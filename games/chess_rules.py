"""西洋棋盤面：規則判定(games/duel.py)和電腦(games/duel_ai.py)共用。

內部是 12×10 的一維陣列(外圈 OFF)，格子 = 21 + 列*10 + 行；對外的格號 0..63 是白方視角由左上(a8)往右往下數。
棋子代碼：白 1..6 = P N B R Q K，黑 = 白 + 8。走法 = (起, 迄, 升變成什麼；0 = 不是升變)。side：0 白、1 黑。
"""
from __future__ import annotations

import random
from typing import Optional

EMPTY, OFF = 0, 7
P, N, B, R, Q, K = range(1, 7)
CHARS = '.PNBRQK  pnbrqk'
CODE = {c: i for i, c in enumerate(CHARS) if c != ' '}
SQ = [21 + r * 10 + c for r in range(8) for c in range(8)]
START = 'rnbqkbnr' + 'pppppppp' + '.' * 32 + 'PPPPPPPP' + 'RNBQKBNR'

DIAG, ORTH = (-11, -9, 9, 11), (-10, -1, 1, 10)
AROUND = DIAG + ORTH
LEAP = (-21, -19, -12, -8, 8, 12, 19, 21)
RAYS = {B: DIAG, R: ORTH, Q: AROUND}
FOE = tuple(tuple(9 <= q <= 14 if side == 0 else 1 <= q <= 6 for q in range(15)) for side in (0, 1))
A8, E8, H8, A1, E1, H1 = 21, 25, 28, 91, 95, 98
# 王車易位權：1 白短 2 白長 4 黑短 8 黑長；動到(或被吃掉)王、車的原位就失去
KEEP = {A1: ~2, H1: ~1, E1: ~3, A8: ~8, H8: ~4, E8: ~12}

_z = random.Random(20261222)
Z = [[_z.getrandbits(64) for _ in range(120)] for _ in range(15)]
Z_TURN = _z.getrandbits(64)
Z_CASTLE = [_z.getrandbits(64) for _ in range(16)]
Z_EP = [_z.getrandbits(64) for _ in range(120)]


def _tables(end: bool) -> list[list[int]]:
    """每種棋子在每一格的分數(含子力)；白正黑負。end = 殘局：國王往中間走、兵往前衝。"""
    t = [[0] * 120 for _ in range(15)]
    adv = [0, 4, 10, 22, 45, 80, 130, 0] if end else [0, 0, 3, 10, 20, 42, 85, 0]
    for r in range(8):
        for c in range(8):
            up, mid = 7 - r, abs(c - 3.5) + abs(r - 3.5)      # up：離自己底線幾步；mid：1(正中央)..7(角落)
            center = c in (3, 4)
            king = 28 - 9 * mid if end else (26 if c in (1, 2, 6) else 6 if c in (0, 7) else 0) - 28 * min(up, 3)
            v = {
                P: 100 + adv[up] + (0 if end or not center else {1: -14, 2: 6, 3: 16, 4: 12}.get(up, 0)),
                N: 320 + 26 - 9 * mid, B: 332 + 14 - 4 * mid - (8 if up == 0 else 0),
                R: 500 + (18 if up == 6 else 0) + (5 if center else 0), Q: 905 - 2 * mid - (0 if up < 3 or end else 6), K: king,
            }
            for k, x in v.items():
                t[k][21 + r * 10 + c] = round(x)
                t[k + 8][21 + (7 - r) * 10 + c] = -round(x)
    return t


MID, END = _tables(False), _tables(True)
VALUE = (0, 100, 320, 330, 500, 900, 20000, 0, 0, 100, 320, 330, 500, 900, 20000)      # 排吃子順序用


