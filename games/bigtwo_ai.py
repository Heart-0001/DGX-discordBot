"""大老二的電腦玩家：只看自己的手牌和桌上公開的資訊(出過的牌、每個人剩幾張)。

把手牌拆成最少手出完的組合，每一手估一個「出了之後沒人壓得過」的機率 win；要失去幾次主導權才出得完 = 手牌的好壞 rest。
每個選擇比較：出完這手之後的 rest + 拿不到主導權的代價 + 讓別人先走掉的風險。
數字是自我對打調出來的：一個對三個「有得出就出最小」的，勝率 36%(平均是 25%)。
"""
from __future__ import annotations

from typing import Iterable, Iterator, Optional

from games.bigtwo_rules import FULL, IRON, PAIR, SF, SINGLE, STRAIGHT, TWO, Hand, combos, groups

LEAD, RISK, STEP = 0.45, 4.0, 0.05                                   # 沒有主導權 / 讓人走掉 / 多一手的代價
USE = {TWO: 0.35}                                                    # 別人有更大的牌時真的會拿來壓的機率，老二會捨不得
USE_ANY = 0.9
HAS_PAIR = (0, 0, 0.25, 0.6, 0.9)                                    # 某個點數還有幾張沒看到 → 有人拿著一對的機率
FOLLOW = {SINGLE: 0.5, PAIR: 0.6}                                    # 大一點的單張、對子可以跟著別人的牌出掉
CLOSE = {1: 1.0, 2: 0.35, 3: 0.21, 4: 0.12, 5: 0.14}                 # 桌上那手是剩幾張的人出的 → 不擋他就會走掉的機率
BEHIND = 0.45                                                        # 後面每多一個人，要我來擋的機率乘上這個

Other = tuple[int, bool, bool]       # 其他人：(剩幾張, 這一輪 PASS 了, 桌上的牌是他出的)，從下家開始排


class Table:
    """這一刻看得到的情況。"""

    def __init__(self, hand: Iterable[int], gone: Iterable[int], others: list[Other]):
        self.hidden = sorted(set(range(52)) - set(hand) - set(gone))
        self.others = others
        self.by = [len(g) for g in groups(self.hidden)]
        self.share = min(1.0, sum(n for n, *_ in others) / max(1, len(self.hidden)))      # 不滿 4 人時，沒看到的牌有些沒發
        self.five = sum(min(1.0, max(0, n - 4) / 9) for n, *_ in others) / 3             # 剩 5 張以上的人才壓得過五張
        self._win: dict[tuple, float] = {}
        self._rest: dict[tuple, float] = {}

    def win(self, h: Hand) -> float:
        k = h[0], h[1]
        if k not in self._win:
            self._win[k] = self._calc(h)
        return self._win[k]

    def _calc(self, h: Hand) -> float:
        kind, key, cards = h
        p = 1.0
        if kind == SINGLE:
            for c in self.hidden:
                if c > cards[0]:
                    p *= 1 - self.share * USE.get(c // 4, USE_ANY)
            return p
        if kind == PAIR:
            for r in range(cards[0] // 4 + 1, TWO + 1):
                p *= 1 - self.share * USE.get(r, USE_ANY) * HAS_PAIR[self.by[r]]
            return p
        return {STRAIGHT: 0.35 + 0.03 * key[0], FULL: 0.28 + 0.025 * key[0], IRON: 0.95, SF: 0.97}.get(kind, 1.0) ** self.five

    def cost(self, h: Hand) -> float:
        return (1 - self.win(h)) * (1 - FOLLOW.get(h[0], 0) * h[2][0] / 51)

    def rest(self, hand: Iterable[int]) -> float:
        key = tuple(sorted(hand))
        if key not in self._rest:
            # 最後一手不用管大小，所以扣掉最貴的那一手
            self._rest[key] = min(sum(c) - max(c) + STEP * len(c) for c in self._splits(key, 2)) if key else -RISK
        return self._rest[key]

    def _splits(self, hand: tuple[int, ...], fives: int) -> Iterator[list[float]]:
        out = []
        for g in groups(hand):
            for i in range(0, len(g) - 1, 2):               # 小的先配對，多的留單張
                out.append(self.cost((PAIR, (g[i + 1],), (g[i], g[i + 1]))))
            if len(g) % 2:
                out.append(self.cost((SINGLE, (g[-1],), (g[-1],))))
        yield out
        if fives and len(hand) >= 5:
            for h in distinct(x for x in combos(hand) if len(x[2]) >= 5):
                left = tuple(c for c in hand if c not in h[2])
                for more in self._splits(left, fives - 1):
                    yield [self.cost(h), *more]

    def danger(self, h: Hand) -> float:
        """出這手之後，剛好有人能一次出完的機率。"""
        size, p = len(h[2]), 0.0
        for n, passed, _ in self.others:
            if n == size and not passed:
                p += sum(c > h[2][0] for c in self.hidden) / max(1, len(self.hidden)) if size == 1 else (1 - self.win(h)) * (0.25 if size == 2 else 0.12)
        return min(1.0, p)


def distinct(hands: Iterable[Hand]) -> Iterator[Hand]:
    """五張的牌型，點數一樣的只留一個(同花順全留)；單張和對子大小不同就算不同。"""
    seen = set()
    for h in hands:
        k = (h[0], h[1] if len(h[2]) < 5 or h[0] == SF else tuple(c // 4 for c in h[2]))
        if k not in seen:
            seen.add(k)
            yield h


def choose(hand: list[int], legal: list[Hand], can_pass: bool, gone: list[int], others: list[Other]) -> Optional[tuple[int, ...]]:
    """要出的牌；None = PASS。"""
    done = next((h for h in legal if len(h[2]) == len(hand)), None)
    if done or not legal:
        return done and done[2]
    t = Table(hand, gone, others)
    best, pick = float('inf'), None
    if can_pass:
        owner = next((n for n, _, mine in others if mine), 0)
        behind = sum(not passed and not mine for _, passed, mine in others)
        best = t.rest(hand) + LEAD + RISK * CLOSE.get(owner, 0) * BEHIND ** behind
    for h in distinct(legal):
        v = t.rest(c for c in hand if c not in h[2]) + (1 - t.win(h)) * LEAD + RISK * t.danger(h)
        if v < best - 1e-9:
            best, pick = v, h[2]
    return pick


def discard(hand: list[int]) -> list[int]:
    """換牌：最多丟 3 張沒有用的小單張(9 以下、不在對子或五張牌型裡)，梅花 3 留著先出。"""
    used = {c for h in combos(hand) if len(h[2]) >= 5 for c in h[2]}
    return [g[0] for g in groups(hand)[:7] if len(g) == 1 and g[0] not in used and g[0]][:3]
