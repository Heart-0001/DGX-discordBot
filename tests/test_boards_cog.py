"""桌遊房間 Cog(cogs/boards.py)測試。"""
from __future__ import annotations

import asyncio

import pytest

from cogs import boards
from tests.test_frontier_cog import CID, GID, FakeAct, FakeBot, FakeWS


@pytest.fixture
def cog(tmp_path, monkeypatch):
    monkeypatch.setattr(boards, 'DATA_FILE', str(tmp_path / 'b.json'))
    monkeypatch.setattr(boards, 'STATS_FILE', str(tmp_path / 's.json'))
    monkeypatch.setattr(boards, 'SPEED', 0)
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
        assert hub['data']['rooms']['dusk'] == {'status': 'playing', 'n': 5, 'rooms': 1}
        assert (await call(cog, B, 'disband'))['ok'] is False
        del cog.bot.guild.voice_map[A]                                    # 房主離開語音 → 其他人可以解散
        assert (await call(cog, B, 'disband'))['ok']
        assert not cog.rooms
        await cog.cog_unload()
    asyncio.run(go())


@pytest.mark.parametrize('game,n', [('harbor', 3), ('dusk', 7), ('bigtwo', 4), ('uno', 5), ('riichi', 4), ('riichi', 3), ('castle', 3), ('island', 4), ('rummy', 3)])
def test_full_game_with_away_human_and_reload(cog, game, n):
    """真人不動 → 逾時兩次後電腦代打 → 打完計入戰績；中途重開 bot 能接著打。"""
    async def go():
        nonlocal cog
        await call(cog, A, 'join', game)
        for _ in range(n - 1):
            await call(cog, A, 'add_bot', game)
        await call(cog, A, 'start', game)
        key = (game, CID, 1)
        cog2 = boards.BoardsCog(cog.bot)                                  # 模擬重啟
        assert cog2.rooms[key]['game'].step_seq == cog.rooms[key]['game'].step_seq
        await cog.cog_unload()
        cog = cog2
        await cog.cog_load()
        room = cog.rooms[key]
        assert room['paused'] and cog._next_bot(room) is None             # 重啟後先停著，有人連回來才繼續
        cog.bot.act.online[CID] = {A}
        await cog._roll_call(key)
        assert not room['paused'] and room['deadline']
        for _ in range(400):
            g = room['game']
            if g.phase == 'gameover':
                break
            if cog._next_bot(room) is None:                               # 輪到真人：讓時間到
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
    g = cog.rooms[(game, CID, 1)]['game']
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
        g = cog.rooms[('xiangqi', CID, 1)]['game']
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
        await cog.left(CID, B)                                            # 下棋的人斷線：先等他連回來，不用推
        assert not act.pushed and len(cog.rooms[('chess', CID, 1)]['members']) == 2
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
        room = cog.rooms[('chess', CID, 1)]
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
        key = ('xiangqi', CID, 1)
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
        await asyncio.wait_for(cog._bots[('chess', CID, 1)], 5)
        assert len(cog.rooms[('chess', CID, 1)]['game'].s['moves']) == 1
        await cog.cog_unload()
    asyncio.run(go())


def test_duel_clock_survives_restart(cog):
    async def go():
        await call(cog, A, 'join', 'xiangqi')
        await call(cog, B, 'join', 'xiangqi')
        await call(cog, A, 'options', 'xiangqi', options={'clock': '5'})
        r = await call(cog, A, 'start', 'xiangqi')
        assert 299 <= r['data']['deadline'] - r['data']['now'] <= 300
        key = ('xiangqi', CID, 1)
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


# ── 大老二 / UNO：累計分數、沒輪到也能做的事 ──
def test_totals_add_up_and_reset(cog):
    async def go():
        nonlocal cog
        key = ('bigtwo', CID, 1)
        await call(cog, A, 'join', 'bigtwo')
        await call(cog, B, 'join', 'bigtwo')
        await call(cog, A, 'add_bot', 'bigtwo')
        want = {str(A): 0, str(B): 0, '1': 0}
        seats = None
        for _ in range(3):
            assert (await call(cog, B, 'start', 'bigtwo'))['ok'] == (seats is not None)       # 第一局只有房主能開；再來一局誰按都行
            if seats is None:
                assert (await call(cog, A, 'start', 'bigtwo'))['ok']
            room = cog.rooms[key]
            g = room['game']
            assert seats in (None, [p['uid'] for p in g.players])                               # 同一群人坐原位
            seats = [p['uid'] for p in g.players]
            while g.phase != 'gameover':
                if cog._next_bot(room) is None:
                    uid = g.pending_uids()[0]
                    assert (await call(cog, uid, 'act', 'bigtwo', seq=g.step_seq, action=g.bot_action(g.seat_of(uid))))['ok']
                await asyncio.wait_for(cog._bots[key], 5) if key in cog._bots else None
            for u, x in g.points().items():
                want[str(u)] += x
            v = (await call(cog, A, 'state', 'bigtwo'))['data']
            assert v['scored'] and {m['uid']: m['total'] for m in v['members']} == want and sum(want.values()) == 0
        cog2 = boards.BoardsCog(cog.bot)                                                        # 重啟後分數還在
        await cog.cog_unload()
        cog = cog2
        await call(cog, A, 'lobby', 'bigtwo')
        v = (await call(cog, A, 'state', 'bigtwo'))['data']
        assert v['status'] == 'lobby' and {m['uid']: m['total'] for m in v['members']} == want   # 回大廳也還在
        assert not (await call(cog, B, 'reset', 'bigtwo'))['ok']
        v = (await call(cog, A, 'reset', 'bigtwo'))['data']
        assert not any(m['total'] for m in v['members']) and cog.stats['bigtwo'][str(A)]['games'] == 3
        assert not (await call(cog, A, 'state', 'harbor'))['data']['scored']
        await cog.cog_unload()
    asyncio.run(go())


