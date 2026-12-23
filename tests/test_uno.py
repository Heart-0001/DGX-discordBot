"""UNO：說明書上的每條規則 + 選用玩法。Referee 是另外寫的一套規則，整局逐步對照。"""
from __future__ import annotations

import json
import random
from collections import Counter

import pytest

from games.board_base import BoardError
from games.uno import COLOR, UnoGame, VALUE, face, label, worth

ALL = {(c, v): [i for i in range(108) if (COLOR[i], VALUE[i]) == (c, v)] for c, v in zip(COLOR, VALUE)}
SHORT = {'S': 'skip', 'R': 'rev', 'D': '+2', 'W': 'wild', 'F': '+4'}


class Pick:
    """'r5 gS W F' → 牌號；同一局裡不會重複發同一張"""

    def __init__(self):
        self.left = {k: list(v) for k, v in ALL.items()}

    def __call__(self, text):
        out = []
        for x in text.split():
            k = ('w', SHORT[x]) if x in 'WF' else (x[0], SHORT.get(x[1:], x[1:]))
            out.append(self.left[k].pop(0))
        return out


def mk(hands, top='r5', deck='', turn=0, color=None, **opts):
    """指定手牌、最上面那張、接下來會抽到的牌(由左到右)。其他的牌墊在牌堆底下。"""
    g = UnoGame([(1001 + i, f'P{i}') for i in range(len(hands))], opts, random.Random(1))
    pick, s = Pick(), g.s
    for p, h in zip(g.players, hands):
        p.update(hand=pick(h), uno=False)
    s['discard'] = pick(top)
    nxt = pick(deck)
    used = {c for p in g.players for c in p['hand']} | set(s['discard']) | set(nxt)
    s['deck'] = [c for c in range(108) if c not in used] + nxt[::-1]
    s.update(color=color or COLOR[s['discard'][-1]], dir=1, draw=0, open=None, acts=[], logs=[])
    g.set_pending('turn', [turn], 30)
    return g


def find(g, seat, text):
    k = ('w', SHORT[text]) if text in 'WF' else (text[0], SHORT.get(text[1:], text[1:]))
    return next(c for c in g.players[seat]['hand'] if (COLOR[c], VALUE[c]) == k)


def play(g, seat, text, **kw):
    g.act(1001 + seat, {'card': find(g, seat, text), **kw})


def do(g, seat, **a):
    g.act(1001 + seat, a)


def no(g, seat, why='', **a):
    before = json.dumps(g.to_dict())
    with pytest.raises(BoardError, match=why):
        g.act(1001 + seat, a)
    assert json.dumps(g.to_dict()) == before


def now(g):
    return g.pending['kind'], g.pending['seats'][0]


def size(g):
    return [len(p['hand']) for p in g.players]


