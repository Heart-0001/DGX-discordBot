"""桌遊房間 Cog(cogs/boards.py)測試。"""
from __future__ import annotations

import asyncio

import pytest

from tests.test_frontier_cog import CID, GID, FakeAct, FakeBot, FakeWS


def _load():
    import sys
    keys = [k for k in sys.modules if k == 'discord' or k.startswith('discord.')]
    fake = {k: sys.modules[k] for k in keys} if keys and not getattr(sys.modules['discord'], '__file__', None) else {}
    for k in fake:
        del sys.modules[k]
    try:
        import cogs.boards as b
    finally:
        if fake:
            for k in [k for k in sys.modules if k == 'discord' or k.startswith('discord.')]:
                del sys.modules[k]
            sys.modules.update(fake)
    return b


boards = _load()


@pytest.fixture
def cog(tmp_path, monkeypatch):
    monkeypatch.setattr(boards, 'DATA_FILE', str(tmp_path / 'b.json'))
    monkeypatch.setattr(boards, 'STATS_FILE', str(tmp_path / 's.json'))
    monkeypatch.setattr(boards, 'BOT_DELAY', 0)
    monkeypatch.setattr(boards, 'EVENT_PAUSE', 0)
    monkeypatch.setattr(boards, 'BOT_FAST', 0)
    act = FakeAct()
    c = boards.BoardsCog(FakeBot(act))
    for u in (5001001, 5001002):
        c.bot.guild.voice_map[u] = CID
    return c


async def call(cog, uid, op, game='dusk', **kw):
    ws = FakeWS()
    await cog.op(ws, GID, CID, {'id': uid, 'name': f'U{uid}'} if uid else None, {'id': 1, 'op': op, 'game': game, **kw})
    return ws.sent[-1]


A, B = 5001001, 5001002


def test_lobby_flow(cog):
    async def go():
        assert (await call(cog, None, 'join'))['ok'] is False
        assert (await call(cog, 777777, 'join'))['ok'] is False           # 不在語音
        r = await call(cog, A, 'join')
        assert r['ok'] and r['data']['is_host'] and r['data']['why']
        await call(cog, B, 'join')
        assert (await call(cog, B, 'start'))['ok'] is False               # 不是房主
        for _ in range(3):
            await call(cog, A, 'add_bot')
        r = await call(cog, A, 'options', options={'overlord': True})
        assert '暗影' in r['data']['why']
        assert (await call(cog, A, 'start'))['ok'] is False
        await call(cog, A, 'options', options={'overlord': False})
        r = await call(cog, A, 'start')
        assert r['ok'] and r['data']['status'] == 'playing' and r['data']['deadline']
        assert (await call(cog, A, 'leave'))['ok'] is False
        assert (await call(cog, A, 'act', seq=-1, action={}))['ok'] is False
        hub = await call(cog, A, 'hub')
        assert hub['data']['rooms']['dusk'] == {'status': 'playing', 'n': 5}
        assert (await call(cog, B, 'disband'))['ok'] is False
        del cog.bot.guild.voice_map[A]                                    # 房主離開語音 → 其他人可以解散
        assert (await call(cog, B, 'disband'))['ok']
        assert not cog.rooms
        await cog.cog_unload()
    asyncio.run(go())


@pytest.mark.parametrize('game,n', [('harbor', 3), ('dusk', 7)])
def test_full_game_with_away_human_and_reload(cog, game, n):
    """真人不動 → 逾時兩次後電腦代打 → 打完計入戰績；中途重開 bot 能接著打。"""
    async def go():
        nonlocal cog
        await call(cog, A, 'join', game)
        for _ in range(n - 1):
            await call(cog, A, 'add_bot', game)
        await call(cog, A, 'start', game)
        key = (game, CID)
        cog2 = boards.BoardsCog(cog.bot)                                  # 模擬重啟
        assert cog2.rooms[key]['game'].step_seq == cog.rooms[key]['game'].step_seq
        await cog.cog_unload()
        cog = cog2
        await cog.cog_load()                                              # 重啟後電腦要自己接著動
        room = cog.rooms[key]
        for _ in range(400):
            g = room['game']
            if g.phase == 'gameover':
                break
            if cog._bot_uid(room) is None:                                # 輪到真人：讓時間到
                await cog._timeout(key, g, g.step_seq, 0)
            t = cog._bots.get(key)
            if t:
                await asyncio.wait_for(t, 30)                             # 電腦一路打到輪到真人或結束
        assert room['game'].phase == 'gameover'
        assert cog.stats[game][str(A)]['games'] == 1
        assert len(cog.stats[game]) == 1                                  # 電腦不算
        r = await call(cog, A, 'start', game)
        assert r['data']['status'] == 'playing'
        await cog.cog_unload()
    asyncio.run(go())


