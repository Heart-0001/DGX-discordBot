"""拉密：組合、破冰、重排、鬼牌、結束和計分。整局的獨立裁判在 tools/new3/ref_rummy。"""
from __future__ import annotations

import asyncio
import json
import random
from itertools import combinations

import pytest

from games.board_base import BoardError
from games.rummy import COLORS, JOKER, RummyGame, color, num, plan, read, steps, worth


def T(text):
    """'r5 r6 J r5'' → 牌號；加 ' 是第二張一樣的，J / J' 是兩張鬼牌"""
    return [(JOKER if x[0] == 'J' else COLORS.index(x[0]) * 13 + int(x[1:].rstrip("'")) - 1) + x.count("'") * (1 if x[0] == 'J' else 52) for x in text.split()]


def mk(hands, table=(), opened=True, turn=0, pool=''):
    g = RummyGame([(1001 + i, f'P{i}') for i in range(len(hands))], {}, random.Random(1))
    for p, h in zip(g.players, hands):
        p.update(hand=T(h), opened=opened, drew=None)
    g.s.update(table=[T(x) for x in table], pool=T(pool)[::-1], fresh=[], acts=[], logs=[])
    g.set_pending('turn', [turn], 90)
    return g


def lay(g, seat, *sets):
    g.act(1001 + seat, {'table': [T(x) for x in sets]})


def no(g, seat, why, a):
    before = json.dumps(g.to_dict())
    with pytest.raises(BoardError, match=why):
        g.act(1001 + seat, a)
    assert json.dumps(g.to_dict()) == before


@pytest.mark.parametrize('text,points', [
    ('r3 r4 r5', 12), ('r5 r3 r4', 12), ('k7 r7 b7', 21), ('k7 r7 b7 o7', 28), ('r11 r12 r13', 36), ('J r4 r5', 12), ('r4 r5 J', 15), ('r4 J r6', 15),
    ('r12 r13 J', 36), ('k9 J r9', 27), ('J J\' r9', 27), ('r9 J J\'', 30), ('k1 k2 k3 k4 k5 k6 k7 k8 k9 k10 k11 k12 k13', 91), ("r13 J J'", 39),
])
def test_good_sets(text, points):
    assert read(T(text))[1] == points


@pytest.mark.parametrize('text', ['r3 r4', "r3 r3' r3", 'r12 r13 r1', 'r3 r4 b5', 'k7 r7 b7 o7 J', "k7 r7 b7 r7'", 'r3 r4 r6', 'r3 J r6', "r3 r4 r4' r5",
                                  'k1 k2 k3 k4 k5 k6 k7 k8 k9 k10 k11 k12 k13 J', 'J'])
def test_bad_sets(text):
    assert read(T(text)) is None


def test_read_agrees_with_brute_force():
    """3–4 張的所有組合(兩副牌各拿幾個數字 + 鬼牌)跟定義直接比。"""
    pool = T("r1 r2 r3 r4 b2 b3 k2 k3 o2 r2' b2' r12 r13 J J'")

    def ok(ts):
        n, real = len(ts), [t for t in ts if t < JOKER]
        group = len({num(t) for t in real}) == 1 and len({color(t) for t in real}) == len(real) and n <= 4
        run = len({color(t) for t in real}) == 1 and any({num(t) for t in real} <= set(range(a, a + n)) for a in range(1, 15 - n)) and len({num(t) for t in real}) == len(real)
        return group or run
    for n in (3, 4):
        for ts in combinations(pool, n):
            assert (read(list(ts)) is not None) == ok(ts), [(color(t), num(t)) for t in ts]


def test_first_meld():
    g = mk(['r9 r10 r11 b3 b4 b5 k1', 'k2 k3 k4'], ['o1 o2 o3'], opened=False)
    no(g, 0, '30 分，現在是 12', {'table': [T('o1 o2 o3'), T('b3 b4 b5')]})
    g.players[0]['hand'] += T('o4')
    no(g, 0, '破冰之前', {'table': [T('r9 r10 r11'), T('o1 o2 o3 o4')]})
    lay(g, 0, 'o1 o2 o3', 'r9 r10 r11')
    assert g.players[0]['opened'] and g.pending['seats'] == [1] and g.s['fresh'] == T('r9 r10 r11')


