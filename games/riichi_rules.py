"""日本麻將的牌理：聽牌、拆牌、役、符、點數。純函式，不碰牌局狀態(牌局在 riichi.py)。規則照雀魂四人段位場，出處見 tools/BOARD_PROTOCOL.md。

一張牌是 0..135，>> 2 是牌種 0..33：一萬~九萬 0-8、一筒~九筒 9-17、一索~九索 18-26、東南西北 27-30、白發中 31-33。
紅五是每種五的第一張(16、52、88)。副露是 {'type': chi|pon|ankan|minkan|kakan, 'tiles': [...]}，暗槓以外都算副露。
"""
from __future__ import annotations

from functools import lru_cache
from itertools import product
from typing import Any, Iterable, Optional

RED = frozenset((16, 52, 88))
NUM = '一二三四五六七八九'
KINDS = [NUM[i] + s for s in '萬筒索' for i in range(9)] + list('東南西北白發中')
WINDS = '東南西北'
YAOCHU = frozenset([0, 8, 9, 17, 18, 26, *range(27, 34)])       # 么九牌
TERMINAL = frozenset([0, 8, 9, 17, 18, 26])
GREEN = frozenset([19, 20, 21, 23, 25, 32])
OPEN = ('chi', 'pon', 'minkan', 'kakan')
KANS = ('ankan', 'minkan', 'kakan')
LIMITS = {2000: '滿貫', 3000: '跳滿', 4000: '倍滿', 6000: '三倍滿', 8000: '累計役滿'}
YAKUMAN_NAME = {1: '役滿', 2: '兩倍役滿', 3: '三倍役滿', 4: '四倍役滿', 5: '五倍役滿', 6: '六倍役滿'}
NORTH = 30
PAO = ('大三元', '大四喜')                   # 有包牌的役滿


def counts(tiles: Iterable[int]) -> list[int]:
    c = [0] * 34
    for t in tiles:
        c[t >> 2] += 1
    return c


def dora_of(indicator: int, three: bool = False) -> int:
    """指示牌 → 寶牌的牌種。three = 三人麻將：沒有二萬到八萬，一萬的下一張是九萬。"""
    k = indicator >> 2
    if three and k == 0:
        return 8
    if k < 27:
        return k // 9 * 9 + (k % 9 + 1) % 9
    return 27 + (k - 26) % 4 if k < 31 else 31 + (k - 30) % 3


# ── 拆牌 ──
@lru_cache(maxsize=1 << 15)
def _sets(c: tuple[int, ...], runs: bool) -> tuple[tuple[tuple[bool, int], ...], ...]:
    """同一門的牌全部拆成面子的每一種拆法：[(是不是刻子, 第幾格), ...]；拆不完回傳空的。"""
    i = next((i for i, n in enumerate(c) if n), None)
    if i is None:
        return ((),)
    out = []
    if c[i] >= 3:
        out += [((True, i), *r) for r in _sets((*c[:i], c[i] - 3, *c[i + 1:]), runs)]
    if runs and i < 7 and c[i + 1] and c[i + 2]:
        out += [((False, i), *r) for r in _sets((*c[:i], c[i] - 1, c[i + 1] - 1, c[i + 2] - 1, *c[i + 3:]), runs)]
    return tuple(out)


@lru_cache(maxsize=1 << 15)
def _paired(c: tuple[int, ...], runs: bool) -> tuple[tuple[int, tuple[tuple[bool, int], ...]], ...]:
    """同一門拆成「一對 + 面子」的每一種拆法：[(對子在第幾格, 面子), ...]。"""
    return tuple((i, r) for i, n in enumerate(c) if n >= 2 for r in _sets((*c[:i], n - 2, *c[i + 1:]), runs))


def _parts(c: list[int]) -> list[tuple[int, tuple[int, ...], bool]]:
    return [(0, tuple(c[:9]), True), (9, tuple(c[9:18]), True), (18, tuple(c[18:27]), True), (27, tuple(c[27:]), False)]


def is_seven_pairs(c: list[int]) -> bool:
    return sum(n == 2 for n in c) == 7


