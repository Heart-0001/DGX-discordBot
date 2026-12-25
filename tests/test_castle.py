"""拼城記：板塊資料、放置、計分、農夫。整局的獨立裁判在 tools/new3/ref_castle。"""
from __future__ import annotations

import json
import random

import pytest

from games.board_base import BoardError
from games.castle import MEN, START, STEP, TILES, CastleGame, sides


def mk(cells, tile, n=2, bag='', turn=0, **opts):
    """cells = [(x, y, 板塊, 轉幾次, 人在哪個特徵, 誰的)]，接下來要放 tile，之後依序抽 bag。"""
    g = CastleGame([(1001 + i, f'P{i}') for i in range(n)], opts, random.Random(1))
    g.s.update(board=[[*c, *[None] * (6 - len(c)), 0] for c in cells], tile=tile, bag=list(bag[::-1]), acts=[], logs=[])
    for c in g.s['board']:
        if c[4] is not None:
            g.players[c[5]]['men'] -= 1
    g.set_pending('place', [turn], 90)
    return g


def put(g, seat, x, y, r=0, man=None):
    g.act(1001 + seat, {'x': x, 'y': y, 'r': r, 'man': man})


def no(g, seat, why, **a):
    before = json.dumps(g.to_dict())
    with pytest.raises(BoardError, match=why):
        g.act(1001 + seat, a)
    assert json.dumps(g.to_dict()) == before


