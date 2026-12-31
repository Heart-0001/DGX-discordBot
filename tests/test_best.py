"""代打專用的最強算法(games/best.py)：不偷看、不出錯、聽得懂引擎、接在房間裡會動。"""
from __future__ import annotations

import asyncio
import json
import os
import random

import pytest

from games import best

SIZES = [('uno', 4), ('bigtwo', 4), ('bigtwo', 3), ('harbor', 2), ('harbor', 4), ('harbor', 7), ('dusk', 5), ('dusk', 8), ('castle', 3),
         ('island', 4), ('frontier', 5)]
OPTS = {'uno': {'stack': 'any', 'seven0': True, 'jump': True}, 'bigtwo': {'swap': True}, 'dusk': {'phantom': True}, 'harbor': {}}


def start(name, n, seed):
    if name == 'frontier':
        from games.frontier_logic import Game
        return Game([(i + 1, f'P{i}') for i in range(n)], seed, exp_frontier=True, exp_events=True)
    opts = {**OPTS.get(name, {}), **({'overlord': True, 'mirror': True} if (name, n) == ('dusk', 8) else {})}
    return best.kit(name).cls([(i + 1, f'P{i}') for i in range(n)], opts, random.Random(seed))


def turns(name, n, seed, most):
    """用一般電腦打一局，沿路每次輪到人就交出 (遊戲, 座位)。"""
    g, k = start(name, n, seed), best.kit(name)
    for _ in range(most):
        if g.phase == 'gameover':
            return
        x = g.bot_extra() if name != 'frontier' else None
        if x:
            g.act(g.players[x[0]]['uid'], x[1])
            continue
        if name == 'frontier':
            u = g.pending['uid'] if g.pending.get('uid') is not None else g.pending['uids'][0]
            yield g, u
            g.act(u, k.base(g, u))
        else:
            seat = g.pending['seats'][0]
            yield g, seat
            g.act(g.players[seat]['uid'], g.bot_action(seat))


def look(name, g, seat):
    """這個座位的畫面；拿掉模擬時本來就會變的(名字用的 uid、紀錄)。"""
    v = g.view(seat if name == 'frontier' else g.players[seat]['uid'])
    v = json.loads(json.dumps(v))
    v.pop('logs', None)
    return v


@pytest.mark.parametrize('name,n', SIZES)
def test_deal_only_changes_what_the_player_cannot_see(name, n):
    """重新發牌之後，他自己的畫面要一模一樣；別人手上看不到的東西要真的換過。"""
    k, r, changed, checked = best.kit(name), random.Random(5), 0, 0
    for i, (g, seat) in enumerate(turns(name, n, 11, 400)):
        if i % 7:
            continue
        state = json.loads(json.dumps(g.to_dict()))
        a, b = k.load(json.loads(json.dumps(state))), k.load(json.loads(json.dumps(state)))
        try:
            k.deal(b, seat, r)
        except ValueError:
            continue
        x, y = look(name, a, seat), look(name, b, seat)
        if name == 'dusk' and a.pending['kind'] in ('vote', 'quest'):       # 誰投完了：模擬時當作大家都還沒投
            for v in (x, y):
                v['pending'].pop('seats')
                for p in v['players']:
                    p.pop('waiting')
        if name == 'bigtwo' and a.pending['kind'] == 'swap':
            for v in (x, y):
                v['pending'].pop('seats')
                for p in v['players']:
                    p.pop('active')
        assert x == y
        changed += a.to_dict() != b.to_dict()
        checked += 1
    assert checked >= 2 and changed >= checked * 0.5


@pytest.mark.parametrize('name,n', SIZES)
def test_pick_is_always_legal(name, n):
    """每個會比較的走法都真的能走，模擬也都打得完。"""
    k, seen = best.kit(name), 0
    skip = {'castle': 9, 'frontier': 11, 'island': 17, 'harbor': 9}.get(name, 5)
    for i, (g, seat) in enumerate(turns(name, n, 3, 400)):
        if i % skip or seen >= 6:
            continue
        seen += 1
        state = json.loads(json.dumps(g.to_dict()))
        for a in k.options(k.load(json.loads(json.dumps(state))), seat):
            k.act(k.load(json.loads(json.dumps(state))), seat, a)
        best._worlds.fail = ''
        a = best.pick(name, state, seat, 20, count=3)
        assert not best._worlds.fail
        k.act(k.load(json.loads(json.dumps(state))), seat, a)
        assert g.to_dict() == state or name == 'frontier'                   # 沒有動到正在打的那一局


def test_uci_squares():
    assert best.to_uci('chess', [52, 36, None]) == 'e2e4' and best.from_uci('chess', 'e2e4') == {'f': 52, 't': 36}
    assert best.from_uci('chess', 'a7a8q') == {'f': 8, 't': 0, 'p': 'q'} and best.to_uci('chess', [8, 0, 'q']) == 'a7a8q'
    assert best.from_uci('xiangqi', 'h3e3') == {'f': 70, 't': 67} and best.from_uci('xiangqi', 'b10c8') == {'f': 1, 't': 20}
    for i in range(90):
        assert best.from_uci('xiangqi', best.to_uci('xiangqi', [i, 89 - i])) == {'f': i, 't': 89 - i}


@pytest.mark.parametrize('name', ['chess', 'xiangqi'])
def test_engine_beats_easy(name):
    """引擎走的每一步我們的規則都認，而且穩贏「簡單」。"""
    if not os.path.exists(os.path.join(best.ENGINES, 'stockfish')):
        pytest.skip('這台沒有裝引擎')
    from games import duel_ai

    async def go():
        pos, moves, r = duel_ai.RULES[name](), [], random.Random(1)
        while not pos.outcome() if moves else True:
            a = await best.engine(name, moves, 0.05) if pos.turn == 0 else duel_ai.choose(name, moves, 'easy', r, 0.05)
            moves.append([a['f'], a['t'], a.get('p')])
            pos.play(pos.parse(*moves[-1]))
            assert len(moves) < 300
        assert pos.outcome()[0] == 0
    asyncio.run(go())


def test_extra_catches_and_answers():
    g = start('uno', 4, 1)
    g.s['open'] = 2
    assert best.extra('uno', g, 0) == {'action': 'catch'} and best.extra('uno', g, 2) == {'action': 'uno'}
    g = start('island', 3, 1)
    for _ in range(12):
        g.act(g.players[g.pending['seats'][0]]['uid'], g.bot_action(g.pending['seats'][0]))
    t = g.s['turn']
    g.s.update(offer={'no': 1, 'give': [0, 0, 0, 0, 1], 'want': [1, 0, 0, 0, 0], 'said': {}, 'bots': {}})
    me = (t + 1) % 3
    g.players[me]['res'] = [0] * 5
    assert best.extra('island', g, me) == {'action': 'no', 'no': 1} and best.extra('island', g, t) is None
    g.s['offer']['said'][str(me)] = False
    assert best.extra('island', g, me) is None


def test_ask_runs_in_another_process(monkeypatch):
    g = start('uno', 3, 2)
    seat = g.pending['seats'][0]
    before = json.dumps(g.to_dict())
    a = asyncio.run(best.ask('uno', g, seat, 30))
    assert json.dumps(g.to_dict()) == before
    g.act(g.players[seat]['uid'], a)