# ── 獨立的裁判 ──
class Referee:
    def __init__(self, g):
        self.o, self.n = g.s['options'], len(g.players)
        self.sync(g)

    def sync(self, g):
        s, w = g.s, g.pending
        self.hand, self.said = [set(p['hand']) for p in g.players], [p['uno'] for p in g.players]
        self.deck, self.pile = list(s['deck']), list(s['discard'])
        self.color, self.way, self.fine, self.late = s['color'], s['dir'], s['draw'], s['open']
        self.kind, self.who, self.drawn = w['kind'], w['seats'][0], w.get('card')
        self.by, self.cheat = (s['dare']['seat'], s['dare']['bad']) if s['dare'] else (None, None)
        self.score = self.mixed = None
        self.idle = s['stuck']

    def same(self, g):
        s, w = g.s, g.pending
        assert [set(p['hand']) for p in g.players] == self.hand
        assert set(s['deck']) == set(self.deck) and s['discard'] == self.pile
        if not self.mixed:
            assert s['deck'] == self.deck
        assert (s['color'], s['dir'], s['draw'], s['open'], s['stuck']) == (self.color, self.way, self.fine, self.late, self.idle)
        assert [p['uno'] for p in g.players] == self.said
        if self.score:
            assert g.phase == 'gameover' and [g.points()[p['uid']] for p in g.players] == self.score
        else:
            assert (w['kind'], w['seats'], w.get('card')) == (self.kind, [self.who], self.drawn)
            assert sorted(c for h in self.hand for c in h) + [] == sorted(set(range(108)) - set(self.deck) - set(self.pile))

    def ok(self, c):
        (col, v), top = (COLOR[c], VALUE[c]), VALUE[self.pile[-1]]
        if self.fine:
            return {'no': False, 'same': v == top, 'any': v == top or (top, v) == ('+2', '+4')}[self.o['stack']]
        return col == 'w' or col == self.color or v == top

    def cards(self, seat):
        if seat != self.who or self.kind == 'color' or (self.kind == 'dare' and not self.hand[self.by]):
            return set()
        return {self.drawn} if self.kind == 'drawn' else {c for c in self.hand[seat] if self.ok(c)}

    def twins(self, seat):
        top = self.pile[-1]
        return {c for c in self.hand[seat] if self.o['jump'] and self.kind == 'turn' and COLOR[c] != 'w' and face(c)[1:] == face(top)[1:]}

    def may_uno(self, seat):
        ready = seat == self.who and self.kind in ('turn', 'drawn') and len(self.hand[seat]) == 2 and self.cards(seat) and not self.said[seat]
        return bool(ready) or self.late == seat

    def pull(self, seat, k, g):
        got = []
        for _ in range(k):
            if not self.deck and len(self.pile) > 1:               # 洗牌的順序猜不到：拿真的那局來對
                self.mixed = True
                self.deck, self.pile = self.pile[:-1], self.pile[-1:]
                now_in, stop = {c for p in g.players for c in p['hand']}, (g.pending or {}).get('card')
                self.deck.sort(key=lambda c: (c in now_in) + (c in now_in and c != stop))        # 「抽到能出為止」停在 stop
            if self.deck:
                got.append(self.deck.pop())
        self.hand[seat] |= set(got)
        if got:
            self.said[seat] = False
            self.late = None if self.late == seat else self.late
        return got

    def after(self, seat, k=1):
        return (seat + k * self.way) % self.n

    def begin(self, seat, g):
        if self.fine and not any(self.ok(c) for c in self.hand[seat]):
            k, self.fine = self.fine, 0
            self.pull(seat, k, g)
            seat = self.after(seat)
        self.kind, self.who, self.drawn = 'turn', seat, None

    def finish(self, seat):
        pts = [sum(map(worth, h)) for h in self.hand]
        self.score = [sum(pts) - pts[i] if i == seat else 0 for i in range(self.n)]
        self.late = None

    def put(self, seat, c, a, g):
        v, old = VALUE[c], self.color
        self.hand[seat].discard(c)
        self.pile.append(c)
        rest = self.hand[seat]
        cheat, called = any(COLOR[x] == old for x in rest), self.said[seat] or a.get('uno') is True
        self.color = COLOR[c] if COLOR[c] != 'w' else a.get('color') or old or 'r'
        self.idle = 0
        if v == 'rev' and self.n > 2:
            self.way *= -1
        if rest and self.o['seven0'] and v == '7':
            t = a['target']
            self.hand[seat], self.hand[t] = self.hand[t], self.hand[seat]
            self.said = [False] * self.n
        if rest and self.o['seven0'] and v == '0':
            self.hand = [self.hand[(i - self.way) % self.n] for i in range(self.n)]
            self.said = [False] * self.n
        one = len(self.hand[seat]) == 1
        self.said[seat] = one and called
        self.late = seat if one and not called else None
        to = self.after(seat, 2 if v == 'skip' or (v == 'rev' and self.n == 2) else 1)
        if v == '+4' and self.o['dare'] and not self.fine:
            self.kind, self.who, self.drawn, self.by, self.cheat, self.fine = 'dare', to, None, seat, cheat, 4
            return
        self.fine += 4 if v == '+4' else 2 if v == '+2' else 0
        if rest:
            self.begin(to, g)
        else:
            k, self.fine = self.fine, 0
            self.pull(to, k, g)
            self.finish(seat)

    def do(self, seat, a, g):
        """g 是已經做完這個動作的真局(只有洗牌時會看)。"""
        what = a.get('action')
        if what == 'uno':
            self.said[seat] = True
            self.late = None if self.late == seat else self.late
        elif what == 'catch':
            t, self.late = self.late, None
            self.pull(t, 2, g)
        elif what == 'jump' or 'card' in a:
            self.put(seat, a['card'], a, g)
        elif self.kind == 'color':
            self.color = a['color']
            self.begin(seat, g)
        elif a.get('keep'):
            self.late = None
            self.begin(self.after(seat), g)
        elif a.get('draw'):
            self.late = None
            if self.fine:
                k, self.fine = self.fine, 0
                self.pull(seat, k, g)
                self.begin(self.after(seat), g)
                return
            got = self.pull(seat, 1, g)
            while self.o['until'] and got and not self.ok(got[-1]):
                more = self.pull(seat, 1, g)
                if not more:
                    break
                got = more
            self.idle = 0 if got else self.idle + 1
            if got and self.ok(got[-1]):
                self.kind, self.drawn = 'drawn', got[-1]
            elif self.idle >= self.n:
                self.finish(min(range(self.n), key=lambda i: sum(map(worth, self.hand[i]))))
            else:
                self.begin(self.after(seat), g)
        else:                                                        # 被 +4：質疑或收下
            self.late = None
            out, (guilty, k) = not self.hand[self.by], (a.get('dare') is True and self.cheat, self.fine)
            self.fine = 0
            if guilty:
                self.pull(self.by, k, g)
                self.begin(seat, g)
                return
            self.pull(seat, k + 2 * (a.get('dare') is True), g)
            if out:
                self.finish(self.by)
            else:
                self.begin(self.after(seat), g)


