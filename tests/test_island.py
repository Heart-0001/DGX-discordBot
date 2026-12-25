"""拓荒島：地圖、資源、建設、盜賊、交易、發展卡、最長道路。整局的獨立裁判在 tools/new3/ref_island。"""
from __future__ import annotations

import json
import random

import pytest

from games.board_base import BoardError
from games.island import (AT_SPOT, BANK, CORNERS, COST, DESERT, EDGES, GEO, LAND, LINKS, NE, NEAR, NV, IslandGame)


def mk(n=3, seed=1, **opts):
    """開局放完、輪到座位 0、已經擲過骰子的牌局；棋盤清空讓測試自己擺。"""
    g = IslandGame([(1001 + i, f'P{i}') for i in range(n)], opts, random.Random(seed))
    g.s.update(order=[], turn=0, rolled=True, logs=[], acts=[])
    g.set_pending('main', [0], 120)
    return g


def give(g, seat, *res):
    for i, x in enumerate(res):
        g.players[seat]['res'][i] += x
        g.s['bank'][i] -= x


def do(g, seat, **a):
    g.act(1001 + seat, a)


def no(g, seat, why, **a):
    before = json.dumps(g.to_dict())
    with pytest.raises(BoardError, match=why):
        g.act(1001 + seat, a)
    assert json.dumps(g.to_dict()) == before


def path(start, n, avoid=()):
    """從 start 出發、不重複路口的 n 段路：(路段, 路口)"""
    def go(v, seen, out):
        if len(out) == n:
            return out
        for e, u in LINKS[v]:
            if u not in seen and u not in avoid:
                r = go(u, seen | {u}, out + [(e, u)])
                if r:
                    return r
        return None
    return go(start, {start}, [])


def test_map_shape():
    assert (NV, NE, len(LAND)) == (54, 72, 19)
    assert sorted(len(x) for x in AT_SPOT) == [1] * 18 + [2] * 12 + [3] * 24
    assert sorted(len(x) for x in LINKS) == [2] * 18 + [3] * 36
    ports = [v for e, _ in GEO['port'] for v in EDGES[e]]
    assert len(set(ports)) == 18                                  # 九個港口不共用路口
    assert all(sum(set(EDGES[e]) <= set(c) for c in CORNERS) == 1 for e, _ in GEO['port'])        # 都在海邊


def test_numbers_red_never_touch():
    for seed in range(30):
        s = IslandGame([(1, 'a'), (2, 'b')], {}, random.Random(seed)).s
        assert s['nums'][s['land'].index(DESERT)] == 0 and s['robber'] == s['land'].index(DESERT)
        assert not any({s['nums'][i], s['nums'][j]} <= {6, 8} for i in range(19) for j in NEAR[i])


def test_setup_is_a_snake_and_second_town_pays():
    g = IslandGame([(1001 + i, f'P{i}') for i in range(3)], {}, random.Random(5))
    seen = []
    while g.pending['kind'] != 'roll':
        seat = g.pending['seats'][0]
        if g.pending['kind'] == 'town0':
            seen.append(seat)
            v = g.bot_action(seat)['spot']
            do(g, seat, spot=v)
            for _, u in LINKS[v]:
                with pytest.raises(BoardError):
                    do(g, seat, spot=u)
            if len(seen) > 3:
                assert sum(g.players[seat]['res']) == sum(g.s['land'][h] != DESERT for h in AT_SPOT[v])
        else:
            far = next(e for e in range(NE) if g.s['last'] not in EDGES[e])
            no(g, seat, '剛蓋的村莊', edge=far)
            do(g, seat, **g.bot_action(seat))
    assert seen[:3] == seen[3:][::-1] and g.pending['seats'] == [seen[0]]


