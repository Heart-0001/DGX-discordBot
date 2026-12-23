"""大老二：牌型、大小、計分、出牌流程。Referee 是另外寫的一套規則(不共用 bigtwo_rules)，整局逐步對照。"""
from __future__ import annotations

import json
import random
from collections import Counter
from itertools import combinations

import pytest

from games.bigtwo import BigTwoGame
from games.bigtwo_rules import BOMB, DRAGON, RANKS, beats, bonus, classify, combos, hints, leftover, worth
from games.board_base import BoardError


def C(text):
    """'3c 10h As' → 牌號"""
    return sorted(RANKS.index(x[:-1]) * 4 + 'cdhs'.index(x[-1]) for x in text.split())


def H(text):
    return classify(C(text))


# ── 獨立的裁判 ──
FACE = '3456789TJQKA2'
STRAIGHTS = ['A2345', '34567', '45678', '56789', '6789T', '789TJ', '89TJQ', '9TJQK', 'TJQKA', '23456']      # 官網寫的順序，小 → 大
TOP = '5789TJQKA2'                                                                                         # 各自比哪一張的花色


def ref_type(cards):
    f, suits = Counter(FACE[c // 4] for c in cards), {c % 4 for c in cards}
    shape = sorted(f.values())
    big = max(f, key=lambda x: (f[x], FACE.index(x)))
    if len(cards) == 1:
        return 'single', (cards[0],)
    if shape == [2]:
        return 'pair', (max(cards),)
    if shape == [1] * 13:
        return 'dragon', (len(suits) == 1,)
    if shape == [2, 3]:
        return 'full', (FACE.index(big),)
    if shape == [1, 4]:
        return 'iron', (FACE.index(big),)
    for i, s in enumerate(STRAIGHTS):
        if set(s) == set(f) and len(cards) == 5:
            suit = next(c % 4 for c in cards if FACE[c // 4] == TOP[i])
            return ('sf' if len(suits) == 1 else 'straight'), (i, suit)
    return None


POWER = {'iron': 1, 'sf': 2, 'dragon': 3}


def ref_beats(a, b):
    if POWER.get(a[0], 0) != POWER.get(b[0], 0):
        return POWER.get(a[0], 0) > POWER.get(b[0], 0)
    return a[0] == b[0] and a[1] > b[1]


class Referee:
    def __init__(self, hands, guard):
        self.hands, self.guard, self.n = [set(h) for h in hands], guard, len(hands)
        self.turn = next(i for i, h in enumerate(hands) if 0 in h)
        self.top, self.owner, self.out, self.first = None, None, set(), True

    def follower(self, seat):
        k = (seat + 1) % self.n
        while k in self.out:
            k = (k + 1) % self.n
        return k

    def legal(self):
        me, h = self.turn, sorted(self.hands[self.turn])
        watch = self.guard and len(self.hands[self.follower(me)]) == 1
        plays = set()
        for size in (1, 2, 5, 13):
            for cs in combinations(h, size):
                t = ref_type(cs)
                if t and (not self.first or 0 in cs) and (self.top is None or ref_beats(t, self.top)) and not (watch and size == 1 and cs[0] != max(h)):
                    plays.add(cs)
        can_pass = self.top is not None and not (watch and self.top[0] == 'single' and max(h) > self.top[1][0])
        return plays, can_pass

    def play(self, cards):
        me = self.turn
        if cards:
            self.hands[me] -= set(cards)
            self.top, self.owner, self.first = ref_type(cards), me, False
        else:
            self.out.add(me)
        self.turn = self.follower(me)
        if self.turn == self.owner and not cards:
            self.top, self.out = None, set()
        return not self.hands[me]

    def scores(self, last):
        x2 = 1
        kind, key = ref_type(last)
        if kind in POWER or (kind in ('single', 'pair') and min(last) >= 48) or (kind == 'straight' and key[0] == 9) or (kind == 'full' and key[0] == 12):
            x2 = 2
        out = []
        for h in self.hands:
            fives = [(ref_type(c)[0], set(c)) for c in combinations(sorted(h), 5) if ref_type(c)]
            irons, flushes = [c for k, c in fives if k == 'iron'], [c for k, c in fives if k == 'sf']
            both = any(not a & b for a in irons for b in flushes)
            pts = len(h) * 2 ** sum(c >= 48 for c in h) * (2 if len(h) >= 10 else 1) * x2
            out.append(-pts * (4 if both else 2 if irons or flushes else 1))
        out[self.turn_of_winner()] = 0
        return [-sum(out) if not h else p for h, p in zip(self.hands, out)]

    def turn_of_winner(self):
        return next(i for i, h in enumerate(self.hands) if not h)


def mk(n=4, seed=1, hands=None, **opts):
    g = BigTwoGame([(1001 + i, f'P{i}') for i in range(n)], opts, random.Random(seed))
    if hands:                                     # 指定手牌，拿梅花 3 的人先出
        for p, h in zip(g.players, hands):
            p['hand'] = C(h)
        g._begin()
    return g


def go(g, seat, text=''):
    assert g.pending['seats'] == [seat], f'輪到 {g.pending["seats"]}'
    g.act(1001 + seat, {'cards': C(text)} if text else {'pass': True})


def no(g, seat, text='', why=''):
    before = json.dumps(g.to_dict())
    with pytest.raises(BoardError, match=why):
        g.act(1001 + seat, {'cards': C(text)} if text else {'pass': True})
    assert json.dumps(g.to_dict()) == before


def follow(g, ref, rng, policy):
    """照 policy 打完一局，每一步都跟裁判對。"""
    for _ in range(600):
        seat = g.pending['seats'][0]
        assert (g.pending['kind'], g.pending['seats']) == ('play', [ref.turn])
        plays, can_pass = ref.legal()
        mine = {h[2] for h in g.legal(seat)}
        assert mine == plays, (g.s['table'], g.players[seat]['hand'], mine ^ plays)
        assert (not g.why_no_pass(seat)) == can_pass and (plays or can_pass)
        v = g.view(1001 + seat)
        assert {tuple(c) for _, c, ok in v['combos'] if ok} == plays and bool(v['pending']['no_pass']) != can_pass
        assert {ref_type(c) for cs in v['hints'].values() for c in cs} == {ref_type(c) for c in plays}       # 提示：每種大小都有、都出得出來
        a = policy(g, seat)
        assert tuple(sorted(a.get('cards') or ())) in plays or (a.get('pass') and can_pass)
        g.act(1001 + seat, a)
        done = ref.play(tuple(a.get('cards') or ()))
        assert [set(p['hand']) for p in g.players] == ref.hands
        if done:
            assert g.phase == 'gameover' and g.s['winners'] == [seat]
            assert [g.points()[1001 + i] for i in range(ref.n)] == ref.scores(tuple(a['cards']))
            return
        if rng.random() < 0.1:                                       # 中途存檔再讀回來
            g.s = BigTwoGame.from_dict(json.loads(json.dumps(g.to_dict()))).s
    raise AssertionError('沒有結束')


def rand_policy(rng, eager=0.7):
    def f(g, seat):
        plays = g.legal(seat)
        if plays and (g.why_no_pass(seat) or rng.random() < eager):
            return {'cards': list(rng.choice(plays)[2])}
        return {'pass': True}
    return f


@pytest.mark.parametrize('n', [2, 3, 4])
@pytest.mark.parametrize('guard', [True, False])
def test_whole_games_match_referee(n, guard):
    for seed in range(8):
        rng = random.Random(seed)
        g = mk(n, seed, guard=guard)
        follow(g, Referee([p['hand'] for p in g.players], guard), rng, rand_policy(rng) if seed % 2 else lambda g, i: g.bot_action(i))


# ── 牌型 ──
def test_types_from_full_deck():
    got = combos(range(52))
    assert Counter(h[0] for h in got) == {'single': 52, 'pair': 78, 'straight': 10200, 'full': 3744, 'iron': 624, 'sf': 40}       # 已知的組合數
    assert all(ref_type(h[2]) == (h[0], h[1]) for h in got)


def test_combos_match_brute_force():
    rng = random.Random(3)
    for _ in range(60):
        hand = sorted(rng.sample(range(52), rng.randint(1, 13)))
        want = {c for k in (1, 2, 5, 13) for c in combinations(hand, k) if ref_type(c)}
        got = combos(hand)
        assert {h[2] for h in got} == want and len(got) == len(want)
        assert all(classify(c) is None for k in (3, 4, 6) for c in combinations(hand[:7], k))


def test_order_from_official_page():
    steps = ['Ac 2d 3h 4s 5c', '3c 4d 5h 6s 7c', '4c 5d 6h 7s 8c', '9c 10d Jh Qs Kc', '10c Jd Qh Ks Ac', '2c 3d 4h 5s 6c']       # 順子由小到大
    steps += ['3c 3d 3h 3s 4c', '2c 2d 2h 2s 3c', 'Ac 2c 3c 4c 5c', '2s 3s 4s 5s 6s', '3c 4d 5h 6s 7c 8d 9h 10s Jc Qd Kh As 2c',
              ' '.join(f'{r}s' for r in RANKS)]                                                                                      # 鐵支 < 同花順 < 一條龍
    hands = [H(x) for x in steps]
    for i, a in enumerate(hands):
        for j, b in enumerate(hands):
            assert beats(a, b) == (i > j), (steps[i], steps[j])
    for bad in ('Jc Qd Kh As 2c', 'Qc Kd Ah 2s 3c', 'Kc Ad 2h 3s 4c', '3c 3d 3h', '3c 3d 4c 4d 5c', '3c 5c 7c 9c Jc'):               # 繞過去的順子、三條、兩對、同花都沒有
        assert H(bad) is None, bad


@pytest.mark.parametrize('big,small', [
    ('2s', '2h'), ('2c', 'As'), ('4c', '3s'), ('3s 3c', '3h 3d'), ('2c 2d', 'As Ah'),
    ('5s Ac 2d 3h 4s', '5h As 2s 3s 4c'), ('2s 3c 4d 5h 6c', '2h 3s 4s 5s 6s'), ('7s 3c 4d 5h 6c', '7h 3s 4s 5s 6d'),              # 同點數比最大那張的花色
    ('4c 4d 4h 3c 3d', '3s 3h 3c As Ac'), ('4c 4d 4h 4s 3c', '3c 3d 3h 3s 2s'),
    ('3c 3d 3h 3s 4c', '2s'), ('3c 4c 5c 6c 7c', '2s 2h'), ('3c 3d 3h 3s 4c', '2s 2h 2d As Ah')])
def test_beats(big, small):
    assert beats(H(big), H(small)) and not beats(H(small), H(big))


def test_other_types_do_not_beat():
    for a, b in (('3c 3d 3h 4s 4c', '2s 2h'), ('2s 2h', '3c'), ('2c 2d 2h 3s 3c', '3c 4d 5h 6s 7c'), ('2s 3c 4d 5h 6c', '3c 3d 3h 4s 4c')):
        assert not beats(H(a), H(b)) and not beats(H(b), H(a))


# ── 計分 ──
def test_score_examples():
    assert leftover(C('6c 7c 8c 9c 9d 9h 9s 10c')) == (True, False)             # 官網的例子：同一張不能兩邊都算
    assert leftover(C('3c 4c 5c 6c 7c 8c 8d 8h 8s 9d')) == (True, True)
    for hand, pts in (('3c 4d 6h', 3), ('3c 2s', 4), ('2c 2d', 8), ('2c 2d 2h', 24), ('2c 2d 2h 2s 3c', 160), ('3c 4d 5h 7s 8c 9d 10h Js Qc', 9),
                      ('3c 4d 5h 7s 8c 9d 10h Js Qc Kd', 20), ('3c 3d 3h 3s 4c', 10), ('3c 4c 5c 6c 7c', 10), ('3c 4c 5c 6c 7c 8c 8d 8h 8s 9d', 80)):
        assert worth(C(hand))[0] == pts, hand
    for last, name in (('2s', '尾張老二'), ('2c 2d', '尾張老二'), ('2c 3d 4h 5s 6c', '尾張老二'), ('2c 2d 2h 3s 3c', '尾張老二'), ('As', None), ('As 2s 3c 4c 5c', None),
                       ('3s 3c 3d 2c 2d', None), ('3c 3d 3h 3s 2s', '尾張鐵支'), ('2c 3c 4c 5c 6c', '尾張同花順')):
        assert bonus(H(last)) == name, last
    assert bonus(classify(range(3, 52, 4))) == '一條龍'


def test_result_adds_up():
    g = mk(3, hands=['3c 2s', '3d 2c 2d', '4c 5c 6c 7c 8c'], guard=False)
    go(g, 0, '3c'), go(g, 1, '3d'), go(g, 2, '4c'), go(g, 0, '2s')
    r = g.s['result']
    assert r['bonus'] == '尾張老二' and g.points() == {1001: 16 + 8, 1002: -16, 1003: -8}      # 2 張老二 2×4、剩 4 張 4，都再 ×2
    assert g.winner_uids == [1001] and '贏 24 分' in g.s['win_text']


# ── 流程 ──
def test_first_play_needs_club_three():
    g = mk(hands=['3d 4d 5d', '3c 4c 5c 6c 7h 3h', '3s 4s 5s', '4h 5h 6h'])
    assert g.pending['seats'] == [1]
    no(g, 0, '3d', '還沒輪到')
    no(g, 1, '', '不能 PASS')
    no(g, 1, '4c', '梅花 3')
    no(g, 1, '4c 5c', '牌型')
    go(g, 1, '3c 3h')                                                          # 搭配任何牌型都可以
    no(g, 2, '4s', '要出一對')


def test_pass_locks_until_round_ends():
    g = mk(hands=['3c 9c Kc', '4c 10c 2c', '5c Jc Ac', '6c Qc 3d'], guard=False)
    go(g, 0, '3c'), go(g, 1, '4c'), go(g, 2), go(g, 3, '6c'), go(g, 0, '9c'), go(g, 1, '10c')
    assert g.pending['seats'] == [3]                                           # 2 號 PASS 過，跳過他
    no(g, 3, '3d', '比桌上的大')
    go(g, 3, 'Qc'), go(g, 0), go(g, 1)
    assert g.pending['seats'] == [3] and g.s['table'] is None                  # 都 PASS 了：最後出牌的人自由出
    assert not any(p['passed'] for p in g.players)
    no(g, 3, '', '不能 PASS')
    go(g, 3, '3d')
    assert g.phase == 'gameover' and g.s['winners'] == [3]


def test_bombs_cut_in():
    g = mk(hands=['3c 2s 9c', '4c 4d 4h 4s 5d 9d', '5c 6c 7c 8c 9h Kd', '3d 3h 3s Kh Ks Ah'])
    go(g, 0, '3c'), go(g, 1, '4c 4d 4h 4s 5d'), go(g, 2)
    no(g, 3, 'Kh Ks 3d 3h 3s', '要出鐵支')
    go(g, 3), go(g, 0)
    assert g.pending['seats'] == [1] and g.s['table'] is None


def test_guard_rule():
    """頂大：下一個能出牌的人剩 1 張，單張要從最大的出，壓得過就不能 PASS。"""
    g = mk(hands=['3c 5c 9c 9d Ks', '4c 6s', '7c 8c Qh', '7d 8d Jh'])
    go(g, 0, '3c'), go(g, 1, '4c')                                             # 1 號剩 1 張；他的上家是 0 號
    go(g, 2, '7c'), go(g, 3)                                                   # 2、3 號不受限
    no(g, 0, '9c', '最大'), no(g, 0, '', '要出')
    go(g, 0, 'Ks'), go(g, 1), go(g, 2)
    assert g.pending['seats'] == [0]
    no(g, 0, '5c', '最大')
    go(g, 0, '9c 9d')                                                          # 出對子不受限
    go(g, 1), go(g, 2), go(g, 3)
    assert not g.why_no_pass(0) or g.s['table'] is None

    g = mk(hands=['3c 5c 9c', '4c 6s', '7c 8c Qh', '7d 8d Kh'])
    go(g, 0, '3c'), go(g, 1, '4c'), go(g, 2, '7c'), go(g, 3)
    no(g, 0, '', '要出')
    go(g, 0, '9c')
    assert not g.why_no_pass(1)                                                # 剩 1 張的人自己不受限(下家 2 號還有 2 張)
    go(g, 1)
    assert g._next(0) == 2 and not g.guarded(0)                                # 他 PASS 之後，這一輪就不用顧他了
    g = mk(hands=['3c 5c 9c', '4c 6s', '7c 8c Qh', '7d 8d Kh'], guard=False)
    go(g, 0, '3c'), go(g, 1, '4c'), go(g, 2, '7c'), go(g, 3), go(g, 0)         # 關掉就隨便


def test_guard_moves_forward():
    g = mk(hands=['3c 4c 5c', '6c 9c 10c', '7c Jc Qc', '8c 2s'])
    go(g, 0, '3c'), go(g, 1, '6c'), go(g, 2), go(g, 3, '8c')                   # 3 號剩 1 張，上家 2 號 PASS 了 → 1 號要頂
    go(g, 0)
    assert g.guarded(1)
    no(g, 1, '9c', '最大'), no(g, 1, '', '要出')
    go(g, 1, '10c')


def test_dragon_wins_at_once():
    dragon = '3d 4c 5c 6c 7c 8c 9c 10c Jc Qc Kc Ac 2c'
    g = mk(2, hands=['3c 5d 5h', dragon])
    go(g, 0, '3c'), go(g, 1, dragon)                                           # 用壓牌的方式出
    assert g.phase == 'gameover' and g.s['result']['bonus'] == '一條龍' and g.s['winners'] == [1]
    assert H(dragon)[0] == DRAGON and DRAGON in BOMB


@pytest.mark.parametrize('n', [2, 3, 4])
def test_deal(n):
    firsts = Counter()
    for seed in range(300):
        g = mk(n, seed)
        cards = [c for p in g.players for c in p['hand']]
        assert len(cards) == len(set(cards)) == 13 * n and all(len(p['hand']) == 13 for p in g.players)
        first = g.pending['seats'][0]
        assert 0 in g.players[first]['hand']
        firsts[first] += 1
    assert min(firsts.values()) > 300 / n * 0.7                                # 梅花 3 不會偏向某個座位


def test_bad_input():
    g = mk()
    seat = g.pending['seats'][0]
    other = next(c for c in range(52) if c not in g.players[seat]['hand'])
    for cards in (None, 'x', [0, 0], [other], ['0'], [True], [0.0], [None], [], [[0]], [-1], [99]):
        with pytest.raises(BoardError):
            g.act(1001 + seat, {'cards': cards})
    for a in ({}, {'pass': 1}, {'pass': 'true'}, None, [], 'x'):
        with pytest.raises(BoardError):
            g.act(1001 + seat, a)
    with pytest.raises(BoardError):
        g.act(9, {'pass': True})


def test_timeouts_finish_the_game():
    """沒人理：單張出最小的、不是單張就 PASS，照樣打得完。"""
    for n in (2, 3, 4):
        g = mk(n, seed=n)
        for _ in range(400):
            if g.phase == 'gameover':
                break
            seat, plays = g.pending['seats'][0], g.legal(g.pending['seats'][0])
            t, before = g.s['table'], g.players[g.pending['seats'][0]]['hand']
            g.timeout()
            if plays and (t is None or t['kind'] == 'single') and plays[0][0] == 'single':
                assert set(before) - set(g.players[seat]['hand']) == set(plays[0][2])
            else:
                assert g.players[seat]['hand'] == before
        assert g.phase == 'gameover'


# ── 換牌 ──
def test_swap():
    rng = random.Random(1)
    own = 0
    for seed in range(300):
        n = rng.choice((2, 3, 4))
        g = mk(n, seed, swap=True)
        assert g.pending['kind'] == 'swap' and len(g.pending['seats']) == n
        before = [set(p['hand']) for p in g.players]
        give = [rng.sample(p['hand'], rng.randint(0, 3)) for p in g.players]
        seq = g.step_seq
        for i in rng.sample(range(n), n):
            assert g.step_seq == seq and g.view(1001 + i)['pending']['mine']
            g.act(1001 + i, {'cards': give[i]})
            if g.pending['kind'] == 'swap':
                assert not g.view(1001 + i)['pending']['mine'] and g.view(1001 + i)['pending']['give'] == sorted(give[i])
                with pytest.raises(BoardError):
                    g.act(1001 + i, {'cards': []})
        after = [set(p['hand']) for p in g.players]
        assert all(len(h) == 13 for h in after) and set().union(*after) == set().union(*before)
        back = sum(len(set(x) & a) for x, a in zip(give, after))
        most, total = max(map(len, give)), sum(map(len, give))
        assert back == max(0, 2 * most - total)                                # 除非別人放的不夠換，不會拿回自己的
        own += back
        for i, p in enumerate(g.players):
            assert set(p['got']) == after[i] - before[i]
            assert g.view(1001 + i)['got'] == p['got']
        assert g.pending['kind'] == 'play' and 0 in after[g.pending['seats'][0]]
    assert own
    g = mk(4, swap=True)
    with pytest.raises(BoardError, match='最多'):
        g.act(1001, {'cards': g.players[0]['hand'][:4]})
    g.timeout()                                                                # 逾時 = 不換
    assert g.pending['kind'] == 'play' and not any(p['got'] for p in g.players)


# ── 視角 ──
def test_view_hides_other_hands():
    g = mk(hands=['3c 4c 5c', '3d 4d 5d', '3h 4h 5h', '3s 4s 5s'])
    v = json.loads(json.dumps(g.view(1002)))
    assert v['hand'] == C('3d 4d 5d') and [p['n'] for p in v['players']] == [3] * 4 and all(p['hand'] is None for p in v['players'])
    assert not v['pending']['mine'] and all(not ok for *_, ok in v['combos']) and v['hints'] == {}
    w = json.loads(json.dumps(g.view(9)))                                      # 觀戰
    assert w['me'] is None and w['hand'] == [] and w['combos'] == [] and all(p['hand'] is None for p in w['players'])
    me = g.view(1001)
    assert me['pending']['first'] and me['pending']['free'] and me['pending']['no_pass']
    go(g, 0, '3c'), go(g, 1, '3d')
    v = g.view(1003)
    assert v['players'][0]['said']['cards'] == [0] and v['table']['seat'] == 1 and not v['pending']['first']
    go(g, 2), go(g, 3, '3s'), go(g, 0), go(g, 1)
    assert [bool(x['cards']) for x in g.view(9)['trick']] == [True, True, False, True, False, False]      # 桌上看得到這一輪每個人做了什麼


def test_same_people_keep_seats():
    people = [(1001 + i, f'P{i}') for i in range(4)]
    a = BigTwoGame(BigTwoGame.seating(people, {}, None, random.Random(5)), {}, random.Random(5))
    assert [u for u, _ in BigTwoGame.seating(people, {}, a, random.Random(1))] == [p['uid'] for p in a.players]
    assert {tuple(u for u, _ in BigTwoGame.seating(people, {}, None, random.Random(i))) for i in range(60)} != {(1001, 1002, 1003, 1004)}
    assert len(BigTwoGame.seating(people[:3], {}, a, random.Random(1))) == 3


# ── 提示 ──
def test_hints_keep_other_groups():
    hand = C('4c 5c 5d 6c 7c 8c 9s')
    h = hints(hand, combos(hand))
    assert h['straight'][0] in (tuple(C('4c 5c 6c 7c 8c')), tuple(C('4c 5d 6c 7c 8c')), tuple(C('5c 6c 7c 8c 9s')), tuple(C('5d 6c 7c 8c 9s')))
    assert h['single'][0] == (C('4c')[0],) and list(h) == ['single', 'pair', 'straight', 'sf']
    hand = C('4c 5c 5d 9h 9s 9d Kc Ks')
    assert hints(hand, combos(hand))['full'] == [tuple(C('9h 9s 9d 5c 5d'))]                 # 葫蘆配最小的對子


# ── 電腦 ──
def test_bot_blocks_the_last_card():
    """桌上那手是剩 1 張的人出的、後面沒人能擋：壓得過就一定要壓。"""
    g = mk(hands=['3c 4c 5c Kd', '6c 9c', '7h 7d Ah 5d', '3d 4d 8d'], guard=False)
    go(g, 0, '3c'), go(g, 1, '6c')
    go(g, 2), go(g, 3)
    assert g.bot_action(0) == {'cards': C('Kd')}


def test_bot_finishes_when_it_can():
    g = mk(2, hands=['3c 3d', '4c 4d'])
    assert g.bot_action(0) == {'cards': [0, 1]}
