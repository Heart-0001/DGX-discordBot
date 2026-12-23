"""象棋 / 西洋棋的電腦：迭代加深 + alpha-beta。

搜尋很吃 CPU，bot 一律用 ask() 開另一個行程算，不能在事件迴圈裡直接呼叫 choose()(會卡住音樂和其他人的操作)。
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import sys
import time
from typing import Optional

from games import chess_rules, xiangqi_rules

RULES = {'chess': chess_rules.Chess, 'xiangqi': xiangqi_rules.Xiangqi}
VALUES = {'chess': chess_rules.VALUE, 'xiangqi': xiangqi_rules.VALUE}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MATE = 100_000
# 難度：(最多看幾步, 最多想幾秒, 分數亂數, 要不要把連續吃子算完)
LEVELS = {'easy': (2, 1.0, 45, False), 'normal': (3, 1.5, 14, True), 'hard': (30, 4.0, 5, True)}


class OutOfTime(Exception):
    """時間到。盤面會停在搜尋到一半的樣子，不能再用。"""


class Search:
    def __init__(self, pos, seconds: float, settle: bool = True):
        self.pos, self.settle = pos, settle
        self.end, self.nodes = time.perf_counter() + seconds, 0
        self.value = VALUES[pos.KEY]
        self.table: dict[int, tuple] = {}
        self.history: dict[tuple, int] = {}
        self.killer: list[Optional[tuple]] = [None] * 128
        self.seen: set[int] = set()             # 這盤棋和目前這條變化走過的局面

    def _tick(self):
        self.nodes += 1
        if not self.nodes & 255 and time.perf_counter() > self.end:
            raise OutOfTime

    def quiet(self, alpha: int, beta: int) -> int:
        """把吃子交換算完再評分，不然會看到一半以為賺到。"""
        self._tick()
        pos, V = self.pos, self.value
        best = -pos.score if pos.turn else pos.score
        if best >= beta or not self.settle:
            return best
        alpha = max(alpha, best)
        b, stand = pos.b, best
        caps = pos.pseudo(True)
        caps.sort(key=lambda m: V[b[m[1]]] * 8 - V[b[m[0]]], reverse=True)
        for m in caps:
            if stand + V[b[m[1]]] + 150 <= alpha and not m[2]:
                continue
            if not pos.try_push(m):
                continue
            v = -self.quiet(-beta, -alpha)
            pos.pop()
            if v > best:
                best = v
                if v > alpha:
                    alpha = v
                    if v >= beta:
                        break
        return best

    def deep(self, depth: int, alpha: int, beta: int, ply: int, null: bool = True) -> int:
        self._tick()
        pos = self.pos
        key = pos.key
        if key in self.seen:
            return 0                            # 走回頭路 = 和局
        check = pos.in_check()
        if check and ply < 40:
            depth += 1
        if depth <= 0:
            return self.quiet(alpha, beta)
        hit, hint = self.table.get(key), None
        if hit:
            d, kind, v, hint = hit
            if d >= depth and (kind == 0 or (kind > 0 and v >= beta) or (kind < 0 and v <= alpha)):
                return v
        if null and not check and depth >= 3 and beta < MATE // 2 and pos.has_big():
            pos.push_null()                     # 讓對方多走一步還是贏很多，就不用細看了
            v = -self.deep(depth - 3, -beta, 1 - beta, ply + 1, False)
            pos.pop_null()
            if v >= beta:
                return beta
        V, b, H, kill = self.value, pos.b, self.history, self.killer[ply]

        def order(m):
            if m == hint:
                return 1 << 30
            if b[m[1]] or m[2]:
                return (1 << 24) + V[b[m[1]]] * 8 - V[b[m[0]]] + (4000 if m[2] else 0)
            return (1 << 22) if m == kill else H.get(m, 0)
        moves = pos.pseudo()
        moves.sort(key=order, reverse=True)
        best, choice, floor, legal = -MATE * 2, None, alpha, 0
        self.seen.add(key)
        for m in moves:
            calm = not b[m[1]] and not m[2]
            if not pos.try_push(m):
                continue
            legal += 1
            if legal == 1:
                v = -self.deep(depth - 1, -beta, -alpha, ply + 1)
            else:                               # 後面的走法先用窄窗快看，比目前好才重算
                cut = 1 if calm and legal > 4 and depth >= 3 and not check else 0
                v = -self.deep(depth - 1 - cut, -alpha - 1, -alpha, ply + 1)
                if v > alpha and (cut or v < beta):
                    v = -self.deep(depth - 1, -beta, -alpha, ply + 1)
            pos.pop()
            if v > best:
                best, choice = v, m
                if v > alpha:
                    alpha = v
                    if v >= beta:
                        if calm:
                            self.killer[ply] = m
                            H[m] = H.get(m, 0) + depth * depth
                        break
        self.seen.discard(key)
        if not legal:
            return ply - MATE if check or pos.STUCK_LOSES else 0
        self.table[key] = (depth, 1 if best >= beta else 0 if best > floor else -1, best, choice)
        return best


def choose(game: str, moves: list, level: str = 'normal', rng: Optional[random.Random] = None, seconds: Optional[float] = None) -> dict:
    """moves = 開局到現在每一步 [f, t, p]；回傳要走的 {'f', 't'(, 'p')}。"""
    rng = rng or random.Random()
    depth, limit, noise, settle = LEVELS[level]
    pos = RULES[game]()
    past = {pos.key}
    for x in moves:
        pos.play(pos.parse(*x))
        past.add(pos.key)
    me = pos.turn
    legal = pos.legal()
    if len(legal) == 1:
        return pos.out(legal[0])
    fixed = {}                                  # 走下去就結束的(將死、和局、長將判負)不用搜尋
    for m in legal:
        pos.play(m)
        end = pos.outcome()
        pos.unplay()
        if end:
            if end[0] == me:
                return pos.out(m)
            fixed[m] = 0 if end[0] is None else -MATE
    pos.prepare()
    s = Search(pos, limit if seconds is None else seconds, settle)
    s.seen = past - {pos.key}
    fuzz = {m: rng.randint(-noise, noise) for m in legal}
    score = {m: fixed.get(m, 0) for m in legal}
    legal.sort(key=lambda m: (s.value[pos.b[m[1]]], rng.random()), reverse=True)
    best, now = legal[0], {}
    try:
        for d in range(1, depth + 1):
            alpha, now = -MATE * 2, {}
            for m in legal:
                if m in fixed:
                    v = fixed[m]
                else:
                    pos.push(m)                 # 分數接近的要知道確切差多少才能加亂數，所以窗開大一點
                    v = -s.deep(d - 1, -MATE * 2, -(alpha - 2 * noise), 1)
                    pos.pop()
                now[m] = v
                alpha = max(alpha, v)
            score = now
            best = max(legal, key=lambda m: score[m] + fuzz[m])
            legal.sort(key=lambda m: score[m], reverse=True)
            if abs(alpha) > MATE - 200:
                best = legal[0]
                break
    except OutOfTime:
        if now:                                 # 這一層沒看完：前面排最好的那幾步已經重算過，可以採用
            top = max(now, key=now.get)
            if top is not best and best in now and now[top] > now[best] + noise:
                best = top
    choose.info = {'depth': d, 'nodes': s.nodes, 'score': score.get(best, 0)}
    return pos.out(best)


async def ask(game: str, moves: list, level: str) -> dict:
    """開另一個行程想，回傳走法；失敗丟例外。"""
    p = await asyncio.create_subprocess_exec(
        sys.executable, '-m', 'games.duel_ai', cwd=ROOT,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        q = json.dumps({'game': game, 'moves': moves, 'level': level}).encode()
        out, err = await asyncio.wait_for(p.communicate(q), LEVELS[level][1] + 15)
    finally:
        if p.returncode is None:
            p.kill()
    if p.returncode:
        raise RuntimeError(f'電腦想到一半掛了: {err.decode(errors="replace")[-400:]}')
    return json.loads(out)


if __name__ == '__main__':
    if hasattr(os, 'nice'):
        os.nice(10)                             # 讓音樂和 bot 優先
    req = json.load(sys.stdin)
    print(json.dumps(choose(req['game'], req['moves'], req['level'])))