OPTS = [dict(zip(('stack', 'seven0', 'jump', 'until', 'dare'), v)) for v in (
    ('no', False, False, False, True), ('same', False, False, False, True), ('any', True, True, False, True), ('any', True, True, True, True),
    ('no', True, False, False, False), ('any', False, True, False, False), ('same', False, True, True, False))]


def moves(ref, rng):
    """這一步所有合法的動作(座位, 動作)，喊 UNO / 抓人 / 搶出也算。"""
    w, out = ref.who, []

    def full(seat, c, base):
        a = {**base, 'card': c}
        if COLOR[c] == 'w':
            a['color'] = rng.choice('rygb')
        if VALUE[c] == '7' and ref.o['seven0'] and len(ref.hand[seat]) > 1:
            a['target'] = rng.choice([i for i in range(ref.n) if i != seat])
        if len(ref.hand[seat]) == 2 and rng.random() < 0.3:
            a['uno'] = True
        return a
    out += [(w, full(w, c, {})) for c in ref.cards(w)]
    if ref.kind == 'turn':
        out.append((w, {'draw': True}))
    if ref.kind == 'drawn':
        out.append((w, {'keep': True}))
    if ref.kind == 'color':
        out.append((w, {'color': rng.choice('rygb')}))
    if ref.kind == 'dare':
        out += [(w, {'dare': True}), (w, {'accept': True})]
    for i in range(ref.n):
        out += [(i, full(i, c, {'action': 'jump'})) for c in ref.twins(i)]
        if ref.may_uno(i):
            out.append((i, {'action': 'uno'}))
        if ref.late not in (None, i):
            out.append((i, {'action': 'catch'}))
    return out


def follow(g, rng, bots, limit=3000):
    ref, seen = Referee(g), Counter()
    for _ in range(limit):
        n = len(g.players)
        for i in range(n):
            v = g.view(1001 + i)
            assert set(v['can']) == ref.cards(i) and v['uno'] == ref.may_uno(i)
            assert set(v['jump']) == (ref.twins(i) if i != ref.who else set())
        if bots and rng.random() < 0.8:
            x = g.bot_extra() if rng.random() < 0.5 else None
            seat, a = x or (ref.who, g.bot_action(ref.who))
        else:
            every = moves(ref, rng)
            seat, a = rng.choice([m for m in every if 'card' in m[1] and rng.random() < 0.8] or every)
        bad = rng.choice([c for c in range(108) if c not in ref.cards(seat) and c not in ref.twins(seat)])
        for wrong in ({'card': bad, 'target': (seat + 1) % n, **({} if ref.kind == 'color' else {'color': 'r'})}, {'action': 'jump', 'card': bad}):
            with pytest.raises(BoardError):
                g.act(1001 + seat, wrong)
        g.act(1001 + seat, a)
        ref.do(seat, a, g)
        ref.same(g)
        seen[a.get('action') or next(k for k in ('card', 'draw', 'keep', 'color', 'dare', 'accept') if k in a)] += 1
        seen['洗牌'] += bool(ref.mixed)
        if g.phase == 'gameover':
            return seen
        ref.sync(g)
        if rng.random() < 0.05:
            g.s = UnoGame.from_dict(json.loads(json.dumps(g.to_dict()))).s
    raise AssertionError('沒有結束')


@pytest.mark.parametrize('opts', OPTS)
def test_whole_games_match_referee(opts):
    for seed in range(12):
        rng = random.Random(seed)
        n = rng.randint(2, 10)
        follow(UnoGame([(1001 + i, f'P{i}') for i in range(n)], opts, random.Random(seed)), rng, bots=seed % 3 != 0)


