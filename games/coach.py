"""西洋棋教練：評等每一步、講為什麼、給提示、整盤復盤。

分數全部來自 Stockfish(DGX `~/engines`)。講解不是憑感覺寫的：每一句都要在盤面上數得出來，或是引擎算的變化真的走得到才講。
評等門檻照 chess.com 公開的表(勝率掉 2 / 5 / 10 / 20%)，勝率和準確率的公式照 Lichess；出處在 tools/chess_coach/RESEARCH.md。
房間怎麼用在 cogs/boards.py 的 `_coach`；教練說話的口氣在 games/coach_talk.py。
"""
from __future__ import annotations

import asyncio
import math
import os
from collections import OrderedDict
from typing import Any, Optional

from games.best import ENGINES, to_uci
from games.chess_rules import AROUND, CHARS, DIAG, LEAP, ORTH, RAYS, SQ, B, Chess, K, N, P, Q, R
from games.openings import opening

WORTH = (0, 1, 3, 3, 5, 9, 99)
BAD = ('mistake', 'miss', 'blunder')
GETS = {'win', 'fork', 'promo', 'retake', 'trade'}      # 這幾種才叫「有子可以賺」
THINK = 0.45                 # 每個局面算幾秒
REVIEW = 0.3                 # 整盤復盤時每個局面算幾秒
JOBS = 3                     # 同時最多開幾個引擎
THREADS = 2
MATE = 10_000


def exe() -> str:
    return os.path.join(ENGINES, 'stockfish')


def ready() -> bool:
    return os.path.exists(exe())


# ══════════════ 引擎 ══════════════
_gate: dict[Any, asyncio.Semaphore] = {}


def fen(pos: Chess, turn: Optional[int] = None) -> str:
    rows = []
    cells = pos.cells()
    for r in range(8):
        row, gap = '', 0
        for c in cells[r * 8:r * 8 + 8]:
            if c == '.':
                gap += 1
                continue
            row += (str(gap) if gap else '') + c
            gap = 0
        rows.append(row + (str(gap) if gap else ''))
    castle = ''.join(ch for i, ch in enumerate('KQkq') if pos.castle >> i & 1) or '-'
    return f'{"/".join(rows)} {"wb"[pos.turn if turn is None else turn]} {castle} - 0 1'


async def search(moves: list, seconds: float, lines: int = 3, at: str = '') -> list[dict]:
    """這個局面最好的幾步，由好到壞：{'pv': [uci…], 'cp': 輪到的人的分數, 'mate': 幾步將死(負 = 被將死)或 None}。at = 改用這個 FEN。"""
    loop = asyncio.get_running_loop()
    gate = _gate.get(loop)
    if gate is None:
        _gate.clear()
        gate = _gate[loop] = asyncio.Semaphore(JOBS)
    async with gate:
        p = await asyncio.create_subprocess_exec('nice', '-n', '10', exe(), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            where = f'fen {at}' if at else 'startpos' + (' moves ' + ' '.join(to_uci('chess', m) for m in moves) if moves else '')
            p.stdin.write('\n'.join(['uci', f'setoption name Threads value {THREADS}', 'setoption name Hash value 64', f'setoption name MultiPV value {lines}',
                                     f'position {where}', f'go movetime {int(seconds * 1000)}', '']).encode())
            await p.stdin.drain()

            async def answer():
                got: dict[int, dict] = {}
                while line := (await p.stdout.readline()).decode():
                    if line.startswith('bestmove'):
                        return [got[i] for i in sorted(got)]
                    if line.startswith('info') and ' multipv ' in line and ' pv ' in line and 'bound' not in line:
                        w = line.split()
                        kind, val = w[w.index('score') + 1], int(w[w.index('score') + 2])
                        got[int(w[w.index('multipv') + 1])] = {
                            'pv': w[w.index('pv') + 1:], 'mate': val if kind == 'mate' else None,
                            'cp': val if kind == 'cp' else math.copysign(MATE, val)}
                raise RuntimeError('引擎沒有回答')
            return await asyncio.wait_for(answer(), seconds + 8)
        finally:
            if p.returncode is None:
                p.kill()
            await p.wait()


def win(line: dict) -> float:
    """勝率 0..100(輪到的人)。"""
    if line['mate'] is not None:
        return 100.0 if line['mate'] > 0 else 0.0
    return 100 / (1 + math.exp(-0.00368208 * line['cp']))


def accuracy(loss: float) -> float:
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * max(0.0, loss)) - 3.1669 + 1))


