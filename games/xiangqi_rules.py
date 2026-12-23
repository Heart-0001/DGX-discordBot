"""象棋盤面：規則判定(games/duel.py)和電腦(games/duel_ai.py)共用。

內部是 14×13 的一維陣列(外圈兩層 OFF)，格子 = (列+2)*13 + 行+2；對外的格號 0..89 是紅方視角由左上往右往下數
(第 0 列 = 黑方底線、第 9 列 = 紅方底線)。棋子代碼：紅 1..7 = K A E H R C P(帥仕相傌俥炮兵)，黑 = 紅 + 8。
走法 = (起, 迄, 0)。side：0 紅、1 黑。
"""
from __future__ import annotations

import random
from typing import Optional

EMPTY, OFF = 0, 8
K, A, E, H, R, C, P = range(1, 8)
CHARS = '.KAEHRCP kaehrcp'
CODE = {c: i for i, c in enumerate(CHARS) if c != ' '}
NAMES = '　帥仕相傌俥炮兵　將士象馬車包卒'
W = 13
SQ = [(r + 2) * W + c + 2 for r in range(10) for c in range(9)]
START = ('rheakaehr' + '.........' + '.c.....c.' + 'p.p.p.p.p' + '.........'
         + '.........' + 'P.P.P.P.P' + '.C.....C.' + '.........' + 'RHEAKAEHR')
HAN = '零一二三四五六七八九'

ORTH, DIAG = (-W, -1, 1, W), (-W - 1, -W + 1, W - 1, W + 1)
HORSE = tuple((leg, leg + side) for leg, sides in ((-W, DIAG[:2]), (W, DIAG[2:]), (-1, (DIAG[0], DIAG[2])), (1, (DIAG[1], DIAG[3])))
              for side in sides)                      # (馬腿, 落點)
FOE = tuple(tuple(9 <= q <= 15 if side == 0 else 1 <= q <= 7 for q in range(16)) for side in (0, 1))
_rc = {s: divmod(i, 9) for i, s in enumerate(SQ)}
PALACE = tuple(frozenset(s for s, (r, c) in _rc.items() if 3 <= c <= 5 and lo <= r <= lo + 2) for lo in (7, 0))
HOME = tuple(frozenset(s for s, (r, _) in _rc.items() if (r >= 5) == (side == 0)) for side in (0, 1))      # 自己這半邊

_z = random.Random(20261223)
Z = [[_z.getrandbits(64) for _ in range(14 * W)] for _ in range(16)]
Z_TURN = _z.getrandbits(64)


def _tables() -> list[list[int]]:
    """每種棋子在每一格的分數(含子力)；紅正黑負。"""
    t = [[0] * (14 * W) for _ in range(16)]
    for i, s in enumerate(SQ):
        r, c = divmod(i, 9)
        up, off = 9 - r, abs(c - 4)              # up：離自己底線幾步；off：離中線幾行
        if up <= 4:
            pawn = 90 + (22 if off == 0 else 8 if off == 2 else 0) + (8 if up == 4 else 0)
        else:
            pawn = 130 if up == 9 else 190 + 12 * (4 - off) + (10 * (up - 5))
        v = {
            K: 20 - 12 * up - (0 if off == 0 else 6), A: 200 + (6 if up == 1 else 0), E: 205 + (12 if off == 0 else 0),
            H: 400 + 6 * min(up, 7) - 7 * off - (16 if up == 0 else 0) - (14 if off == 4 else 0),
            R: 900 + (14 if off in (0, 1) else 8 if off == 3 else 0) + (12 if up in (5, 6, 8) else 0) - (10 if up == 0 and off == 4 else 0),
            C: 450 + (16 if off == 0 else 6 if off == 1 else 0) + (8 if up in (2, 9) else 0), P: pawn,
        }
        for k, x in v.items():
            t[k][s] = x
            t[k + 8][SQ[(9 - r) * 9 + c]] = -x
    return t


T = _tables()
VALUE = (0, 20000, 200, 200, 400, 900, 450, 150, 0, 20000, 200, 200, 400, 900, 450, 150)      # 排吃子順序用