def test_rearranging_and_what_is_refused():
    g = mk(['r6 k9', 'k2 k3 k4'], ['r3 r4 r5', "r6' b6 k6 o6"])
    no(g, 0, '收回手上', {'table': [T('r3 r4 r5')]})
    no(g, 0, '至少', {'table': [T('r3 r4 r5'), T("r6' b6 k6 o6")]})
    no(g, 0, '湊不成', {'table': [T('r3 r4 r5'), T("r6' b6 k6 o6"), T('k9')]})
    no(g, 0, '沒有這張', {'table': [T('r3 r4 r5 r6'), T("r6' b6 k6 o6"), T('k2 k3 k4')]})
    no(g, 0, '兩次', {'table': [T('r3 r4 r5 r6'), T("r6' b6 k6 o6"), T('r3 r4 r5')]})
    no(g, 0, '格式', {'table': [[True, 2, 3]]})
    no(g, 0, '格式', {'table': 'x'})
    lay(g, 0, "r3 r4 r5 r6'", 'r6 b6 k6 o6')
    assert g.players[0]['hand'] == T('k9')


def test_joker_must_stay_on_the_table():
    g = mk(['r4 k1', 'k2'], ['r3 J r5'])
    no(g, 0, '收回', {'table': [T('r3 r4 r5')]})
    no(g, 0, '湊不成', {'table': [T('r3 r4 r5'), T('J')]})
    lay(g, 0, 'r3 r4 r5 J')


def test_draw_then_empty_pool_then_lowest_wins():
    g = mk(['r1 r2', 'k9 J', 'b5'], pool='o7')
    g.act(1001, {'draw': True})
    assert g.players[0]['drew'] == T('o7')[0] and g.view(1002)['drew'] is None
    assert 'o' not in [f[1] for f in g.view(1002)['hand']]
    for seat in (1, 2, 0):
        g.act(1001 + seat, {'draw': True})
    assert g.phase == 'gameover' and g.s['winners'] == [2]
    assert g.points() == {1001: 5 - 10, 1002: 5 - 39, 1003: 39}


def test_going_out_scores():
    g = mk(['r6', 'k9 J'], ['r3 r4 r5'])
    lay(g, 0, 'r3 r4 r5 r6')
    assert g.s['winners'] == [0] and g.points() == {1001: 39, 1002: -39}


def test_tile_counts():
    for n, total, jokers in ((2, 106, 2), (4, 106, 2), (5, 160, 4), (6, 160, 4)):
        g = RummyGame([(i + 1, 'x') for i in range(n)], {}, random.Random(1))
        every = g.s['pool'] + [t for p in g.players for t in p['hand']]
        assert len(every) == len(set(every)) == total and sum(t >= JOKER for t in every) == jokers


def test_bot_splits_a_run():
    # 5 6 7 8 9 中間拆開，補一張 7 變成兩組
    table = plan([T('r5 r6 r7 r8 r9')], T("r7'"), True)
    assert table and all(read(x) for x in table) and len(table) == 2
    assert plan([], T('r1 r2 r3 k9'), False) is None              # 不到 30 分不能破冰


@pytest.mark.parametrize('n', [2, 4, 6])
def test_bots_finish_legally(n):
    g = RummyGame([(i + 1, f'P{i}') for i in range(n)], {}, random.Random(n))
    total = 106 if n < 5 else 160
    for k in range(600):
        if g.phase == 'gameover':
            break
        if k == 15:
            g = RummyGame.from_dict(json.loads(json.dumps(g.to_dict())))
        seat = g.pending['seats'][0]
        g.act(seat + 1, g.bot_action(seat))
        every = [t for x in g.s['table'] for t in x] + g.s['pool'] + [t for p in g.players for t in p['hand']]
        assert len(every) == len(set(every)) == total and all(read(x) for x in g.s['table'])
    assert g.phase == 'gameover' and abs(sum(g.points().values())) < 0.5
    assert worth(JOKER) == 30


def test_two_jokers_and_a_ten_is_thirty():
    g = mk(["J J' r10 k1", 'k2'], opened=False)
    lay(g, 0, "J J' r10")
    assert g.players[0]['opened']


