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