class Xiangqi:
    KEY = 'xiangqi'
    N_SQ = 90
    START = START
    STUCK_LOSES = True           # 沒有合法走法 = 輸(困斃)

    def __init__(self, cells: str = START, turn: int = 0):
        self.b = [OFF] * (14 * W)
        self.king = [0, 0]
        for s, ch in zip(SQ, cells):
            self.b[s] = CODE[ch]
            if ch in 'Kk':
                self.king[ch == 'k'] = s
        self.turn, self.half = turn, 0
        self.stack: list[tuple] = []
        self.moves_played: list[tuple] = []
        self.checks: list[bool] = []             # 每一步有沒有將軍(判斷長將)
        self.prepare()
        self.reps = [self.rep_key()]

    @classmethod
    def from_fen(cls, fen: str) -> 'Xiangqi':
        """通用 FEN：馬 N/H、象 B/E 都收。"""
        board, turn = fen.split()[:2]
        table = str.maketrans('NnBb', 'HhEe')
        cells = ''.join('.' * int(c) if c.isdigit() else c.translate(table) for c in board if c != '/')
        return cls(cells, int(turn == 'b'))

    def prepare(self):
        self.score = sum(T[self.b[s]][s] for s in SQ if self.b[s])
        self.key = Z_TURN if self.turn else 0
        for s in SQ:
            if self.b[s]:
                self.key ^= Z[self.b[s]][s]

    # ── 攻擊與走法 ──
    def exposed(self, side: int) -> bool:
        """這一方的將帥有沒有被攻擊(含將帥對臉)。"""
        b, s, base = self.b, self.king[side], 0 if side else 8
        rook, cannon, king, horse, pawn = base | R, base | C, base | K, base | H, base | P
        if b[s - 1] == pawn or b[s + 1] == pawn or b[s + (W if side else -W)] == pawn:
            return True
        for d in DIAG:                           # 馬腿在將帥的斜角
            if not b[s + d]:
                v = -W if d < 0 else W
                if b[s + d + v] == horse or b[s + d + d - v] == horse:
                    return True
        for o in ORTH:
            t = s + o
            while not b[t]:
                t += o
            q = b[t]
            if q == OFF:
                continue
            if q == rook or (q == king and (o == W or o == -W)):
                return True
            t += o
            while not b[t]:
                t += o
            if b[t] == cannon:
                return True
        return False

    def in_check(self) -> bool:
        return self.exposed(self.turn)

    def pseudo(self, caps: bool = False) -> list[tuple]:
        """不管自己的將帥會不會被將的所有走法；caps = 只要吃子。"""
        b, side, out = self.b, self.turn, []
        foe, add = FOE[side], out.append
        for f in SQ:
            p = b[f]
            if not p or p >> 3 != side:
                continue
            k = p & 7
            if k == R:
                for o in ORTH:
                    t = f + o
                    while not b[t]:
                        if not caps:
                            add((f, t, 0))
                        t += o
                    if foe[b[t]]:
                        add((f, t, 0))
            elif k == C:
                for o in ORTH:
                    t = f + o
                    while not b[t]:
                        if not caps:
                            add((f, t, 0))
                        t += o
                    if b[t] != OFF:
                        t += o
                        while not b[t]:
                            t += o
                        if foe[b[t]]:
                            add((f, t, 0))
            elif k == H:
                for leg, d in HORSE:
                    if not b[f + leg]:
                        q = b[f + d]
                        if foe[q] or (not q and not caps):
                            add((f, f + d, 0))
            elif k == P:
                fwd = W if side else -W
                for o in (fwd,) if f in HOME[side] else (fwd, -1, 1):
                    q = b[f + o]
                    if foe[q] or (not q and not caps):
                        add((f, f + o, 0))
            elif k == E:
                for o in DIAG:
                    t = f + o + o
                    if not b[f + o] and t in HOME[side]:
                        q = b[t]
                        if foe[q] or (not q and not caps):
                            add((f, t, 0))
            else:
                for o in DIAG if k == A else ORTH:
                    t = f + o
                    if t in PALACE[side]:
                        q = b[t]
                        if foe[q] or (not q and not caps):
                            add((f, t, 0))
        return out

    def legal(self) -> list[tuple]:
        out = []
        for m in self.pseudo():
            if self.try_push(m):
                self.pop()
                out.append(m)
        return out

    # ── 走 / 退 ──
    def push(self, m: tuple):
        f, t, _ = m
        b = self.b
        p, cap = b[f], b[t]
        self.stack.append((m, cap, self.half, self.score, self.key))
        self.score += T[p][t] - T[p][f] - T[cap][t]
        self.key ^= Z_TURN ^ Z[p][f] ^ Z[p][t]
        if cap:
            self.key ^= Z[cap][t]
            self.half = 0
        else:
            self.half += 1
        b[f], b[t] = EMPTY, p
        if p & 7 == K:
            self.king[self.turn] = t
        self.turn = 1 - self.turn

    def pop(self):
        (f, t, _), cap, self.half, self.score, self.key = self.stack.pop()
        b = self.b
        p = b[t]
        b[f], b[t] = p, cap
        self.turn = 1 - self.turn
        if p & 7 == K:
            self.king[self.turn] = f

    def try_push(self, m: tuple) -> bool:
        """走下去；會讓自己的將帥被吃就退回來，回傳 False。"""
        side = self.turn
        self.push(m)
        if self.exposed(side):
            self.pop()
            return False
        return True

    def push_null(self):
        self.stack.append((None, 0, self.half, self.score, self.key))
        self.key ^= Z_TURN
        self.turn = 1 - self.turn

    def pop_null(self):
        _, _, self.half, self.score, self.key = self.stack.pop()
        self.turn = 1 - self.turn

    def has_big(self) -> bool:
        """輪到的一方還有沒有車馬炮(沒有的話不能用空步剪枝)。"""
        lo = self.turn << 3
        return any(lo | H <= self.b[s] <= lo | C for s in SQ)

    # ── 對外：格號 0..89 ──
    @staticmethod
    def out(m: tuple) -> dict:
        return {'f': SQ.index(m[0]), 't': SQ.index(m[1])}

    @staticmethod
    def parse(f, t, p=None) -> Optional[tuple]:
        if not (isinstance(f, int) and isinstance(t, int) and 0 <= f < 90 and 0 <= t < 90):
            return None
        return SQ[f], SQ[t], 0

    def cells(self) -> str:
        return ''.join(CHARS[self.b[s]] for s in SQ)

    def edits(self, m: tuple) -> list[list]:
        """這一步讓哪些格子變成什麼(前端回放用)。要在走之前呼叫。"""
        return [[SQ.index(m[0]), '.'], [SQ.index(m[1]), CHARS[self.b[m[0]]]]]

    def captured(self, m: tuple) -> str:
        q = self.b[m[1]]
        return CHARS[q] if q else ''

    def notation(self, m: tuple) -> str:
        """中文記譜：紅方用國字、黑方用阿拉伯數字，例如 炮二平五、馬8進7、前俥進三。要在走之前呼叫。"""
        side, p = self.turn, self.b[m[0]]
        k = p & 7
        (r1, c1), (r2, c2) = _rc[m[0]], _rc[m[1]]
        num = (lambda n: HAN[n]) if side == 0 else str
        file = (lambda c: 9 - c) if side == 0 else (lambda c: c + 1)

        def ahead(s):                            # 越前面的排越前
            r = _rc[s][0]
            return r if side == 0 else -r
        head = NAMES[p] + num(file(c1))
        if k not in (K, A, E):                   # 仕相同一直線不用分前後：能進的一定在後、能退的一定在前
            mates = [s for s in SQ if self.b[s] == p]
            column = sorted((s for s in mates if _rc[s][1] == c1), key=ahead)
            if len(column) > 1:
                i = column.index(m[0])
                crowded = {_rc[s][1] for s in mates if sum(_rc[x][1] == _rc[s][1] for x in mates) > 1}
                if len(crowded) > 1:             # 兩條直線都有疊兵：從右到左、從前到後編號
                    order = sorted((s for s in mates if _rc[s][1] in crowded), key=lambda s: (file(_rc[s][1]), ahead(s)))
                    head = num(order.index(m[0]) + 1) + NAMES[p]
                elif len(column) == 2:
                    head = '前後'[i] + NAMES[p]
                elif len(column) == 3:
                    head = '前中後'[i] + NAMES[p]
                else:
                    head = num(i + 1) + NAMES[p]
        if r1 == r2:
            return f'{head}平{num(file(c2))}'
        fwd = (r2 < r1) == (side == 0)
        step = num(file(c2)) if c1 != c2 else num(abs(r1 - r2))
        return f'{head}{"進" if fwd else "退"}{step}'

    # ── 真的下一步(留下重複局面和將軍的紀錄) ──
    def rep_key(self) -> str:
        return f'{self.cells()}{self.turn}'

    def play(self, m: tuple):
        self.push(m)
        self.moves_played.append(m)
        self.checks.append(self.in_check())
        self.reps.append(self.rep_key())

    def unplay(self):
        self.pop()
        self.moves_played.pop()
        self.checks.pop()
        self.reps.pop()

    def bare(self, side: int) -> bool:
        """沒有能過河的子(車馬炮兵)，不可能將死對方。"""
        lo = side << 3
        return not any(lo | H <= self.b[s] <= lo | P for s in SQ)

    def outcome(self) -> Optional[tuple[Optional[int], str]]:
        """play() 之後看結束了沒：(贏的一方或 None, 原因)。"""
        if not self.legal():
            return 1 - self.turn, '將死' if self.in_check() else '困斃（無子可動）'
        if self.bare(0) and self.bare(1):
            return None, '雙方都沒有進攻的子'
        now = self.reps[-1]
        if self.reps.count(now) >= 3:
            first = [i for i, x in enumerate(self.reps) if x == now][-3]
            loop = self.checks[first:]           # 這幾次重複之間的每一步
            mover = 1 - self.turn                # 剛走完的一方
            last, other = loop[::-1][::2], loop[::-1][1::2]
            if all(last) != all(other):
                loser = mover if all(last) else self.turn
                return 1 - loser, '長將判負'
            return None, '同一個局面出現三次'
        if self.half >= 120:
            return None, '60 回合沒有吃子'
        return None