def test_production_robber_and_empty_bank():
    g = mk()
    h = next(h for h in range(19) if g.s['nums'][h] == 8 and g.s['land'][h] != DESERT)
    k = g.s['land'][h]
    a, b = CORNERS[h][0], CORNERS[h][3]
    g.s['spots'][a], g.s['spots'][b] = [0, 2], [1, 1]
    others = [x for x in range(19) if g.s['nums'][x] == 8 and x != h]
    for x in others:
        g.s['nums'][x] = 3
    g._produce(8)
    assert g.players[0]['res'][k] == 2 and g.players[1]['res'][k] == 1
    g.s['robber'] = h
    g._produce(8)
    assert g.players[0]['res'][k] == 2
    g.s['robber'] = next(x for x in range(19) if x != h)
    g.s['bank'][k] = 2                                            # 要 3 張只剩 2：兩個人都沒有
    g._produce(8)
    assert g.players[0]['res'][k] == 2 and g.players[1]['res'][k] == 1
    g.s['spots'][b], g.s['bank'][k] = None, 1                     # 只有一個人要拿：拿走剩的
    g._produce(8)
    assert g.players[0]['res'][k] == 3 and g.s['bank'][k] == 0


def test_seven_discards_half_then_robber_steals():
    g = mk()
    give(g, 1, 3, 3, 3, 0, 0)
    give(g, 2, 7, 0, 0, 0, 0)
    h = next(h for h in range(19) if h != g.s['robber'])
    g.s['spots'][CORNERS[h][0]], g.s['spots'][CORNERS[h][3]] = [1, 1], [2, 1]
    g.s['rolled'] = False
    g.set_pending('roll', [0], 30)
    dice = iter([3, 4])
    g.rng.randint = lambda a, b: next(dice)
    do(g, 0, roll=True)
    assert g.pending['kind'] == 'discard' and g.pending['seats'] == [1]             # 剛好 7 張不用丟
    no(g, 1, '4 張', cards=[3, 0, 0, 0, 0])
    no(g, 1, '4 張', cards=[4, 0, 0, 0, 0])
    no(g, 1, '格式', cards=[5, -1, 0, 0, 0])
    do(g, 1, cards=[2, 2, 0, 0, 0])
    assert g.pending['kind'] == 'robber' and g.pending['seats'] == [0]
    no(g, 0, '換一塊', hex=g.s['robber'])
    no(g, 0, '選一個人', hex=h)
    no(g, 0, '選一個人', hex=h, target=0)
    do(g, 0, hex=h, target=2)
    assert sum(g.players[0]['res']) == 1 and sum(g.players[2]['res']) == 6
    assert g.view(1001)['stole']['res'] == 0 and g.view(1003)['stole'] and g.view(1002)['stole'] is None


def test_building_costs_and_connection():
    g = mk()
    (e1, v1), (e2, v2), (e3, _) = path(0, 3)
    g.s['spots'][0], g.s['roads'][e1] = [0, 1], 0
    no(g, 0, '資源不夠', do='road', edge=e2)
    give(g, 0, 5, 5, 2, 5, 3)
    no(g, 0, '接在', do='road', edge=e3)
    no(g, 0, '不能蓋', do='town', spot=v2)                         # 還沒有路
    do(g, 0, do='road', edge=e2)
    no(g, 0, '不能蓋', do='town', spot=v1)                         # 太近
    do(g, 0, do='town', spot=v2)
    do(g, 0, do='city', spot=0)
    assert g.players[0]['res'] == [3, 3, 1, 2, 0] and g.score(0) == 3
    assert sum(g.s['bank']) + sum(g.players[0]['res']) == 5 * BANK


def test_road_cannot_pass_an_opponent_town():
    g = mk()
    (e1, v1), (e2, _) = path(0, 2)
    g.s['spots'][0], g.s['roads'][e1], g.s['spots'][v1] = [0, 1], 0, [1, 1]
    give(g, 0, 2, 2, 0, 0, 0)
    no(g, 0, '接在', do='road', edge=e2)


def test_longest_road_cut_and_ties():
    g = mk()
    way = path(0, 6)
    for e, _ in way:
        g.s['roads'][e] = 0
    g._longest()
    assert g.s['longest'] == 0 and g.road_length(0) == 6
    used = {0, *(v for _, v in way)}
    start = next(v for v in range(NV - 1, 0, -1) if v not in used and path(v, 6, used))
    for e, _ in path(start, 6, used):
        g.s['roads'][e] = 1
    g._longest()
    assert g.s['longest'] == 0                                    # 平手：原本的人留著
    g.s['spots'][way[2][1]] = [2, 1]                              # 別人的房子把路截成 3 + 3
    g._longest()
    assert g.road_length(0) == 3 and g.s['longest'] == 1
    g.s['roads'] = [None if x == 1 else x for x in g.s['roads']]
    g._longest()
    assert g.s['longest'] is None