def test_opening_player_cannot_shift_a_joker():
    g = mk(['k10 r10 b10 k1', 'k2'], ['J r5 r6'], opened=False)
    no(g, 0, '破冰之前', {'table': [T('r5 r6 J'), T('k10 r10 b10')]})
    lay(g, 0, 'J r5 r6', 'k10 r10 b10')


def test_bot_does_not_miss_these():
    assert plan([T('k2 r2 b2 o2'), T('k3 k4 k5')], T('k1 o12'), True)            # 要拆兩組才放得下 1
    assert plan([], T('k7 r7 b7 o7 o1 o2 J'), False)                             # 不用鬼牌就湊不到 30 分


def test_bot_rearranges_more_than_two_sets():
    # 要動三組：拿走 k4 之後 k5 k6 要靠 k7 補，k7 在另一組
    table = [T('r1 r2 r3 r4'), T('k4 k5 k6'), T('k7 r7 b7 o7')]
    new = plan(table, T('o4'), True)
    assert new and sorted(map(sorted, new)) == sorted(map(sorted, [T('r1 r2 r3'), T('k5 k6 k7'), T('r7 b7 o7'), T('r4 k4 o4')]))


def test_bot_leaves_other_sets_alone():
    table = [T('o7 o8 o9'), T('r3 r4 r5'), T('k9 r9 b9')]
    assert plan(table, T('r6 k1'), True) == [T('o7 o8 o9'), T('r3 r4 r5 r6'), T('k9 r9 b9')]


def test_bot_keeps_the_joker_until_it_matters():
    table = [T('r3 r4 r5')]
    assert plan(table, T('J k1'), True) is None                                  # 只放得下鬼牌：留著
    assert plan(table, T('J k1'), True, True)                                    # 牌堆沒牌了：能放就放
    assert sum(map(len, plan(table, T('J r6'), True))) == 5                      # 全部放得下就直接贏


def test_steps_move_one_tile_at_a_time():
    rng, n = random.Random(5), 0
    g = RummyGame([(i + 1, f'P{i}') for i in range(4)], {}, random.Random(5))
    while g.phase != 'gameover' and n < 60:
        seat = g.pending['seats'][0]
        a, before = g.bot_action(seat), [list(x) for x in g.s['table']]
        if 'table' in a:
            moves, prev = steps(before, a['table']), {t for x in before for t in x}
            assert moves[-1][1] == a['table']
            for t, table in moves:
                now = [x for s in table for x in s]
                assert len(now) == len(set(now)) and prev <= set(now) <= prev | {t}
                prev = set(now)
            n += 1
        g.act(seat + 1, a)
    assert n > 5


def test_rehearse_shows_the_moves_and_stays_out_of_the_save():
    g = mk(['r6 r7 k9', 'k2'], ['r3 r4 r5'])
    saved, waits, seen = json.dumps(g.to_dict()), [], []
    for wait in g.rehearse(0, {'table': [T('r3 r4 r5 r6 r7')]}):
        waits.append(wait)
        v = g.view(1002)
        seen.append(([len(x) for x in v['show']['table']], v['players'][0]['n']))
    assert seen == [([4], 2), ([5], 1)] and waits[0] == 0.5 and json.dumps(g.to_dict()) == saved
    lay(g, 0, 'r3 r4 r5 r6 r7')
    assert g.view(1002)['show'] is None
    g.remaining = 8                                                              # 快沒時間了：排快一點
    assert sum(g.rehearse(1, {'table': [T('r3 r4 r5 r6 r7'), T('k2')]})) < 4


def test_private_rehearse_is_only_for_the_player():
    g = mk(['r6 r7 k9', 'k2'], ['r3 r4 r5'])
    before = [json.dumps(g.view(u)) for u in (1002, 9999)]                      # 對手、觀眾
    for _ in g.rehearse(0, {'table': [T('r3 r4 r5 r6 r7')]}, True):
        assert g.view(1001)['show'] and [json.dumps(g.view(u)) for u in (1002, 9999)] == before
    for _ in g.rehearse(0, {'table': [T('r3 r4 r5 r6 r7')]}):                   # 下一次是電腦：大家都看得到
        assert g.view(1002)['show']


def test_think_in_another_process():
    g = mk(['r6 k9', 'k2'], ['r3 r4 r5'])
    assert asyncio.run(g.think(0)) == {'table': [T('r3 r4 r5 r6')]}