def uno_table(cog, hands, top='r5', **opts):
    """真人 A 坐 0 號、電腦坐後面，指定手牌。"""
    from tests.test_uno import mk
    g = mk(hands, top, **opts)
    for i, p in enumerate(g.players):
        p['uid'] = A if i == 0 else B if i == 1 and opts.get('two') else i
    return g


async def uno_room(cog, g, monkeypatch, speed):
    await call(cog, A, 'join', 'uno')
    for _ in g.players[1:]:
        await call(cog, A, 'add_bot', 'uno')
    await call(cog, A, 'start', 'uno')
    room = cog.rooms[('uno', CID, 1)]
    room['game'] = g
    g._plan()
    monkeypatch.setattr(boards, 'SPEED', speed)
    return room


def test_bot_catches_but_waits_for_the_human(cog, monkeypatch):
    """忘了喊 UNO：電腦會抓，但先留時間；補喊了就不抓。"""
    from games.uno import UnoGame
    from tests.test_uno import find

    async def go():
        caught = saved = 0
        for shout in (False, True):
            for seed in range(6):
                g = uno_table(cog, ['r1 r2', 'g1 g2 g3', 'y1 y2 y3'])
                g.rng.seed(seed)
                room = await uno_room(cog, g, monkeypatch, 0.02)
                assert (await call(cog, A, 'act', 'uno', seq=g.step_seq, action={'card': find(g, 0, 'r1')}))['ok']
                assert g.s['open'] == 0 and g.bot_wait() > 2
                if shout:
                    r = await call(cog, A, 'act', 'uno', seq=0, action={'action': 'uno'})        # 畫面慢一步也收
                    assert r['ok'] and g.s['open'] is None and g.bot_extra() is None
                await asyncio.wait_for(cog._bots[('uno', CID, 1)], 5)                               # 電腦打到又輪到 A
                assert room['game'] is g and isinstance(g, UnoGame)
                n = len(g.players[0]['hand'])
                caught += not shout and n >= 3
                saved += shout and any(a['do'] == 'catch' for a in g.s['acts'])
                await call(cog, A, 'disband', 'uno')
        assert 0 < caught < 6 and saved == 0
        await cog.cog_unload()
    asyncio.run(go())


def test_wait_restarts_when_someone_acts(cog, monkeypatch):
    """電腦停頓到一半有人搶出：重新算停頓，不會馬上接著抓人。"""
    from tests.test_uno import find

    async def go():
        g = uno_table(cog, ['r5 r1 r5', 'g1 g2 g3', 'y1 y2 y3'], top='r9', jump=True)
        await uno_room(cog, g, monkeypatch, 0.1)
        assert (await call(cog, A, 'act', 'uno', seq=g.step_seq, action={'card': find(g, 0, 'r5')}))['ok']
        await asyncio.sleep(0.08)                                                                # 電腦 1 號正在停頓(0.13 秒)
        r = await call(cog, A, 'act', 'uno', seq=0, action={'action': 'jump', 'card': find(g, 0, 'r5')})
        assert r['ok'] and g.s['open'] == 0
        await asyncio.sleep(0.12)
        assert g.s['open'] == 0 and g.pending['seats'] == [1]                                    # 還在等我喊
        assert (await call(cog, A, 'act', 'uno', seq=0, action={'action': 'uno'}))['ok'] and g.players[0]['uno']
        r = await call(cog, A, 'act', 'uno', seq=0, action={'draw': True})                       # 一般動作還是要看步驟對不對
        assert not r['ok'] and '再按一次' in r['error']
        await cog.cog_unload()
    asyncio.run(go())