# ══════════════ 盤面上數得出來的事 ══════════════
def side_of(p: int) -> int:
    return p >> 3


def worth(p: int) -> int:
    return WORTH[p & 7]


NOPE = -99


def attackers(b: list, t: int, side: int) -> list[int]:
    """side 有哪些子打得到 t 這一格(不管牽制)。"""
    out, base = [], side << 3
    d = 10 if side == 0 else -10
    out += [t + d + x for x in (-1, 1) if b[t + d + x] == base | P]
    out += [t + o for o in LEAP if b[t + o] == base | N]
    for dirs, kinds in ((DIAG, (base | B, base | Q)), (ORTH, (base | R, base | Q))):
        for o in dirs:
            s = t + o
            while not b[s]:
                s += o
            if b[s] in kinds:
                out.append(s)
    out += [t + o for o in AROUND if b[t + o] == base | K]
    return out


def see(b: list, t: int, side: int, first: Optional[int] = None) -> int:
    """side 從 t 開始吃、雙方輪流吃回來，side 最後淨賺幾分(划不來就不吃 = 0)。first = 指定用哪個子先吃，這時可能是負的；不能這樣吃 = NOPE。"""
    for a in [first] if first is not None else sorted(attackers(b, t, side), key=lambda s: worth(b[s])):
        nb = b[:]
        nb[t], nb[a] = b[a], 0
        if b[a] & 7 == K:
            if attackers(nb, t, 1 - side):
                continue                                               # 國王不能去吃有人顧的子
        elif _opens(b, nb, side):
            continue                                                   # 被釘在國王前面，不能動
        got = worth(b[t]) - see(nb, t, 1 - side)
        return got if first is not None else max(0, got)
    return 0 if first is None else NOPE


def _opens(b: list, nb: list, side: int) -> bool:
    """b → nb 這一動，有沒有讓 side 的國王多被誰打到。"""
    king = side << 3 | K
    if king not in b:
        return False
    k = b.index(king)
    return bool(set(attackers(nb, k, 1 - side)) - set(attackers(b, k, 1 - side)))


def escapes(b: list, s: int) -> bool:
    """對方能不能直接把 s 上的子吃掉而且不虧(平換也算)。"""
    foe = 1 - side_of(b[s])
    return any(see(b, s, foe, a) >= 0 for a in attackers(b, s, foe))


def loose(b: list, side: int) -> dict[int, int]:
    """side 有哪些子放著會被吃虧掉：{格子: 虧幾分}。"""
    return {s: x for s in SQ if b[s] and side_of(b[s]) == side and b[s] & 7 != K and (x := see(b, s, 1 - side)) > 0}


def sights(b: list, s: int) -> list[int]:
    """s 上的子打得到哪些有子的格子。"""
    p = b[s]
    k, side = p & 7, side_of(p)
    if k == P:
        d = -10 if side == 0 else 10
        return [s + d + x for x in (-1, 1) if b[s + d + x] not in (0, 7)]
    if k in (N, K):
        return [s + o for o in (LEAP if k == N else AROUND) if b[s + o] not in (0, 7)]
    out = []
    for o in RAYS[k]:
        t = s + o
        while not b[t]:
            t += o
        if b[t] != 7:
            out.append(t)
    return out


def fork(b: list, s: int) -> list[int]:
    """s 上的子是不是同時打到兩個以上「真的吃得到便宜」的子(國王也算)；不是就回空的。"""
    me = side_of(b[s])
    hit = []
    for t in sights(b, s):
        q = b[t]
        if side_of(q) == me:
            continue
        if q & 7 == K:
            hit.append(t)
        elif worth(q) >= 3 and see(b, t, me, s) >= 2:
            hit.append(t)
    if len(hit) < 2 or escapes(b, s):
        return []
    return sorted(hit, key=lambda t: -worth(b[t]))


