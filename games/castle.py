"""拼城記：卡卡頌基本版(72 張 + 農夫)的玩法，名稱和美術自己做。規則出處在 tools/BOARD_PROTOCOL.md。

板塊的邊 0..3 = 上右下左；草地看半邊 0..7，從上邊的左半開始順時針。轉 r 次 = 順時針 90° × r。
TILES[字母] = (張數, 四邊, 特徵清單)；特徵 = {k: 種類, p: 接到哪些邊(草地是半邊), at: 放人的位置(0–100)}。
每次放板塊都重新把整張地圖連一遍(最多 72 張，很快)，不用存中間狀態。
"""
from __future__ import annotations

import asyncio
from typing import Any, Optional

from games.board_base import BoardError, BoardGame, keep_seats

NAMES = {'city': '城', 'road': '路', 'abbey': '修道院', 'field': '草地'}
WHO = {'city': '騎士', 'road': '旅人', 'abbey': '修士', 'field': '農夫'}
MEN = 7
STEP = ((0, -1), (1, 0), (0, 1), (-1, 0))
MIRROR = (5, 4, 7, 6, 1, 0, 3, 2)               # 半邊 h 貼著隔壁板塊的哪一個半邊


def _c(p, at, shield=0):
    return {'k': 'city', 'p': p, 'at': at, 's': shield}


def _r(p, at):
    return {'k': 'road', 'p': p, 'at': at}


def _f(p, at, near=()):
    return {'k': 'field', 'p': p, 'at': at, 'c': list(near)}      # c = 這塊草地緊鄰同一張板塊上的哪幾座城


_ABBEY = {'k': 'abbey', 'p': [], 'at': [50, 47]}
TILES: dict[str, tuple[int, str, list[dict[str, Any]]]] = {
    'A': (2, 'FFRF', [_ABBEY, _r([2], [50, 86]), _f([0, 1, 2, 3, 4, 5, 6, 7], [18, 18])]),
    'B': (4, 'FFFF', [_ABBEY, _f([0, 1, 2, 3, 4, 5, 6, 7], [18, 18])]),
    'C': (1, 'CCCC', [_c([0, 1, 2, 3], [50, 50], 1)]),
    'D': (4, 'CRFR', [_c([0], [50, 12]), _r([1, 3], [50, 50]), _f([2, 7], [14, 36], [0]), _f([3, 4, 5, 6], [50, 78])]),
    'E': (5, 'CFFF', [_c([0], [50, 12]), _f([2, 3, 4, 5, 6, 7], [50, 66], [0])]),
    'F': (2, 'FCFC', [_c([1, 3], [50, 50], 1), _f([0, 1], [50, 10], [0]), _f([4, 5], [50, 90], [0])]),
    'G': (1, 'FCFC', [_c([1, 3], [50, 50]), _f([0, 1], [50, 10], [0]), _f([4, 5], [50, 90], [0])]),
    'H': (3, 'FCFC', [_c([1], [88, 50]), _c([3], [12, 50]), _f([0, 1, 4, 5], [50, 50], [0, 1])]),
    'I': (2, 'CCFF', [_c([0], [50, 12]), _c([1], [88, 50]), _f([4, 5, 6, 7], [35, 65], [0, 1])]),
    'J': (3, 'CRRF', [_c([0], [50, 12]), _r([1, 2], [58, 58]), _f([2, 5, 6, 7], [22, 60], [0]), _f([3, 4], [84, 84])]),
    'K': (3, 'CFRR', [_c([0], [50, 12]), _r([2, 3], [42, 58]), _f([2, 3, 4, 7], [78, 60], [0]), _f([5, 6], [16, 84])]),
    'L': (3, 'CRRR', [_c([0], [50, 12]), _r([1], [82, 50]), _r([2], [50, 82]), _r([3], [18, 50]), _f([2, 7], [14, 35], [0]), _f([3, 4], [80, 80]), _f([5, 6], [20, 80])]),
    'M': (2, 'CFFC', [_c([0, 3], [28, 28], 1), _f([2, 3, 4, 5], [70, 70], [0])]),
    'N': (3, 'CFFC', [_c([0, 3], [28, 28]), _f([2, 3, 4, 5], [70, 70], [0])]),
    'O': (2, 'CRRC', [_c([0, 3], [26, 26], 1), _r([1, 2], [61, 61]), _f([2, 5], [88, 30], [0]), _f([3, 4], [86, 86])]),
    'P': (3, 'CRRC', [_c([0, 3], [26, 26]), _r([1, 2], [61, 61]), _f([2, 5], [88, 30], [0]), _f([3, 4], [86, 86])]),
    'Q': (1, 'CCFC', [_c([0, 1, 3], [50, 38], 1), _f([4, 5], [50, 90], [0])]),
    'R': (3, 'CCFC', [_c([0, 1, 3], [50, 38]), _f([4, 5], [50, 90], [0])]),
    'S': (2, 'CCRC', [_c([0, 1, 3], [50, 36], 1), _r([2], [50, 86]), _f([4], [72, 92], [0]), _f([5], [28, 92], [0])]),
    'T': (1, 'CCRC', [_c([0, 1, 3], [50, 36]), _r([2], [50, 86]), _f([4], [72, 92], [0]), _f([5], [28, 92], [0])]),
    'U': (8, 'RFRF', [_r([0, 2], [50, 50]), _f([1, 2, 3, 4], [80, 50]), _f([0, 5, 6, 7], [20, 50])]),
    'V': (9, 'FFRR', [_r([2, 3], [42, 58]), _f([5, 6], [16, 84]), _f([0, 1, 2, 3, 4, 7], [68, 32])]),
    'W': (4, 'FRRR', [_r([1], [82, 50]), _r([2], [50, 82]), _r([3], [18, 50]), _f([0, 1, 2, 7], [50, 20]), _f([3, 4], [80, 80]), _f([5, 6], [20, 80])]),
    'X': (1, 'RRRR', [_r([0], [50, 18]), _r([1], [82, 50]), _r([2], [50, 82]), _r([3], [18, 50]),
                      _f([1, 2], [80, 20]), _f([3, 4], [80, 80]), _f([5, 6], [20, 80]), _f([0, 7], [20, 20])]),
}
START = 'D'


