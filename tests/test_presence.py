"""關掉 Activity 的人怎麼處理(games/presence.py)：桌遊和荒野槍聲各跑一次同一套。"""
from __future__ import annotations

import asyncio

import pytest

from cogs import boards, frontier
from games import presence
from tests.test_frontier_cog import CID, GID, FakeAct, FakeBot, FakeWS

A, B, C = 5001001, 5001002, 5001003


class Clock:
    """presence 看到的時間；真的時間不動，牌局的倒數才不會跟著觸發。"""
    skip = 0.0

    @classmethod
    def time(cls):
        import time
        return time.time() + cls.skip


class Table:
    """一張桌子的共用操作；kind = 桌遊的 key 或 'frontier'。"""
    def __init__(self, kind, cog):
        self.kind, self.cog, self.key = kind, cog, CID if kind == 'frontier' else (kind, CID)

    @property
    def room(self):
        return self.cog.rooms.get(self.key)

    @property
    def uids(self):
        return [m['uid'] for m in self.room['members']]

    async def op(self, uid, op, **kw):
        ws = FakeWS()
        m = {'id': 1, 'op': 'state' if op == 'watch' and self.kind == 'frontier' else op, 'game': self.kind, **kw}
        await self.cog.op(ws, GID, CID, {'id': uid, 'name': f'U{uid}'}, m)
        return ws.sent[-1]

    async def pass_time(self, sec):
        Clock.skip += sec
        await self.cog._roll_call(self.key)

    async def quit(self, *uids):
        for u in uids:
            self.cog.bot.act.online[CID].discard(u)
            await self.cog.left(CID, u, True)

    async def start(self, humans, bots):
        for u in humans:
            assert (await self.op(u, 'join'))['ok']
        for _ in range(4 - len(humans) if self.kind == 'riichi' else bots):
            assert (await self.op(humans[0], 'add_bot'))['ok']
        assert (await self.op(humans[0], 'start'))['ok']


def make(kind, tmp_path, monkeypatch):
    mod = frontier if kind == 'frontier' else boards
    monkeypatch.setattr(mod, 'DATA_FILE', str(tmp_path / 'd.json'))
    monkeypatch.setattr(mod, 'STATS_FILE', str(tmp_path / 's.json'))
    monkeypatch.setattr(mod, 'BOT_DELAY', 30)                  # 電腦先別動，只看輪到誰
    monkeypatch.setattr(mod, *(('PLAY_PAUSE_PLAIN', 30) if kind == 'frontier' else ('BOT_FAST', 30)))
    monkeypatch.setattr(presence, 'time', Clock)
    Clock.skip = 0.0
    bot = FakeBot(FakeAct())
    bot.act.online[CID] = {A, B, C}
    bot.guild.voice_map.update({u: CID for u in (A, B, C)})
    return Table(kind, (frontier.FrontierCog if kind == 'frontier' else boards.BoardsCog)(bot))


@pytest.fixture(params=['frontier', 'uno', 'harbor', 'riichi'])
def table(request, tmp_path, monkeypatch):
    return make(request.param, tmp_path, monkeypatch)


def go(coro, table):
    async def run():
        await coro()
        await table.cog.cog_unload()
    asyncio.run(run())


def test_lobby_removes_who_left(table):
    async def t():
        for u in (A, B):
            await table.op(u, 'join')
        await table.quit(A)
        await table.pass_time(presence.QUIT_AFTER - 5)
        assert table.uids == [A, B]                                   # 重新整理頁面也會斷一下，先等
        table.cog.bot.act.pushed.clear()
        await table.pass_time(10)
        assert table.uids == [B] and table.room['host'] == B          # 房主換人
        assert B in {u for _, u, _ in table.cog.bot.act.pushed}       # 還在的人馬上看到
        table.cog.bot.act.online[CID].discard(B)                      # 網路斷掉(不是自己關的)：等久一點
        await table.cog.left(CID, B, False)
        await table.pass_time(presence.GONE_AFTER - 5)
        assert table.uids == [B]
        await table.pass_time(10)
        assert table.room is None                                     # 真人走光：房間收掉
        assert (await table.op(C, 'join'))['ok'] and table.uids == [C]
    go(t, table)