def pinned(b: list, s: int) -> Optional[tuple[int, int]]:
    """s 上的遠程子把對方哪個子釘在誰(國王或皇后)前面：(被釘的, 後面的)。"""
    me, k = side_of(b[s]), b[s] & 7
    if k not in RAYS:
        return None
    for o in RAYS[k]:
        t = s + o
        while not b[t]:
            t += o
        if b[t] == 7 or side_of(b[t]) == me or b[t] & 7 in (P, K, Q):
            continue
        u = t + o
        while not b[u]:
            u += o
        if b[u] == 7 or side_of(b[u]) == me or not (b[u] & 7 == K or (b[u] & 7 == Q and k != Q)):
            continue
        if see(b, s, 1 - me) == 0 and s not in sights(b, t):
            return t, u
    return None


def balance(b: list, side: int) -> int:
    return sum(worth(b[s]) * (1 if side_of(b[s]) == side else -1) for s in SQ if b[s] and b[s] & 7 != K)


def move_of(uci: str, pos: Chess) -> Optional[tuple]:
    f, t = ((8 - int(uci[i + 1])) * 8 + 'abcdefgh'.index(uci[i]) for i in (0, 2))
    m = Chess.parse(f, t, uci[4] if len(uci) > 4 else None)
    return m if m in pos.legal() else None


def settle(pos: Chess, pv: list[str], side: int, limit: int = 7) -> int:
    """照變化往下走幾步，side 的子力差是多少(只在沒有人正在吃來吃去的時候算)。走完盤面會還原。"""
    now = balance(pos.b, side)
    n, last, loud = 0, None, False
    for uci in pv:
        m = move_of(uci, pos)
        if m is None:
            break
        hot = bool(pos.captured(m)) or bool(m[2])
        if not hot and not pos.in_check():
            now, last = balance(pos.b, side), None
            if n >= limit:
                break
        pos.push(m)
        n += 1
        last = m[1] if hot else last
        if n >= limit + 6:
            loud = True
            break
    else:
        loud = True
    if loud:                                                            # 還在吃來吃去就沒有下文了：照現在的盤面算
        now = balance(pos.b, side)
        if last is not None and pos.b[last] and side_of(pos.b[last]) != pos.turn:      # 剛吃完：對方還能吃回來的先扣掉
            back = see(pos.b, last, pos.turn)
            now += back if pos.turn == side else -back
    for _ in range(n):
        pos.pop()
    return now


# ══════════════ 為什麼 ══════════════
NAMES = ('', '士兵', '騎士', '主教', '城堡', '皇后', '國王')


