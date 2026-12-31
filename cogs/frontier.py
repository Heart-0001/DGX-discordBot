"""「荒野槍聲」後端房間管理 Cog。

每個語音頻道可以同時開好幾桌（games/rooms.py，key = ('frontier', cid, 第幾桌)），透過 cogs/act_live.py 的 WebSocket 互動（協定見 tools/FRONTIER_PROTOCOL.md）：
  上行 {type:'frontier', id, op, ...}
  下行 {type:'frontier', id, ok, data|error}；{type:'frontier-push', data:<RoomView>}
狀態存於 data/frontier.json（只寫這個檔），bot 重啟後自動讀回，有人連回來才繼續。關掉 Activity 的人怎麼處理在 games/presence.py。
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import time
from typing import Any, Optional

from discord.ext import commands

from games import best
from games.frontier_ai import choose_action as ai_choose_action
from games.frontier_cards import CHARS_BY_KEY
from games.frontier_logic import FrontierError, Game
from games.rooms import Key, Rooms

log = logging.getLogger(__name__)

DATA_FILE = os.path.join('data', 'frontier.json')
STATS_FILE = os.path.join('data', 'frontier_stats.json')   # 每人勝敗與角色紀錄
MIN_PLAYERS = 4
MAX_PLAYERS = 7
EXP_MIN_PLAYERS = 3
EXP_MAX_PLAYERS = 8
BOT_UID_MAX = 1000          # 電腦玩家的 uid 用 1..999（Discord uid 不可能這麼小）
BOT_DELAY = 1.6            # 電腦每個動作間隔秒數
PLAY_PAUSE_TARGET = 3.0    # 有人對別人出牌(開火、繳械…)後，電腦先等軌跡動畫播完
PLAY_PAUSE_PLAIN = 1.2     # 其他出牌後的額外停頓
JUDGE_PAUSE = 5.0          # 翻完判定牌，讓真人看清楚結果


def _is_bot_uid(uid: Any) -> bool:
    return isinstance(uid, int) and 0 < uid < BOT_UID_MAX


def _norm_options(raw: Any) -> dict[str, bool]:
    if not isinstance(raw, dict):
        return {'exp_frontier': False, 'exp_events': False}
    return {
        'exp_frontier': bool(raw.get('exp_frontier', False)),
        'exp_events': bool(raw.get('exp_events', False)),
    }


def _player_bounds(opts: dict[str, bool]) -> tuple[int, int]:
    if opts.get('exp_frontier'):
        return EXP_MIN_PLAYERS, EXP_MAX_PLAYERS
    return MIN_PLAYERS, MAX_PLAYERS


class FrontierCog(Rooms, commands.Cog):
    ERROR = FrontierError
    log = log

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.rooms: dict[Key, dict[str, Any]] = {}
        self.watch: dict[Key, dict[int, str]] = {}
        self._lists: dict[tuple[str, int], Any] = {}
        self._timers: dict[Key, asyncio.Task] = {}      # key → timeout task
        self._bot_tasks: dict[Key, asyncio.Task] = {}   # key → 電腦玩家行動 task
        self.stats: dict[str, Any] = self._load_stats()
        self._play_seen: dict[Key, int] = {}            # key → 電腦已看過的 last_play seq
        self._judge_seen: dict[Key, int] = {}           # key → 已讓人看過的判定 seq
        self._roll: Optional[asyncio.Task] = None       # 點名(games/presence.py)
        self._reg_cog()
        self._load()

    async def cog_load(self):
        for room in self.rooms.values():
            room['paused'] = self._playing(room)        # 重啟後先停著，有人連回來才繼續
        self._roll = asyncio.get_running_loop().create_task(self._roll_calls())
        log.info(f'🤠 荒野槍聲已載入（恢復 {len(self.rooms)} 間房）')

    async def cog_unload(self):
        self._unreg_cog()
        for task in [*self._timers.values(), *self._bot_tasks.values(), *filter(None, [self._roll])]:
            task.cancel()
        self._timers.clear()
        self._bot_tasks.clear()

    # ── 存讀檔（只寫 DATA_FILE） ──
    def _backup_bad_file(self):
        bad_path = f'{DATA_FILE}.bad-{int(time.time())}'
        try:
            os.replace(DATA_FILE, bad_path)
            log.warning(f'🤠 已將損壞的存檔改名為 {bad_path}')
        except OSError as e:
            log.warning(f'🤠 損壞存檔改名失敗: {e!r}')

    def _load(self):
        try:
            with open(DATA_FILE, encoding='utf-8') as f:
                raw = json.load(f)
        except FileNotFoundError:
            self.rooms = {}
            return
        except Exception as e:
            log.exception(f'🤠 讀取存檔失敗，改從空狀態啟動: {e!r}')
            self._backup_bad_file()
            self.rooms = {}
            return
        if not isinstance(raw, dict):
            log.warning('🤠 存檔根層級不是 dict，改從空狀態啟動')
            self._backup_bad_file()
            self.rooms = {}
            return
        loaded: dict[Key, dict[str, Any]] = {}
        had_bad = False
        for k, v in raw.items():
            try:
                cid, no = map(int, (k.split(':') + ['1'])[:2])       # 以前一個頻道只有一桌，沒有桌號
                game_data = v.get('game')
                game = Game.from_dict(game_data) if isinstance(game_data, dict) else None
                loaded[('frontier', cid, no)] = {
                    'gid': int(v.get('gid', 0)),
                    'host': int(v['host']) if v.get('host') is not None else None,
                    'members': [{'uid': int(m['uid']), 'name': str(m.get('name') or ''),
                                 **({'bot': True} if m.get('bot') else {})}
                                for m in v.get('members', [])],
                    'options': _norm_options(v.get('options')),
                    'game': game,
                    'deadline': float(v['deadline']) if v.get('deadline') is not None else None,
                    'stats_done': bool(v.get('stats_done', game is not None and game.phase == 'gameover')),
                }
            except Exception as e:
                had_bad = True
                log.warning(f'🤠 略過損壞的房間資料 {k}: {e!r}')
        if had_bad and not loaded:
            self._backup_bad_file()
        self.rooms = loaded

    # ── 戰績（勝敗場、角色） ──
    def _load_stats(self) -> dict[str, Any]:
        try:
            with open(STATS_FILE, encoding='utf-8') as f:
                raw = json.load(f)
            return raw if isinstance(raw, dict) else {}
        except FileNotFoundError:
            return {}
        except Exception as e:
            log.warning(f'🤠 讀取戰績失敗: {e!r}')
            return {}

    def _write_stats(self):
        parent = os.path.dirname(STATS_FILE)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = STATS_FILE + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.stats, f, ensure_ascii=False)
            os.replace(tmp, STATS_FILE)
        except OSError as e:
            log.warning(f'🤠 戰績存檔失敗: {e!r}')

    def _record_stats(self) -> bool:
        changed = False
        for room in self.rooms.values():
            game: Optional[Game] = room.get('game')
            if game is None or game.phase != 'gameover' or room.get('stats_done'):
                continue
            room['stats_done'] = True
            winners = set(game.winner_uids or [])
            for p in game.players:
                uid = p['uid']
                if _is_bot_uid(uid):
                    continue
                st = self.stats.setdefault(str(uid), {'name': '', 'games': 0, 'wins': 0, 'chars': {}})
                st['name'] = p.get('name') or st.get('name', '')
                win = uid in winners
                st['games'] = st.get('games', 0) + 1
                st['wins'] = st.get('wins', 0) + (1 if win else 0)
                if p.get('char'):
                    c = st.setdefault('chars', {}).setdefault(p['char'], [0, 0])
                    c[0] += 1
                    c[1] += 1 if win else 0
            changed = True
        if changed:
            self._write_stats()
        return changed

    def _stats_view(self, uid: int) -> dict[str, Any]:
        st = self.stats.get(str(uid))
        if not st or not st.get('games'):
            return {'games': 0, 'wins': 0, 'rate': None, 'best_char': None, 'top_char': None}
        chars = [(k, v[0], v[1]) for k, v in (st.get('chars') or {}).items()
                 if k in CHARS_BY_KEY and v[0] > 0]
        best = max(chars, key=lambda c: (c[2] / c[1], c[1]), default=None)
        top = max(chars, key=lambda c: (c[1], c[2]), default=None)
        wins = st.get('wins', 0)
        return {
            'games': st['games'],
            'wins': wins,
            'rate': round(wins * 100 / st['games']),
            'best_char': {'name': CHARS_BY_KEY[best[0]].full_name, 'games': best[1], 'wins': best[2],
                          'rate': round(best[2] * 100 / best[1])} if best else None,
            'top_char': {'name': CHARS_BY_KEY[top[0]].full_name, 'games': top[1]} if top else None,
        }

    def _save(self):
        self._record_stats()
        parent = os.path.dirname(DATA_FILE)
        if parent:
            os.makedirs(parent, exist_ok=True)
        payload = {}
        for (_, cid, no), room in self.rooms.items():
            game: Optional[Game] = room.get('game')
            payload[f'{cid}:{no}'] = {
                'gid': room['gid'],
                'host': room['host'],
                'members': room['members'],
                'options': _norm_options(room.get('options')),
                'game': game.to_dict() if game else None,
                'deadline': room.get('deadline'),
                'stats_done': bool(room.get('stats_done')),
            }
        tmp = DATA_FILE + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(payload, f, ensure_ascii=False)
            os.replace(tmp, DATA_FILE)
        except OSError as e:
            log.warning(f'🤠 荒野槍聲存檔失敗: {e!r}')

    # ── 視角、權限與推送 ──
    def _act(self):
        return self.bot.get_cog('ActLiveCog')

    # ── 點名(games/presence.py)要的 ──
    def _max(self, key: Key) -> int:
        return _player_bounds(_norm_options(self.rooms[key].get('options')))[1]

    def _message(self, key: Key, uid: int) -> dict[str, Any]:
        return {'type': 'frontier-push', 'data': self._room_view(key, uid)}

    def _playing(self, room: Optional[dict[str, Any]]) -> bool:
        game: Optional[Game] = room.get('game') if room else None
        return bool(game and game.phase != 'gameover' and game.pending)

    def _say(self, room: dict[str, Any], name: str, back: bool):
        room['game']._log(f'👋 {name} 回來了' if back else f'🚪 {name} 離開了，先由電腦代打')

    def _arm(self, key: Key):
        self._schedule_timeout(key)

    def _drop_room(self, key: Key):
        self._cancel_timer(key)
        t = self._bot_tasks.pop(key, None)
        if t and not t.done():
            t.cancel()
        self.rooms.pop(key, None)
        for d in (self.watch, self._play_seen, self._judge_seen):
            d.pop(key, None)
        self._save()

    def _empty_room_view(self, viewer_uid: Optional[int], *, logged_in: bool) -> dict[str, Any]:
        return {
            'exists': False,
            'status': 'none',
            'logged_in': logged_in,
            'my_uid': str(viewer_uid) if viewer_uid is not None else None,
            'host': None,
            'members': [],
            'options': {'exp_frontier': False, 'exp_events': False},
            'joined': False,
            'is_host': False,
            'can_start': False,
            'min_players': MIN_PLAYERS,
            'max_players': MAX_PLAYERS,
            'deadline': None,
            'can_disband': False,
            'paused': False,
            'watchers': [],
            'game': None,
            'room': 0,
            'my_room': 0,
            'rooms': [],
        }

    def _room_view(self, key: Key, viewer_uid: Optional[int], *, logged_in: bool = True) -> dict[str, Any]:
        room = self.rooms.get(key)
        if not room:
            return {**self._empty_room_view(viewer_uid, logged_in=logged_in), **self._where(key, viewer_uid)}
        opts = _norm_options(room.get('options'))
        min_p, max_p = _player_bounds(opts)
        game: Optional[Game] = room.get('game')
        if game is None:
            status = 'lobby'
        elif game.phase == 'gameover':
            status = 'gameover'
        else:
            status = 'playing'
        joined = viewer_uid is not None and any(m['uid'] == viewer_uid for m in room['members'])
        is_host = viewer_uid is not None and room['host'] == viewer_uid
        game_view = game.view(viewer_uid if viewer_uid is not None else -1) if game else None
        return {
            'exists': True,
            'status': status,
            'logged_in': logged_in,
            'my_uid': str(viewer_uid) if viewer_uid is not None else None,
            'host': str(room['host']) if room['host'] is not None else None,
            'members': [{'uid': str(m['uid']), 'name': m['name'], 'bot': bool(m.get('bot')),
                         'stats': None if m.get('bot') else self._stats_view(m['uid'])} for m in room['members']],
            'options': opts,
            'joined': joined,
            'is_host': is_host,
            'can_start': status == 'lobby' and is_host and min_p <= len(room['members']) <= max_p,
            'min_players': min_p,
            'max_players': max_p,
            'deadline': room.get('deadline') if status == 'playing' else None,
            'can_disband': self._may_disband(key, viewer_uid),
            'paused': self._deserted(room),
            'watchers': self._watchers(key, viewer_uid),
            'game': game_view,
            **self._where(key, viewer_uid),
        }

    async def _notify_room_error(self, key: Key, targets: set[int], text: str):
        act = self._act()
        if not act:
            return
        for uid in targets:
            await act.send_channel_user(key[1], uid, {'type': 'toast', 'text': text, 'ok': False})

    # ── 逾時計時器 ──
    def _cancel_timer(self, key: Key):
        old = self._timers.pop(key, None)
        if old and not old.done() and old is not asyncio.current_task():      # 逾時自己會走到這裡：不能把自己取消，不然新畫面推不出去
            old.cancel()

    def _update_deadline(self, room: dict[str, Any]):
        game: Optional[Game] = room.get('game')
        if not game or game.phase == 'gameover' or not game.pending:
            room['deadline'] = None
        else:
            room['deadline'] = time.time() + float(game.pending.get('timeout_sec', 20))

    def _schedule_timeout(self, key: Key):
        self._cancel_timer(key)
        room = self.rooms.get(key)
        if not room:
            return
        game: Optional[Game] = room.get('game')
        dl = room.get('deadline')
        if not game or game.phase == 'gameover' or not game.pending or dl is None:
            return
        seq = game.step_seq
        delay = max(0.05, dl - time.time())
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._timers[key] = loop.create_task(self._timeout_worker(key, seq, delay))

    async def _timeout_worker(self, key: Key, expected_seq: int, delay: float):
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            return
        room = self.rooms.get(key)
        if not room:
            return
        game: Optional[Game] = room.get('game')
        if not game or game.phase == 'gameover' or game.step_seq != expected_seq:
            return
        try:
            game.timeout()
        except Exception as e:
            log.exception(f'🤠 房間 {key} 逾時處理失敗，嘗試強制推進: {e!r}')
            recovered = False
            try:
                game._set_pending(None)
                game._advance()
                recovered = game.step_seq != expected_seq
            except Exception as e2:
                log.exception(f'🤠 房間 {key} 強制推進也失敗，重置回大廳: {e2!r}')
            if not recovered:
                targets = {m['uid'] for m in room['members']}
                act = self._act()
                if act and room.get('gid'):
                    targets.update(u for u in act.users_in(key[1]) if self._in_voice(room['gid'], key[1], u))
                self._cancel_timer(key)
                room['game'] = None
                room['deadline'] = None
                self._save()
                await self._notify_room_error(key, targets, '荒野槍聲發生異常，已自動回到大廳')
                await self._push(key)
                return
        self._update_deadline(room)
        self._save()
        self._schedule_timeout(key)
        await self._push(key)
        self._kick_bots(key)

    # ── 電腦玩家（隨便出牌） ──
    def _pending_bot(self, room: dict[str, Any]) -> Optional[int]:
        game: Optional[Game] = room.get('game')
        if not self._playing(room) or room.get('paused'):
            return None
        bots = {m['uid'] for m in room['members'] if m.get('bot')} | (room.get('gone') or set()) | self._auto_uids()
        if not bots:
            return None
        pend = game.pending
        uids = [pend['uid']] if pend.get('uid') is not None else list(pend.get('uids') or [])
        for u in uids:
            if int(u) in bots:
                return int(u)
        return None

    def _kick_bots(self, key: Key):
        room = self.rooms.get(key)
        if not room or self._pending_bot(room) is None:
            return
        t = self._bot_tasks.get(key)
        if t and not t.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._bot_tasks[key] = loop.create_task(self._bot_loop(key))

    @staticmethod
    def _bot_pick(acts: list[dict[str, Any]]) -> dict[str, Any]:
        ends = [a for a in acts if a.get('action') == 'end_play']
        rest = [a for a in acts if a.get('action') not in ('end_play', 'ability')]
        if ends and (not rest or random.random() < 0.3):
            return ends[0]
        if rest:
            # 能出牌就出，回應時盡量閃 / 自救
            good = [a for a in rest if a.get('action') in ('dodge', 'whiskey', 'discard_bang', 'counter')]
            if good and random.random() < 0.8:
                return random.choice(good)
            return random.choice(rest)
        return random.choice(acts)

    async def _bot_loop(self, key: Key):
        try:
            for _ in range(400):
                await asyncio.sleep(BOT_DELAY)
                room = self.rooms.get(key)
                if not room:
                    return
                u = self._pending_bot(room)
                if u is None:
                    return
                game: Game = room['game']
                lj = getattr(game, 'last_judge', None)
                if lj and lj.get('seq') != self._judge_seen.get(key):
                    self._judge_seen[key] = lj.get('seq')
                    await asyncio.sleep(JUDGE_PAUSE)   # 讓真人看清楚判定結果
                    room = self.rooms.get(key)
                    if not room or room['game'] is not game or self._pending_bot(room) != u:
                        continue
                lp = getattr(game, 'last_play', None)
                if lp and lp.get('seq') != self._play_seen.get(key):
                    first = key not in self._play_seen
                    self._play_seen[key] = lp.get('seq')
                    if not first:
                        # 讓真人看清楚剛剛誰對誰出了什麼牌
                        await asyncio.sleep(PLAY_PAUSE_TARGET if lp.get('target_uid') is not None else PLAY_PAUSE_PLAIN)
                        room = self.rooms.get(key)
                        if not room or room['game'] is not game or self._pending_bot(room) != u:
                            continue
                prev = game.step_seq
                done = moved = False
                acts = game.legal_actions(u) or []
                random.shuffle(acts)
                for _try in range(6):
                    if not acts:
                        break
                    a = None
                    if _try == 0 and u in self._auto_uids():      # 自己開的代打用最強的算法
                        try:
                            a = await best.ask('frontier', game, u, room['deadline'] - time.time() if room.get('deadline') else None)
                        except Exception as e:
                            log.exception(f'🤠 {key} 代打想不出來，改用一般電腦: {e!r}')
                        if self.rooms.get(key) is not room or room['game'] is not game or game.step_seq != prev or self._pending_bot(room) != u:
                            moved = True                          # 想的時候本人自己出了、時間到、解散
                            break
                    if _try == 0 and a not in acts:
                        try:
                            a = ai_choose_action(game, u, acts)
                        except Exception as e:
                            log.warning(f'🤠 電腦 AI 出錯，改隨機: {e!r}')
                    if a is None:
                        a = self._bot_pick(acts)
                    try:
                        game.act(u, a)
                        done = True
                        break
                    except FrontierError:
                        acts = [x for x in acts if x is not a]
                if moved:
                    continue
                if not done:
                    try:
                        game.timeout()
                    except Exception as e:
                        log.warning(f'🤠 電腦玩家 {u} 無法行動，停止: {e!r}')
                        return
                if game.step_seq != prev:
                    self._update_deadline(room)
                    self._schedule_timeout(key)
                self._save()
                await self._push(key)
        except asyncio.CancelledError:
            return
        except Exception as e:
            log.exception(f'🤠 房間 {key} 電腦玩家出錯: {e!r}')

    # ── WebSocket 入口（由 ActLiveCog 呼叫） ──
    async def op(self, ws, gid: int, cid: int, sess: Optional[dict], m: dict):
        rid = m.get('id')
        name = str(m.get('op') or '')
        if not cid:
            await self._reply(ws, rid, error='找不到語音頻道，請在語音頻道中開啟 Activity')
            return
        if not sess:
            # 未登入者不回傳房間與成員資訊
            if name in ('state', 'watch'):
                await self._reply(ws, rid, data=self._empty_room_view(None, logged_in=False))
            else:
                await self._reply(ws, rid, error='要先授權登入才能玩（重開 Activity 時按「授權」）')
            return
        uid = int(sess['id'])
        uname = str(sess.get('name') or f'玩家{uid % 1000}')
        if name == 'emote':                  # 丟表情：不能動到點名 / 倒數 / 存檔 / 推播
            try:
                await self._op_emote('frontier', cid, uid, uname, m)
            except FrontierError as e:
                await self._reply(ws, rid, error=str(e))
                return
            except Exception as e:
                log.exception(f'🤠 荒野槍聲丟表情失敗: {e!r}')
                await self._reply(ws, rid, error='出了點問題，等一下再試')
                return
            await self._reply(ws, rid, data=None)
            return
        key, seat, more = self._pick('frontier', cid, uid, m.get('room')), self._seat('frontier', cid, uid), []
        for k in {key, seat} & set(self.rooms):
            await self._welcome(k, uid)
        if name in ('state', 'watch'):       # watch = 打開 / 關掉這一桌的畫面
            off = name == 'watch' and m.get('on') is False
            if off:
                key = ('frontier', cid, 0)
            elif not self._may_look(key, uid):
                await self._reply(ws, rid, error='請先加入這個語音頻道才能查看牌桌')
                return
            for mem in self.rooms[key]['members'] if key in self.rooms and sess.get('name') else ():
                if mem['uid'] == uid:
                    mem['name'] = sess['name']
            moved = self._look(key, uid, None if off else uname) if name == 'watch' else []
            await self._reply(ws, rid, data=self._room_view(key, uid, logged_in=True))
            for k in moved:
                await self._push(k)
            return
        before = {x['uid'] for x in self.rooms[key]['members'] if not x.get('bot')} if key in self.rooms else set()
        try:
            push = False
            if name in ('new', 'create', 'join'):        # create：還沒更新的舊畫面
                key, old = self._sit(key, gid, uid, uname, new=name == 'new')
                more = [old, *self._look(key, uid, uname)]
                push = True
            elif name == 'leave':
                push = self._op_leave(key, uid)
                if push:
                    before, more = {uid}, [key, *self._look(key, uid, None)]
                    key = ('frontier', cid, 0)
            elif name == 'set_options':
                push = self._op_set_options(key, uid, m)
            elif name == 'start':
                push = self._op_start(key, uid)
            elif name == 'act':
                push = self._op_act(key, uid, m.get('action'))
            elif name == 'auto_dodge':
                raw_enabled = m.get('enabled')
                if not isinstance(raw_enabled, bool):
                    raise FrontierError('enabled 必須是布林值')
                push = self._op_auto_dodge(key, uid, raw_enabled)
            elif name == 'auto':
                self._toggle_auto(uid, m)
                push = False
            elif name == 'rematch':
                push = self._op_rematch(key, uid)
            elif name == 'lobby':
                push = self._op_lobby(key, uid)
            elif name == 'disband':
                push = self._op_disband(key, uid)
            elif name == 'add_bot':
                push = self._op_add_bot(key, uid)
            elif name == 'remove_bot':
                push = self._op_remove_bot(key, uid)
            else:
                await self._reply(ws, rid, error=f'不支援的操作：{name}')
                return
            data = self._room_view(key, uid, logged_in=True)
        except FrontierError as e:
            await self._reply(ws, rid, error=str(e))
            return
        except Exception as e:
            log.exception(f'🤠 荒野槍聲操作 {name} 失敗: {e!r}')
            await self._reply(ws, rid, error='出了點問題，等一下再試')
            return

        await self._reply(ws, rid, data=data)
        if push:
            for k in {k for k in (key, *more) if k and k[2]}:
                await self._push(k, before)
                self._kick_bots(k)

    # ── 各操作實作 ──
    def _enter(self, key: Key, gid: int, uid: int, uname: str):
        room = self.rooms.get(key)
        existing = next((m for m in room['members'] if m['uid'] == uid), None) if room else None
        if existing:
            # 已入座玩家允許暫離語音後重連，不踢掉
            existing['name'] = uname
            self._save()
            return
        if not self._in_voice((room['gid'] if room else 0) or gid, key[1], uid):
            raise FrontierError('請先加入這個語音頻道才能加入牌桌')
        if room is None:
            room = self.rooms[key] = {'gid': gid, 'host': uid, 'members': [], 'options': _norm_options(None), 'game': None, 'deadline': None}
        elif self._playing(room):
            raise FrontierError('牌局正在進行中，請等這局結束再加入')
        elif len(room['members']) >= self._max(key):
            bot = next((m for m in reversed(room['members']) if m.get('bot')), None)
            if bot is None:
                raise FrontierError(f'房間已滿（最多 {self._max(key)} 人），可以在這裡觀戰')
            room['members'].remove(bot)          # 真人優先，電腦讓位
        room['members'].append({'uid': uid, 'name': uname})
        self._save()

    def _op_leave(self, key: Key, uid: int) -> bool:
        room = self.rooms.get(key)
        if room is None:
            return False
        game: Optional[Game] = room.get('game')
        if game is not None and game.phase != 'gameover':
            raise FrontierError('牌局進行中不能離開座位（斷線重連會接回原位）')
        if not any(m['uid'] == uid for m in room['members']):
            raise FrontierError('你不在這間房裡')
        self._leave_room(key, {uid})
        return True

    def _op_set_options(self, key: Key, uid: int, m: dict[str, Any]) -> bool:
        room = self.rooms.get(key)
        if room is None:
            raise FrontierError('還沒有建立房間')
        if room.get('game') is not None and room['game'].phase != 'gameover':
            raise FrontierError('牌局進行中不能修改模組設定')
        if room['host'] != uid:
            raise FrontierError('只有房主可以切換擴充模組')
        opts = _norm_options(room.get('options'))
        for key in ('exp_frontier', 'exp_events'):
            if key in m:
                if not isinstance(m[key], bool):
                    raise FrontierError(f'{key} 必須是布林值')
                opts[key] = m[key]
        if not opts['exp_frontier'] and len(room['members']) > MAX_PLAYERS:
            raise FrontierError(f'目前有 {len(room["members"])} 人，關閉邊城擴充前需先減至 {MAX_PLAYERS} 人以內')
        room['options'] = opts
        self._save()
        return True

    def _op_start(self, key: Key, uid: int) -> bool:
        room = self.rooms.get(key)
        if room is None:
            raise FrontierError('還沒有建立房間')
        if room.get('game') is not None and room['game'].phase != 'gameover':
            raise FrontierError('牌局已經開始了')
        if room['host'] != uid:
            raise FrontierError('只有房主可以開始遊戲')
        opts = _norm_options(room.get('options'))
        min_p, max_p = _player_bounds(opts)
        if not (min_p <= len(room['members']) <= max_p):
            raise FrontierError(f'需要 {min_p}–{max_p} 人才能開始（目前 {len(room["members"])} 人）')
        players = [(m['uid'], m['name']) for m in room['members']]
        game = Game(players, exp_frontier=opts['exp_frontier'], exp_events=opts['exp_events'])
        room['game'] = game
        room['stats_done'] = False
        self._update_deadline(room)
        self._save()
        self._schedule_timeout(key)
        return True

    def _op_act(self, key: Key, uid: int, action: Any) -> bool:
        room = self.rooms.get(key)
        if room is None or room.get('game') is None:
            raise FrontierError('目前沒有進行中的牌局')
        game: Game = room['game']
        prev_seq = game.step_seq
        game.act(uid, action)
        if game.step_seq != prev_seq:
            self._update_deadline(room)
            self._schedule_timeout(key)
        self._save()
        return True

    def _op_auto_dodge(self, key: Key, uid: int, enabled: bool) -> bool:
        room = self.rooms.get(key)
        if room is None or room.get('game') is None:
            raise FrontierError('目前沒有進行中的牌局')
        game: Game = room['game']
        game.set_auto_dodge(uid, enabled)
        self._save()
        return False

    def _op_rematch(self, key: Key, uid: int) -> bool:
        room = self.rooms.get(key)
        if room is None:
            raise FrontierError('找不到房間')
        if room.get('game') is not None and room['game'].phase != 'gameover':
            raise FrontierError('這一局還沒結束')
        if not any(m['uid'] == uid for m in room['members']):
            raise FrontierError('你不在這間房裡')
        opts = _norm_options(room.get('options'))
        min_p, max_p = _player_bounds(opts)
        if not (min_p <= len(room['members']) <= max_p):
            raise FrontierError(f'需要 {min_p}–{max_p} 人才能再來一局（目前 {len(room["members"])} 人）')
        players = [(m['uid'], m['name']) for m in room['members']]
        room['game'] = Game(players, exp_frontier=opts['exp_frontier'], exp_events=opts['exp_events'])
        room['stats_done'] = False
        self._update_deadline(room)
        self._save()
        self._schedule_timeout(key)
        return True

    def _op_lobby(self, key: Key, uid: int) -> bool:
        room = self.rooms.get(key)
        if room is None:
            return False
        if not any(m['uid'] == uid for m in room['members']):
            raise FrontierError('你不在這間房裡')
        if room.get('game') is not None and room['game'].phase != 'gameover':
            raise FrontierError('牌局進行中不能退回大廳')
        self._cancel_timer(key)
        room['game'] = None
        room['deadline'] = None
        self._save()
        return True

    def _op_disband(self, key: Key, uid: int) -> bool:
        room = self.rooms.get(key)
        if room is None:
            return False
        if not self._may_disband(key, uid):
            raise FrontierError('只有房主可以解散牌桌')
        self._drop_room(key)
        log.info(f'🤠 房間 {key} 被 {uid} 解散')
        return True

    def _lobby_host_room(self, key: Key, uid: int) -> dict[str, Any]:
        room = self.rooms.get(key)
        if room is None:
            raise FrontierError('還沒有建立房間')
        if room['host'] != uid:
            raise FrontierError('只有房主可以加減電腦玩家')
        if room.get('game') is not None and room['game'].phase != 'gameover':
            raise FrontierError('牌局進行中不能加減電腦玩家')
        return room

    def _op_add_bot(self, key: Key, uid: int) -> bool:
        room = self._lobby_host_room(key, uid)
        _, max_p = _player_bounds(_norm_options(room.get('options')))
        if len(room['members']) >= max_p:
            raise FrontierError(f'房間已滿（最多 {max_p} 人）')
        used = {m['uid'] for m in room['members']}
        n = next(i for i in range(1, BOT_UID_MAX) if i not in used)
        room['members'].append({'uid': n, 'name': f'🤖電腦{n}', 'bot': True})
        self._save()
        return True

    def _op_remove_bot(self, key: Key, uid: int) -> bool:
        room = self._lobby_host_room(key, uid)
        bots = [m for m in room['members'] if m.get('bot')]
        if not bots:
            raise FrontierError('沒有電腦玩家')
        room['members'].remove(bots[-1])
        self._save()
        return True

    @staticmethod
    async def _reply(ws, rid, data=None, error: str = ''):
        if ws.closed:
            return
        msg = {'type': 'frontier', 'id': rid, 'ok': not error}
        if error:
            msg['error'] = error
        else:
            msg['data'] = data
        try:
            await ws.send_json(msg)
        except (ConnectionResetError, RuntimeError):
            pass


async def setup(bot: commands.Bot):
    await bot.add_cog(FrontierCog(bot))