def test_reconnect_keeps_seat(table):
    async def t():
        await table.op(A, 'join')
        await table.quit(A)
        await table.pass_time(presence.QUIT_AFTER - 5)
        table.cog.bot.act.online[CID].add(A)
        await table.pass_time(5)
        await table.pass_time(1000)
        assert table.uids == [A]
    go(t, table)


def test_leaving_mid_game_hands_seat_to_bot(table):
    async def t():
        await table.start([A, B], 3)
        room, game = table.room, table.room['game']
        await table.quit(A)
        await table.pass_time(presence.QUIT_AFTER + 1)
        assert room['gone'] == {A} and A in table.uids and room['host'] == B and not room.get('paused')
        pend = {'frontier': lambda: table.cog._pending_bot(room), 'x': lambda: (table.cog._next_bot(room) or [None])[0]}
        who = pend.get(table.kind, pend['x'])
        acting = game.pending_uids() if hasattr(game, 'pending_uids') else [game.pending.get('uid'), *(game.pending.get('uids') or [])]
        if A in acting:
            assert who() is not None
        assert (await table.op(B, 'state'))['data']['can_disband']    # 接任房主
        await table.op(A, 'watch')                                    # 本人回來(連線名單還沒更新也算)
        assert room['gone'] == set()
        table.cog.bot.act.online[CID].add(A)
        await table.pass_time(1)
        assert room['gone'] == set() and not room.get('paused')
    go(t, table)


def test_everyone_leaves_pauses_then_closes(table):
    async def t():
        await table.start([A], 4)
        room = table.room
        await table.quit(A)
        await table.pass_time(presence.QUIT_AFTER + 1)
        assert room['paused'] and room['deadline'] is None
        assert (table.cog._pending_bot(room) if table.kind == 'frontier' else table.cog._next_bot(room)) is None      # 電腦也停
        v = (await table.op(C, 'state'))['data']
        assert v['paused'] and v['can_disband']                       # 頻道裡其他人可以收掉
        await table.op(A, 'watch')
        assert table.room is room and not room['paused'] and room['deadline']                                        # 回來就繼續
        await table.pass_time(presence.GONE_AFTER + 1)
        assert room['paused']
        table.cog.bot.act.pushed.clear()
        await table.pass_time(presence.CLOSE_AFTER)
        assert table.room is None
        assert C in {u for _, u, _ in table.cog.bot.act.pushed}       # 開著畫面的人看到房間沒了
    go(t, table)


def test_outsider_can_close_deserted_table_only(table):
    async def t():
        await table.start([A], 4)
        assert not (await table.op(C, 'disband'))['ok']
        await table.quit(A)
        await table.pass_time(presence.QUIT_AFTER + 1)
        table.cog.bot.guild.voice_map.pop(C)
        assert not (await table.op(C, 'disband'))['ok']               # 不在語音的不行
        table.cog.bot.guild.voice_map[C] = CID
        assert (await table.op(C, 'disband'))['ok'] and table.room is None
    go(t, table)


@pytest.mark.parametrize('playing', [False, True])
def test_restart_does_not_leave_ghosts(table, playing):
    """bot 重啟：沒人連回來，大廳一分鐘、牌局十分鐘就收掉。"""
    async def t():
        if playing:
            await table.start([A], 4)
        else:
            await table.op(A, 'join')
        await table.cog.cog_unload()
        table.cog = type(table.cog)(table.cog.bot)
        await table.cog.cog_load()
        table.cog.bot.act.online[CID] = {C}
        await table.pass_time(0)
        assert table.uids[0] == A and bool(table.room['paused']) == playing
        await table.pass_time(presence.GONE_AFTER + 1)
        assert bool(table.room) == playing
        await table.pass_time(presence.CLOSE_AFTER)
        assert table.room is None
    go(t, table)


def test_gone_player_is_removed_when_game_ends(table):
    async def t():
        await table.start([A, B], 3)
        await table.quit(A)
        await table.pass_time(presence.QUIT_AFTER + 1)
        g = table.room['game']
        if table.kind == 'frontier':
            g.phase, g.winner_uids = 'gameover', [B]
        else:
            g.finish([0], '測試')
            table.room['counted'] = True                              # 沒真的打完，不用算戰績
        await table.pass_time(1)
        assert A not in table.uids and B in table.uids
        assert (await table.op(C, 'join'))['ok']                      # 位子空出來了
    go(t, table)
