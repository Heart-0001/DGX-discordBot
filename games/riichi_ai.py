"""日本麻將的電腦：只看自己看得到的牌(game.seen)，不偷看。牌效率為主，有人立直而自己還遠就改打安全牌。"""
from __future__ import annotations

from typing import Any, Optional

from games import riichi_rules as R

DRAGONS = (31, 32, 33)
RANK_RISK = (5, 8, 10, 12, 12, 12, 10, 8, 5)          # 無筋時 1~9 打出去的危險程度


def choose(g, seat: int) -> dict[str, Any]:
    kind = g.pending['kind']
    if kind == 'end':
        return {'do': 'ready'}
    if kind == 'call':
        return _call(g, seat, next(o for i, o in g.pending['opts'] if i == seat))
    return _turn(g, seat, g.pending['opts'])


# ── 手牌評估 ──
def _values(g, seat: int) -> set[int]:
    """碰了就有役的牌種。"""
    return {*DRAGONS, 27 + g.wind(seat), 27 + g.s['round']}


def _plans(g, seat: int, melds: list[dict], c: list[int]) -> list[Optional[frozenset]]:
    """鳴牌之後靠什麼役和：None = 已經有役(或門清)，隨便湊；不然是只能用的牌種。空的 = 沒有役可以做。"""
    if not any(m['type'] in R.OPEN for m in melds):
        return [None]
    val = _values(g, seat)
    if any(m['type'] != 'chi' and m['tiles'][0] >> 2 in val for m in melds) or any(c[k] >= 3 for k in val):
        return [None]
    used = {t >> 2 for m in melds for t in m['tiles']}
    out: list[Optional[frozenset]] = []
    if not used & R.YAOCHU:
        out.append(frozenset(range(34)) - R.YAOCHU)
    suits = {k // 9 for k in used if k < 27}
    if len(suits) == 1:
        n = suits.pop() * 9
        out.append(frozenset([*range(n, n + 9), *range(27, 34)]))
    if all(m['type'] != 'chi' for m in melds) and len(melds) >= 2 and sum(n >= 2 for n in c) >= 5 - len(melds):
        out.append(None)                                      # 對對和
    return out


def _far(g, c: list[int], melds: int, plans: list[Optional[frozenset]]) -> int:
    return min((R.shanten(c if p is None else [n if k in p else 0 for k, n in enumerate(c)], melds, g.three) for p in plans), default=9)


def _keep(g, seat: int, tile: int, c: list[int]) -> float:
    """留著這張的價值(寶牌、紅五、役牌對子)；拿來決定差不多的時候打哪張。"""
    k = tile >> 2
    v = 5.0 * sum(R.dora_of(d, g.three) == k for d in g.s['dora'][:g.s['dora_n']]) + 4.0 * (tile in R.RED and g.s['options']['red'])
    if k in _values(g, seat):
        v += 3 if c[k] == 2 else 1
    if k < 27:
        v += 1.5 - abs(k % 9 - 4) * 0.3                       # 中張比較好用
    return v


def _worth(g, seat: int) -> int:
    """手上大概有幾翻的寶牌。"""
    p = g.players[seat]
    tiles = [*p['hand'], *(t for m in p['melds'] for t in m['tiles'])]
    dora = [R.dora_of(d, g.three) for d in g.s['dora'][:g.s['dora_n']]]
    return sum((t >> 2) in dora for t in tiles for _ in range(dora.count(t >> 2) or 0)) + sum(t in R.RED for t in tiles) * g.s['options']['red'] \
        + len(p['north']) * (1 + dora.count(R.NORTH))


# ── 防守 ──
def _risk(g, foe: dict, k: int, seen: list[int]) -> float:
    safe = {x['t'] >> 2 for x in foe['river']} | set(foe['safe'])
    if k in safe:
        return 0
    if k >= 27 or (g.three and k < 9):                        # 三人的一萬、九萬不能組順子，跟字牌一樣
        return (7, 6, 3, 1, 0)[seen[k]]
    r, n = k % 9, float(RANK_RISK[k % 9])
    side = [x for x in (r - 3, r + 3) if 0 <= x < 9]
    ok = sum(k - r + x in safe for x in side)
    if ok == len(side):
        n *= 0.25
    elif ok:
        n *= 0.7
    return n * (0.5 if seen[k] >= 3 else 1)


def _threats(g, seat: int) -> list[dict]:
    return [p for i, p in enumerate(g.players) if i != seat and (p['riichi'] or sum(m['type'] != 'ankan' for m in p['melds']) >= 3)]


# ── 自己的回合 ──
def _turn(g, seat: int, o: dict) -> dict[str, Any]:
    p = g.players[seat]
    if o['tsumo']:
        return {'do': 'tsumo'}
    c, n = R.counts(p['hand']), len(p['melds'])
    plans = _plans(g, seat, p['melds'], c)
    if o['nine'] and _far(g, c, n, plans) > 3:
        return {'do': 'nine'}
    if o['north'] and _pull(g, p, c, n, plans):
        return {'do': 'north'}
    foes = _threats(g, seat)
    for x in o['kans']:                                       # 槓：不會離聽牌更遠、沒人立直才槓
        k = x['k']
        rest = [0 if i == k else v for i, v in enumerate(c)]
        if (p['riichi'] or not foes) and _far(g, rest, n + (x['type'] == 'ankan'), plans) <= _far(g, c, n, plans):
            return {'do': 'kan', 'k': k}
    if len(o['discards']) == 1:
        return {'do': 'discard', 'tile': o['discards'][0]}
    seen = g.seen(seat)
    rows = []
    for t in {(t >> 2, t in R.RED): t for t in o['discards']}.values():
        k = t >> 2
        c[k] -= 1
        far = _far(g, c, n, plans)
        rows.append([far, k, t])
        c[k] += 1
    best = min(r[0] for r in rows)
    risk = {r[2]: sum(_risk(g, f, r[1], seen) for f in foes) for r in rows}
    push = not foes or best <= 0 or (best == 1 and _worth(g, seat) >= 2)
    if not push:
        return {'do': 'discard', 'tile': min(rows, key=lambda r: (risk[r[2]], r[0], _keep(g, seat, r[2], c)))[2]}

    def score(r) -> float:
        far, k, t = r
        c[k] -= 1
        good = sum(4 - seen[d] for d in range(34) if seen[d] < 4 and _better(g, c, d, n, plans, far))
        c[k] += 1
        return good - _keep(g, seat, t, c) * (1.2 if best <= 1 else 1) - risk[t] * 0.6
    tile = max((r for r in rows if r[0] == best), key=score)[2]
    if best == 0 and tile in o['riichi'] and len(g.s['wall']) >= 6:
        held = [x for x in p['hand'] if x != tile]
        left = sum(4 - seen[w] for w in R.waits(R.counts(held), [v - (k == tile >> 2) for k, v in enumerate(g._held(p))]))
        if left:
            return {'do': 'riichi', 'tile': tile}
    return {'do': 'discard', 'tile': tile}


def _pull(g, p: dict, c: list[int], n: int, plans: list) -> bool:
    """拔北幾乎都賺；只有拔了會離和牌更遠(北是刻子、聽牌的將、國士)才留著。"""
    if p['riichi']:
        return True
    now = _far(g, c, n, plans)
    c[R.NORTH] -= 1
    after = _far(g, c, n, plans)
    c[R.NORTH] += 1
    return after <= now or (now >= 2 and c[R.NORTH] == 2 and sum(c[k] > 0 for k in R.YAOCHU) < 10)


def _better(g, c: list[int], d: int, n: int, plans: list, far: int) -> bool:
    c[d] += 1
    ok = _far(g, c, n, plans) < far
    c[d] -= 1
    return ok


# ── 別人打的牌 ──
def _call(g, seat: int, o: dict) -> dict[str, Any]:
    if o.get('ron'):
        return {'do': 'ron'}
    p, tile = g.players[seat], g.pending['tile']
    c, n = R.counts(p['hand']), len(p['melds'])
    now = _far(g, c, n, _plans(g, seat, p['melds'], c))
    if now == 0 or (_threats(g, seat) and now >= 2):
        return {'do': 'pass'}
    picks = []
    for do in ('pon', 'chi'):
        for use in o.get(do, []):
            rest = [t for t in p['hand'] if t not in use]
            c2 = R.counts(rest)
            melds = [*p['melds'], {'type': do, 'tiles': [*use, tile]}]
            plans = _plans(g, seat, melds, c2)
            ban = [tile >> 2] if do == 'pon' else g._swap(tile >> 2, min([*use, tile]) >> 2)
            far = 9
            for k in {t >> 2 for t in rest} - set(ban):
                c2[k] -= 1
                far = min(far, _far(g, c2, n + 1, plans))
                c2[k] += 1
            sure = None in plans
            # 有役的碰(役牌)門清三向聽以內就碰；靠斷么、染手的要真的比較近
            if far < now and (sure or far <= 2):
                picks.append((far, not sure, sum(t in R.RED for t in use) * -1, {'do': do, 'tiles': use}))
    if not picks:
        return {'do': 'pass'}
    far, unsure, _, act = min(picks, key=lambda x: x[:3])
    if not p['melds'] and unsure and now >= 3 and _worth(g, seat) == 0:
        return {'do': 'pass'}
    return act