def sq(s: int) -> str:
    return 'abcdefgh'[s % 10 - 1] + str(10 - s // 10)


def thing(b: list, s: int) -> str:
    return f'{sq(s)} 的{NAMES[b[s] & 7]}'


def call(pos: Chess, m: tuple) -> str:
    """一步棋用講的：「騎士 f3」「城堡吃 e7」。"""
    f, t, promo = m
    k = pos.b[f] & 7
    if k == K and abs(t - f) == 2:
        return '入堡'
    verb = '吃 ' if pos.captured(m) else ' '
    return f'{NAMES[k]}{verb}{sq(t)}' + (f' 升變{NAMES[promo]}' if promo else '')


def one(kind: int) -> str:
    return ('一座' if kind == R else '一個') + NAMES[kind]


def amount(n: int) -> str:
    return {1: '一個兵', 2: '大約兩個兵', 3: '一個騎士或主教', 5: '一座城堡', 9: '一個皇后'}.get(n, f'大約 {n} 個兵的子力')


def good_points(pos: Chess, m: tuple, last: Optional[tuple], line: dict) -> list[tuple[str, str]]:
    """這一步好在哪裡(pos = 走之前)：[(種類, 說明)]，重要的在前面。{A} = 走的人，{B} = 對方。last = prior(pos)。"""
    b0, me, out = pos.b[:], pos.turn, []
    f, t, _ = m
    kind, cap = b0[f] & 7, pos.captured(m)
    was_loose = loose(b0, me)
    their_loose = loose(b0, 1 - me)
    nets = not cap or settle(pos, line.get('pv') or [], me) > balance(b0, me)      # 有時吃完這個，對方會從別的地方討回來
    pos.push(m)
    try:
        b, check = pos.b[:], pos.in_check()
        if check and not pos.legal():
            return [('mate', '將死，結束！')]
        if line['mate'] and line['mate'] > 0:
            out.append(('mate', f'{line["mate"]} 步之內將死，{{B}}跑不掉'))
        back = see(b, t, 1 - me)
        gain = worth(CODE[cap]) + worth(b[t]) - worth(b0[f]) - back if cap else 0     # 升變多出來的也算
        what = one(CODE[cap] & 7) if cap else ''
        if cap:
            owed = worth(last[2]) if last and last[1] == t and last[2] else 0          # 對方上一手在這一格吃掉{A}幾分
            if owed and owed == worth(CODE[cap]):
                out.append(('retake', f'把{what[2:]}吃回來' + ('' if back else '，帳算清楚')))
            elif owed > worth(CODE[cap]):
                out.append(('retake', f'至少拿回{what}'))
            elif owed and gain > owed and nets:
                out.append(('win', f'用{one(last[2])}換到{what}，這筆划算'))
            elif owed:
                out.append(('trade', f'吃掉{what}'))
            elif gain > 0 and not nets:
                out.append(('trade', f'吃掉{what}'))
            elif gain >= worth(CODE[cap]):
                out.append(('win', f'白吃{what}'))
            elif gain > 0:
                out.append(('win', f'用{NAMES[kind]}換{{B}}{what}，這筆划算'))
            else:
                out.append(('trade', f'用{NAMES[kind]}換掉{{B}}{what}'))
        if m[2]:
            out.append(('promo', f'兵升變成{NAMES[m[2]]}'))
        two = fork(b, t)
        if two:
            out.append(('fork', f'{NAMES[b[t] & 7]}一次抓{"兩三四五六七八"[len(two) - 2]}個：' + '、'.join(thing(b, x) for x in two[:3])))
        now = loose(b, me)
        safe = [s for s in was_loose if s != f and was_loose[s] >= 2 and b[s] == b0[s] and s not in now]
        if f in was_loose and was_loose[f] >= 2 and t not in now and not cap:
            out.append(('save', f'把被盯上的{NAMES[kind]}救走'))
        elif safe:
            out.append(('save', f'顧好了 {thing(b, safe[0])}，不然會被吃'))
        if kind == K and abs(t - f) == 2:
            out.append(('castle', '國王躲好，城堡也出來了'))
        hit = [s for s, x in loose(b, 1 - me).items() if x >= 2 and s not in their_loose and (b[s] == b0[s])]
        if hit and not two and t not in now:                            # 自己馬上會被吃掉的子嚇不了人
            hit.sort(key=lambda s: -worth(b[s]))
            out.append(('threat', f'盯上 {thing(b, hit[0])}，下一步就想吃'))
        pin = pinned(b, t)
        if pin and not two:
            out.append(('pin', f'把 {thing(b, pin[0])}釘住了，它一動，後面的{NAMES[b[pin[1]] & 7]}就露出來'))
        if check and not out:
            out.append(('check', '將軍，逼{B}先處理國王'))
        if not out and len(pos.moves_played) < 24:
            home = 9 if me == 0 else 2
            if kind in (N, B) and f // 10 == home and t // 10 != home:
                out.append(('develop', f'把{NAMES[kind]}叫出來上班'))
            elif kind == P and sq(t) in ('d4', 'e4', 'd5', 'e5', 'c4', 'c5'):
                out.append(('center', '搶中央'))
        if not out and kind == R and not any(b[s] & 7 == P for s in SQ if s % 10 == t % 10 and b[s]):
            out.append(('file', f'城堡站上 {sq(t)[0]} 線，整條都沒有兵擋路'))
        if not out and kind == P and passed(b, t, me):
            out.append(('push', '通路兵往前衝，離升變又近一步'))
    finally:
        pos.pop()
    return out


def prior(pos: Chess) -> Optional[tuple]:
    """上一手：(起點, 終點, 吃掉什麼子)；沒吃 = 0。吃過路兵也算吃到兵。"""
    if not pos.stack or pos.stack[-1][0] is None:
        return None
    (f, t, _), p, cap = pos.stack[-1][:3]
    return f, t, cap & 7 or (P if p & 7 == P and (t - f) % 10 else 0)


def passed(b: list, t: int, side: int) -> bool:
    d, foe = (-10 if side == 0 else 10), (1 - side) << 3 | P
    s = t + d
    while b[s] != 7:
        if foe in (b[s - 1], b[s], b[s + 1]):
            return False
        s += d
    return True


CODE = {c: i for i, c in enumerate(CHARS) if c != ' '}


def bad_points(pos: Chess, m: tuple, best: dict, reply: Optional[dict], lost: int, skipped: int = 0, drop: int = 0) -> list[tuple[str, str]]:
    """這一步壞在哪裡(pos = 走之前)。reply = 對方最好的回應；lost = 算下去真的會少幾分子力；skipped = 沒有少，但本來可以多賺幾分；drop = 不管是不是這步的錯，算下去少幾分。"""
    out: list[tuple[str, str]] = []
    b0, me = pos.b[:], pos.turn
    f, t, _ = m
    kind = b0[f] & 7
    pos.push(m)
    try:
        r = move_of(reply['pv'][0], pos) if reply and reply['pv'] else None
        if r is None:
            return out
        b, hit = pos.b[:], r[1]
        say = f'「{call(pos, r)}」'
        if reply['mate'] and reply['mate'] > 0 and not (best['mate'] and best['mate'] < 0):
            n = reply['mate']
            return [('mated', f'{{B}}走{say}就將死了' if n == 1 else f'{{B}}可以走{say}，{n} 步之內將死{{A}}')]
        if skipped >= 2:
            out.append(('passed', f'本來可以賺到{amount(skipped)}，這步沒拿'))
        if lost >= 1:
            prey = b[hit]
            take = see(b, hit, 1 - me) if prey else 0
            if prey and take >= 1:
                name, by = NAMES[prey & 7], NAMES[b[r[0]] & 7]
                alone = not attackers(b, hit, me)
                if hit == t:
                    out.append(('hang', f'{name}走到 {sq(t)}，{{B}}的{by}可以直接吃' + ('，而且旁邊沒人保護' if alone else '，換下來{A}虧')))
                elif see(b0, hit, 1 - me) >= 1:
                    out.append(('ignored', f'{{A}}在 {thing(b, hit)}本來就被盯著，這步沒有處理，{{B}}的{by}會把它吃掉'))
                elif f in attackers(b0, hit, me):
                    out.append(('unguard', f'{NAMES[kind]}一走，{thing(b, hit)}就沒人顧好了，{{B}}的{by}會去吃'))
                else:
                    out.append(('opened', f'這一走，{{B}}的{by}就能吃 {thing(b, hit)}了'))
            pos.push(r)
            two = fork(pos.b, r[1])
            pin = pinned(pos.b, r[1]) if pos.b[r[1]] & 7 in RAYS else None
            nb = pos.b[:]
            pos.pop()
            if two and not out:
                out.append(('forked', f'{{B}}可以走{say}，一次抓到{{A}}在 ' + '、'.join(thing(nb, x) for x in two[:3])))
            elif pin and not out:
                out.append(('pinned', f'{{B}}可以走{say}，把{{A}}在 {thing(nb, pin[0])}釘死在{NAMES[nb[pin[1]] & 7]}前面'))
            if not out and lost >= 1:
                out.append(('lose', f'{{B}}接著走{say}，算下去{{A}}會少{amount(lost)}'))
        if not out:
            why = [x for x in good_points(pos, r, prior(pos), reply) if x[0] in ('threat', 'pin', 'fork', 'push', 'check', 'win')]
            if why:
                text = why[0][1].replace('{A}', '{_}').replace('{B}', '{A}').replace('{_}', '{B}')
                out.append(('annoy', ('' if why[0][0] == 'win' or drop else '沒有馬上掉子，但') + f'{{B}}可以走{say}：{text}'))
    finally:
        pos.pop()
    return out


def habits(pos: Chess, m: tuple) -> Optional[str]:
    """沒有馬上掉子時，可以講的下棋習慣。"""
    me, n = pos.turn, len(pos.moves_played)
    f, t, _ = m
    kind = pos.b[f] & 7
    rights = pos.castle & (12 if me else 3)
    if kind == K and rights and abs(t - f) != 2 and n < 40:
        return '國王自己動過，就再也不能入堡了'
    if n >= 20:
        return None
    home = (9 if me == 0 else 2) * 10
    idle = sum(pos.b[home + c] == (me << 3 | k) for c, k in ((2, N), (3, B), (6, B), (7, N)))
    if kind == Q and f // 10 == home // 10 and idle >= 3:
        return f'皇后太早出門，騎士和主教還有 {idle} 個在家，等一下只會被追著跑'
    mine = pos.moves_played[-2::-2]
    if kind in (N, B, Q, R) and mine and mine[0][1] == f and idle >= 2 and not pos.captured(m):
        return f'開局連動同一個{NAMES[kind]}，其他子還有 {idle} 個沒出來'
    if kind == P and t % 10 in (1, 8) and idle >= 2:
        return f'還在開局，邊邊的兵先不用急，騎士和主教還有 {idle} 個沒出來'
    return None


# ══════════════ 評等 ══════════════
def judge(moves: list, before: list[dict], after: list[dict], prev: Optional[float] = None) -> dict:
    """最後一步走得怎麼樣。before / after = 走之前 / 之後的 search()；after 空的 = 棋局在這裡結束。prev = 對方上一步掉了多少勝率。"""
    pos = Chess()
    for x in moves[:-1]:
        pos.play(pos.parse(*x))
    m, me = pos.parse(*moves[-1]), pos.turn
    top, uci = before[0], to_uci('chess', moves[-1])
    same = next((x for x in before if x['pv'][0] == uci), None)
    only = len(pos.legal()) == 1
    if after:
        flip = {'pv': [uci, *after[0]['pv']], 'cp': -after[0]['cp'], 'mate': None if after[0]['mate'] is None else -after[0]['mate']}
        if flip['mate'] is not None and flip['mate'] > 0:
            flip['mate'] += 1
    else:
        pos.push(m)
        dead = pos.in_check() and not pos.legal()
        pos.pop()
        flip = {'pv': [uci], 'cp': MATE if dead else 0, 'mate': 1 if dead else None}
    w0, w1 = win(top), win(flip)
    loss = 0.0 if top['pv'][0] == uci else max(0.0, (w0 - win(same)) if same and after else w0 - w1)
    # 子力：走這步算下去，跟走最好的那步算下去差多少
    gain_best = settle(pos, top['pv'], me)
    gain_mine = settle(pos, flip['pv'], me)
    lost = gain_best - gain_mine
    base = balance(pos.b, me)
    book, name = opening(moves)
    missed = bool(top['mate'] and 0 < top['mate'] <= 5 and not (flip['mate'] and flip['mate'] > 0) and top['pv'][0] != uci)
    was = prior(pos)
    left = flip['mate'] - 1 if after and flip['mate'] and flip['mate'] > 0 else flip['mate']      # 這步走掉了，剩下幾步將死
    good = good_points(pos, m, was, {**flip, 'mate': left})
    top_m = move_of(top['pv'][0], pos)
    top_good = good_points(pos, top_m, was, top) if top_m else []

    if only:
        grade = 'forced'
    elif book and loss < 10:
        grade = 'book'
    elif loss <= 0.05:
        grade = 'best'
    else:
        grade = 'excellent' if loss <= 2 else 'good' if loss <= 5 else 'inaccuracy' if loss <= 10 else 'mistake' if loss <= 20 else 'blunder'
    hung = lost >= 2 and gain_mine < base and flip['cp'] <= top['cp'] - 150
    if grade in ('best', 'excellent', 'good') and top['pv'][0] != uci and hung:
        grade = 'inaccuracy'                                            # 贏很多時送子，勝率幾乎不動，可是還是要講
    if grade in ('best', 'excellent', 'good', 'inaccuracy') and top['pv'][0] != uci:    # 已經贏很多或輸很多時勝率幾乎不動，但這兩種一定要攔
        dies = flip['mate'] is not None and -3 <= flip['mate'] < 0 and not (top['mate'] is not None and top['mate'] < 0)
        if dies or (base - gain_mine >= 5 and lost >= 5 and flip['cp'] <= top['cp'] - 300):
            grade = 'mistake'
    if missed and not only and grade != 'book':
        grade = 'miss'
    elif grade in ('mistake', 'blunder') and prev is not None and prev >= 10 and w1 >= w0 - prev - 5 and gain_mine >= base:
        grade = 'miss'                                                  # 對方送上門的沒拿到，回到他走錯之前的樣子
    if grade in ('best', 'excellent') and not only:
        gap = w0 - win(before[1]) if len(before) > 1 else 0
        if sacrifice(pos, m, flip, me) and w1 >= 50 and (len(before) < 2 or win(before[1]) < 95):
            grade = 'brilliant'
        elif grade == 'best' and gap >= 15 and w1 >= 40 and flip['mate'] != 1 and not any(k == 'retake' for k, _ in good) and not obvious(pos, m):
            grade = 'great'
    out = {
        'ply': len(moves), 'side': me, 'grade': grade, 'loss': round(loss, 1), 'cp': white(flip, me), 'mate': (left if me == 0 else -left) if after and left is not None else 0 if flip['mate'] else None, 'win': round(w1 if me == 0 else 100 - w1, 1),
        'say': call(pos, m), 'good': good, 'bad': [], 'habit': None, 'opening': name, 'was': int(top['cp']), 'now': int(flip['cp']), 'to': round(w1, 1),
        'drop': max(0, base - gain_mine),
        'best': None, 'reply': None,
    }
    if top_m and top_m != m:
        out['best'] = {**Chess.out(top_m), 'say': call(pos, top_m), 'why': top_good[:2]}
    if grade in ('inaccuracy', *BAD):
        out['bad'] = bad_points(pos, m, top, after[0] if after else None, base - gain_mine if lost > 0 and gain_mine < base else 0,
                                gain_best - base if gain_mine >= base and not missed and GETS & {k for k, _ in top_good} else 0, out['drop'])
        if missed:
            out['bad'].insert(0, ('nomate', f'這裡本來有 {top["mate"]} 步將死'))
        if not out['bad']:
            out['habit'] = habits(pos, m)
    if after:
        pos.push(m)
        r = move_of(after[0]['pv'][0], pos)
        if r:
            out['reply'] = {**Chess.out(r), 'say': call(pos, r)}
        pos.pop()
    return out


def white(line: dict, side: int) -> int:
    cp = int(max(-MATE, min(MATE, line['cp'])))
    return cp if side == 0 else -cp


def obvious(pos: Chess, m: tuple) -> bool:
    """直接白吃一個子，誰都看得到，不算「關鍵好棋」。"""
    return bool(pos.captured(m)) and see(pos.b, m[1], pos.turn, m[0]) >= 2


def sacrifice(pos: Chess, m: tuple, line: dict, side: int) -> bool:
    """真的棄子：走完之後有個騎士以上的子放著讓人吃，而且是這一步造成的(不是本來就救不了)。"""
    b0 = pos.b[:]
    if b0[m[0]] & 7 == K:
        return False                                                    # 國王走開(含入堡)不算棄子
    had = loose(b0, side)
    paid = worth(CODE[pos.captured(m)]) if pos.captured(m) else 0
    pos.push(m)
    now = loose(pos.b, side)
    can = {x[1] for x in pos.legal()}                                   # 對方真的能合法吃到
    pos.pop()
    for s, x in now.items():
        piece = b0[m[0]] if s == m[1] else b0[s]
        if piece & 7 == P or s not in can or x - paid < 2:
            continue
        if s == m[1] and m[0] in had and had[m[0]] >= x:
            continue                                                    # 本來就要掉的子
        if s != m[1] and had.get(s, 0) >= x:
            continue
        return True
    return False


# ══════════════ 提示、威脅 ══════════════
HINTS = {
    'mate': '有將死的路線', 'win': '有子可以賺', 'fork': '有一步可以同時抓兩個子', 'save': '你有子被盯上了，先處理', 'promo': '兵可以升變',
    'retake': '有子要吃回來', 'castle': '國王還在中間吹風', 'threat': '有一步可以逼對手', 'pin': '可以把對手的子釘住', 'check': '有一步將軍很煩人',
    'develop': '還有子在家睡覺', 'center': '中央還有位置', 'trade': '有一個換子對你有利', 'file': '有一條空的直線', 'push': '你的通路兵可以動了',
}


def hint(moves: list, lines: list[dict]) -> Optional[dict]:
    """輪到的人該走什麼：先給方向和哪個子，再給完整的走法。"""
    pos = Chess()
    for x in moves:
        pos.play(pos.parse(*x))
    m = move_of(lines[0]['pv'][0], pos) if lines else None
    if m is None:
        return None
    why = good_points(pos, m, prior(pos), lines[0])
    return {**Chess.out(m), 'say': call(pos, m), 'kind': why[0][0] if why else '', 'idea': HINTS.get(why[0][0], '') if why else '',
            'piece': NAMES[pos.b[m[0]] & 7], 'why': why[:2]}


async def threat(moves: list) -> Optional[dict]:
    """輪到的人如果什麼都不做，對方下一步想幹嘛。沒有具體威脅就 None。"""
    pos = Chess()
    for x in moves:
        pos.play(pos.parse(*x))
    if pos.in_check() or not pos.legal():
        return None
    foe = 1 - pos.turn
    got = await search([], THINK / 2, 1, fen(pos, foe))
    if not got:
        return None
    pos.push_null()
    try:
        m = move_of(got[0]['pv'][0], pos)
        if m is None:
            return None
        base = balance(pos.b, foe)
        gain = settle(pos, got[0]['pv'], foe) - base
        why = good_points(pos, m, None, got[0])
        near = got[0]['mate'] and 0 < got[0]['mate'] <= 3
        if not near and gain < 2:
            return None
        why = [x for x in why if x[0] in ('mate', 'win', 'fork', 'promo')]
        return {**Chess.out(m), 'say': call(pos, m), 'mate': got[0]['mate'] if near else None, 'gain': gain, 'why': why[:1]}
    finally:
        pos.pop_null()


# ══════════════ 算過的記起來 ══════════════
def quiet(t: asyncio.Future):
    """沒人在等的工作失敗了也不要在 log 裡抱怨。"""
    if not t.cancelled():
        t.exception()


class Memo:
    """同一個局面只算一次；同時有人問就一起等。失敗的不留。"""

    def __init__(self, size: int):
        self.size, self.d = size, OrderedDict()

    async def get(self, key, make):
        t = self.d.get(key)
        if t is None or t.cancelled() or (t.done() and t.exception()):
            t = self.d[key] = asyncio.ensure_future(make())
            t.add_done_callback(quiet)
            while len(self.d) > self.size:
                self.d.popitem(last=False)
        else:
            self.d.move_to_end(key)
        try:
            return await asyncio.shield(t)                              # 問的人走了也讓它算完，下次就有
        except asyncio.CancelledError:
            raise
        except Exception:
            if self.d.get(key) is t:
                del self.d[key]
            raise

    def have(self, key) -> bool:
        t = self.d.get(key)
        return bool(t and t.done() and not t.cancelled() and not t.exception())


_looks, _notes, _threats = Memo(1500), Memo(1500), Memo(200)


def _sig(moves: list) -> str:
    return ' '.join(to_uci('chess', m) for m in moves)


async def look(moves: list, seconds: float = THINK) -> list[dict]:
    """這個局面的分析；已經結束的局面回空的。"""
    async def make():
        pos = Chess()
        for x in moves:
            pos.play(pos.parse(*x))
        return await search(moves, seconds) if pos.legal() else []
    return await _looks.get(_sig(moves), make)


async def note(moves: list, seconds: float = THINK) -> dict:
    """最後一步的評等和原因。"""
    moves = [list(m) for m in moves]

    async def make():
        before, after = await asyncio.gather(look(moves[:-1], seconds), look(moves, seconds))
        prev = None
        if len(moves) > 1:
            older = await look(moves[:-2], seconds)
            prev = win(older[0]) - (100 - win(before[0])) if older and before else None
        return await asyncio.to_thread(judge, moves, before, after, prev)
    return await _notes.get(_sig(moves), make)


async def danger(moves: list) -> Optional[dict]:
    return await _threats.get(_sig(moves), lambda: threat(moves))


def report(notes: list[dict]) -> list[dict]:
    """雙方各自的準確率(平均和調和平均各半，調和平均會把大失誤算重一點)和每種評等幾次。"""
    out = []
    for side in (0, 1):
        mine = [x for x in notes if x['side'] == side]
        acc = [accuracy(x['loss']) for x in mine]
        count: dict[str, int] = {}
        for x in mine:
            count[x['grade']] = count.get(x['grade'], 0) + 1
        score = (sum(acc) / len(acc) + len(acc) / sum(1 / max(a, 1) for a in acc)) / 2 if acc else None
        out.append({'acc': None if score is None else round(score, 1), 'count': count})
    return out
