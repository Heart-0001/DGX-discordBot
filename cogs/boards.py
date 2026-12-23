"""桌遊房間 Cog：霧港議會、暮影王庭、大老二、UNO、日本麻將、象棋、西洋棋共用。協定見 tools/BOARD_PROTOCOL.md。

每個語音頻道、每款遊戲各一間房，走 cogs/act_live.py 的 WebSocket：
  上行 {type:'board', id, game, op, ...}；下行 {type:'board', id, ok, data|error}、{type:'board-push', game, data}
狀態存 data/boards.json，重啟後接著玩；戰績存 data/boards_stats.json。關掉 Activity 的人怎麼處理在 games/presence.py。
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

from games.bigtwo import BigTwoGame
from games.board_base import BOT_UID_MAX, BoardError, BoardGame
from games.duel import ChessGame, XiangqiGame
from games.dusk import DuskGame
from games.harbor import HarborGame
from games.presence import Presence
from games.riichi import RiichiGame
from games.uno import UnoGame

log = logging.getLogger(__name__)

DATA_FILE = os.path.join('data', 'boards.json')
STATS_FILE = os.path.join('data', 'boards_stats.json')
GAMES: dict[str, type[BoardGame]] = {g.KEY: g for g in (HarborGame, DuskGame, BigTwoGame, UnoGame, RiichiGame, XiangqiGame, ChessGame)}
BOT_DELAY = 1.5
BOT_FAST = 0.3            # 大家同時按的步驟(投票…)不用演；下棋本來就要想，也不用另外等
EVENT_PAUSE = 2.2         # 有大字提示時，電腦多等一下讓人看完
SPEED = 1.0               # 上面這些停頓的倍率(測試設 0)
AWAY_AFTER = 2            # 連續逾時幾次就先由電腦代打

Key = tuple[str, int]     # (game, cid)


def _write_json(path: str, data: Any):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    tmp = path + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError as e:
        log.warning(f'🎲 存檔失敗 {path}: {e!r}')


def _read_json(path: str) -> dict:
    try:
        with open(path, encoding='utf-8') as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            return raw
        raise ValueError('根層級不是 dict')
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log.warning(f'🎲 讀取 {path} 失敗，改從空狀態開始: {e!r}')
        try:
            os.replace(path, f'{path}.bad-{int(time.time())}')
        except OSError:
            pass
        return {}


class BoardsCog(Presence, commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.rooms: dict[Key, dict[str, Any]] = {}
        self.stats: dict[str, Any] = _read_json(STATS_FILE)
        self._timers: dict[Key, asyncio.Task] = {}
        self._bots: dict[Key, asyncio.Task] = {}
        self._roll: Optional[asyncio.Task] = None
        self.watch: dict[Key, dict[int, str]] = {}      # 正開著這款畫面的人：uid → 名字(觀戰名單)
        self._load()

    async def cog_load(self):
        for room in self.rooms.values():
            room['paused'] = self._playing(room)         # 重啟後先停著，有人連回來才繼續
        self._roll = asyncio.get_running_loop().create_task(self._roll_calls())
        log.info(f'🎲 桌遊已載入（恢復 {len(self.rooms)} 間房）')

    async def cog_unload(self):
        for t in [*self._timers.values(), *self._bots.values(), *filter(None, [self._roll])]:
            t.cancel()

    # ── 存讀檔 ──
    def _load(self):
        for k, v in _read_json(DATA_FILE).items():
            try:
                name, cid = k.split(':')
                cls = GAMES[name]
                self.rooms[(name, int(cid))] = {
                    'gid': int(v['gid']), 'host': int(v['host']), 'members': v['members'],
                    'options': cls.norm_options(v.get('options')), 'deadline': v.get('deadline'),
                    'game': cls.from_dict(v['game']) if v.get('game') else None,
                    'counted': bool(v.get('counted')), 'totals': v.get('totals') or {}, 'away': {},
                }
            except Exception as e:
                log.warning(f'🎲 略過壞掉的房間 {k}: {e!r}')

    def _save(self):
        for (name, _), room in self.rooms.items():
            g = room['game']
            if g and g.phase == 'gameover' and not room['counted']:
                room['counted'] = True
                for uid, pts in g.points().items():
                    room['totals'][str(uid)] = round(room['totals'].get(str(uid), 0) + pts, 1)
                self._count(name, g)
        _write_json(DATA_FILE, {f'{n}:{c}': {
            'gid': r['gid'], 'host': r['host'], 'members': r['members'], 'options': r['options'],
            'deadline': r['deadline'], 'counted': r['counted'], 'totals': r['totals'], 'game': r['game'].to_dict() if r['game'] else None,
        } for (n, c), r in self.rooms.items()})

    def _count(self, name: str, g: BoardGame):
        if not g.COUNT_BOTS and any(p['uid'] < BOT_UID_MAX for p in g.players):
            return
        wins = set(g.winner_uids)
        for p in g.players:
            if p['uid'] < BOT_UID_MAX:
                continue
            st = self.stats.setdefault(name, {}).setdefault(str(p['uid']), {'games': 0, 'wins': 0})
            st['name'] = p['name']
            st['games'] += 1
            st['wins'] += p['uid'] in wins
            st['draws'] = st.get('draws', 0) + (not wins)
        _write_json(STATS_FILE, self.stats)

    # ── 視角與推送 ──
    @staticmethod
    def _playing(room: Optional[dict]) -> bool:
        return bool(room and room['game'] and room['game'].phase != 'gameover')

    def _cid(self, key: Key) -> int:
        return key[1]

    def _say(self, room: dict, name: str, back: bool):
        g = room['game']
        icon, title = ('👋', f'{name} 回來了') if back else ('🚪', f'{name} 離開了')
        g.log(f'{icon} {title}' + ('' if back else '，先由電腦代打'))
        g.announce(icon, title, '' if back else '先由電腦代打，回來就能接著玩')

    def _view(self, key: Key, uid: Optional[int]) -> dict[str, Any]:
        name, _ = key
        cls, room = GAMES[name], self.rooms.get(key)
        out: dict[str, Any] = {
            'game_key': name, 'status': 'none', 'logged_in': uid is not None, 'my_uid': str(uid) if uid is not None else None,
            'host': None, 'members': [], 'options': cls.norm_options({}), 'joined': False, 'is_host': False,
            'why': '', 'min': cls.MIN, 'max': cls.MAX, 'deadline': None, 'now': time.time(), 'away': False, 'game': None,
            'watchers': [], 'scored': cls.points is not BoardGame.points, 'paused': False,
        }
        if not room or uid is None:
            return out
        g = room['game']
        st = self.stats.get(name, {})
        members = []
        for m in room['members']:
            x = st.get(str(m['uid'])) or {}
            members.append({'uid': str(m['uid']), 'name': m['name'], 'bot': bool(m.get('bot')),
                            'games': x.get('games', 0), 'wins': x.get('wins', 0), 'draws': x.get('draws', 0),
                            'total': room['totals'].get(str(m['uid']), 0),
                            'away': room['away'].get(m['uid'], 0) >= AWAY_AFTER})
        out.update(status='lobby' if not g else 'playing' if self._playing(room) else 'gameover', host=str(room['host']),
                   members=members, options=room['options'], joined=any(m['uid'] == uid for m in room['members']),
                   is_host=room['host'] == uid, why=cls.check(len(members), room['options']),
                   deadline=room['deadline'], away=room['away'].get(uid, 0) >= AWAY_AFTER,
                   can_disband=self._may_disband(key, uid), paused=self._deserted(room), watchers=self._watchers(key, room, uid), game=g.view(uid) if g else None)
        return out

    def _watchers(self, key: Key, room: dict, viewer: Optional[int] = None) -> list[str]:
        """正在看、沒下場的人；給某個人看的名單不列他自己"""
        act = self.bot.get_cog('ActLiveCog')
        here = act.users_in(key[1]) if act else set()
        seated = {m['uid'] for m in room['members']}
        return [n for u, n in self.watch.get(key, {}).items() if u in here and u not in seated and u != viewer]

    async def left(self, cid: int, uid: int, quit_: bool = False):
        """有人斷線(cogs/act_live.py 通知)：從觀戰名單拿掉；下場的人由點名處理。同一個人還開著別的視窗就不動"""
        act = self.bot.get_cog('ActLiveCog')
        if act and uid in act.users_in(cid):
            return
        if quit_:
            self._note_quit(cid, uid)
        for key, seen in list(self.watch.items()):
            if key[1] != cid or seen.pop(uid, None) is None:
                continue
            room = self.rooms.get(key)
            if room and not any(m['uid'] == uid for m in room['members']):
                await self._push(key)

    async def _push(self, key: Key, also: Optional[set[int]] = None):
        act = self.bot.get_cog('ActLiveCog')
        if not act:
            return
        room, cid = self.rooms.get(key), key[1]
        targets = set(also or ())
        if room:
            targets |= {m['uid'] for m in room['members'] if not m.get('bot')}
        targets |= {u for u in act.users_in(cid) if not room or self._in_voice(room['gid'], cid, u)}     # 房間收掉了：開著的人都要知道
        for uid in targets:
            try:
                await act.send_channel_user(cid, uid, {'type': 'board-push', 'game': key[0], 'data': self._view(key, uid)})
            except Exception as e:
                log.warning(f'🎲 推送給 {uid} 失敗: {e!r}')

    # ── 倒數 ──
    def _arm(self, key: Key):
        old = self._timers.pop(key, None)
        if old and old is not asyncio.current_task():
            old.cancel()
        room = self.rooms.get(key)
        if self._playing(room) and room['deadline']:
            self._timers[key] = asyncio.get_running_loop().create_task(self._timeout(key, room['game'], room['game'].step_seq, room['deadline']))

    def _after(self, key: Key, prev_seq: Optional[int]):
        """動作之後：進到下一步就重設倒數，然後存檔。"""
        room = self.rooms[key]
        g = room['game']
        if g.step_seq != prev_seq:
            room['deadline'] = time.time() + g.pending['timeout_sec'] if self._playing(room) else None
            self._arm(key)
        self._save()

    async def _timeout(self, key: Key, game: BoardGame, seq: int, deadline: float):
        await asyncio.sleep(max(0.05, deadline - time.time()))
        room = self.rooms.get(key)
        if not room or room['game'] is not game or not self._playing(room) or game.step_seq != seq:
            return
        for uid in game.pending_uids() if not game.pending.get('soft') else ():      # soft：不按也沒關係的步驟(不鳴牌、看結果)
            room['away'][uid] = room['away'].get(uid, 0) + 1
        try:
            game.timeout()
        except Exception as e:
            log.exception(f'🎲 {key} 逾時處理失敗，退回大廳: {e!r}')
            room.update(game=None, deadline=None)
            self._save()
        else:
            self._after(key, seq)
        await self._push(key)
        self._kick_bots(key)

    # ── 電腦玩家(含代打離開的人) ──
    def _next_bot(self, room: Optional[dict]) -> Optional[tuple[int, Optional[dict]]]:
        """接下來哪個電腦要動：(uid, 沒輪到也要做的動作)；都不用就 None。"""
        if not self._playing(room) or room.get('paused'):
            return None
        g = room['game']
        extra = g.bot_extra()
        if extra:
            return g.players[extra[0]]['uid'], extra[1]
        auto = {m['uid'] for m in room['members'] if m.get('bot')}
        auto |= {u for u, n in room['away'].items() if n >= AWAY_AFTER} | (room.get('gone') or set())
        uid = next((u for u in g.pending_uids() if u in auto), None)
        return None if uid is None else (uid, None)

    def _kick_bots(self, key: Key):
        t = self._bots.get(key)
        if (t and not t.done()) or self._next_bot(self.rooms.get(key)) is None:
            return
        self._bots[key] = asyncio.get_running_loop().create_task(self._bot_loop(key))

    @staticmethod
    def _tell_time(room: dict):
        """動作之前告訴遊戲這一步還剩幾秒(對弈計時用；倒數以房間的 deadline 為準，重啟也不會亂)。"""
        room['game'].remaining = max(0.0, room['deadline'] - time.time()) if room['deadline'] else None

    async def _bot_loop(self, key: Key):
        while True:
            room = self.rooms.get(key)
            if self._next_bot(room) is None:
                return
            game = room['game']
            ev = (game.s['event'] or {}).get('seq')
            kind, new = game.pending['kind'], ev != room.get('seen_ev')
            fast = kind == 'move' or (kind in ('reveal', 'vote', 'quest') and not new)
            wait, now = game.bot_wait(), (game.step_seq, game.bot_extra())
            await asyncio.sleep(SPEED * (wait if wait is not None else BOT_FAST if fast else BOT_DELAY + (EVENT_PAUSE if new else 0)))
            room['seen_ev'] = ev
            room = self.rooms.get(key)
            nxt = self._next_bot(room)
            if nxt is None:
                return
            if room['game'] is not game or (game.step_seq, game.bot_extra()) != now:
                continue                         # 等的時候有人先動了：重新算要停多久
            uid, action = nxt
            seq, seat = game.step_seq, game.seat_of(uid)
            try:
                action = action or await game.think(seat)
            except Exception as e:
                log.exception(f'🎲 {key} 電腦玩家想不出來，改用預設動作: {e!r}')
                action = game.default_action(seat)
            if self.rooms.get(key) is not room or room['game'] is not game or game.step_seq != seq or self._next_bot(room) != nxt:
                continue                         # 想的時候有人悔棋、認輸、解散，或本人回來了
            self._tell_time(room)
            try:
                game.act(uid, action)
            except Exception as e:
                log.exception(f'🎲 {key} 電腦玩家出錯，改用預設動作: {e!r}')
                try:
                    game.act(uid, game.default_action(seat))
                except Exception as e2:
                    log.exception(f'🎲 {key} 預設動作也失敗，等倒數處理: {e2!r}')
                    return
            self._after(key, seq)
            await self._push(key)

    # ── WebSocket 入口 ──
    async def op(self, ws, gid: int, cid: int, sess: Optional[dict], m: dict):
        rid, name, game = m.get('id'), str(m.get('op') or ''), m.get('game')
        uid = int(sess['id']) if sess else None
        try:
            if not cid:
                raise BoardError('找不到語音頻道，請在語音頻道中開啟 Activity')
            if name == 'hub':        # 遊戲選單：每款目前的狀態
                await self._reply(ws, rid, {'rooms': {k: self._brief((k, cid)) for k in GAMES} if sess else {}})
                return
            if not isinstance(game, str) or game not in GAMES:
                raise BoardError('沒有這款遊戲')
            key: Key = (game, cid)
            if uid is not None:
                await self._welcome(key, uid)
            room = self.rooms.get(key)
            if name in ('state', 'watch'):       # watch = 打開 / 關掉這款的畫面，順便進出觀戰名單
                if room and uid is not None and not any(x['uid'] == uid for x in room['members']) \
                        and not self._in_voice(room['gid'], cid, uid):
                    raise BoardError('請先加入這個語音頻道才能查看牌桌')
                was = self._watchers(key, room) if room else []
                if name == 'watch' and uid is not None:
                    self.watch.setdefault(key, {}).pop(uid, None)
                    if m.get('on') is not False:
                        self.watch[key][uid] = str(sess.get('name') or f'玩家{uid % 1000}')
                await self._reply(ws, rid, self._view(key, uid))
                if room and self._watchers(key, room) != was:
                    await self._push(key)
                return
            if uid is None:
                raise BoardError('要先授權登入才能玩（重開 Activity 時按「授權」）')
            fn = getattr(self, f'_op_{name}', None) if name in OPS else None
            if fn is None:
                raise BoardError(f'不支援的操作：{name}')
            before = {x['uid'] for x in room['members'] if not x.get('bot')} if room else set()
            uname = str(sess.get('name') or f'玩家{uid % 1000}')
            fn(key, gid, uid, uname, m)
        except BoardError as e:
            await self._reply(ws, rid, error=str(e))
            return
        except Exception as e:
            log.exception(f'🎲 {game} 操作 {name} 失敗: {e!r}')
            await self._reply(ws, rid, error='出了點問題，等一下再試')
            return
        await self._reply(ws, rid, self._view(key, uid))
        await self._push(key, before)
        self._kick_bots(key)

    def _brief(self, key: Key) -> dict[str, Any]:
        room = self.rooms.get(key)
        return {'status': 'none' if not room else 'playing' if self._playing(room) else 'lobby',
                'n': len(room['members']) if room else 0}

    # ── 各操作 ──
    def _room(self, key: Key) -> dict[str, Any]:
        room = self.rooms.get(key)
        if room is None:
            raise BoardError('還沒有建立房間')
        return room

    def _lobby(self, key: Key, uid: int, host: bool = True) -> dict[str, Any]:
        room = self._room(key)
        if self._playing(room):
            raise BoardError('牌局進行中不能這樣做')
        if host and room['host'] != uid:
            raise BoardError('只有房主可以這樣做')
        return room

    def _op_join(self, key: Key, gid: int, uid: int, uname: str, m: dict):
        room = self.rooms.get(key)
        mine = next((x for x in room['members'] if x['uid'] == uid), None) if room else None
        if mine:
            mine['name'] = uname
            room['away'].pop(uid, None)
            return
        if not self._in_voice(room['gid'] if room else gid, key[1], uid):
            raise BoardError('請先加入這個語音頻道')
        if room is None:
            room = self.rooms[key] = {'gid': gid, 'host': uid, 'members': [], 'options': GAMES[key[0]].norm_options({}),
                                      'game': None, 'deadline': None, 'counted': False, 'totals': {}, 'away': {}}
        elif self._playing(room):
            raise BoardError('牌局進行中，等這局結束再加入')
        elif len(room['members']) >= GAMES[key[0]].MAX:
            bot = next((x for x in reversed(room['members']) if x.get('bot')), None)
            if bot is None:
                raise BoardError(f'座位滿了（{GAMES[key[0]].MAX} 人），可以在這裡觀戰')
            room['members'].remove(bot)          # 真人優先，電腦讓位
        room['members'].append({'uid': uid, 'name': uname})
        self._save()

    def _op_leave(self, key: Key, gid: int, uid: int, uname: str, m: dict):
        self._lobby(key, uid, host=False)
        self._leave_room(key, {uid})

    def _op_options(self, key: Key, gid: int, uid: int, uname: str, m: dict):
        room = self._lobby(key, uid)
        new = m.get('options')
        if not isinstance(new, dict):
            raise BoardError('設定格式錯誤')
        room['options'] = GAMES[key[0]].norm_options({**room['options'], **new})
        self._save()

    def _op_add_bot(self, key: Key, gid: int, uid: int, uname: str, m: dict):
        room = self._lobby(key, uid)
        if len(room['members']) >= GAMES[key[0]].MAX:
            raise BoardError('房間已滿')
        used = {x['uid'] for x in room['members']}
        n = next(i for i in range(1, BOT_UID_MAX) if i not in used)
        room['members'].append({'uid': n, 'name': f'電腦{n}', 'bot': True})
        self._save()

    def _op_remove_bot(self, key: Key, gid: int, uid: int, uname: str, m: dict):
        room = self._lobby(key, uid)
        bot = next((x for x in reversed(room['members']) if x.get('bot')), None)
        if bot is None:
            raise BoardError('沒有電腦玩家')
        room['members'].remove(bot)
        self._save()

    def _op_start(self, key: Key, gid: int, uid: int, uname: str, m: dict):
        """開始；結算畫面按「再來一局」也是這個(房內任何人都可以)。"""
        room = self._lobby(key, uid, host=self.rooms.get(key, {}).get('game') is None)
        if not any(x['uid'] == uid for x in room['members']):
            raise BoardError('你不在這間房裡')
        cls = GAMES[key[0]]
        players = [(x['uid'], x['name']) for x in sorted(room['members'], key=lambda x: x['uid'] != room['host'])]
        room['game'] = cls(cls.seating(players, room['options'], room['game'], random.Random()), room['options'])
        room.update(counted=False, away={})
        self._after(key, None)

    def _op_reset(self, key: Key, gid: int, uid: int, uname: str, m: dict):
        """累計分數歸零。"""
        self._lobby(key, uid)['totals'] = {}
        self._save()

    def _op_lobby(self, key: Key, gid: int, uid: int, uname: str, m: dict):
        room = self._lobby(key, uid, host=False)
        if not any(x['uid'] == uid for x in room['members']):
            raise BoardError('你不在這間房裡')
        room.update(game=None, deadline=None)
        self._save()

    def _op_act(self, key: Key, gid: int, uid: int, uname: str, m: dict):
        room = self._room(key)
        g = room['game']
        if not g:
            raise BoardError('目前沒有進行中的牌局')
        room['away'].pop(uid, None)
        a = m.get('action')
        if m.get('seq') != g.step_seq and not (isinstance(a, dict) and a.get('action') in g.RACE):      # 連點兩下、或畫面還沒更新
            raise BoardError('畫面剛更新，請再按一次')
        seq = g.step_seq
        self._tell_time(room)
        g.act(uid, a)
        self._after(key, seq)

    def _op_disband(self, key: Key, gid: int, uid: int, uname: str, m: dict):
        self._room(key)
        if not self._may_disband(key, uid):
            raise BoardError('只有房主可以解散牌桌')
        self._drop_room(key)

    def _drop_room(self, key: Key):
        for tasks in (self._timers, self._bots):
            t = tasks.pop(key, None)
            if t:
                t.cancel()
        self.rooms.pop(key)
        self._save()

    @staticmethod
    async def _reply(ws, rid, data=None, error: str = ''):
        if ws.closed:
            return
        try:
            await ws.send_json({'type': 'board', 'id': rid, 'ok': not error, **({'error': error} if error else {'data': data})})
        except (ConnectionResetError, RuntimeError):
            pass


OPS = {'join', 'leave', 'options', 'add_bot', 'remove_bot', 'start', 'lobby', 'reset', 'act', 'disband'}


async def setup(bot: commands.Bot):
    await bot.add_cog(BoardsCog(bot))