def test_road_loop_length():
    g = mk()
    c = CORNERS[9]
    for i in range(6):
        g.s['roads'][EDGES.index(tuple(sorted((c[i], c[(i + 1) % 6]))))] = 0
    assert g.road_length(0) == 6


def test_bank_and_ports():
    g = mk()
    give(g, 0, 4, 0, 0, 0, 0)
    no(g, 0, '選要換', do='bank', give=0, get=0)
    no(g, 0, '選要換', do='bank', give=True, get=1)
    do(g, 0, do='bank', give=0, get=4)
    assert g.players[0]['res'] == [0, 0, 0, 0, 1]
    at = {k: EDGES[e][0] for (e, _), k in zip(GEO['port'], g.s['ports'])}
    g.s['spots'][at[None]] = [0, 1]
    assert g.rates(0) == [3] * 5
    g.s['spots'][at[2]] = [0, 1]
    assert g.rates(0) == [3, 3, 2, 3, 3]


def test_trade_between_players():
    g = mk()
    give(g, 0, 2, 0, 0, 0, 0)
    give(g, 1, 0, 1, 0, 0, 0)
    no(g, 0, '不能用送的', do='offer', give=[1, 0, 0, 0, 0], want=[0] * 5)
    no(g, 0, '同一種', do='offer', give=[1, 0, 0, 0, 0], want=[1, 1, 0, 0, 0])
    no(g, 0, '不夠', do='offer', give=[3, 0, 0, 0, 0], want=[0, 1, 0, 0, 0])
    do(g, 0, do='offer', give=[1, 0, 0, 0, 0], want=[0, 1, 0, 0, 0])
    no(g, 0, '還沒答應', do='deal', **{'with': 1})
    no(g, 2, '不夠', action='yes', no=1)
    no(g, 1, '結束', action='yes', no=9)
    no(g, 0, '結束', action='yes', no=1)
    seq = g.step_seq
    do(g, 1, action='yes', no=1)
    assert g.step_seq == seq                                      # 別人回答不會重設倒數
    do(g, 0, do='deal', **{'with': 1})
    assert g.players[0]['res'] == [1, 1, 0, 0, 0] and g.players[1]['res'] == [1, 0, 0, 0, 0] and g.s['offer'] is None


def test_dev_card_limits():
    g = mk()
    give(g, 0, 0, 0, 2, 2, 2)
    g.s['deck'][-2:] = ['mono', 'plenty']
    do(g, 0, do='card')
    no(g, 0, '下回合', dev='plenty', get=[2, 0, 0, 0, 0])
    p = g.players[0]
    p['dev'] += ['plenty', 'mono', 'knight']
    no(g, 0, '選 2 張', dev='plenty', get=[3, 0, 0, 0, 0])
    no(g, 0, '沒有這種', dev=['x'])
    do(g, 0, dev='plenty', get=[1, 1, 0, 0, 0])
    assert p['res'] == [1, 1, 1, 1, 1]
    no(g, 0, '一張', dev='mono', res=0)
    assert 'fresh' in g.view(1001) and g.view(1002)['dev'] == [] and g.view(1002)['fresh'] == []
    do(g, 0, do='end')
    assert p['fresh'] == [] and p['dev'].count('plenty') == 1


def test_monopoly_and_road_card():
    g = mk()
    give(g, 1, 3, 0, 0, 0, 0)
    give(g, 2, 2, 1, 0, 0, 0)
    g.players[0]['dev'] = ['mono', 'road']
    do(g, 0, dev='mono', res=0)
    assert [p['res'][0] for p in g.players] == [5, 0, 0]
    g.s['played'] = False
    g.s['spots'][0] = [0, 1]
    do(g, 0, dev='road')
    for _ in range(2):
        do(g, 0, edge=g.can(0)['roads'][0])
    assert g.pending['kind'] == 'main' and len(g.roads_of(0)) == 2 and g.players[0]['res'][0] == 5


def test_army_and_knight_before_rolling():
    g = mk()
    g.players[0].update(dev=['knight'], knights=2)
    g.s['rolled'] = False
    g.set_pending('roll', [0], 30)
    do(g, 0, dev='knight')
    assert g.s['army'] == 0
    do(g, 0, hex=next(h for h in range(19) if h != g.s['robber']))
    assert g.pending['kind'] == 'roll'                            # 還是要擲骰子
    g.players[1]['knights'] = 3
    assert g.score(1) == 0


