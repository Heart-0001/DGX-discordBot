"""桌遊房間 Cog：除了荒野槍聲，每一款都用這個。協定見 tools/BOARD_PROTOCOL.md。

每個語音頻道、每款遊戲可以同時開好幾桌(games/rooms.py)，走 cogs/act_live.py 的 WebSocket：
  上行 {type:'board', id, game, op, room, ...}；下行 {type:'board', id, ok, data|error}、{type:'board-push', game, data}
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

from games import best, coach, coach_talk
from games.bigtwo import BigTwoGame
from games.board_base import BOT_UID_MAX, BoardError, BoardGame
from games.castle import CastleGame
from games.chess_rules import Chess
from games.duel import ChessGame, XiangqiGame
from games.dusk import DuskGame
from games.harbor import HarborGame
from games.island import IslandGame
from games.riichi import RiichiGame
from games.rooms import Key, Rooms
from games.rummy import RummyGame
from games.uno import UnoGame

log = logging.getLogger(__name__)

DATA_FILE = os.path.join('data', 'boards.json')
STATS_FILE = os.path.join('data', 'boards_stats.json')
GAMES: dict[str, type[BoardGame]] = {g.KEY: g for g in (HarborGame, DuskGame, CastleGame, IslandGame, RummyGame, BigTwoGame, UnoGame, RiichiGame, XiangqiGame, ChessGame)}
BOT_DELAY = 1.5
BOT_FAST = 0.3            # 大家同時按的步驟(投票…)不用演；下棋本來就要想，也不用另外等
EVENT_PAUSE = 2.2         # 有大字提示時，電腦多等一下讓人看完
SPEED = 1.0               # 上面這些停頓的倍率(測試設 0)
AWAY_AFTER = 2            # 連續逾時幾次就先由電腦代打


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


class BoardsCog(Rooms, commands.Cog):
    ERROR = BoardError
    log = log

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.rooms: dict[Key, dict[str, Any]] = {}
        self.stats: dict[str, Any] = _read_json(STATS_FILE)
        self._timers: dict[Key, asyncio.Task] = {}
        self._bots: dict[Key, asyncio.Task] = {}
        self._roll: Optional[asyncio.Task] = None
        self._talks: set[asyncio.Task] = set()           # 教練正在算的
        self.watch: dict[Key, dict[int, str]] = {}
        self._lists: dict[tuple[str, int], Any] = {}
        self._reg_cog()
        self._load()

    async def cog_load(self):
        for room in self.rooms.values():
            room['paused'] = self._playing(room)         # 重啟後先停著，有人連回來才繼續
        self._roll = asyncio.get_running_loop().create_task(self._roll_calls())
        log.info(f'🎲 桌遊已載入（恢復 {len(self.rooms)} 間房）')

    async def cog_unload(self):
        self._unreg_cog()
        for t in [*self._timers.values(), *self._bots.values(), *self._talks, *filter(None, [self._roll])]:
            t.cancel()

    # ── 存讀檔 ──
    def _load(self):
        for k, v in _read_json(DATA_FILE).items():
            try:
                name, cid, no = (k.split(':') + ['1'])[:3]           # 以前一個頻道只有一桌，沒有桌號
                cls = GAMES[name]
                self.rooms[(name, int(cid), int(no))] = {
                    'gid': int(v['gid']), 'host': int(v['host']), 'members': v['members'],
                    'options': cls.norm_options(v.get('options')), 'deadline': v.get('deadline'),
                    'game': cls.from_dict(v['game']) if v.get('game') else None,
                    'counted': bool(v.get('counted')), 'totals': v.get('totals') or {}, 'away': {},
                }
            except Exception as e:
                log.warning(f'🎲 略過壞掉的房間 {k}: {e!r}')

    def _save(self):
        for (name, *_), room in self.rooms.items():
            g = room['game']
            if g and g.phase == 'gameover' and not room['counted']:
                room['counted'] = True
                for uid, pts in g.points().items():
                    room['totals'][str(uid)] = round(room['totals'].get(str(uid), 0) + pts, 1)
                self._count(name, g)
        _write_json(DATA_FILE, {f'{n}:{c}:{no}': {
            'gid': r['gid'], 'host': r['host'], 'members': r['members'], 'options': r['options'],
            'deadline': r['deadline'], 'counted': r['counted'], 'totals': r['totals'], 'game': r['game'].to_dict() if r['game'] else None,
        } for (n, c, no), r in self.rooms.items()})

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

    def _max(self, key: Key) -> int:
        return GAMES[key[0]].MAX

    def _message(self, key: Key, uid: int) -> dict[str, Any]:
        return {'type': 'board-push', 'game': key[0], 'data': self._view(key, uid)}

    def _say(self, room: dict, name: str, back: bool):
        g = room['game']
        icon, title = ('👋', f'{name} 回來了') if back else ('🚪', f'{name} 離開了')
        g.log(f'{icon} {title}' + ('' if back else '，先由電腦代打'))
        g.announce(icon, title, '' if back else '先由電腦代打，回來就能接著玩')

    def _view(self, key: Key, uid: Optional[int]) -> dict[str, Any]:
        name = key[0]
        cls, room = GAMES[name], self.rooms.get(key)
        out: dict[str, Any] = {
            'game_key': name, 'status': 'none', 'logged_in': uid is not None, 'my_uid': str(uid) if uid is not None else None,
            'host': None, 'members': [], 'options': cls.norm_options({}), 'joined': False, 'is_host': False,
            'why': '', 'min': cls.MIN, 'max': cls.MAX, 'deadline': None, 'now': time.time(), 'away': False, 'game': None,
            'watchers': [], 'scored': cls.points is not BoardGame.points, 'paused': False, **self._where(key, uid),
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
                   can_disband=self._may_disband(key, uid), paused=self._deserted(room), watchers=self._watchers(key, uid), game=g.view(uid) if g else None)
        return out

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
        mine = self._auto_uids()
        for uid in mine:
            seat = g.seat_of(uid)
            act = best.extra(g.KEY, g, seat) if seat is not None else None
            if act:
                return uid, act
        auto = {m['uid'] for m in room['members'] if m.get('bot')}
        auto |= {u for u, n in room['away'].items() if n >= AWAY_AFTER} | (room.get('gone') or set()) | mine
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
                action = action or await self._think(key, room, seat)
            except Exception as e:
                log.exception(f'🎲 {key} 電腦玩家想不出來，改用預設動作: {e!r}')
                action = game.default_action(seat)
            if self.rooms.get(key) is not room or room['game'] is not game or game.step_seq != seq or self._next_bot(room) != nxt:
                continue                         # 想的時候有人悔棋、認輸、解散，或本人回來了
            self._tell_time(room)
            if not await self._rehearse(key, room, seat, action, nxt):
                continue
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

    async def _think(self, key: Key, room: dict, seat: int) -> dict:
        """自己開的代打用 games/best.py 最強的算法；出錯就跟一般電腦一樣。"""
        game = room['game']
        if game.players[seat]['uid'] in self._auto_uids():
            try:
                return await best.ask(game.KEY, game, seat, room['deadline'] - time.time() if room['deadline'] else None)
            except Exception as e:
                log.exception(f'🎲 {key} 代打想不出來，改用一般電腦: {e!r}')
        return await game.think(seat)

    async def _rehearse(self, key: Key, room: dict, seat: int, action: dict, nxt: tuple) -> bool:
        """電腦一步一步擺給人看(拉密搬牌)。擺到一半局面變了(時間到、本人接手、解散)就回 False，不能再送出動作。"""
        game = room['game']
        seq = game.step_seq
        private = nxt[0] in self._auto_uids() - (room.get('gone') or set())      # 自己開的代打：過程只有本人看得到
        for wait in game.rehearse(seat, action, private):
            await self._push(key)
            await asyncio.sleep(SPEED * wait)
            if self.rooms.get(key) is not room or room['game'] is not game or game.step_seq != seq or self._next_bot(room) != nxt:
                game.unrehearse()
                if self.rooms.get(key) is room:
                    await self._push(key)
                return False
        return True

    # ── WebSocket 入口 ──
    async def op(self, ws, gid: int, cid: int, sess: Optional[dict], m: dict):
        rid, name, game = m.get('id'), str(m.get('op') or ''), m.get('game')
        uid = int(sess['id']) if sess else None
        try:
            if not cid:
                raise BoardError('找不到語音頻道，請在語音頻道中開啟 Activity')
            if name == 'hub':        # 遊戲選單：每款目前的狀態
                await self._reply(ws, rid, {'rooms': {k: self._brief(k, cid) for k in GAMES if self._may_look((k, cid, 0), uid)} if sess else {}})
                return
            if not isinstance(game, str) or game not in GAMES:
                raise BoardError('沒有這款遊戲')
            uname = str(sess.get('name') or f'玩家{uid % 1000}') if sess else ''
            if name == 'emote':                  # 丟表情：不能動到點名 / 倒數 / 存檔 / 推播
                if uid is None:
                    raise BoardError('要先授權登入才能丟表情（重開 Activity 時按「授權」）')
                await self._op_emote(game, cid, uid, uname, m)
                await self._reply(ws, rid, None)
                return
            if name == 'coach':                  # 教練要算一下：另外跑，才不會卡住這個人的其他操作
                t = asyncio.ensure_future(self._coach(ws, game, cid, uid, m))
                self._talks.add(t)
                t.add_done_callback(self._talks.discard)
                return
            key, seat, more = self._pick(game, cid, uid, m.get('room')), self._seat(game, cid, uid), []
            if uid is not None:
                for k in {key, seat} & set(self.rooms):
                    await self._welcome(k, uid)
            if name in ('state', 'watch'):       # watch = 打開 / 關掉這一桌的畫面，順便進出觀戰名單
                off = name == 'watch' and m.get('on') is False
                if off:
                    key = (game, cid, 0)
                elif uid is not None and not self._may_look(key, uid):
                    raise BoardError('請先加入這個語音頻道才能查看牌桌')
                moved = self._look(key, uid, None if off else uname) if name == 'watch' and uid is not None else []
                await self._reply(ws, rid, self._view(key, uid))
                for k in moved:
                    await self._push(k)
                return
            if uid is None:
                raise BoardError('要先授權登入才能玩（重開 Activity 時按「授權」）')
            if name == 'auto':
                self._toggle_auto(uid, m)
                await self._reply(ws, rid, self._view(key, uid))
                return
            fn = getattr(self, f'_op_{name}', None) if name in OPS else None
            if fn is None and name not in ('new', 'join'):
                raise BoardError(f'不支援的操作：{name}')
            before = {x['uid'] for x in self.rooms[key]['members'] if not x.get('bot')} if key in self.rooms else set()
            if fn:
                fn(key, gid, uid, uname, m)
                if name == 'leave':
                    before, more = {uid}, [key, *self._look(key, uid, None)]
                    key = (game, cid, 0)
            else:
                key, old = self._sit(key, gid, uid, uname, new=name == 'new')
                more = [old, *self._look(key, uid, uname)]
        except BoardError as e:
            await self._reply(ws, rid, error=str(e))
            return
        except Exception as e:
            log.exception(f'🎲 {game} 操作 {name} 失敗: {e!r}')
            await self._reply(ws, rid, error='出了點問題，等一下再試')
            return
        await self._reply(ws, rid, self._view(key, uid))
        for k in {k for k in (key, *more) if k and k[2]}:
            await self._push(k, before)
            self._kick_bots(k)

    # ── 西洋棋教練(只讀，不動牌局) ──
    async def _coach(self, ws, name: str, cid: int, uid: Optional[int], m: dict):
        rid = m.get('id')
        try:
            await self._reply(ws, rid, await self._coach_say(name, cid, uid, m))
        except BoardError as e:
            await self._reply(ws, rid, error=str(e))
        except Exception as e:
            log.exception(f'🐴 教練出錯: {e!r}')
            await self._reply(ws, rid, error='教練恍神了，等一下再試')

    async def _coach_say(self, name: str, cid: int, uid: Optional[int], m: dict) -> dict[str, Any]:
        """what = note(第 ply 步的講評)、hint(第 ply 步之後該走什麼)、review(整盤)、try(復盤時重試第 ply 步)。"""
        key = self._pick(name, cid, uid, m.get('room'))
        g = (self.rooms.get(key) or {}).get('game')
        if uid is None or not self._may_look(key, uid) or not isinstance(g, ChessGame):
            raise BoardError('這裡沒有棋局可以講評')
        over, me = g.phase == 'gameover', g.seat_of(uid)
        if not over and not g.coached:
            raise BoardError('跟真人下的時候教練不能講話，下完再一起看')
        if not coach.ready():
            raise BoardError('找不到西洋棋引擎，教練今天請假')
        moves, what, n = [list(x) for x in g.s['moves']], m.get('what'), m.get('ply')
        if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= len(moves) or (n and m.get('last') != moves[n - 1][:2]):
            raise BoardError('盤面換了，再按一次')
        if what == 'review':
            if not over or n != len(moves):
                raise BoardError('下完才能看整盤講評')
            return await self._coach_review(g, moves, me)
        sig = f'{key}{n}'
        if what == 'hint':
            if not over and (n != len(moves) or g.pending['kind'] != 'move' or me not in g.pending['seats']):
                raise BoardError('輪到你的時候才能問')
            h = coach.hint(moves[:n], await coach.look(moves[:n]))
            if not h:
                raise BoardError('這裡已經沒有棋可以走了')
            return coach_talk.hint_text(h)
        if what == 'note' and n:
            x, threat, idea = await coach.note(moves[:n]), None, None
            if not over and me is not None and x['side'] != me and n == len(moves):
                idea = coach.hint(moves, await coach.look(moves))
                threat = None if x['grade'] in coach.BAD else await coach.danger(moves)
            return coach_talk.compose(x, me, sig, threat, idea)
        if what == 'try' and over and n:
            pos = Chess()
            for x in moves[:n - 1]:
                pos.play(pos.parse(*x))
            if 'f' not in m:
                to: dict[int, list[int]] = {}
                for x in map(pos.out, pos.legal()):
                    if x['t'] not in to.setdefault(x['f'], []):
                        to[x['f']].append(x['t'])
                return {'legal': to}
            mv = pos.parse(m.get('f'), m.get('t'), m.get('p'))
            if mv is None or mv not in pos.legal():
                raise BoardError('不能這樣走')
            o = pos.out(mv)
            x = await coach.note([*moves[:n - 1], [o['f'], o['t'], o.get('p')]])
            return {**coach_talk.compose(x, x['side'], sig), 'edits': pos.edits(mv), 'f': o['f'], 't': o['t'], 'ok': x['grade'] not in ('inaccuracy', *coach.BAD)}
        raise BoardError('教練聽不懂')

    @staticmethod
    async def _coach_review(g: ChessGame, moves: list, me: Optional[int]) -> dict[str, Any]:
        """整盤講評要算一陣子：每次最多等一秒就先回報進度，前端再來問。"""
        jobs = [asyncio.ensure_future(coach.note(moves[:i + 1], coach.REVIEW)) for i in range(len(moves))]
        if not jobs:
            raise BoardError('一步都沒走，沒有東西可以講評')
        done, wait = await asyncio.wait(jobs, timeout=1)
        for t in wait:
            t.cancel()                               # 只是不等了；coach 裡面還在繼續算
        for t in done:
            t.result()
        if wait:
            return {'done': len(done), 'total': len(jobs)}
        notes = [t.result() for t in jobs]
        both, sig = coach.report(notes), str(len(moves))
        return {'done': len(jobs), 'total': len(jobs), 'notes': [coach_talk.compose(x, me, f'{sig}{x["ply"]}') for x in notes], 'sides': both,
                'text': coach_talk.summary(both[me], g.s['result']['winner'], me, sig) if me is not None else '整盤看完了，點棋譜一步一步看。'}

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

    def _enter(self, key: Key, gid: int, uid: int, uname: str):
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
        if self._seat(*key[:2], uid) != key:
            raise BoardError('你不在這間房裡')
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
        self.watch.pop(key, None)
        self._save()

    @staticmethod
    async def _reply(ws, rid, data=None, error: str = ''):
        if ws.closed:
            return
        try:
            await ws.send_json({'type': 'board', 'id': rid, 'ok': not error, **({'error': error} if error else {'data': data})})
        except (ConnectionResetError, RuntimeError):
            pass


OPS = {'leave', 'options', 'add_bot', 'remove_bot', 'start', 'lobby', 'reset', 'act', 'disband'}


async def setup(bot: commands.Bot):
    await bot.add_cog(BoardsCog(bot))