def test_rummy_bot_lays_tiles_one_by_one(cog, monkeypatch):
    """拉密的電腦一張一張搬給大家看；搬到一半時間到，不能再送出原本那一手。"""
    async def go():
        assert (await call(cog, A, 'new', game='rummy'))['ok']
        await call(cog, A, 'add_bot', game='rummy')
        assert (await call(cog, A, 'start', game='rummy'))['ok']
        key, room = next(iter(cog.rooms.items()))
        g = room['game']
        cog.act = cog.bot.get_cog('ActLiveCog')
        cog.act.online[CID] = {A}
        bot = next(i for i in (0, 1) if g.is_bot(i))

        def rig():
            g.show = None
            g.players[bot].update(hand=[5, 6, 7, 50], opened=True)       # 放得下黑 6 7 8，橘 12 放不下
            g.s.update(table=[[2, 3, 4]], phase='playing')
            g.set_pending('turn', [bot], 90)
            cog.act.pushed.clear()
            cog._kick_bots(key)

        def shows():
            return [sum(map(len, m['data']['game']['show']['table'])) for _, u, m in cog.act.pushed if u == A and m['data']['game']['show']]

        monkeypatch.setattr(boards, 'SPEED', 0.1)
        for t in list(cog._bots.values()):
            t.cancel()
        await asyncio.sleep(0)
        rig()
        for _ in range(100):
            await asyncio.sleep(0.05)
            if g.s['table'] != [[2, 3, 4]]:
                break
        assert shows() == [4, 5, 6] and sorted(sum(g.s['table'], [])) == [2, 3, 4, 5, 6, 7] and g.show is None
        assert g.players[bot]['hand'] == [50]

        await asyncio.sleep(0.05)
        monkeypatch.setattr(boards, 'SPEED', 0.4)
        rig()
        for _ in range(100):
            await asyncio.sleep(0.05)
            if g.show:
                break
        assert g.show
        g.timeout()                                                       # 時間到：抽一張換人
        await asyncio.sleep(0.6)
        assert g.show is None and g.s['table'] == [[2, 3, 4]] and len(g.players[bot]['hand']) == 5
        await cog.cog_unload()
    asyncio.run(go())


def test_rummy_auto_play_is_shown_only_to_its_owner(cog, monkeypatch):
    """自己開的代打：排牌過程只有本人看得到，別人看到的是一次出完；人離開了就跟電腦一樣給大家看。"""
    from games import rooms
    monkeypatch.setattr(rooms, 'AUTO_UIDS', {A})
    monkeypatch.setattr(rooms, 'AUTO_ON', set())

    async def go():
        assert (await call(cog, A, 'new', game='rummy'))['ok']
        assert (await call(cog, B, 'join', game='rummy', room=1))['ok']
        assert (await call(cog, A, 'start', game='rummy'))['ok']
        key, room = next(iter(cog.rooms.items()))
        g, act = room['game'], cog.bot.get_cog('ActLiveCog')
        act.online[CID] = {A, B}
        a = g.seat_of(A)
        monkeypatch.setattr(boards, 'SPEED', 0.05)
        for gone in (False, True):
            rooms.AUTO_ON.add(A)
            room['gone'] = {A} if gone else set()
            g.players[a].update(hand=[5, 6, 7, 50], opened=True)
            g.s.update(table=[[2, 3, 4]])
            g.set_pending('turn', [a], 90)
            act.pushed.clear()
            cog._kick_bots(key)
            for _ in range(100):
                await asyncio.sleep(0.05)
                if g.s['table'] != [[2, 3, 4]]:
                    break
            await asyncio.sleep(0.05)
            seen = {u: [m['data']['game'] for _, w, m in act.pushed if w == u] for u in (A, B)}
            assert sum(bool(v['show']) for v in seen[A]) == 3
            assert sum(bool(v['show']) for v in seen[B]) == (3 if gone else 0)
            if not gone:
                assert {(v['players'][a]['n'], sum(map(len, v['table']))) for v in seen[B]} == {(4, 3), (1, 6)}      # 沒有中間狀態
            assert 'auto' not in act.pushed[-1][2]['data'] or act.pushed[-1][1] == A
        await cog.cog_unload()
    asyncio.run(go())


@pytest.mark.parametrize('game', ['uno', 'island', 'harbor', 'rummy', 'xiangqi'])
def test_auto_play_uses_its_own_algorithm(cog, monkeypatch, game):
    """自己開的代打走 games/best.py；同桌的電腦不會。算法壞掉就跟一般電腦一樣，牌局不會卡住。"""
    from games import best, rooms
    monkeypatch.setattr(rooms, 'AUTO_UIDS', {A})
    monkeypatch.setattr(rooms, 'AUTO_ON', {A})
    asked = []

    async def ask(name, g, seat, left=None):
        asked.append((name, g.players[seat]['uid'], left))
        if len(asked) % 3 == 0:
            raise RuntimeError('壞掉')
        return g.bot_action(seat) if name != 'rummy' else await g.think(seat)
    monkeypatch.setattr(best, 'ask', ask)

    async def go():
        assert (await call(cog, A, 'new', game=game))['ok']
        for _ in range(1 if game == 'xiangqi' else 2):
            assert (await call(cog, A, 'add_bot', game=game))['ok']
        cog.bot.get_cog('ActLiveCog').online[CID] = {A}
        await call(cog, A, 'options', game=game, options={'level': 'easy'})
        assert (await call(cog, A, 'start', game=game))['ok']
        g = next(iter(cog.rooms.values()))['game']
        for _ in range(600):
            await asyncio.sleep(0.01)
            if len(asked) >= 5 or g.phase == 'gameover':
                break
        assert asked and {(n, u) for n, u, _ in asked} == {(game, A)}
        assert all(x is None or x > 0 for *_, x in asked)
        await cog.cog_unload()
    asyncio.run(go())