def test_win_only_on_own_turn():
    g = mk(goal='8')
    g.players[1]['dev'] = ['vp'] * 8
    do(g, 0, do='end')
    assert g.phase == 'gameover' and g.s['winners'] == [1]
    assert g.view(1001)['players'][1]['points'] == 8


def test_hidden_points_stay_hidden():
    g = mk()
    g.players[1]['dev'] = ['vp', 'knight']
    v = g.view(1001)
    assert v['players'][1]['points'] == 0 and v['players'][1]['dev'] == 2
    assert g.view(1002)['players'][1]['points'] == 1
    assert 'vp' not in json.dumps(v)


def test_kind_robber_option():
    g = mk(kind=True)
    h = next(h for h in range(19) if h != g.s['robber'])
    g.s['spots'][CORNERS[h][0]] = [1, 1]
    assert h not in g.robber_spots(0)
    assert h in g.robber_spots(1)


@pytest.mark.parametrize('n', [2, 3, 4])
def test_bots_finish_and_cards_add_up(n):
    g = IslandGame([(i + 1, f'P{i}') for i in range(n)], {}, random.Random(n))
    for k in range(3000):
        if g.phase == 'gameover':
            break
        if k == 150:
            g = IslandGame.from_dict(json.loads(json.dumps(g.to_dict())))
        x = g.bot_extra()
        seat, a = x if x else (g.pending['seats'][0], None)
        g.act(seat + 1, a or g.bot_action(seat))
        assert all(g.s['bank'][i] + sum(p['res'][i] for p in g.players) == BANK for i in range(5))
        assert min(min(p['res']) for p in g.players) >= 0
        ps = g.players
        assert len(g.s['deck']) + sum(len(p['dev']) + len(p['fresh']) + p['knights'] for p in ps) <= 25
    assert g.phase == 'gameover' and g.score(g.s['winners'][0]) >= 10
    assert set(COST) == {'road', 'town', 'city', 'card'}


def test_offer_is_void_after_spending():
    g = mk()
    (e1, _), (e2, _) = path(0, 2)
    g.s['spots'][0], g.s['roads'][e1] = [0, 1], 0
    give(g, 0, 1, 1, 0, 0, 0)
    give(g, 1, 0, 1, 0, 0, 0)
    no(g, 0, '沒有出價', do='cancel')
    do(g, 0, do='offer', give=[1, 0, 0, 0, 0], want=[0, 0, 1, 0, 0])
    do(g, 0, do='road', edge=e2)
    assert g.s['offer'] is None and g.bot_action(0)['do'] != 'deal'


def test_offers_are_limited():
    g = mk()
    give(g, 0, 1, 0, 0, 0, 0)
    for _ in range(8):
        do(g, 0, do='offer', give=[1, 0, 0, 0, 0], want=[0, 1, 0, 0, 0])
    no(g, 0, '最多出價', do='offer', give=[1, 0, 0, 0, 0], want=[0, 1, 0, 0, 0])


def test_any_dev_card_before_rolling():
    g = mk()
    g.players[0]['dev'] = ['mono']
    give(g, 1, 0, 2, 0, 0, 0)
    g.s['rolled'] = False
    g.set_pending('roll', [0], 30)
    assert g.can(0)['dev'] == ['mono']
    do(g, 0, dev='mono', res=1)
    assert g.players[0]['res'][1] == 2 and g.pending['kind'] == 'roll'


def test_plenty_with_a_nearly_empty_bank():
    g = mk()
    (e1, _), (e2, _) = path(0, 2)
    g.s['spots'][0], g.s['roads'][e1], g.s['roads'][e2] = [0, 1], 0, 0
    g.players[0].update(dev=['plenty'], res=[0, 1, 1, 1, 0])
    g.s['bank'] = [1, 0, 0, 0, 0]
    assert g.bot_action(0) == {'dev': 'plenty', 'get': [1, 0, 0, 0, 0]}
    g.s['bank'] = [0] * 5
    no(g, 0, '銀行沒有', dev='plenty', get=[0] * 5)
