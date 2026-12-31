"""拉密：把手上的數字牌全部放到桌上。規則照 rummikub.com 的說明書，出處在 tools/BOARD_PROTOCOL.md。

一張牌 = 一個整數：0..155 = 第幾副 × 52 + 顏色 × 13 + (數字 − 1)，156..159 是鬼牌。2–4 人用兩副，5–6 人用三副。
輪到自己時一次送出「整張桌子變成什麼樣子」，合法才算數；不合法就退回，不會真的弄亂桌面，所以也沒有罰抽 3 張。
"""
from __future__ import annotations

import time
from typing import Any, Iterator, Optional

from games import rummy_ai
from games.board_base import BoardError, BoardGame, keep_seats

COLORS = 'krbo'                                # 黑、紅、藍、橘
COLOR_NAMES = {'k': '黑', 'r': '紅', 'b': '藍', 'o': '橘'}
JOKER = 156
HAND, OPEN, JOKER_COST = 14, 30, 30
JOKER_KEEP = -150                              # 電腦：用一張鬼牌要能多放兩張以上才划算
MOVE_SEC, LOOK_SEC = 0.5, 0.8                  # 電腦排牌：一張幾秒、排完停多久


def color(t: int) -> str:
    return 'j' if t >= JOKER else COLORS[t // 13 % 4]


def num(t: int) -> int:
    return 0 if t >= JOKER else t % 13 + 1


def face(t: int) -> list:
    return [t, color(t), num(t)]


def worth(t: int) -> int:
    return num(t) or JOKER_COST


def read(tiles: list[int]) -> Optional[tuple[list[int], int]]:
    """一組牌合不合法：(排好的順序, 分數)；不合法是 None。鬼牌照擺的位置算，擺不通才自動換位置。"""
    n, real = len(tiles), [t for t in tiles if t < JOKER]
    if n < 3 or n > 13:
        return None
    if not real:
        return tiles, 13 * n                   # 只有鬼牌(三副牌才可能)：當作一組 13
    nums, cols = {num(t) for t in real}, {color(t) for t in real}
    group = n * min(nums) if len(nums) == 1 and len(cols) == len(real) and n <= 4 else 0
    if len(cols) == 1 and len(nums) == len(real):
        at = next(i for i, t in enumerate(tiles) if t < JOKER)
        first = num(tiles[at]) - at
        if first >= 1 and first + n - 1 <= 13 and all(t >= JOKER or num(t) == first + i for i, t in enumerate(tiles)):
            return tiles, max(group, sum(range(first, first + n)))       # 一張牌配兩張鬼牌兩種都算，取高的
    if group:
        return tiles, group
    if len(cols) == 1 and len(nums) == len(real) and max(nums) - min(nums) < n:
        by, jokers, first = {num(t): t for t in real}, [t for t in tiles if t >= JOKER], min(min(nums), 14 - n)
        return [by[v] if v in by else jokers.pop() for v in range(first, first + n)], sum(range(first, first + n))
    return None


# ── 電腦：一個數字一個數字往上掃，記住每種顏色還沒收尾的順子有多長 ──
def solve(must: list[int], hand: list[int], opening: bool = False, save: int = 8, wild: int = 55) -> Optional[tuple[list[list[int]], list[int]]]:
    """must 全部要用掉，hand 盡量用：(排出來的每一組, 用掉的手牌)。排不出來是 None。opening = 破冰，比分數不比張數，save = 用一張鬼牌要多幾分才划算。
    wild = 放下手上一張鬼牌算幾分(一般的牌是 100 + 數字)；負的 = 要多放好幾張才值得用。"""
    have = {}
    for own, tiles in ((0, must), (1, hand)):
        for t in tiles:
            if t < JOKER:
                have.setdefault((num(t), t // 13 % 4), ([], []))[own].append(t)
    j_must, j_all = sum(t >= JOKER for t in must), sum(t >= JOKER for t in (*must, *hand))
    layer: dict[tuple, tuple] = {(((), (), (), ()), 0): (0, None, None)}     # (順子, 用了幾張鬼牌) → (分數, 上一步, 選擇)
    for v in range(1, 14):
        cells = {(k[0], k[1], 0, 0): (sc, (k, None), None) for k, (sc, *_) in layer.items()}
        prev_layer = layer
        for c in range(4):
            own, extra = have.get((v, c), ((), ()))
            nxt: dict[tuple, tuple] = {}
            for (runs, jk, size, most), (sc, root, path) in cells.items():
                short = sum(x < 3 for x in runs[c])
                long = len(runs[c]) - short
                for j in range(j_all - jk + 1):
                    for u in range(len(own), len(own) + len(extra) + 1):
                        total = u + j
                        if total < short:
                            continue
                        gain = (v * total if opening else (u - len(own)) * 100 + (u - len(own)) * v) - j * (save if opening else 0)
                        for g in range(total - short + 1):
                            spare = total - g - short
                            keep = min(spare, long)
                            lens = tuple(sorted([x + 1 for x in runs[c] if x < 3] + [3] * keep + [1] * (spare - keep)))
                            key = ((*runs[:c], lens, *runs[c + 1:]), jk + j, size + g, max(most, g))
                            if key not in nxt or nxt[key][0] < sc + gain:
                                nxt[key] = (sc + gain, root, (path, (u, j, g)))
            cells = nxt
        layer = {}
        for (runs, jk, size, most), (sc, (back, _), path) in cells.items():
            if size and most > size // 3:                    # 同數字的分不成每組 3–4 張、顏色不重複
                continue
            key = (runs, jk)
            if key not in layer or layer[key][0] < sc:
                layer[key] = (sc, (prev_layer, back), path)
    ends = [(sc + (jk - j_must) * (0 if opening else wild), k) for k, (sc, *_) in layer.items() for jk in [k[1]]
            if jk >= j_must and all(x == 3 for r in k[0] for x in r)]
    if not ends:
        return None
    key, steps = max(ends)[1], []
    at = layer
    while at[key][1] is not None:
        _, (before, back), path = at[key]
        row = []
        while path:
            path, pick = path
            row.append(pick)
        steps.append(row[::-1])
        at, key = before, back
    return _build(steps[::-1], have, sorted((t for t in must if t >= JOKER)) + [t for t in hand if t >= JOKER], set(hand))


def _build(steps, have, jokers, mine):
    done, runs = [], [[] for _ in range(4)]
    jokers = list(jokers)
    for v, row in enumerate(steps, 1):
        groups_of = []
        for c, (u, j, g) in enumerate(row):
            own, extra = have.get((v, c), ((), ()))
            tiles = [*own, *extra][:u] + [jokers.pop(0) for _ in range(j)]
            groups_of.append([tiles.pop() for _ in range(g)])
            short = [r for r in runs[c] if len(r) < 3]
            rest = [r for r in runs[c] if len(r) >= 3]
            go = short + rest[:len(tiles) - len(short)]
            done += rest[len(tiles) - len(short):] if len(tiles) - len(short) < len(rest) else []
            for r, t in zip(go, tiles):
                r.append(t)
            runs[c] = go + [[t] for t in tiles[len(go):]]
        size = sum(map(len, groups_of))
        if size:
            k = max(-(-size // 4), max(map(len, groups_of)))
            groups = [[] for _ in range(k)]
            for tiles in sorted(groups_of, key=len, reverse=True):
                for grp, t in zip(sorted(groups, key=len), tiles):
                    grp.append(t)
            done += groups
    done += [r for rs in runs for r in rs]
    return done, [t for s in done for t in s if t in mine]


def plan(table: list[list[int]], hand: list[int], opened: bool, dry: bool = False, seconds: float = 2.0) -> Optional[list[list[int]]]:
    """電腦要把桌面變成什麼樣子；沒得出就 None。整張桌子一起重排，找出這一手最多能放幾張(一樣多就放數字大的)。dry = 牌堆沒牌了，不用再留鬼牌。"""
    if not opened:                                               # 破冰只能用手牌
        got = solve(hand, []) or next((x for x in (solve([], hand, wild=JOKER_KEEP), solve([], hand, True, 8), solve([], hand, True, 0))
                                       if x and x[1] and sum(read(s)[1] for s in x[0]) >= OPEN), None)
        return table + got[0] if got and sum(read(s)[1] for s in got[0]) >= OPEN else None
    every = [t for s in table for t in s]
    if solve(every + hand, []):                                  # 全部放得下：直接贏
        must = hand
    else:
        must = solve(every, hand, wild=55 if dry else JOKER_KEEP)[1]
    if not must:
        return None
    # 要放哪幾張決定了，再看哪幾組其實不用拆，不要整桌大風吹
    end, torn, sets = time.perf_counter() + seconds, list(range(len(table))), solve(every + must, [])[0]
    for i in range(len(table)):
        if time.perf_counter() > end:
            break
        less = [x for x in torn if x != i]
        got = solve([t for x in less for t in table[x]] + must, [])
        if got:
            torn, sets = less, got[0]
    return _settle([s if i not in torn else [] for i, s in enumerate(table)], table, sets)


def _settle(keep: list[list[int]], table: list[list[int]], sets: list[list[int]]) -> list[list[int]]:
    """重排過的每一組放回跟它最像的舊位置，其他的接在後面：牌移動得最少。"""
    out, rest = [list(s) for s in keep], list(sets)
    pairs = sorted(((len(set(s) & set(x)), i, k) for i, s in enumerate(table) if not keep[i] for k, x in enumerate(sets)), key=lambda p: -p[0])
    for same, i, k in pairs:
        if same and not out[i] and sets[k] in rest:
            out[i] = sets[k]
            rest.remove(sets[k])
    return [s for s in out if s] + rest


def steps(old: list[list[int]], new: list[list[int]]) -> list[tuple[int, list[list[int]]]]:
    """從 old 排成 new，一次搬一張：[(搬哪張, 搬完的桌面)]，最後一個就是 new。中間會有湊不成的組。"""
    spots = [list(s) for s in old]                               # 前面是舊的組(每組找一個最像的目標)，後面是新開的
    goal: dict[int, int] = {}                                    # 目標第幾組 → 放在哪個位置
    for same, i, k in sorted(((len(set(s) & set(x)), i, k) for i, s in enumerate(old) for k, x in enumerate(new)), key=lambda p: -p[0]):
        if same and k not in goal and i not in goal.values():
            goal[k] = i
    for k in range(len(new)):
        if k not in goal:
            goal[k] = len(spots)
            spots.append([])
    was, out = {t for s in old for t in s}, []
    for k, want in sorted(enumerate(new), key=lambda x: any(t not in was for t in x[1])):      # 先搬桌上的，再從手上放
        spot = spots[goal[k]]
        for t in sorted((t for t in want if t not in spot), key=lambda t: t not in was):
            for s in spots:
                if t in s:
                    s.remove(t)
            at = want.index(t)
            near = next((spot.index(x) + 1 for x in reversed(want[:at]) if x in spot), None)
            spot.insert(near if near is not None else next((spot.index(x) for x in want[at + 1:] if x in spot), len(spot)), t)
            out.append((t, [list(s) for s in spots if s]))
    if out:
        out[-1] = (out[-1][0], [list(s) for s in new])
    return out


class RummyGame(BoardGame):
    KEY = 'rummy'
    MIN, MAX = 2, 6
    OPTIONS = {'time': ('90', '60', '120', '180')}
    seating = classmethod(keep_seats)

    show: Optional[tuple[int, list[list[int]]]] = None      # 電腦正在排的桌面(剛搬哪張, 桌面)，只給人看，不存檔
    show_to: Optional[int] = None                           # 只給這個座位看；None = 大家都看得到

    def setup(self):
        n = len(self.players)
        copies = 2 if n <= 4 else 3
        pool = [*range(52 * copies), *range(JOKER, JOKER + (2 if n <= 4 else 4))]
        self.rng.shuffle(pool)
        for p in self.players:
            p.update(hand=[pool.pop() for _ in range(HAND)], opened=False, drew=None)
        # fresh = 上一手新放的牌(畫面標出來)；idle = 連續幾個人沒出牌(牌抽完之後才算)
        self.s.update(pool=pool, table=[], fresh=[], idle=0, acts=[], result=None)
        first = self.rng.randrange(n)
        self.log(f'🎲 {self.name(first)} 先開始')
        self._turn(first)

    def _turn(self, seat: int):
        self.set_pending('turn', [seat], int(self.s['options']['time']))

    def _next(self, seat: int):
        self._turn((seat + 1) % len(self.players))

    def _note(self, seat: int, do: str, **kw):
        acts = self.s['acts']
        acts.append({'id': acts[-1]['id'] + 1 if acts else 1, 'seat': seat, 'do': do, **kw})
        del acts[:-12]

    # ── 動作 ──
    def do_turn(self, seat: int, a: dict):
        self.show = None
        if 'table' in a:
            self._play(seat, a['table'])
        elif a.get('draw') is True or a.get('pass') is True:
            self._draw(seat)
        else:
            raise BoardError('請出牌或抽牌')

    def _draw(self, seat: int):
        s, p = self.s, self.players[seat]
        s['fresh'] = []
        if s['pool']:
            p['drew'] = s['pool'].pop()
            p['hand'].append(p['drew'])
            s['idle'] = 0
            self._note(seat, 'draw')
            self.log(f'{p["name"]} 抽 1 張')
        else:
            p['drew'] = None
            s['idle'] += 1
            self._note(seat, 'pass')
            self.log(f'{p["name"]} 沒有出牌')
            if s['idle'] >= len(self.players):
                self._stuck()
                return
        self._next(seat)

    def check_table(self, seat: int, raw: Any) -> tuple[list[list[int]], list[int]]:
        """檢查送來的桌面：(排好的每一組, 從手上放下去的牌)，不合法就丟出看得懂的原因。"""
        p, old = self.players[seat], self.s['table']
        if not isinstance(raw, list) or len(raw) > 60 or not all(isinstance(x, list) and len(x) <= 160 and all(type(t) is int for t in x) for x in raw):
            raise BoardError('動作格式錯誤')
        flat, before = [t for x in raw for t in x], {t for x in old for t in x}
        if len(flat) != len(set(flat)):
            raise BoardError('同一張牌放了兩次')
        if not before <= set(flat):
            raise BoardError('桌上原本的牌不能收回手上')
        used = [t for t in flat if t not in before]
        if not set(used) <= set(p['hand']):
            raise BoardError('你沒有這張牌')
        if not used:
            raise BoardError('至少要從手上放一張牌，不然就抽牌')
        out, points = [], 0
        for x in raw:
            if not x:
                continue
            got = read(x)
            if got is None:
                raise BoardError('桌上還有湊不成的牌組')
            out.append(got[0])
            points += got[1] if set(x) <= set(used) else 0
        if not p['opened']:
            if sorted(x for x in raw if set(x) & before) != sorted(old):      # 連順序都不能動，不然鬼牌會變成別的數字
                raise BoardError('破冰之前不能動桌上的牌')
            if points < OPEN:
                raise BoardError(f'第一次出牌要湊滿 {OPEN} 分，現在是 {points} 分')
        return out, used

    def _play(self, seat: int, raw: Any):
        s, p = self.s, self.players[seat]
        out, used = self.check_table(seat, raw)
        first, p['opened'] = not p['opened'], True
        p['hand'] = [t for t in p['hand'] if t not in used]
        p['drew'] = None
        s.update(table=out, fresh=used, idle=0)
        self._note(seat, 'play', n=len(used), open=first)
        self.log(f'{p["name"]} {"破冰，" if first else ""}放下 {len(used)} 張')
        if p['hand']:
            self._next(seat)
        else:
            self._end([seat], f'{p["name"]} 出完了')

    # ── 結束 ──
    def _stuck(self):
        left = [sum(map(worth, p['hand'])) for p in self.players]
        low = min(left)
        wins = [i for i, x in enumerate(left) if x == low]
        self._end(wins, '沒有人能出牌了，' + '、'.join(self.name(i) for i in wins) + ' 手上分數最少')

    def _end(self, wins: list[int], why: str):
        left = [sum(map(worth, p['hand'])) for p in self.players]
        low = min(left)
        lose = [low - x for x in left]
        gain = round(-sum(lose) / len(wins), 1)
        gain = int(gain) if gain == int(gain) else gain
        rows = [{'seat': i, 'left': len(p['hand']), 'sum': left[i], 'points': gain if i in wins else lose[i]} for i, p in enumerate(self.players)]
        self.s['result'] = {'rows': rows, 'stuck': bool(self.players[wins[0]]['hand'])}
        self.finish(wins, f'{why}，得 {gain} 分')

    def points(self) -> dict[int, float]:
        return {self.players[r['seat']]['uid']: r['points'] for r in self.s['result']['rows']}

    # ── 視角 ──
    def view(self, uid: int) -> dict[str, Any]:
        s, me, w = self.s, self.seat_of(uid), self.pending
        over = self.phase == 'gameover'
        mine = self.players[me] if me is not None else None
        show = self.show if self.show_to in (None, me) else None
        laid = {t for x in show[1] for t in x} if show else set()
        return {
            'key': self.KEY, 'phase': self.phase, 'step_seq': self.step_seq, 'me': me, 'options': s['options'],
            'players': [{'uid': str(p['uid']), 'name': p['name'], 'seat': i, 'bot': self.is_bot(i), 'n': len(set(p['hand']) - laid), 'opened': p['opened'],
                         'active': bool(w and i in w['seats']), 'hand': [face(t) for t in sorted(p['hand'])] if over else None}
                        for i, p in enumerate(self.players)],
            'hand': [face(t) for t in mine['hand']] if mine else [], 'opened': bool(mine and mine['opened']), 'drew': mine['drew'] if mine else None,
            'table': [[face(t) for t in x] for x in s['table']], 'fresh': s['fresh'],
            'show': {'t': show[0], 'table': show[1]} if show else None, 'left': len(s['pool']), 'acts': s['acts'],
            'pending': {'kind': w['kind'], 'seats': w['seats'], 'mine': me in w['seats']} if w else None,
            'event': s['event'], 'winners': s['winners'], 'win_text': s['win_text'], 'result': s['result'], 'logs': s['logs'][-40:],
        }

    # ── 電腦 ──
    def bot_wait(self) -> float:
        return 1.8

    async def think(self, seat: int) -> dict[str, Any]:
        p = self.players[seat]
        return self._answer(await rummy_ai.ask(self.s['table'], p['hand'], p['opened'], not self.s['pool']))

    def unrehearse(self):
        self.show = None

    def rehearse(self, seat: int, action: dict[str, Any], private: bool = False) -> Iterator[float]:
        if 'table' not in action:
            return
        moves = steps(self.s['table'], action['table'])
        self.show_to = seat if private else None
        room = (self.remaining if self.remaining is not None else 60) - LOOK_SEC - 5      # 牌很多也不能排到超時
        for i, self.show in enumerate(moves):
            yield min(MOVE_SEC, max(0, room) / len(moves)) + (LOOK_SEC if i == len(moves) - 1 else 0)

    def bot_action(self, seat: int) -> dict[str, Any]:
        p = self.players[seat]
        return self._answer(plan(self.s['table'], p['hand'], p['opened'], not self.s['pool']))

    @staticmethod
    def _answer(table: Optional[list[list[int]]]) -> dict[str, Any]:
        return {'table': table} if table else {'draw': True}

    def default_action(self, seat: int) -> dict[str, Any]:
        return {'draw': True}