def test_push_only_own_secret(cog):
    async def go():
        await call(cog, A, 'join')
        await call(cog, B, 'join')
        for _ in range(3):
            await call(cog, A, 'add_bot')
        await call(cog, A, 'start')
        last = {u: m for _, u, m in cog.bot.act.pushed if m['data']['game']}
        for u, m in last.items():
            known = [p for p in m['data']['game']['players'] if p['role']]
            assert [p['uid'] for p in known] == [str(u)]
        await cog.cog_unload()
    asyncio.run(go())


# ── 象棋 / 西洋棋：觀戰、換邊、電腦 ──
C = 5001003


def quick(monkeypatch):
    """電腦不開子行程，走第一個合法走法；回傳呼叫紀錄。"""
    from games import duel_ai
    calls = []

    async def ask(game, moves, level):
        calls.append((game, len(moves), level))
        p = duel_ai.RULES[game]()
        for x in moves:
            p.play(p.parse(*x))
        return p.out(p.legal()[0])
    monkeypatch.setattr(duel_ai, 'ask', ask)
    return calls


async def move(cog, game='xiangqi'):
    """輪到的真人走第一個合法走法。"""
    g = cog.rooms[(game, CID)]['game']
    uid = g.pending_uids()[0]
    o = g._pos.out(g._pos.legal()[0])
    return await call(cog, uid, 'act', game, seq=g.step_seq, action={'action': 'move', **o})


def test_duel_spectators(cog):
    async def go():
        cog.bot.guild.voice_map[C] = CID
        cog.bot.act.online[CID] = {A, B, C}
        await call(cog, A, 'join', 'xiangqi')
        await call(cog, B, 'join', 'xiangqi')
        r = await call(cog, C, 'join', 'xiangqi')
        assert not r['ok'] and '觀戰' in r['error']
        await call(cog, A, 'watch', 'xiangqi')
        r = await call(cog, C, 'watch', 'xiangqi', on=True)
        assert r['ok'] and r['data']['watchers'] == []                    # 自己不列在自己看到的名單
        assert (await call(cog, B, 'state', 'xiangqi'))['data']['watchers'] == [f'U{C}']     # 下棋的人不算觀戰
        assert (await call(cog, A, 'start', 'xiangqi'))['ok']
        cog.bot.act.pushed.clear()
        assert (await move(cog))['ok']
        seen = {u: m['data']['game'] for _, u, m in cog.bot.act.pushed}
        assert {A, B, C} <= set(seen) and seen[C]['me'] is None and not seen[C]['legal'] and len(seen[C]['moves']) == 1
        g = cog.rooms[('xiangqi', CID)]['game']
        r = await call(cog, C, 'act', 'xiangqi', seq=g.step_seq, action={'action': 'resign'})
        assert not r['ok'] and g.phase == 'playing'                       # 觀戰的人不能動
        await call(cog, C, 'watch', 'xiangqi', on=False)
        assert (await call(cog, A, 'state', 'xiangqi'))['data']['watchers'] == []
        assert not (await call(cog, 777777, 'watch', 'xiangqi'))['ok']    # 不在語音
        await cog.cog_unload()
    asyncio.run(go())


def test_spectator_disconnect_updates_list(cog):
    async def go():
        act = cog.bot.act
        cog.bot.guild.voice_map[C] = CID
        act.online[CID] = {A, B, C}
        for u in (A, B):
            await call(cog, u, 'join', 'chess')
            await call(cog, u, 'watch', 'chess')
        await call(cog, C, 'watch', 'chess')
        await cog.left(CID, C)                                            # 還開著另一個視窗 → 不動
        assert (await call(cog, A, 'state', 'chess'))['data']['watchers'] == [f'U{C}']
        act.online[CID].discard(C)
        act.pushed.clear()
        await cog.left(CID, C)
        assert {u: m['data']['watchers'] for _, u, m in act.pushed} == {A: [], B: []}      # 下棋的人馬上收到新名單
        act.pushed.clear()
        act.online[CID].discard(B)
        await cog.left(CID, B)                                            # 下棋的人斷線：名單沒變，不用推
        assert not act.pushed and len(cog.rooms[('chess', CID)]['members']) == 2
        act.online[CID].add(C)
        await call(cog, C, 'watch', 'chess')                              # 連回來又出現
        assert (await call(cog, A, 'state', 'chess'))['data']['watchers'] == [f'U{C}']
        await cog.cog_unload()
    asyncio.run(go())