def sides(t: str, r: int) -> str:
    e = TILES[t][1]
    return e[-r:] + e[:-r] if r else e


def _ports() -> dict[tuple[str, int], tuple[dict[int, int], dict[int, int]]]:
    """(板塊, 轉幾次) → (邊 → 城或路的編號, 半邊 → 草地的編號)"""
    out = {}
    for t, (_, _, feats) in TILES.items():
        for r in range(4):
            edge, half = {}, {}
            for i, f in enumerate(feats):
                for p in f['p']:
                    if f['k'] == 'field':
                        half[(p + 2 * r) % 8] = i
                    else:
                        edge[(p + r) % 4] = i
            out[t, r] = edge, half
    return out


PORTS = _ports()
SPIN = {t: 1 if len(set(e)) == 1 and len(TILES[t][2]) <= 2 and t != 'A' else 4 for t, (_, e, _) in TILES.items()}      # 怎麼轉都一樣的不用轉


class CastleGame(BoardGame):
    KEY = 'castle'
    MIN, MAX = 2, 5
    OPTIONS = {'farmer': True, 'time': ('90', '60', '150')}
    seating = classmethod(keep_seats)

    def setup(self):
        s = self.s
        bag = [t for t, (n, *_) in TILES.items() for _ in range(n - (t == START))]
        self.rng.shuffle(bag)
        for p in self.players:
            p.update(score=0, men=MEN, got={'city': 0, 'road': 0, 'abbey': 0, 'field': 0})
        # board = [[x, y, 板塊, 轉幾次, 放在哪個特徵(沒有人是 null), 誰的人, 誰放的], …]
        s.update(board=[[0, 0, START, 0, None, None, None]], bag=bag, tile=None, acts=[], tossed=[], result=None)
        first = self.rng.randrange(len(self.players))
        self.log(f'🎲 {self.name(first)} 先開始')
        self._turn(first)

    def _note(self, seat: int, do: str, **kw):
        acts = self.s['acts']
        acts.append({'id': acts[-1]['id'] + 1 if acts else 1, 'seat': seat, 'do': do, **kw})
        del acts[:-12]

    # ── 地圖 ──
    def grid(self) -> dict[tuple[int, int], list]:
        return {(c[0], c[1]): c for c in self.s['board']}

    @staticmethod
    def fits(grid: dict, x: int, y: int, t: str, r: int) -> bool:
        e, touch = sides(t, r), False
        for d, (dx, dy) in enumerate(STEP):
            c = grid.get((x + dx, y + dy))
            if c:
                touch = True
                if sides(c[2], c[3])[(d + 2) % 4] != e[d]:
                    return False
        return touch and (x, y) not in grid

    @staticmethod
    def regions(grid: dict) -> dict[tuple[int, int, int], dict[str, Any]]:
        """把相連的特徵合成一塊：(x, y, 特徵編號) → 那一塊。同一塊的每個特徵指到同一個 dict。"""
        up: dict[tuple, tuple] = {(x, y, i): (x, y, i) for (x, y), c in grid.items() for i in range(len(TILES[c[2]][2]))}

        def find(a):
            while up[a] != a:
                up[a] = up[up[a]]
                a = up[a]
            return a
        for (x, y), c in grid.items():
            edge, half = PORTS[c[2], c[3]]
            for d in (1, 2):
                n = (x + STEP[d][0], y + STEP[d][1])
                o = grid.get(n)
                if not o:
                    continue
                e2, h2 = PORTS[o[2], o[3]]
                if d in edge:
                    up[find((x, y, edge[d]))] = find((*n, e2[(d + 2) % 4]))
                for h in (2 * d, 2 * d + 1):
                    if h in half:
                        up[find((x, y, half[h]))] = find((*n, h2[MIRROR[h]]))
        out: dict[tuple, dict[str, Any]] = {}
        for a in up:
            x, y, i = a
            c = grid[x, y]
            f, root = TILES[c[2]][2][i], find(a)
            g = out.get(root)
            if g is None:
                g = out[root] = {'k': f['k'], 'id': root, 'cells': set(), 'open': 0, 'shield': 0, 'men': {}, 'at': [], 'cities': set()}
            g['cells'].add((x, y))
            g['shield'] += f.get('s', 0)
            if c[4] == i:
                g['men'][c[5]] = g['men'].get(c[5], 0) + 1
                g['at'].append((x, y))
            if f['k'] == 'abbey':
                g['open'] = 8 - sum((x + dx, y + dy) in grid for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)
            elif f['k'] == 'field':
                g['cities'] |= {find((x, y, j)) for j in f['c']}
            else:
                g['open'] += sum((x + STEP[(p + c[3]) % 4][0], y + STEP[(p + c[3]) % 4][1]) not in grid for p in f['p'])
        return {a: out[find(a)] for a in up}

    def _regs(self, grid: dict) -> dict:
        """目前地圖的 regions；地圖和派出去的人都沒變就用上次算好的。"""
        key = len(grid), tuple(p['men'] for p in self.players)
        if getattr(self, '_last', (None,))[0] != key:
            self._last = key, self.regions(grid)
        return self._last[1]

    @staticmethod
    def _uniq(reg: dict) -> list[dict]:
        return list({id(g): g for g in reg.values()}.values())

    def value(self, g: dict, reg: dict, final: bool = False) -> int:
        """這一塊值幾分：完成的、或遊戲結束時沒完成的。"""
        n = len(g['cells'])
        if g['k'] == 'field':
            return 3 * sum(reg[c]['open'] == 0 for c in g['cities'])
        if g['k'] == 'abbey':
            return 9 - g['open']
        if g['k'] == 'road':
            return n
        return (n + g['shield']) * (1 if final and g['open'] else 2)

    @staticmethod
    def leaders(g: dict) -> list[int]:
        top = max(g['men'].values(), default=0)
        return sorted(i for i, n in g['men'].items() if n == top) if top else []

    def moves(self) -> dict[tuple[int, int, int], list[int]]:
        """現在這張可以放哪裡：(x, y, 轉幾次) → 可以放人的特徵。"""
        s, grid = self.s, self.grid()
        key = (self.step_seq, s['tile'], len(grid))
        if getattr(self, '_memo', (None,))[0] == key:
            return self._memo[1]
        reg, out = self._regs(grid), {}
        t = s['tile']
        for x, y in sorted({(x + dx, y + dy) for x, y in grid for dx, dy in STEP} - set(grid)):
            for r in range(SPIN[t]):
                if self.fits(grid, x, y, t, r):
                    taken = self._taken(grid, reg, x, y, t, r)
                    out[x, y, r] = [i for i, f in enumerate(TILES[t][2]) if i not in taken and (f['k'] != 'field' or s['options']['farmer'])]
        self._memo = (key, out)
        return out

    def _joined(self, grid: dict, reg: dict, x: int, y: int, t: str, r: int) -> list[tuple[list[int], dict[int, dict]]]:
        """放下去之後連在一起的特徵：[(新板塊上的哪幾個, 接到的舊區塊)]。兩個特徵可能繞過同一塊舊的地連成一塊。"""
        groups: list[tuple[list[int], dict[int, dict]]] = []
        for i in range(len(TILES[t][2])):
            ids, old = [i], {id(reg[n]): reg[n] for n in self._links(grid, x, y, t, r, i)}
            for g in [g for g in groups if set(g[1]) & set(old)]:
                groups.remove(g)
                ids, old = ids + g[0], {**old, **g[1]}
            groups.append((ids, old))
        return groups

    def _taken(self, grid: dict, reg: dict, x: int, y: int, t: str, r: int) -> set[int]:
        """已經有人、不能再派人的特徵。"""
        return {i for ids, old in self._joined(grid, reg, x, y, t, r) if any(g['men'] for g in old.values()) for i in ids}

    @staticmethod
    def _links(grid: dict, x: int, y: int, t: str, r: int, i: int) -> list[tuple[int, int, int]]:
        """新板塊的特徵 i 會接到隔壁的哪些特徵。"""
        f, out = TILES[t][2][i], []
        for p in f['p']:
            if f['k'] == 'field':
                h = (p + 2 * r) % 8
                d = h // 2
            else:
                d = (p + r) % 4
            n = (x + STEP[d][0], y + STEP[d][1])
            c = grid.get(n)
            if c:
                edge, half = PORTS[c[2], c[3]]
                out.append((*n, half[MIRROR[h]] if f['k'] == 'field' else edge[(d + 2) % 4]))
        return out

    # ── 回合 ──
    def _turn(self, seat: int):
        s = self.s
        while s['bag']:
            s['tile'] = s['bag'].pop()
            if self.moves():
                self.set_pending('place', [seat], int(s['options']['time']))
                return
            s['tossed'].append(s['tile'])                       # 哪裡都放不下：移出遊戲，重抽一張
            self._memo = (None,)
            self.log('🗑️ 抽到的板塊放不下，換一張')
        s['tile'] = None
        self._final()

    def do_place(self, seat: int, a: dict):
        s, p = self.s, self.players[seat]
        x, y, r, m = (a.get(k) for k in ('x', 'y', 'r', 'man'))
        if any(type(v) is not int for v in (x, y, r)) or not (m is None or type(m) is int):
            raise BoardError('動作格式錯誤')
        t = s['tile']
        r = r % SPIN[t] if 0 <= r < 4 else r
        free = self.moves().get((x, y, r))
        if free is None:
            raise BoardError('這裡放不下，邊邊的城、路、草地都要接得起來')
        if m is not None:
            if not p['men']:
                raise BoardError('你的人都派出去了')
            if m not in free:
                real = 0 <= m < len(TILES[t][2])
                raise BoardError('這一局沒有農夫' if real and TILES[t][2][m]['k'] == 'field' and not s['options']['farmer'] else '這塊已經有人了' if real else '不能放在這裡')
            p['men'] -= 1
        s['board'].append([x, y, t, r, m, seat if m is not None else None, seat])
        self._note(seat, 'place', x=x, y=y, man=m)
        self.log(f'{p["name"]} 放了一張板塊' + (f'，派出{WHO[TILES[t][2][m]["k"]]}' if m is not None else ''))
        self._settle(x, y)
        s['tile'] = None
        self._turn((seat + 1) % len(self.players))

    def _settle(self, x: int, y: int):
        """放下板塊之後，算剛完成的城、路、修道院。"""
        grid = self.grid()
        reg = self._regs(grid)
        for g in self._uniq(reg):
            if g['k'] == 'field' or g['open'] or not g['men']:
                continue
            self._pay(g, self.value(g, reg))
            for at in g['at']:
                c = grid[at]
                self.players[c[5]]['men'] += 1
                c[4] = c[5] = None

    def _pay(self, g: dict, pts: int, final: bool = False):
        who = self.leaders(g)
        for i in who:
            self.players[i]['score'] += pts
            self.players[i]['got'][g['k']] += pts
        if final:
            return
        self._note(who[0], 'score', k=g['k'], pts=pts, seats=who, cells=sorted(map(list, g['cells'])))
        self.log(f'✅ {"、".join(self.name(i) for i in who)} 完成{NAMES[g["k"]]}，+{pts} 分')

    def _final(self):
        """遊戲結束：沒完成的和草地。"""
        reg, rows = self.regions(self.grid()), [[] for _ in self.players]
        base = [p['score'] for p in self.players]
        for g in self._uniq(reg):
            if g['men']:
                pts = self.value(g, reg, True)
                self._pay(g, pts, True)
                for i in self.leaders(g):
                    rows[i].append([g['k'], pts, len(g['cells'])])
        self.s['result'] = {'rows': [{'seat': i, 'base': base[i], 'end': sorted(rows[i], key=lambda r: -r[1]), 'got': p['got'], 'total': p['score']} for i, p in enumerate(self.players)]}
        top = max(p['score'] for p in self.players)
        wins = [i for i, p in enumerate(self.players) if p['score'] == top]
        self.finish(wins, f'{"、".join(self.name(i) for i in wins)} 以 {top} 分獲勝')

    # ── 視角 ──
    def view(self, uid: int) -> dict[str, Any]:
        s, me, w = self.s, self.seat_of(uid), self.pending
        mine = bool(w and me in w['seats'])
        spots: dict[str, dict[str, list[int]]] = {}
        if w:
            for (x, y, r), free in self.moves().items():
                spots.setdefault(f'{x},{y}', {})[str(r)] = free if mine and self.players[me]['men'] else []
        return {
            'key': self.KEY, 'phase': self.phase, 'step_seq': self.step_seq, 'me': me, 'options': s['options'],
            'players': [{'uid': str(p['uid']), 'name': p['name'], 'seat': i, 'bot': self.is_bot(i), 'score': p['score'], 'men': p['men'],
                         'active': bool(w and i in w['seats'])} for i, p in enumerate(self.players)],
            'board': s['board'], 'tile': s['tile'], 'spin': SPIN[s['tile']] if s['tile'] else 1, 'left': len(s['bag']), 'spots': spots, 'acts': s['acts'],
            'pending': {'kind': w['kind'], 'seats': w['seats'], 'mine': mine} if w else None,
            'event': s['event'], 'winners': s['winners'], 'win_text': s['win_text'], 'result': s['result'], 'logs': s['logs'][-40:],
        }

    # ── 電腦 ──
    def bot_wait(self) -> float:
        return 1.6

    async def think(self, seat: int) -> dict[str, Any]:
        return await asyncio.to_thread(self.bot_action, seat)

    def _hope(self, k: str, size: int, shield: int, opened: int, left: int) -> float:
        """一塊還沒完成的東西，期望值大概幾分。"""
        if k == 'abbey':
            now, full, chance = 9 - opened, 9, max(0.0, 1 - 0.09 * opened)
        elif k == 'road':
            now, full, chance = size, size + 1, max(0.0, 0.85 - 0.12 * (opened - 1))
        else:
            now, full, chance = size + shield, 2 * (size + shield + 1), max(0.05, 0.75 - 0.2 * (opened - 1))
        chance *= min(1.0, left / (6 * len(self.players)))
        return now + (full - now) * chance

    def ranked(self, seat: int) -> list[tuple]:
        """每種放法(含派誰出去)大概多好：[(分數, x, y, 轉幾次, 放人的特徵)]，好的在前面。"""
        s, grid, left = self.s, self.grid(), len(self.s['bag'])
        reg, t, me = self._regs(grid), s['tile'], self.players[seat]
        feats = TILES[t][2]
        rivals = 0.9 if len(self.players) == 2 else 0.5
        cost = 0 if me['men'] > left else (0, 5.5, 3.8, 2.8, 2.0, 1.5, 1.2, 1.0)[me['men']]
        rest = left / 71

        def gain(men, pts):                                     # 這塊的分數對我有多好
            top = max(men.values(), default=0)
            who = [i for i, n in men.items() if n == top] if top else []
            return (pts if seat in who else 0) - rivals * pts * any(i != seat for i in who)

        def now(g):
            return gain(g['men'], self._hope(g['k'], len(g['cells']), g['shield'], g['open'], left))
        rows = []
        for (x, y, r), free in self.moves().items():
            links = {i: {id(reg[n]): reg[n] for n in self._links(grid, x, y, t, r, i)} for i in range(len(feats))}
            groups = [g for g in self._joined(grid, reg, x, y, t, r) if feats[g[0][0]]['k'] in ('city', 'road')]
            total, plan = 0.15 * sum((x + dx, y + dy) in grid for dx in (-1, 0, 1) for dy in (-1, 0, 1)), []
            for ids, old in groups:
                k = feats[ids[0]]['k']
                size = 1 + len(set().union(*(g['cells'] for g in old.values())))
                shield = sum(feats[i]['s'] for i in ids if k == 'city') + sum(g['shield'] for g in old.values())
                ports = sum(len(feats[i]['p']) for i in ids)
                joined = sum(len(self._links(grid, x, y, t, r, i)) for i in ids)
                opened = sum(g['open'] for g in old.values()) + ports - 2 * joined
                men: dict[int, int] = {}
                for g in old.values():
                    for i, n in g['men'].items():
                        men[i] = men.get(i, 0) + n
                pts = (size + shield) * 2 if k == 'city' else size
                worth = pts if not opened else self._hope(k, size, shield, opened, left)
                total += gain(men, worth) - sum(map(now, old.values()))
                if not opened:
                    total += men.get(seat, 0) * 1.5             # 人可以收回來
                if not men:
                    plan += [(worth - (0 if not opened else cost), i) for i in ids if i in free]
            for dx in (-1, 0, 1):                               # 幫旁邊的修道院補一格
                for dy in (-1, 0, 1):
                    c = grid.get((x + dx, y + dy))
                    if c and c[4] is not None and TILES[c[2]][2][c[4]]['k'] == 'abbey':
                        total += 1.3 if c[5] == seat else -rivals
            for i in free:
                f = feats[i]
                if f['k'] == 'abbey':
                    near = sum((x + dx, y + dy) in grid for dx in (-1, 0, 1) for dy in (-1, 0, 1))
                    plan.append((self._hope('abbey', 1, 0, 8 - near, left) - cost, i))
                elif f['k'] == 'field':                         # 農夫收不回來：城多、或快結束才值得
                    cities = set().union(*(g['cities'] for g in links[i].values()))
                    done = sum(reg[c]['open'] == 0 for c in cities)
                    plan.append((3 * done + (len(cities) - done + len(f['c'])) * 1.1 * min(1, rest * 2) - 2.2 * cost * min(1, rest * 2) - 3 * rest, i))
            luck = total + self.rng.random() * 0.3
            rows += [(luck, x, y, r, None)] + [(luck + v, x, y, r, i) for v, i in plan if me['men']]
        return sorted(rows, key=lambda x: -x[0])

    def bot_action(self, seat: int) -> dict[str, Any]:
        _, x, y, r, m = self.ranked(seat)[0]
        return {'x': x, 'y': y, 'r': r, 'man': m}

    default_action = bot_action