# ── 牌 ──
def test_deck():
    c = Counter(zip(COLOR, VALUE))
    assert len(COLOR) == 108 and set(c) == set(ALL)
    assert all(c[k, '0'] == 1 and all(c[k, v] == 2 for v in [*'123456789', 'skip', 'rev', '+2']) for k in 'rygb')
    assert c['w', 'wild'] == c['w', '+4'] == 4
    assert [worth(ALL[k][0]) for k in (('r', '0'), ('g', '9'), ('b', 'skip'), ('y', 'rev'), ('r', '+2'), ('w', 'wild'), ('w', '+4'))] == [0, 9, 20, 20, 20, 50, 50]
    assert sum(map(worth, range(108))) == 1240
    assert label(ALL['r', '5'][0]) == '紅5' and label(ALL['w', 'wild'][0]) == '萬用牌'


@pytest.mark.parametrize('n', [2, 3, 10])
def test_first_card(n):
    """開局翻到功能牌：當作發牌的人出的。"""
    seen = Counter()
    for seed in range(400):
        g = UnoGame([(1001 + i, f'P{i}') for i in range(n)], {}, random.Random(seed))
        s, v = g.s, VALUE[g.s['discard'][0]]
        assert v != '+4' and len(s['discard']) == 1                              # 翻到 +4 要放回去重翻
        drew = [i for i in range(n) if len(g.players[i]['hand']) == 9]
        assert sorted(s['deck'] + s['discard'] + [c for p in g.players for c in p['hand']]) == list(range(108))
        if v == 'wild':
            assert now(g)[0] == 'color' and s['color'] == ''
            seat = now(g)[1]
            no(g, seat, '選一個顏色'), no(g, seat, '選一個顏色', color='x'), no(g, (seat + 1) % n, '還沒輪到', color='r')
            do(g, seat, color='g')
            assert now(g) == ('turn', seat) and s['color'] == 'g'                # 選完顏色，還是他先出
        else:
            assert now(g)[0] == 'turn'
        assert len(drew) == (v == '+2') and (v != '+2' or g._step(drew[0]) == now(g)[1])
        assert s['dir'] == (-1 if v == 'rev' and n > 2 else 1)
        seen[v] += 1
    assert {'wild', 'skip', 'rev', '+2'} <= set(seen)


# ── 出牌 ──
def test_match_color_number_symbol():
    g = mk(['r1 b5 g5 gS yD W F b9', 'r1'], top='r5')
    v = g.view(1001)
    assert {tuple(face(c)[1:]) for c in v['can']} == {('r', '1'), ('b', '5'), ('g', '5'), ('w', 'wild'), ('w', '+4')}
    no(g, 0, '接不上去', card=find(g, 0, 'b9')), no(g, 1, '還沒輪到', card=find(g, 1, 'r1'))
    g = mk(['gS', 'r1'], top='rS')                                              # 符號一樣也可以
    assert g.view(1001)['can']


def test_draw_then_only_that_card():
    g = mk(['b1 b2 r9', 'r1 r2'], deck='g3 r7 y1')
    do(g, 0, draw=True)                                                         # 抽到不能出的：直接換人
    assert now(g) == ('turn', 1) and size(g) == [4, 2]
    do(g, 1, draw=True)
    assert now(g) == ('drawn', 1) and g.view(1002)['can'] == [find(g, 1, 'r7')]
    assert 'card' not in g.view(1001)['pending']                                # 別人看不到抽到什麼
    no(g, 1, '剛抽到', card=find(g, 1, 'r1'))
    no(g, 1, '剛抽到')
    play(g, 1, 'r7')
    assert now(g) == ('turn', 0)
    do(g, 0, draw=True)
    assert size(g) == [5, 2]
    g = mk(['b1', 'r1'], deck='r3')
    do(g, 0, draw=True), do(g, 0, keep=True)                                    # 也可以留著
    assert now(g) == ('turn', 1) and size(g) == [2, 1]
    g = mk(['r1', 'r1'], deck='g3')                                             # 有得出也可以選擇抽
    do(g, 0, draw=True)
    assert now(g) == ('turn', 1)


def test_draw_until():
    g = mk(['b1', 'r1'], deck='g3 y4 b8 r2 r3', until=True)
    do(g, 0, draw=True)
    assert size(g)[0] == 5 and now(g) == ('drawn', 0) and VALUE[g.pending['card']] == '2'