def test_duel_rematch_stats_and_seat_change(cog):
    async def go():
        cog.bot.guild.voice_map[C] = CID
        await call(cog, A, 'join', 'chess')
        await call(cog, A, 'add_bot', 'chess')
        r = await call(cog, B, 'join', 'chess')                           # 真人進來，電腦讓位
        assert r['ok'] and [m['bot'] for m in r['data']['members']] == [False, False]
        await call(cog, A, 'start', 'chess')
        room = cog.rooms[('chess', CID)]
        first = room['game'].players[0]['uid']
        await call(cog, A, 'act', 'chess', seq=room['game'].step_seq, action={'action': 'resign'})
        assert room['game'].winner_uids == [B]
        await call(cog, B, 'start', 'chess')
        assert room['game'].players[1]['uid'] == first                    # 再來一局換邊
        seq = room['game'].step_seq
        await call(cog, A, 'act', 'chess', seq=seq, action={'action': 'draw'})
        await call(cog, B, 'act', 'chess', seq=seq, action={'action': 'answer', 'accept': True})
        assert cog.stats['chess'][str(A)] == {'name': f'U{A}', 'games': 2, 'wins': 0, 'draws': 1}
        assert (await call(cog, B, 'leave', 'chess'))['ok']               # 下完讓位，換觀戰的人上
        assert (await call(cog, C, 'join', 'chess'))['ok']
        r = await call(cog, C, 'start', 'chess')
        assert r['ok'] and r['data']['status'] == 'playing' and r['data']['game']['me'] is not None
        await cog.cog_unload()
    asyncio.run(go())


def test_duel_bot_undo_while_thinking(cog, monkeypatch):
    calls = quick(monkeypatch)

    async def go():
        await call(cog, A, 'join', 'xiangqi')
        await call(cog, A, 'add_bot', 'xiangqi')
        await call(cog, A, 'options', 'xiangqi', options={'first': 'host', 'level': 'hard', 'clock': 'nope'})
        await call(cog, A, 'start', 'xiangqi')
        key = ('xiangqi', CID)
        g = cog.rooms[key]['game']
        await move(cog)
        await asyncio.wait_for(cog._bots[key], 5)
        assert calls == [('xiangqi', 1, 'hard')] and len(g.s['moves']) == 2
        from games import duel_ai
        gate = asyncio.Event()
        real = duel_ai.ask

        async def slow(*a):
            await gate.wait()
            return await real(*a)
        monkeypatch.setattr(duel_ai, 'ask', slow)
        await move(cog)
        await asyncio.sleep(0.05)                                         # 電腦正在想
        r = await call(cog, A, 'act', 'xiangqi', seq=g.step_seq, action={'action': 'undo'})
        assert r['ok'] and len(r['data']['game']['moves']) == 2 and r['data']['game']['pending']['mine']
        gate.set()
        await asyncio.wait_for(cog._bots[key], 5)
        assert len(g.s['moves']) == 2                                     # 想完的那步要丟掉
        await call(cog, A, 'act', 'xiangqi', seq=g.step_seq, action={'action': 'resign'})
        assert 'xiangqi' not in cog.stats                                 # 跟電腦下不計戰績
        await cog.cog_unload()
    asyncio.run(go())


def test_duel_bot_failure_falls_back(cog, monkeypatch):
    from games import duel_ai

    async def boom(*a):
        raise RuntimeError('x')
    monkeypatch.setattr(duel_ai, 'ask', boom)

    async def go():
        await call(cog, A, 'join', 'chess')
        await call(cog, A, 'add_bot', 'chess')
        await call(cog, A, 'options', 'chess', options={'first': 'guest'})
        await call(cog, A, 'start', 'chess')
        await asyncio.wait_for(cog._bots[('chess', CID)], 5)
        assert len(cog.rooms[('chess', CID)]['game'].s['moves']) == 1
        await cog.cog_unload()
    asyncio.run(go())


def test_duel_clock_survives_restart(cog):
    async def go():
        await call(cog, A, 'join', 'xiangqi')
        await call(cog, B, 'join', 'xiangqi')
        await call(cog, A, 'options', 'xiangqi', options={'clock': '5'})
        r = await call(cog, A, 'start', 'xiangqi')
        assert 299 <= r['data']['deadline'] - r['data']['now'] <= 300
        key = ('xiangqi', CID)
        cog.rooms[key]['deadline'] -= 100                                 # 當作已經想了 100 秒
        await move(cog)
        assert 202 <= cog.rooms[key]['game'].s['clock'][0] <= 203
        cog2 = boards.BoardsCog(cog.bot)                                  # 重啟
        await cog.cog_unload()
        await cog2.cog_load()
        g = cog2.rooms[key]['game']
        assert len(g.s['moves']) == 1 and g.view(A)['cells'] == cog.rooms[key]['game'].view(A)['cells']
        await cog2._timeout(key, g, g.step_seq, 0)                        # 超時判負
        assert g.phase == 'gameover' and len(g.s['winners']) == 1
        await cog2.cog_unload()
    asyncio.run(go())