def is_kokushi(c: list[int]) -> bool:
    return all(c[k] for k in YAOCHU) and sum(c[k] for k in YAOCHU) == 14


def complete(c: list[int]) -> bool:
    """門前的牌(3n+2 張)是不是和牌的形狀。七對子、國士要 14 張都在手上。"""
    head = False
    for _, part, runs in _parts(c):
        r = sum(part) % 3
        if r == 1 or (r == 2 and head):
            break
        if r == 2:
            head = True
            if not _paired(part, runs):
                break
        elif not _sets(part, runs):
            break
    else:
        if head:
            return True
    return sum(c) == 14 and (c.count(2) == 7 or is_kokushi(c))


def waits(c: list[int], held: Optional[list[int]] = None) -> list[int]:
    """聽哪些牌種。c = 手上 3n+1 張的張數；held = 連副露一起算，自己已經拿滿四張的不算聽。"""
    held = held or c
    out = []
    for k in range(34):
        if held[k] < 4:
            c[k] += 1
            if complete(c):
                out.append(k)
            c[k] -= 1
    return out


def splits(c: list[int]) -> list[tuple[int, list[tuple[bool, int]]]]:
    """一般形(對子 + 面子)的每一種拆法：[(對子牌種, [(是不是刻子, 起頭的牌種), ...]), ...]。"""
    parts = _parts(c)
    heads = [i for i, (_, p, _r) in enumerate(parts) if sum(p) % 3 == 2]
    if len(heads) != 1:
        return []
    options = [[(base + pair, [(t, base + i) for t, i in sets]) for pair, sets in _paired(p, runs)] if n == heads[0]
               else [(None, [(t, base + i) for t, i in sets]) for sets in _sets(p, runs)]
               for n, (base, p, runs) in enumerate(parts)]
    return [(next(p for p, _ in combo if p is not None), [s for _, sets in combo for s in sets]) for combo in product(*options)]


# ── 向聽數：還差幾張聽牌(0 = 聽牌，-1 = 和了) ──
_FAR = 99


@lru_cache(maxsize=1 << 17)
def _need(c: tuple[int, ...], a: int, b: int, runs: bool) -> tuple[int, ...]:
    """這一門湊出 m 組面子(+ 對子)最少要補幾張：索引是 m * 2 + 有沒有對子。a、b = 前兩格、前一格開始的順子還要用幾次這格。"""
    if not c:
        return (0,) + (_FAR,) * 9 if not a and not b else (_FAR,) * 10
    out = [_FAR] * 10
    for new in range(3 if runs and len(c) > 2 else 1):          # 同樣的順子三組 = 三組刻子，算到兩組就好
        for tri in (0, 1):
            for head in (0, 1):
                use = a + b + new + 3 * tri + 2 * head
                if use > 4:
                    continue
                cost, shift = max(0, use - c[0]), 2 * (new + tri)
                rest = _need(c[1:], b, new, runs)
                for i in range(10 - shift):
                    if head and i & 1:
                        continue
                    j = i + shift + head
                    if rest[i] + cost < out[j]:
                        out[j] = rest[i] + cost
    return tuple(out)


@lru_cache(maxsize=1 << 17)
def _join(a: tuple[int, ...], b: tuple[int, ...]) -> tuple[int, ...]:
    """兩門合起來最少要補幾張；對子只能有一個。"""
    out = [_FAR] * 10
    for i, x in enumerate(a):
        if x < _FAR:
            for j in range(10 - i):
                if not i & j & 1 and x + b[j] < out[i + j]:
                    out[i + j] = x + b[j]
    return tuple(out)


def shanten(c: list[int], melds: int = 0, three: bool = False) -> int:
    """c = 手上的張數(3n+1 或 3n+2 張)，melds = 已經副露 / 暗槓幾組，three = 三人麻將(萬子不能組順子)。"""
    m, p, s, z = (_need(part, 0, 0, runs and not (three and at == 0)) for at, part, runs in _parts(c))
    best = _join(_join(m, p), _join(s, z))[(4 - melds) * 2 + 1] - 1
    if not melds:
        kinds = 34 - c.count(0)
        pairs = kinds - c.count(1)
        best = min(best, 6 - pairs + max(0, 7 - kinds))
        ends = [c[k] for k in YAOCHU]
        best = min(best, ends.count(0) - any(n > 1 for n in ends))
    return best