def test_skip_reverse_two_players_and_more():
    g = mk(['rS r1 r2', 'r1', 'r3', 'r4'])
    play(g, 0, 'rS')
    assert now(g) == ('turn', 2)
    g = mk(['rR r1 r2', 'r1', 'r3', 'r4'])
    play(g, 0, 'rR')
    assert now(g) == ('turn', 3) and g.s['dir'] == -1
    for x in ('rR', 'rS'):                                                      # 兩個人：迴轉和跳過都是自己再出
        g = mk([f'{x} r1 r2', 'r1 r3'])
        play(g, 0, x)
        assert now(g) == ('turn', 0) and g.s['dir'] == 1
    g = mk(['rD r1 r2', 'r1 r3'])
    play(g, 0, 'rD')
    assert now(g) == ('turn', 0) and size(g) == [2, 4]


def test_draw_two_skips():
    g = mk(['rD r1 r2', 'r1 rD', 'r3 r4', 'r4'])
    play(g, 0, 'rD')
    assert size(g) == [2, 4, 2, 1] and now(g) == ('turn', 2) and g.s['draw'] == 0         # 沒開疊加：手上有 +2 也要抽


def test_wild_needs_color():
    g = mk(['W r1 r2', 'g1 b2'])
    no(g, 0, '選一個顏色', card=find(g, 0, 'W')), no(g, 0, '選一個顏色', card=find(g, 0, 'W'), color='w')
    play(g, 0, 'W', color='g')
    assert g.s['color'] == 'g' and [face(c)[1:] for c in g.view(1002)['can']] == [['g', '1']]


# ── +4 和質疑 ──
def test_dare():
    g = mk(['F r1 b2', 'r1 g3', 'r3 r4'], top='r5')                             # 手上有紅色還出 +4
    play(g, 0, 'F', color='g')
    assert now(g) == ('dare', 1) and size(g) == [2, 2, 2] and g.view(1002)['pending']['by'] == 0 and g.view(1002)['can'] == []
    assert 'bad' not in json.dumps(g.view(1002))
    no(g, 1, '質疑還是收下'), no(g, 1, '接不上去', card=find(g, 1, 'g3')), no(g, 2, '還沒輪到', dare=True)
    do(g, 1, dare=True)
    assert size(g) == [6, 2, 2] and now(g) == ('turn', 1) and g.s['color'] == 'g'         # 出牌的人抽 4，質疑的人照常出
    play(g, 1, 'g3')

    g = mk(['F y1 b2', 'r1 g3', 'r3 r4'], top='r5')                             # 沒有紅色：沒違規
    play(g, 0, 'F', color='g')
    do(g, 1, dare=True)
    assert size(g) == [2, 8, 2] and now(g) == ('turn', 2)                       # 質疑失敗抽 4 + 2，換下一家

    g = mk(['F r1', 'r1 g3', 'r3 r4'], top='r5')
    play(g, 0, 'F', color='g')
    do(g, 1, accept=True)
    assert size(g) == [1, 6, 2] and now(g) == ('turn', 2)


def test_dare_looks_at_color_not_number():
    g = mk(['F g5 W', 'r1', 'r3'], top='r5')                                    # 有同數字、有萬用牌都不算違規，只看顏色
    play(g, 0, 'F', color='b'), do(g, 1, dare=True)
    assert size(g) == [2, 7, 1]
    g = mk(['F g1 y2', 'r1', 'r3'], top='W', color='g')                         # 看的是當時指定的顏色
    play(g, 0, 'F', color='y'), do(g, 1, dare=True)
    assert size(g) == [6, 1, 1]


def test_dare_off():
    g = mk(['F r1 r2', 'r1', 'r3 r4'], dare=False)
    play(g, 0, 'F', color='g')
    assert size(g) == [2, 5, 2] and now(g) == ('turn', 2)


