"""大老二的牌型、大小、計分(純函式)。照神來也大老二的官方規則，出處在 tools/BOARD_PROTOCOL.md。

一張牌 = 0..51：點數 * 4 + 花色。點數 0..12 = 3 4 … K A 2，花色 0..3 = 梅花 方塊 紅心 黑桃，所以數字大的牌就大，梅花 3 = 0。
一手牌 = (牌型, 大小, 牌)；同牌型直接比「大小」這個 tuple。
"""
from __future__ import annotations

from collections import Counter
from itertools import combinations, product
from typing import Iterable, Optional

RANKS = '3 4 5 6 7 8 9 10 J Q K A 2'.split()
SUITS = '♣♦♥♠'
CLUB3 = 0
TWO = 12                                      # 老二的點數

KINDS = SINGLE, PAIR, STRAIGHT, FULL, IRON, SF, DRAGON = ('single', 'pair', 'straight', 'full', 'iron', 'sf', 'dragon')
NAMES = dict(zip(KINDS, ('單張', '一對', '順子', '葫蘆', '鐵支', '同花順', '一條龍')))
BOMB = {IRON: 1, SF: 2, DRAGON: 3}            # 可以壓任何牌型；數字大的壓小的
# 順子的點數 → (第幾小, 同點數時看哪一張的花色)。A2345 最小、23456 最大；JQKA2 這種繞過去的不算
STRAIGHTS = {frozenset((11, 12, 0, 1, 2)): (0, 2), **{frozenset(range(i, i + 5)): (i + 1, i + 4) for i in range(8)},
             frozenset((12, 0, 1, 2, 3)): (9, 12)}
_WINDOWS = [(sorted(w), *v) for w, v in STRAIGHTS.items()]

Hand = tuple[str, tuple, tuple[int, ...]]


def label(card: int) -> str:
    return RANKS[card // 4] + SUITS[card % 4]


def classify(cards: Iterable[int]) -> Optional[Hand]:
    """不重複的幾張牌是什麼牌型；不成牌型回傳 None。"""
    c = tuple(sorted(cards))
    ranks = [x // 4 for x in c]
    if len(c) == 1:
        return SINGLE, c, c
    if len(c) == 2:
        return (PAIR, (c[1],), c) if ranks[0] == ranks[1] else None
    if len(c) == 13:
        return (DRAGON, (int(len({x % 4 for x in c}) == 1),), c) if len(set(ranks)) == 13 else None
    if len(c) != 5:
        return None
    if frozenset(ranks) in STRAIGHTS:
        order, top = STRAIGHTS[frozenset(ranks)]
        suit = next(x % 4 for x in c if x // 4 == top)
        return SF if len({x % 4 for x in c}) == 1 else STRAIGHT, (order, suit), c
    (rank, n), *rest = Counter(ranks).most_common()
    if n == 4:
        return IRON, (rank,), c
    if n == 3 and len(rest) == 1:
        return FULL, (rank,), c
    return None


def beats(a: Hand, b: Optional[Hand]) -> bool:
    """a 能不能壓過 b(b = None 是自由出牌)。"""
    if b is None:
        return True
    return BOMB.get(a[0], 0) > BOMB.get(b[0], 0) or (a[0] == b[0] and a[1] > b[1])


def groups(hand: Iterable[int]) -> list[list[int]]:
    out: list[list[int]] = [[] for _ in RANKS]
    for c in sorted(hand):
        out[c // 4].append(c)
    return out


def combos(hand: Iterable[int]) -> list[Hand]:
    """手牌組得出來的每一手牌，依牌型、大小排好。"""
    hand = sorted(hand)
    by = groups(hand)
    out: list[Hand] = [(SINGLE, (c,), (c,)) for c in hand]
    for g in by:
        out += [(PAIR, (y,), (x, y)) for x, y in combinations(g, 2)]
    for ranks, order, top in _WINDOWS:
        i = ranks.index(top)
        for cs in product(*(by[r] for r in ranks)):
            same = all(c % 4 == cs[0] % 4 for c in cs)
            out.append((SF if same else STRAIGHT, (order, cs[i] % 4), tuple(sorted(cs))))
    for r, g in enumerate(by):
        if len(g) >= 3:
            for q, h in enumerate(by):
                if q != r:
                    out += [(FULL, (r,), tuple(sorted(t + p))) for t in combinations(g, 3) for p in combinations(h, 2)]
        if len(g) == 4:
            out += [(IRON, (r,), tuple(sorted((*g, c)))) for c in hand if c // 4 != r]
    if len(hand) == 13 and all(len(g) == 1 for g in by):
        out.append(classify(hand))
    out.sort(key=lambda h: (KINDS.index(h[0]), h[1], h[2]))
    return out


def hints(hand: Iterable[int], options: Iterable[Hand]) -> dict[str, list[tuple[int, ...]]]:
    """「提示」按鈕用：每個牌型、每種大小只留一組，挑最不會拆散別的牌的。"""
    size = [len(g) for g in groups(hand)]
    best: dict[tuple, tuple] = {}
    for kind, key, cards in options:
        used = Counter(c // 4 for c in cards)
        # 拆掉的對子 / 三條越少越好，再來少用老二和大牌
        cost = (sum(size[r] - n for r, n in used.items() if size[r] > n), sum(n for r, n in used.items() if r == TWO), cards)
        if (kind, key) not in best or cost < best[kind, key]:
            best[kind, key] = cost
    out: dict[str, list[tuple[int, ...]]] = {}
    for (kind, _), cost in sorted(best.items(), key=lambda x: (KINDS.index(x[0][0]), x[0][1])):
        out.setdefault(kind, []).append(cost[2])
    return out


# ── 計分 ──
def leftover(hand: Iterable[int]) -> tuple[bool, bool]:
    """手上還有沒有(鐵支, 同花順)沒出。同一張牌不能兩邊都算；只能算一個的時候算鐵支。"""
    five = [h for h in combos(hand) if h[0] in (IRON, SF)]
    irons, flushes = ([set(h[2]) for h in five if h[0] == k] for k in (IRON, SF))
    if not irons or not flushes:
        return bool(irons), bool(flushes)
    return True, any(a.isdisjoint(b) for a in irons for b in flushes)


def worth(hand: Iterable[int]) -> tuple[int, list[tuple[str, int]]]:
    """輸家剩下的牌幾分：張數，再乘上每一項加倍。"""
    hand = list(hand)
    twos = sum(c // 4 == TWO for c in hand)
    iron, flush = leftover(hand)
    why = [(name, k) for name, k, on in (('剩 10 張以上', 2, len(hand) >= 10), (f'老二 {twos} 張', 2 ** twos, twos),
                                         ('鐵支沒出', 2, iron), ('同花順沒出', 2, flush)) if on]
    pts = len(hand)
    for _, k in why:
        pts *= k
    return pts, why


def bonus(last: Hand) -> Optional[str]:
    """贏家最後一手的加倍名目(都是 ×2)；沒有就 None。"""
    kind, key, cards = last
    if kind in (IRON, SF, DRAGON):
        return {IRON: '尾張鐵支', SF: '尾張同花順', DRAGON: '一條龍'}[kind]
    two = key[0] == 9 if kind == STRAIGHT else key[0] == TWO if kind == FULL else cards[0] // 4 == TWO
    return '尾張老二' if two else None