def test_tiles_are_consistent():
    assert sum(n for n, *_ in TILES.values()) == 72
    assert sum(n for n, _, fs in TILES.values() if any(f.get('s') for f in fs)) == 10
    for t, (_, edges, feats) in TILES.items():
        used = [(f['k'] == 'field', p) for f in feats for p in f['p']]
        assert len(used) == len(set(used)), t
        assert {p for fld, p in used if not fld} == {i for i in range(4) if edges[i] != 'F'}, t
        assert {p for fld, p in used if fld} == {h for h in range(8) if edges[h // 2] != 'C'}, t
        for f in feats:
            assert all(edges[p] == {'city': 'C', 'road': 'R'}[f['k']] for p in f['p']) if f['k'] in ('city', 'road') else True
            assert all(feats[c]['k'] == 'city' for c in f.get('c', []))
    assert sides('D', 1) == 'RCRF'                       # 順時針 90°：上面的城轉到右邊


def test_placing_rules():
    g = mk([(0, 0, 'D', 0)], 'E', bag='UU')
    no(g, 0, '放不下', x=1, y=0, r=0, man=None)          # 路接草地
    no(g, 0, '放不下', x=1, y=1, r=0, man=None)          # 只有斜的碰到
    no(g, 0, '放不下', x=0, y=0, r=0, man=None)
    no(g, 0, '格式', x='0', y=-1, r=0, man=None)
    no(g, 0, '格式', x=0, y=-1, r=True, man=None)
    no(g, 0, '不能放', x=0, y=-1, r=2, man=9)
    no(g, 1, '還沒輪到', x=0, y=-1, r=2, man=None)
    put(g, 0, 0, -1, 2, 0)
    assert g.pending['seats'] == [1]


def test_small_city_scores_four_and_returns_the_man():
    g = mk([(0, 0, 'D', 0)], 'E', bag='UU')
    put(g, 0, 0, -1, 2, 0)
    assert g.players[0]['score'] == 4 and g.players[0]['men'] == MEN
    assert g.s['acts'][-1] == {'id': 2, 'seat': 0, 'do': 'score', 'k': 'city', 'pts': 4, 'seats': [0], 'cells': [[0, -1], [0, 0]]}


def test_shield_and_tie_both_get_full():
    # F 的城東西相通帶盾牌；左右各一張 E 封起來，兩個人各一個騎士
    g = mk([(0, 0, 'E', 1, 0, 0), (2, 0, 'E', 3, 0, 1)], 'F', bag='UU')
    put(g, 0, 1, 0)
    assert [p['score'] for p in g.players] == [8, 8]     # 3 張 × 2 + 盾牌 2
    assert [p['men'] for p in g.players] == [MEN, MEN]


def test_cannot_join_an_occupied_feature_but_can_merge():
    g = mk([(0, 0, 'U', 1, 0, 1)], 'U', bag='UU')
    no(g, 0, '已經有人', x=1, y=0, r=1, man=0)
    put(g, 0, 1, 0, 1, 1)                                 # 旁邊的草地沒有人，可以放農夫
    assert g.players[0]['men'] == MEN - 1


def test_road_loop_counts_each_tile_once():
    g = mk([(0, 0, 'V', 3, 0, 0), (1, 0, 'V', 0), (0, 1, 'V', 2)], 'V', bag='UU')
    put(g, 0, 1, 1, 1)
    assert g.players[0]['score'] == 4 and g.players[0]['men'] == MEN


def test_abbey_needs_all_eight():
    ring = [(x, y, 'B', 0) for x in (-1, 0, 1) for y in (-1, 0, 1) if (x, y) not in ((0, 0), (1, 1))]
    g = mk([(0, 0, 'B', 0, 0, 1), *ring], 'B', bag='BB')
    put(g, 0, 1, 1)
    assert [p['score'] for p in g.players] == [0, 9]
    assert g.players[1]['men'] == MEN


def test_end_scoring_and_farmers():
    # 完成的小城(4 分已經算過)，下面的草地有農夫：+3；沒完成的路每張 1 分
    g = mk([(0, 0, 'E', 0, 1, 0), (0, -1, 'E', 2)], 'A')
    put(g, 1, 0, 1, 2, 1) if g.pending['seats'] == [1] else put(g, 0, 0, 1, 0, 1)
    assert g.phase == 'gameover'
    rows = g.s['result']['rows']
    assert [r['total'] for r in rows] == [4, 0]           # 農夫 3 + 一張沒完成的路 1
    assert ['field', 3, 2] in rows[0]['end'] and ['road', 1, 1] in rows[0]['end']


def test_unfinished_city_and_abbey_are_half():
    g = mk([(0, 0, 'M', 0, 0, 0), (5, 5, 'B', 0, 0, 1)], 'V')
    grid = g.grid()
    reg = g.regions(grid)
    assert g.value(reg[0, 0, 0], reg, True) == 2          # 1 張 + 盾牌 1
    assert g.value(reg[5, 5, 0], reg, True) == 1


def test_farmer_option_off():
    g = mk([(0, 0, 'D', 0)], 'E', farmer=False)
    assert all(TILES['E'][2][i]['k'] != 'field' for free in g.moves().values() for i in free)


def test_unplaceable_tile_is_swapped():
    g = mk([(0, 0, 'B', 0)], 'B', bag='CU')               # 旁邊全是草地，C(四邊城)放不下
    put(g, 0, 1, 0)
    assert g.s['tossed'] == ['C'] and g.s['tile'] == 'U' and g.pending['seats'] == [1]


def test_spots_only_show_choices_to_the_player_in_turn():
    g = mk([(0, 0, 'D', 0)], 'E')
    mine, other = g.view(1001), g.view(1002)
    assert set(mine['spots']) == set(other['spots']) == {'0,-1', '0,1'}
    assert mine['spots']['0,-1'] == {'2': [0, 1]} and not any(f for r in other['spots'].values() for f in r.values())


@pytest.mark.parametrize('n', [2, 3, 4, 5])
def test_bots_finish_and_everything_adds_up(n):
    g = CastleGame([(i + 1, f'P{i}') for i in range(n)], {}, random.Random(n))
    assert g.s['board'][0][2] == START
    k = 0
    while g.phase != 'gameover':
        seat = g.pending['seats'][0]
        g.act(seat + 1, g.bot_action(seat))
        k += 1
        if k == 20:
            g = CastleGame.from_dict(json.loads(json.dumps(g.to_dict())))
        grid = g.grid()
        for (x, y), c in grid.items():
            for d in (1, 2):
                o = grid.get((x + STEP[d][0], y + STEP[d][1]))
                assert not o or sides(c[2], c[3])[d] == sides(o[2], o[3])[d + 2 & 3]
        assert all(p['men'] + sum(c[5] == i for c in g.s['board']) == MEN for i, p in enumerate(g.players))
    assert len(g.s['board']) + len(g.s['tossed']) == 72
    assert all(sum(p['got'].values()) == p['score'] for p in g.players)


def test_field_reached_around_an_abbey_is_occupied_too():
    """新板塊把兩塊草地繞成一塊，另一頭已經有農夫，就不能再派(agy 找到的)。"""
    g = mk([(0, 0, 'D', 0, 3, 0), (0, -1, 'R', 2), (1, -1, 'G', 0), (2, -1, 'E', 3), (2, 0, 'A', 1)], 'U', bag='UU', turn=1)
    assert g.moves()[1, 0, 1] == [0]
    no(g, 1, '已經有人', x=1, y=0, r=1, man=2)