# ── 疊加 ──
def test_stack():
    g = mk(['rD r1 r2', 'gD b1 F', 'r3 r4', 'yD y1 y2'], stack='same')
    play(g, 0, 'rD')
    assert now(g) == ('turn', 1) and g.s['draw'] == 2 and len(g.view(1002)['can']) == 1   # 只能同一種疊
    no(g, 1, '要疊', card=find(g, 1, 'b1')), no(g, 1, '要疊', card=find(g, 1, 'F'), color='r')
    play(g, 1, 'gD')
    assert size(g) == [2, 2, 6, 3] and now(g) == ('turn', 3) and g.s['draw'] == 0         # 2 號沒得疊，一次抽 4 張

    g = mk(['rD r1 r2', 'gD b1 F', 'r3 F', 'F y1 y2', 'r1 r2'], stack='any')    # +4 也能疊 +2，但 +2 不能疊 +4
    play(g, 0, 'rD'), play(g, 1, 'F', color='g')
    assert now(g) == ('turn', 2) and g.s['draw'] == 6                           # 疊上去的 +4 不能質疑
    play(g, 2, 'F', color='g')
    do(g, 3, draw=True)                                                         # 有得疊也可以選擇收下
    assert size(g) == [2, 2, 1, 13, 2] and now(g) == ('turn', 4)

    g = mk(['F y1 y2', 'F gD g2', 'r1 r2'], stack='same')
    play(g, 0, 'F', color='g')
    assert now(g) == ('dare', 1) and [VALUE[c] for c in g.view(1002)['can']] == ['+4']
    no(g, 1, '接不上去', card=find(g, 1, 'gD')), no(g, 1, '選一個顏色', card=find(g, 1, 'F'))
    play(g, 1, 'F', color='g')                                                  # 不質疑，直接再疊
    assert size(g) == [2, 2, 10] and now(g) == ('turn', 0) and g.s['dare'] is None


# ── 7-0 ──
def test_seven_zero():
    g = mk(['r7 r1 r2', 'b1', 'g1 g2 g3 g4', 'y1 y2'], seven0=True)
    no(g, 0, '選擇玩家', card=find(g, 0, 'r7')), no(g, 0, '選別人', card=find(g, 0, 'r7'), target=0), no(g, 0, '選擇玩家', card=find(g, 0, 'r7'), target=9)
    play(g, 0, 'r7', target=2)
    assert size(g) == [4, 1, 2, 2] and COLOR[g.players[0]['hand'][0]] == 'g'
    g = mk(['r0 r1 r2', 'b1', 'g1 g2 g3 g4', 'y1 y2'], seven0=True)
    play(g, 0, 'r0')                                                            # 往出牌方向傳：0→1→2→3→0
    assert size(g) == [2, 2, 1, 4] and COLOR[g.players[2]['hand'][0]] == 'b'
    g = mk(['r0 r1 r2', 'b1', 'g1 g2 g3 g4', 'y1 y2'], seven0=True)
    g.s['dir'] = -1
    play(g, 0, 'r0')
    assert size(g) == [1, 4, 2, 2]
    for x in ('r7', 'r0'):                                                      # 最後一張：直接贏，不換
        g = mk([x, 'b1', 'g1 g2'], seven0=True)
        play(g, 0, x)
        assert g.phase == 'gameover' and g.s['winners'] == [0]
    g = mk(['r7 r1 r2', 'b1'])
    play(g, 0, 'r7')                                                            # 沒開就是普通的 7
    assert size(g) == [2, 1]


# ── 搶出 ──
def test_jump_in():
    g = mk(['r5 r1', 'b1 b2', 'r5 g2 g3', 'y1 b5'], top='b1', jump=True)
    g.s['color'] = 'r'
    play(g, 0, 'r5', uno=True)
    no(g, 3, '一模一樣', action='jump', card=find(g, 3, 'b5'))
    assert g.view(1003)['jump'] and not g.view(1004)['jump']
    do(g, 2, action='jump', card=find(g, 2, 'r5'))
    assert now(g) == ('turn', 3) and size(g) == [1, 2, 2, 2]                    # 從搶的人接著往下，1 號被略過
    g = mk(['r5 r1 r5', 'b1 b2'], top='r2', jump=True)
    play(g, 0, 'r5'), do(g, 0, action='jump', card=find(g, 0, 'r5'))            # 自己有兩張一樣的，可以連著出
    assert now(g) == ('turn', 1) and size(g) == [1, 2]
    g = mk(['r5 r1 r2', 'b1 b2', 'r5 g2'], top='r9')
    play(g, 0, 'r5')
    no(g, 2, '一模一樣', action='jump', card=find(g, 2, 'r5'))                   # 沒開
    g = mk(['W r1 r2', 'b1 b2', 'W g2'], jump=True)
    play(g, 0, 'W', color='b')
    no(g, 2, '一模一樣', action='jump', card=find(g, 2, 'W'), color='r')          # 萬用牌不能搶
    g = mk(['r1 r9 g9', 'b1 b2', 'r5 g2'], jump=True, deck='r3')
    assert g.view(1003)['jump']
    do(g, 0, draw=True)
    no(g, 2, '一模一樣', action='jump', card=find(g, 2, 'r5'))                   # 有人正在決定抽到的牌