class Chess:
    KEY = 'chess'
    N_SQ = 64
    START = START
    STUCK_LOSES = False          # 沒有合法走法又沒被將軍 = 和局

    def __init__(self, cells: str = START, turn: int = 0, castle: int = 15, ep: int = 0, half: int = 0):
        self.b = [OFF] * 120
        self.king = [0, 0]
        for s, ch in zip(SQ, cells):
            self.b[s] = CODE[ch]
            if ch in 'Kk':
                self.king[ch == 'k'] = s
        self.turn, self.castle, self.ep, self.half = turn, castle, ep, half
        self.stack: list[tuple] = []
        self.moves_played: list[tuple] = []
        self.T = MID
        self._reset_sums()
        self.reps = [self.rep_key()]

    @classmethod
    def from_fen(cls, fen: str) -> 'Chess':
        x = fen.split()
        board, turn, castle, ep, half = (x + ['w', '-', '-', '0'][len(x) - 1:])[:5]
        cells = ''.join('.' * int(c) if c.isdigit() else c for c in board if c != '/')
        e = 0 if ep == '-' else 21 + (8 - int(ep[1])) * 10 + 'abcdefgh'.index(ep[0])
        return cls(cells, int(turn == 'b'), sum(1 << 'KQkq'.index(c) for c in castle if c != '-'), e, int(half))

    def _reset_sums(self):
        self.score = sum(self.T[self.b[s]][s] for s in SQ if self.b[s])
        k = Z_CASTLE[self.castle] ^ (Z_TURN if self.turn else 0) ^ (Z_EP[self.ep] if self.ep else 0)
        for s in SQ:
            if self.b[s]:
                k ^= Z[self.b[s]][s]
        self.key = k

    def prepare(self):
        """電腦開始想之前：依剩餘子力選中局 / 殘局的位置分。"""
        big = sum(VALUE[self.b[s]] for s in SQ if self.b[s] & 7 in (N, B, R, Q))
        self.T = END if big <= 2600 else MID
        self._reset_sums()

    # ── 攻擊與走法 ──
    def attacked(self, s: int, by: int) -> bool:
        b, base = self.b, by << 3
        d = -10 if by else 10
        if b[s + d - 1] == base | P or b[s + d + 1] == base | P:
            return True
        x = base | N
        for o in LEAP:
            if b[s + o] == x:
                return True
        x = base | K
        for o in AROUND:
            if b[s + o] == x:
                return True
        x, q = base | R, base | Q
        for o in ORTH:
            t = s + o
            while not b[t]:
                t += o
            if b[t] == x or b[t] == q:
                return True
        x = base | B
        for o in DIAG:
            t = s + o
            while not b[t]:
                t += o
            if b[t] == x or b[t] == q:
                return True
        return False

    def in_check(self) -> bool:
        return self.attacked(self.king[self.turn], 1 - self.turn)

    def pseudo(self, caps: bool = False) -> list[tuple]:
        """不管自己的王會不會被將的所有走法；caps = 只要吃子和升變。"""
        b, side, out = self.b, self.turn, []
        foe, add = FOE[side], out.append
        up, home, last = (-10, 8, 2) if side == 0 else (10, 3, 9)       # 列號(含外圈)：第二排、底線
        for f in SQ:
            p = b[f]
            if not p or p >> 3 != side:
                continue
            k = p & 7
            if k == P:
                t = f + up
                promo = t // 10 == last
                if not b[t]:
                    if promo:
                        out += [(f, t, Q), (f, t, N), (f, t, R), (f, t, B)]
                    elif not caps:
                        add((f, t, 0))
                        if f // 10 == home and not b[t + up]:
                            add((f, t + up, 0))
                for t in (f + up - 1, f + up + 1):
                    if foe[b[t]]:
                        if promo:
                            out += [(f, t, Q), (f, t, N), (f, t, R), (f, t, B)]
                        else:
                            add((f, t, 0))
                    elif t == self.ep and t:
                        add((f, t, 0))
            elif k == N or k == K:
                for o in LEAP if k == N else AROUND:
                    q = b[f + o]
                    if foe[q] or (not q and not caps):
                        add((f, f + o, 0))
                if k == K and not caps and self.castle & (12 if side else 3):
                    self._castling(f, out)
            else:
                for o in RAYS[k]:
                    t = f + o
                    while not b[t]:
                        if not caps:
                            add((f, t, 0))
                        t += o
                    if foe[b[t]]:
                        add((f, t, 0))
        return out

    def _castling(self, f: int, out: list):
        b, foe = self.b, 1 - self.turn
        short, long = (4, 8) if self.turn else (1, 2)
        if self.attacked(f, foe):
            return
        if self.castle & short and not b[f + 1] and not b[f + 2] and not self.attacked(f + 1, foe):
            out.append((f, f + 2, 0))
        if self.castle & long and not b[f - 1] and not b[f - 2] and not b[f - 3] and not self.attacked(f - 1, foe):
            out.append((f, f - 2, 0))

    def legal(self) -> list[tuple]:
        out = []
        for m in self.pseudo():
            if self.try_push(m):
                self.pop()
                out.append(m)
        return out

    # ── 走 / 退 ──
    def push(self, m: tuple):
        f, t, promo = m
        b, side, T = self.b, self.turn, self.T
        p, cap = b[f], b[t]
        self.stack.append((m, p, cap, self.castle, self.ep, self.half, self.score, self.key))
        key, score = self.key ^ Z_TURN ^ Z[p][f], self.score - T[p][f]
        if self.ep:
            key ^= Z_EP[self.ep]
        if cap:
            key ^= Z[cap][t]
            score -= T[cap][t]
        put = p
        k, ep = p & 7, 0
        self.half = 0 if cap or k == P else self.half + 1
        if k == P:
            if promo:
                put = promo | side << 3
            elif t == self.ep:
                s = t + (-10 if side else 10)
                key ^= Z[b[s]][s]
                score -= T[b[s]][s]
                b[s] = EMPTY
            elif abs(t - f) == 20 and (b[t - 1] == (p ^ 8) or b[t + 1] == (p ^ 8)):
                ep = (f + t) // 2                       # 旁邊真的有對方的兵才算有「吃過路兵」
        elif k == K:
            self.king[side] = t
            if abs(t - f) == 2:
                a, z = (t + 1, t - 1) if t > f else (t - 2, t + 1)
                rook = b[a]
                b[a], b[z] = EMPTY, rook
                key ^= Z[rook][a] ^ Z[rook][z]
                score += T[rook][z] - T[rook][a]
        b[f], b[t] = EMPTY, put
        if self.castle and (f in KEEP or t in KEEP):
            key ^= Z_CASTLE[self.castle]
            self.castle &= KEEP.get(f, ~0) & KEEP.get(t, ~0)
            key ^= Z_CASTLE[self.castle]
        if ep:
            key ^= Z_EP[ep]
        self.ep = ep
        self.key, self.score = key ^ Z[put][t], score + T[put][t]
        self.turn = 1 - side

    def pop(self):
        (f, t, _), p, cap, self.castle, self.ep, self.half, self.score, self.key = self.stack.pop()
        b = self.b
        self.turn = side = 1 - self.turn
        b[f], b[t] = p, cap
        k = p & 7
        if k == K:
            self.king[side] = f
            if abs(t - f) == 2:
                a, z = (t + 1, t - 1) if t > f else (t - 2, t + 1)
                b[a], b[z] = b[z], EMPTY
        elif k == P and t == self.ep and t:
            b[t + (-10 if side else 10)] = p ^ 8

    def try_push(self, m: tuple) -> bool:
        """走下去；會讓自己的王被吃就退回來，回傳 False。"""
        side = self.turn
        self.push(m)
        if self.attacked(self.king[side], 1 - side):
            self.pop()
            return False
        return True

    def push_null(self):
        self.stack.append((None, 0, 0, self.castle, self.ep, self.half, self.score, self.key))
        self.key ^= Z_TURN ^ (Z_EP[self.ep] if self.ep else 0)
        self.ep, self.turn = 0, 1 - self.turn

    def pop_null(self):
        _, _, _, self.castle, self.ep, self.half, self.score, self.key = self.stack.pop()
        self.turn = 1 - self.turn

    def has_big(self) -> bool:
        """輪到的一方除了王和兵還有沒有別的子(沒有的話不能用空步剪枝)。"""
        lo = self.turn << 3
        return any(lo | N <= self.b[s] <= lo | Q for s in SQ)

    # ── 對外：格號 0..63 ──
    @staticmethod
    def out(m: tuple) -> dict:
        d = {'f': SQ.index(m[0]), 't': SQ.index(m[1])}
        if m[2]:
            d['p'] = CHARS[m[2]].lower()
        return d

    @staticmethod
    def parse(f, t, p=None) -> Optional[tuple]:
        if not (isinstance(f, int) and isinstance(t, int) and 0 <= f < 64 and 0 <= t < 64):
            return None
        return SQ[f], SQ[t], {'n': N, 'b': B, 'r': R, 'q': Q}.get(p, 0) if isinstance(p, str) else 0

    def cells(self) -> str:
        return ''.join(CHARS[self.b[s]] for s in SQ)

    def edits(self, m: tuple) -> list[list]:
        """這一步讓哪些格子變成什麼(前端回放用)。要在走之前呼叫。"""
        before = self.cells()
        self.push(m)
        after = self.cells()
        self.pop()
        return [[i, c] for i, (a, c) in enumerate(zip(before, after)) if a != c]

    def captured(self, m: tuple) -> str:
        f, t, _ = m
        q = self.b[t]
        if not q and t == self.ep and self.b[f] & 7 == P:
            q = self.b[f] ^ 8
        return CHARS[q] if q else ''

    def notation(self, m: tuple) -> str:
        """代數記譜，例如 Nf3、exd5、O-O、e8=Q+。要在走之前呼叫。"""
        f, t, promo = m
        b, k = self.b, self.b[f] & 7
        name = 'abcdefgh'[t % 10 - 1] + str(10 - t // 10)
        cap = bool(self.captured(m))
        if k == K and abs(t - f) == 2:
            text = 'O-O' if t > f else 'O-O-O'
        elif k == P:
            text = ('abcdefgh'[f % 10 - 1] + 'x' if cap else '') + name + (f'={CHARS[promo]}' if promo else '')
        else:
            same = [x[0] for x in self.legal() if x[1] == t and x[0] != f and b[x[0]] == b[f]]
            hint = ''
            if same:
                if all(x % 10 != f % 10 for x in same):
                    hint = 'abcdefgh'[f % 10 - 1]
                elif all(x // 10 != f // 10 for x in same):
                    hint = str(10 - f // 10)
                else:
                    hint = 'abcdefgh'[f % 10 - 1] + str(10 - f // 10)
            text = CHARS[k] + hint + ('x' if cap else '') + name
        self.push(m)
        if self.in_check():
            text += '+' if self.legal() else '#'
        self.pop()
        return text

    # ── 真的下一步(留下重複局面的紀錄) ──
    def rep_key(self) -> str:
        """判斷「同一個局面」：吃過路兵要真的能吃才算不同。"""
        ep = bool(self.ep) and any(m[1] == self.ep and self.b[m[0]] & 7 == P for m in self.legal())
        return f'{self.cells()}{self.turn}{self.castle}{self.ep if ep else ""}'

    def play(self, m: tuple):
        self.push(m)
        self.moves_played.append(m)
        self.reps.append(self.rep_key())

    def unplay(self):
        self.pop()
        self.moves_played.pop()
        self.reps.pop()

    def bare(self, side: int) -> bool:
        """只剩國王。"""
        lo = side << 3
        return not any(lo | P <= self.b[s] <= lo | Q for s in SQ)

    def _dead(self) -> bool:
        """子力不足：單王對單王、多一匹馬、或剩下的象全在同色格。"""
        rest = [(self.b[s] & 7, (s // 10 + s % 10) % 2) for s in SQ if self.b[s] and self.b[s] & 7 != K]
        if not rest or (len(rest) == 1 and rest[0][0] == N):
            return True
        return all(k == B for k, _ in rest) and len({c for _, c in rest}) == 1

    def outcome(self) -> Optional[tuple[Optional[int], str]]:
        """play() 之後看結束了沒：(贏的一方或 None, 原因)。"""
        if not self.legal():
            return (1 - self.turn, '將死') if self.in_check() else (None, '無子可動（逼和）')
        if self._dead():
            return None, '雙方子力都不夠將死'
        if self.reps.count(self.reps[-1]) >= 3:
            return None, '同一個局面出現三次'
        if self.half >= 100:
            return None, '50 回合沒有吃子也沒有動兵'
        return None