# ── 點數 ──
def basic(han: int, fu: int) -> tuple[int, str]:
    """(基本點, 滿貫以上的名稱)。30 符 4 翻、60 符 3 翻不進位成滿貫。"""
    if han >= 13:
        return 8000, LIMITS[8000]
    base = 6000 if han >= 11 else 4000 if han >= 8 else 3000 if han >= 6 else 2000 if han == 5 else min(2000, fu * 2 ** (2 + han))
    return base, LIMITS.get(base, '')


def up100(n: int) -> int:
    return -(-n // 100) * 100


# ── 役 ──
def _yakuman(form: dict[str, Any], ctx: dict[str, Any]) -> list[tuple[str, int]]:
    """這種拆法有哪些役滿：[(名稱, 幾倍)]。"""
    c, out, w = form['all'], [], form['win']
    if ctx.get('first') and ctx['tsumo']:
        out.append(('天和', 1) if ctx['seat'] == 0 else ('地和', 1))
    if form['kind'] == 'kokushi':
        return [*out, ('國士無雙十三面', 2) if c[w] == 2 else ('國士無雙', 1)]
    kinds = [k for k in range(34) if c[k]]
    if all(k >= 27 for k in kinds):
        out.append(('字一色', 1))
    if form['kind'] == 'pairs':
        return out
    tris = form['tris']
    if form['ankou'] == 4:
        out.append(('四暗刻單騎', 2) if form['wait'] == 'single' else ('四暗刻', 1))
    if {31, 32, 33} <= tris:
        out.append(('大三元', 1))
    winds = len(tris & {27, 28, 29, 30})
    if winds == 4:
        out.append(('大四喜', 2))
    elif winds == 3 and 27 <= form['pair'] <= 30:
        out.append(('小四喜', 1))
    if all(k in GREEN for k in kinds):
        out.append(('綠一色', 1))
    if all(k in TERMINAL for k in kinds):
        out.append(('清老頭', 1))
    if form['kans'] == 4:
        out.append(('四槓子', 1))
    if form['closed'] and not form['kans'] and kinds[-1] < 27 and kinds[0] // 9 == kinds[-1] // 9:
        suit = c[kinds[0] // 9 * 9:][:9]
        if all(n >= need for n, need in zip(suit, (3, 1, 1, 1, 1, 1, 1, 1, 3))):
            suit[w % 9] -= 1
            out.append(('純正九蓮寶燈', 2) if suit == [3, 1, 1, 1, 1, 1, 1, 1, 3] else ('九蓮寶燈', 1))
    return out


def _common(form: dict[str, Any], ctx: dict[str, Any]) -> list[tuple[str, int]]:
    """跟拆法無關的役。"""
    out, closed = [], form['closed']
    if ctx.get('riichi'):
        out.append(('兩立直', 2) if ctx['riichi'] == 2 else ('立直', 1))
        if ctx.get('ippatsu'):
            out.append(('一發', 1))
    if closed and ctx['tsumo']:
        out.append(('門前清自摸和', 1))
    if ctx.get('rinshan'):
        out.append(('嶺上開花', 1))
    elif ctx.get('chankan'):
        out.append(('搶槓', 1))
    elif ctx.get('last'):
        out.append(('海底摸月', 1) if ctx['tsumo'] else ('河底撈魚', 1))
    kinds = [k for k in range(34) if form['all'][k]]
    if not any(k in YAOCHU for k in kinds):
        out.append(('斷么九', 1))
    if all(k in YAOCHU for k in kinds):
        out.append(('混老頭', 2))
    suits = {k // 9 for k in kinds if k < 27}
    if len(suits) == 1:
        out.append(('混一色', 3 if closed else 2) if kinds[-1] >= 27 else ('清一色', 6 if closed else 5))
    return out


def _shape(form: dict[str, Any], ctx: dict[str, Any]) -> list[tuple[str, int]]:
    """一般形才有的役。"""
    out, closed, pair, tris = [], form['closed'], form['pair'], form['tris']
    runs = sorted(form['runs'])
    if closed and not tris and form['wait'] == 'open' and not _value(pair, ctx):
        out.append(('平和', 1))
    if closed:
        twins = sum(runs.count(r) // 2 for r in set(runs))
        if twins:
            out.append(('二盃口', 3) if twins == 2 else ('一盃口', 1))
    out += [(f'役牌 {KINDS[k]}', 1) for k in (31, 32, 33) if k in tris]
    if 27 + ctx['seat'] in tris:
        out.append((f'自風 {WINDS[ctx["seat"]]}', 1))
    if 27 + ctx['round'] in tris:
        out.append((f'場風 {WINDS[ctx["round"]]}', 1))
    if any(r < 9 and r + 9 in runs and r + 18 in runs for r in runs):
        out.append(('三色同順', 2 if closed else 1))
    if any(t < 9 and t + 9 in tris and t + 18 in tris for t in tris):
        out.append(('三色同刻', 2))
    if any(s in runs and s + 3 in runs and s + 6 in runs for s in (0, 9, 18)):
        out.append(('一氣通貫', 2 if closed else 1))
    ends = pair in YAOCHU and all(t in YAOCHU for t in tris) and all(r % 9 in (0, 6) for r in runs)
    if ends and runs:                             # 沒有順子就是混老頭、清老頭
        honors = pair >= 27 or any(t >= 27 for t in tris)
        out.append(('混全帶么九', 2 if closed else 1) if honors else ('純全帶么九', 3 if closed else 2))
    if not runs:
        out.append(('對對和', 2))
    if form['ankou'] == 3:
        out.append(('三暗刻', 2))
    if form['kans'] == 3:
        out.append(('三槓子', 2))
    if pair >= 31 and len(tris & {31, 32, 33}) == 2:
        out.append(('小三元', 2))
    return out


def _value(k: int, ctx: dict[str, Any]) -> int:
    """當對子的符：三元牌、自風、場風各 2 符，連風 4 符。"""
    return 2 if k >= 31 else 2 * (k == 27 + ctx['seat']) + 2 * (k == 27 + ctx['round'])


def _fu(form: dict[str, Any], ctx: dict[str, Any], pinfu: bool) -> int:
    if form['kind'] == 'pairs':
        return 25
    if pinfu:
        return 20 if ctx['tsumo'] else 30
    fu = 20 + _value(form['pair'], ctx) + sum(form['set_fu']) + (0 if form['wait'] in ('open', 'both') else 2)
    if ctx['tsumo']:
        fu += 2
    elif form['closed']:
        fu += 10
    return max(30, -(-fu // 10) * 10)             # 副露的平和形：20 符當 30 符算


def _forms(hand: list[int], melds: list[dict], win: int, tsumo: bool) -> Iterable[dict[str, Any]]:
    """每一種拆法，再加上「和的那張算在哪一組」。"""
    c, w = counts(hand), win >> 2
    every = counts([*hand, *(t for m in melds for t in m['tiles'])])
    closed = not any(m['type'] in OPEN for m in melds)
    base = {'all': every, 'win': w, 'closed': closed, 'kans': sum(m['type'] in KANS for m in melds)}
    if not melds:
        if is_kokushi(c):
            yield {**base, 'kind': 'kokushi'}
            return
        if is_seven_pairs(c):
            yield {**base, 'kind': 'pairs'}
    called = [(m['type'] != 'chi', min(m['tiles']) >> 2, m['type']) for m in melds]
    for pair, sets in splits(c):
        spots = [('single', None)] if pair == w else []
        for i, (tri, k) in enumerate(sets):
            if (tri, k) in sets[:i]:
                continue                          # 一樣的面子算一次就好
            if tri and k == w:
                spots.append(('both', i))
            elif not tri and k <= w <= k + 2:
                edge = w == k + 1 or (w == k + 2 and k % 9 == 0) or (w == k and k % 9 == 6)
                spots.append(('edge' if edge else 'open', i))
        for wait, at in spots:
            ankou, set_fu, tris, runs = 0, [], set(), []
            for i, (tri, k, kind) in enumerate([*((t, k, 'hand') for t, k in sets), *called]):
                if not tri:
                    runs.append(k)
                    continue
                tris.add(k)
                hidden = kind == 'ankan' or (kind == 'hand' and (tsumo or i != at))
                ankou += hidden
                set_fu.append((4 if k in YAOCHU else 2) * (2 if hidden else 1) * (4 if kind in KANS else 1))
            yield {**base, 'kind': 'normal', 'pair': pair, 'wait': wait, 'ankou': ankou, 'set_fu': set_fu, 'tris': tris, 'runs': runs}


def _rank(got: dict[str, Any]) -> tuple[int, int, int, int]:
    return got['base'], got['yakuman'], got['han'], got['fu']       # 跟累計役滿同分時算真的役滿


def evaluate(hand: list[int], melds: list[dict], win: int, ctx: dict[str, Any]) -> Optional[dict[str, Any]]:
    """這副牌和不和得了、值多少。hand 含和的那張(win)；沒有役回傳 None。

    ctx：tsumo、seat(自風 0..3)、round(場風)必填；riichi(1 立直、2 兩立直)、ippatsu、rinshan、chankan、last(海底 / 河底)、
    first(第一巡沒人鳴牌)、dora / ura(指示牌)、red(有沒有紅五)、three(三人麻將)、north(拔了幾張北)選填。
    回傳 {yaku: [[名稱, 翻]], han, fu, yakuman(幾倍，0 = 不是), base, limit}。
    """
    best = None
    for form in _forms(hand, melds, win, ctx['tsumo']):
        top = _yakuman(form, ctx)
        if top:
            n = sum(x for _, x in top)
            got = {'yaku': [[t, x] for t, x in top], 'han': 13 * n, 'fu': 0, 'yakuman': n, 'base': 8000 * n, 'limit': YAKUMAN_NAME.get(n, f'{n} 倍役滿')}
        else:
            if form['kind'] == 'kokushi':
                continue
            yaku = _common(form, ctx) + ([('七對子', 2)] if form['kind'] == 'pairs' else _shape(form, ctx))
            if not yaku:
                continue
            fu = _fu(form, ctx, any(t == '平和' for t, _ in yaku))
            tiles = [*hand, *(t for m in melds for t in m['tiles'])]
            for label, inds in (('寶牌', ctx.get('dora')), ('裡寶牌', ctx.get('ura') if ctx.get('riichi') else None)):
                hit = [dora_of(i, ctx.get('three', False)) for i in inds or ()]
                n = sum(form['all'][k] + ctx.get('north', 0) * (k == NORTH) for k in hit)
                if n:
                    yaku.append((label, n))
            reds = sum(t in RED for t in tiles) if ctx.get('red', True) else 0
            if reds:
                yaku.append(('紅寶牌', reds))
            if ctx.get('north'):
                yaku.append(('拔北', ctx['north']))           # 寶牌，不算役
            han = sum(x for _, x in yaku)
            base, limit = basic(han, fu)
            got = {'yaku': [[t, x] for t, x in yaku], 'han': han, 'fu': fu, 'yakuman': 0, 'base': base, 'limit': limit}
        if best is None or _rank(got) > _rank(best):
            best = got
    return best


# ── 立直後的暗槓 ──
def kan_keeps_wait(c: list[int], k: int, held: list[int]) -> bool:
    """立直後摸到第四張能不能暗槓：聽的牌不能變，而且不管和哪一張，那三張都只能當刻子用。c = 摸牌前手上的張數。"""
    before = waits(c, held)
    after = [n if i != k else 0 for i, n in enumerate(c)]
    if c[k] != 3 or not before or waits(after, [n + (i == k) for i, n in enumerate(held)]) != before:
        return False
    for w in before:
        c[w] += 1
        ok = all((True, k) in sets for _, sets in splits(c)) and not (sum(c) == 14 and is_seven_pairs(c))
        c[w] -= 1
        if not ok:
            return False
    return True