def test_jump_in_with_draw_two():
    g = mk(['rD r1 r2', 'b1 b2', 'rD g2 g3', 'y1 y2'], jump=True)
    play(g, 0, 'rD')
    do(g, 2, action='jump', card=find(g, 2, 'rD'))                              # 效果照算：1 號抽過了，換 3 號抽
    assert size(g) == [2, 4, 2, 4] and now(g) == ('turn', 0)
    g = mk(['rD r1 r2', 'gD b2', 'rD g2 g3', 'y1 y2'], jump=True, stack='same')
    play(g, 0, 'rD')
    do(g, 2, action='jump', card=find(g, 2, 'rD'))
    assert size(g) == [2, 2, 2, 6] and now(g) == ('turn', 0)                    # 開疊加：累積到 4 張給 3 號


# ── 喊 UNO ──
def test_uno_call_and_catch():
    g = mk(['r1 r2', 'r3 r4 b1', 'r6 r7'])
    play(g, 0, 'r1')
    assert g.s['open'] == 0 and g.view(1001)['uno'] and g.view(1002)['open'] == 0
    no(g, 0, '沒有人可以抓', action='catch')
    do(g, 2, action='catch')                                                    # 誰都可以抓，不用輪到
    assert size(g) == [3, 3, 2] and now(g) == ('turn', 1) and g.s['open'] is None
    no(g, 1, '沒有人可以抓', action='catch'), no(g, 0, '不用喊', action='uno')

    g = mk(['r1 r2', 'r3 r4 b1', 'r6 r7'])
    play(g, 0, 'r1'), do(g, 0, action='uno')                                    # 沒被抓到之前補喊就沒事
    no(g, 1, '沒有人可以抓', action='catch')
    assert g.players[0]['uno'] and size(g)[0] == 1

    g = mk(['r1 r2', 'r3 r4 b1', 'r6 r7'])
    do(g, 0, action='uno'), play(g, 0, 'r1')                                    # 出牌前先喊
    assert g.s['open'] is None and g.view(1002)['players'][0]['uno']
    no(g, 1, '沒有人可以抓', action='catch')

    for how in ({'draw': True}, {'card': 'r3'}):                                # 下一個人動作之後就來不及抓了
        g = mk(['r1 r2', 'r3 r4 b1', 'r6 r7'], deck='b9')
        play(g, 0, 'r1')
        play(g, 1, 'r3') if 'card' in how else do(g, 1, **how)
        no(g, 2, '沒有人可以抓', action='catch')
        assert not g.view(1001)['uno']


def test_uno_only_when_it_makes_sense():
    g = mk(['r1 r2 r3', 'r3 r4'])
    no(g, 0, '不用喊', action='uno'), no(g, 1, '不用喊', action='uno')
    g = mk(['b1 b2', 'r3 r4'], deck='g1')                                       # 兩張都出不去：先抽再說
    no(g, 0, '不用喊', action='uno')
    g = mk(['r1 b2', 'r3 r4'], deck='g1')
    do(g, 0, action='uno'), do(g, 0, draw=True)                                 # 喊了卻抽牌：不算數
    assert not g.players[0]['uno']


def test_uno_after_swapping_hands():
    g = mk(['r7 r1', 'b1 b2 b3', 'g1'], seven0=True)
    play(g, 0, 'r7', target=1)                                                  # 換完手上不是 1 張：不用喊
    assert g.s['open'] is None and size(g) == [3, 1, 1]
    g = mk(['r7 r1', 'b1 b2 b3', 'g1'], seven0=True)
    play(g, 0, 'r7', target=2)
    assert g.s['open'] == 0


# ── 結束和計分 ──
def test_last_card_draw_two_counts():
    g = mk(['rD', 'b1 b2', 'gS W'], deck='y9 y8')
    play(g, 0, 'rD')
    assert g.phase == 'gameover' and size(g) == [0, 4, 2]                       # 下一家抽完才算分
    assert g.points() == {1001: 1 + 2 + 9 + 8 + 20 + 50, 1002: 0, 1003: 0} and '得 90 分' in g.s['win_text']


def test_last_card_draw_four():
    g = mk(['F', 'b1', 'g1'], deck='y1 y1 y2 y2 y3 y3')
    play(g, 0, 'F')
    assert now(g) == ('dare', 1)
    do(g, 1, dare=True)                                                         # 最後一張一定沒有違規：抽 6
    assert g.phase == 'gameover' and g.points()[1001] == 1 + 12 + 1 and size(g) == [0, 7, 1]
    g = mk(['F', 'F b1', 'g1'], stack='same')
    play(g, 0, 'F')
    assert g.view(1002)['can'] == []                                            # 人都出完了，不能再疊
    do(g, 1, accept=True)
    assert g.phase == 'gameover' and size(g) == [0, 6, 1]


def test_reshuffle_keeps_top_card():
    g = mk(['b1 b2', 'r1', 'g1'], top='r5')
    g.s['discard'], g.s['deck'] = [*g.s['deck'], *g.s['discard']], []
    top = g.s['discard'][-1]
    do(g, 0, draw=True)
    assert g.s['discard'][-1] == top and len(g.s['deck']) + len(g.s['discard']) == 108 - sum(size(g))


def test_nothing_left_to_draw():
    g = mk(['b1 b2', 'g9', 'y7'], top='r5')
    g.players[2]['hand'] += g.s['deck']
    g.s['deck'] = []
    do(g, 0, draw=True), do(g, 1, draw=True)
    assert g.phase != 'gameover' and size(g)[:2] == [2, 1]
    do(g, 2, draw=True)                                                         # 一整圈沒人出、也沒牌抽：分數最少的贏
    assert g.phase == 'gameover' and g.s['winners'] == [0] and g.s['result']['stuck']


# ── 其他 ──
def test_bad_input():
    g = mk(['r1 r2 W', 'r3', 'r4'])
    for a in (None, [], 'x', {}, {'card': 'r1'}, {'card': True}, {'card': None}, {'card': 999}, {'card': [1]}, {'draw': 1}, {'keep': True}, {'dare': True}, {'accept': True},
              {'card': find(g, 0, 'W'), 'color': ['r']}, {'card': find(g, 0, 'W'), 'color': None}, {'action': 'jump'}, {'action': 'jump', 'card': 'x'}, {'action': '_play'}, {'action': 'catch'}):
        before = json.dumps(g.to_dict())
        with pytest.raises(BoardError):
            g.act(1001, a)
        assert json.dumps(g.to_dict()) == before, a
    g = mk(['r7 r1 r2', 'r3', 'r4'], seven0=True)
    for t in (None, '1', True, -1, 3, 1.0):
        no(g, 0, '選擇玩家', card=find(g, 0, 'r7'), target=t)


@pytest.mark.parametrize('n', [2, 5, 10])
def test_timeouts(n):
    g = UnoGame([(1001 + i, f'P{i}') for i in range(n)], {'stack': 'any'}, random.Random(n))
    turns = 0
    while g.phase != 'gameover':                                                # 沒人理就一直抽，抽到沒牌為止
        g.timeout()
        turns += 1
        assert turns < 300
    assert g.s['result']['stuck'] and not g.s['deck'] and sum(size(g)) == 107
    g = mk(['F r1 b2', 'r1 g3', 'r3 r4'])
    play(g, 0, 'F', color='g'), g.timeout()
    assert size(g) == [2, 6, 2]                                                 # 沒回答 = 收下


def test_view_hides_secrets():
    g = mk(['r1 r2', 'g1 g2 g3', 'y9'])
    v = json.loads(json.dumps(g.view(1002)))
    assert [c[1:] for c in v['hand']] == [['g', '1'], ['g', '2'], ['g', '3']] and all(p['hand'] is None for p in v['players'])
    assert [p['n'] for p in v['players']] == [2, 3, 1] and v['can'] == [] and v['left'] == len(g.s['deck'])
    assert not {'deck', 'extra', 'dare'} & set(v)
    w = g.view(9)
    assert w['me'] is None and w['hand'] == [] and w['can'] == [] and w['jump'] == [] and not w['uno']


def test_bots_react_out_of_turn():
    """有人忘了喊 UNO、或可以搶出的時候，電腦不用輪到也會動；同一步裡答案不會變。"""
    seen = Counter()
    for seed in range(200):
        g = UnoGame([(5001, '人'), (1, '電腦1'), (2, '電腦2'), (3, '電腦3')], {'jump': True}, random.Random(seed))
        for _ in range(400):
            if g.phase == 'gameover':
                break
            x = g.bot_extra()
            assert x == g.bot_extra() and 0 < g.bot_wait() < 4
            if x:
                assert g.is_bot(x[0])
                g.act(g.players[x[0]]['uid'], x[1])
                seen[x[1]['action']] += 1
            else:
                seat = g.pending['seats'][0]
                a = g.bot_action(seat)
                a.pop('uno', None) if seat == 0 or g.rng.random() < 0.3 else None
                g.act(g.players[seat]['uid'], a)
        else:
            raise AssertionError('沒有結束')
    assert seen['catch'] > 20 and seen['jump'] > 20
