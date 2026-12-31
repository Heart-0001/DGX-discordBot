"""代打(heart0001 的「🤖 代打」)專用的電腦：每一款都用自己最強的算法，跟大廳的難度、一般電腦無關。

- 西洋棋、象棋：Stockfish / Fairy-Stockfish(DGX `~/engines`，apt 套件解開來的)。沒有引擎就用 duel_ai 的「困難」。
- 拉密：games/rummy.py 的整桌最佳解(一般電腦也是用它)。試過再加模擬，85 局沒有比較會贏，所以不用。
- 麻將：一般電腦的牌效率 + 防守(riichi_ai.py)。模擬試過約 530 局(同一副牌山對照)，沒有比較好，一步的差別被運氣蓋掉，所以不用。
- 其他：蒙地卡羅。把「看不到的牌」照看得到的情報重新發很多次，每種走法都用一般電腦把整局模擬完，選平均結果最好的。
  絕對不偷看：每次模擬之前一定先經過 deal()，把別人的手牌、牌堆、身分重新發過。
- 每款要有：options(可以選的走法)、deal(重發看不到的)、value(這局對我多好)。第一個走法一定是一般電腦的選擇，
  別的走法要明顯比較好才換，所以算不出差別時不會比一般電腦差。

很吃 CPU，bot 一律用 ask()：開另一個行程，裡面再分給 WORKERS 個行程一起算。
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import random
import sys
import time
from itertools import combinations
from typing import Any, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINES = os.environ.get('BOARD_ENGINES') or os.path.expanduser('~/engines/usr/games')
WORKERS = max(1, min(8, (os.cpu_count() or 2) // 2)) if hasattr(os, 'fork') else 1
SECONDS = 3.0                 # 每一步想多久
SURE = 0.8                    # 要比一般電腦的選擇好幾個標準誤才換
FULL = {'uno': 2, 'harbor': 2, 'dusk': 2}      # 很快就算得準的，少想一點


# ══════════════ 每一款 ══════════════
class Kit:
    """一般的桌遊(繼承 BoardGame 的)。"""
    KEEP = 24                 # 最多比較幾種走法
    LIMIT = 4000
    SOFT = False              # 模擬到上限還沒打完：照當時的局面估，不算失敗

    def __init__(self, cls):
        self.cls = cls

    def load(self, state: dict):
        g = self.cls.from_dict(state)
        for i, p in enumerate(g.players):       # 模擬時全部由電腦打
            p['uid'] = i + 1
        g.s['logs'] = []
        return g

    def options(self, g, seat: int) -> list[dict]:
        return []

    def deal(self, g, seat: int, r: random.Random):
        """把 seat 看不到的東西重新發過。"""

    def act(self, g, seat: int, a: dict):
        g.act(seat + 1, a)

    def over(self, g) -> bool:
        return g.phase == 'gameover'

    def play(self, g):
        for _ in range(self.LIMIT):
            if self.over(g):
                return
            x = g.bot_extra()
            if x:
                g.act(x[0] + 1, x[1])
            else:
                seat = g.pending['seats'][0]
                g.act(seat + 1, g.bot_action(seat))
        if not self.SOFT:
            raise RuntimeError('模擬打不完')

    def value(self, g, seat: int) -> float:
        return len(g.s['winners']) ** -1 if seat in g.s['winners'] else 0.0


def regroup(pool: list, sizes: list[int], r: random.Random) -> list[list]:
    """洗牌後照張數分給每個人；剩下的接在最後一疊。"""
    r.shuffle(pool)
    out, at = [], 0
    for n in sizes:
        out.append(pool[at:at + n])
        at += n
    return [*out, pool[at:]]


class Uno(Kit):
    def options(self, g, seat):
        from games.uno import COLOR, COLORS, VALUE
        kind, hand = g.pending['kind'], g.players[seat]['hand']
        if kind == 'color':
            return [{'color': c} for c in COLORS]
        out, seen = [], set()
        for c in g.can(seat):
            if (COLOR[c], VALUE[c]) in seen:
                continue
            seen.add((COLOR[c], VALUE[c]))
            left = [x for x in hand if x != c]
            colors = [{'color': k} for k in COLORS if any(COLOR[x] == k for x in left) or not left] or [{'color': k} for k in COLORS] if COLOR[c] == 'w' else [{}]
            swap = g.s['options']['seven0'] and left and VALUE[c] == '7'
            who = [{'target': i} for i in range(len(g.players)) if i != seat] if swap else [{}]
            out += [{'card': c, **x, **y, **({'uno': True} if len(left) == 1 else {})} for x in colors for y in who]
        return out + {'turn': [{'draw': True}], 'drawn': [{'keep': True}], 'dare': [{'dare': True}, {'accept': True}]}[kind]

    def fix(self, a, g, seat):
        """一般電腦偶爾會忘記喊 UNO，代打不會。"""
        return {**a, 'uno': True} if 'card' in a and len(g.players[seat]['hand']) == 2 else a

    def deal(self, g, seat, r):
        from games.uno import COLOR
        s, others = g.s, [p for i, p in enumerate(g.players) if i != seat]
        d = s['dare']
        for _ in range(8):
            *hands, s['deck'] = regroup(s['deck'] + [c for p in others for c in p['hand']], [len(p['hand']) for p in others], r)
            for p, h in zip(others, hands):
                p['hand'] = h
            if not d or d['seat'] == seat:
                return
            d['bad'] = any(COLOR[c] == d['color'] for c in g.players[d['seat']]['hand'])
            if not d['bad'] or r.random() < 0.25:            # 手上有那個顏色還出 +4 是違規，多半不會這樣做
                return

    def value(self, g, seat):
        x = g.s['result']
        return 1 + x['gain'] / 1000 if x['seat'] == seat else -g.s['result']['gain'] / 1e5


class BigTwo(Kit):
    KEEP = 16

    def options(self, g, seat):
        from games.bigtwo_ai import discard, distinct
        hand = g.players[seat]['hand']
        if g.pending['kind'] == 'swap':
            low = [c for c in hand if c][:4]
            odd = discard(hand)
            return [{'cards': sorted(x)} for x in {(), *(tuple(odd[:k]) for k in (1, 2, 3)), *(tuple(low[:k]) for k in (1, 2, 3))}]
        legal = sorted(distinct(g.legal(seat)), key=lambda h: (-len(h[2]), h[1]))
        return [{'cards': list(h[2])} for h in legal] + ([] if g.why_no_pass(seat) else [{'pass': True}])

    def deal(self, g, seat, r):
        s, me = g.s, g.players[seat]
        others = [p for p in g.players if p is not me]
        if g.pending['kind'] == 'swap':                      # 別人是不是已經選好了、選什麼都不能看
            for p in others:
                p['give'] = None
            g.pending['seats'] = list(range(len(g.players)))
        free = [c for c in range(52) if c not in me['hand'] and c not in s['gone']]
        sizes = [len(p['hand']) for p in others]
        *hands, rest = regroup(free, sizes, r)
        if not s['gone'] and 0 in rest:                      # 梅花 3 一定有發出去
            h = r.choice(hands)
            h[h.index(h[0])] = 0
        for p, h in zip(others, hands):
            p['hand'] = sorted(h)
        if g.pending['kind'] == 'play' and not s['gone'] and 0 not in me['hand'] and not any(0 in p['hand'] for p in others):
            raise ValueError('沒有梅花 3')

    def value(self, g, seat):
        return g.points()[seat + 1] / 100 + (g.s['result']['seat'] == seat) * 0.3


class Harbor(Kit):
    KEEP = 30

    def options(self, g, seat):
        from games.harbor import price
        s, p, k = g.s, g.players[seat], g.pending['kind']
        if k == 'draft':
            if g.pending['mode'] == 2:
                return [{'role': a, 'discard': b} for a in s['pool'] for b in s['pool'] if a != b]
            return [{'role': r, 'discard': None} for r in s['pool']]
        if k == 'keep':
            return [{'card': c['id']} for c in s['turn']['drawn']]
        t, out = s['turn'], []
        r = t['rank']
        hand = list({c['key']: c for c in p['hand']}.values())
        if not t['took']:
            out += [{'action': 'gold'}] + ([{'action': 'cards'}] if s['deck'] or s['discard'] else [])
        if not t['income'] and g.income_amount(seat, r):
            out.append({'action': 'income'})
        out += [{'action': 'build', 'card': c['id']} for c in hand if not g.build_problem(seat, c)]
        if not t['ability']:
            if r in (1, 2):
                out += [{'action': 'ability', 'role': x} for x in g.role_targets(seat, r)]
            elif r == 3:
                out += [{'action': 'ability', 'target': i} for i in range(len(g.players)) if i != seat]
                if p['hand']:
                    out.append({'action': 'ability', 'cards': [c['id'] for c in p['hand']]})
                    dup = [c['id'] for c in p['hand'] if any(x['key'] == c['key'] for x in p['city'])]
                    dear = [c['id'] for c in p['hand'] if price(c) > p['gold'] + 1]
                    out += [{'action': 'ability', 'cards': x} for x in (dup, dear) if x and len(x) < len(p['hand'])]
            elif r == 8:
                hits = sorted(g.destroy_targets(seat), key=lambda h: (-len(g.players[h['seat']]['city']), h['cost']))
                out += [{'action': 'ability', 'target': h['seat'], 'card': h['card']} for h in hits[:10]]
        if g._has(seat, 'smithy') and not t['smithy'] and p['gold'] >= 2:
            out.append({'action': 'smithy'})
        if g._has(seat, 'pawnshop') and not t['pawnshop']:
            out += [{'action': 'pawnshop', 'card': c['id']} for c in hand]
        return out + ([{'action': 'end'}] if t['took'] else [])

    def deal(self, g, seat, r):
        s, n = g.s, len(g.players)
        others = [p for i, p in enumerate(g.players) if i != seat]
        *hands, s['deck'] = regroup(s['deck'] + [c for p in others for c in p['hand']], [len(p['hand']) for p in others], r)
        for p, h in zip(others, hands):
            p['hand'] = h
        # 角色：叫過號碼沒人回應的(除了被夜刃盯上的)就是沒有人拿
        me, draft = g.players[seat], s['stage'] == 'draft'
        shown = {x for p in others for x in p['shown']}
        free = [x for x in range(1, s['n_roles'] + 1) if x not in s['face_up'] and x not in me['roles'] and x not in shown]
        if draft:
            free = [x for x in free if x not in s['pool']]
        else:
            free = [x for x in free if x > s['rank'] or x == s['killed']]
        saw = set(me.get('saw') or ())                       # 我選的時候看到的那疊：在裡面的只可能是後面的人拿的
        order = [(s['crown0'] + i) % n for i in range(n)] if 'crown0' in s else []
        slots = [(i, k) for i, p in enumerate(g.players) if i != seat for k in range(len(p['roles']) - len(p['shown']))]
        for _ in range(40):
            r.shuffle(free)
            got = dict(zip(slots, free))
            if not saw or not order or n < 4 or all((x in saw) == (order.index(i) > order.index(seat)) for (i, _), x in got.items()):
                break
        for i, p in enumerate(g.players):
            if i != seat:
                p['roles'] = sorted([*p['shown'], *(x for (j, _), x in got.items() if j == i)])
        if draft and len(free) > len(slots) and s['face_down'] not in s['pool']:
            s['face_down'] = free[len(slots)]

    def value(self, g, seat):
        mine, best = g.s['scores'][seat]['total'], max(x['total'] for i, x in enumerate(g.s['scores']) if i != seat)
        return super().value(g, seat) + max(-20, min(20, mine - best)) / 100


class Dusk(Kit):
    KEEP = 26

    def options(self, g, seat):
        k, n = g.pending['kind'], len(g.players)
        if k == 'vote':
            return [{'approve': True}, {'approve': False}]
        if k == 'quest':
            return [{'success': True}] + ([{'success': False}] if g.evil(seat) else [])
        if k == 'mirror':
            return [{'target': i} for i in g.mirror_targets()]
        if k == 'assassin':
            return []
        if k == 'propose':
            teams = [list(t) for t in combinations(range(n), g.size())]
            known = g.known(seat)
            if g.evil(seat):
                bad = {i for i, x in known.items() if x == 'evil'} | {seat}
                need = g.fails_needed(g.s['quest'])
                teams.sort(key=lambda t: (abs(len(bad & set(t)) - need), seat not in t, random.random()))
            else:
                sus = g._suspicion(seat)
                teams.sort(key=lambda t: sum(sus[i] for i in t if i != seat) + 0.2 * (seat not in t))
            return [{'team': t} for t in teams]
        return []

    def decide(self, g, seat):
        """刺客：照每個人的投票、提名，算誰最像先知。"""
        if g.pending['kind'] != 'assassin':
            return None
        seen = {i for i, p in enumerate(g.players) if g.evil(i) and p['role'] != 'overlord'}

        def like(i):
            v = 0.0
            for h in g.s['history']:
                dirty = len(seen & set(h['team']))
                v += math.log(0.8 / 0.5 if h['votes'][i] == (not dirty) else 0.2 / 0.5)
                if h['leader'] == i:
                    v += math.log(0.3 if dirty else 1.6)
            return v
        return {'target': max((i for i in range(len(g.players)) if not g.evil(i)), key=like)}

    def deal(self, g, seat, r):
        s, n, k = g.s, len(g.players), g.pending['kind']
        if k == 'vote':                                      # 別人投了沒看得到，投什麼看不到
            s['votes'], g.pending['seats'] = {}, [seat, *(i for i in range(n) if i != seat)]
        elif k == 'quest':
            s['cards'], g.pending['seats'] = {}, [seat, *(i for i in s['team'] if i != seat)]
        fact = g.known(seat)
        roles = [p['role'] for p in g.players]
        mirror = [(x['target'], x['evil']) for x in s['mirror_log'] if x['by'] == seat]
        from games.dusk import ROLES
        bad = [x for i, x in enumerate(roles) if ROLES[x][1] and i != seat]
        good = [x for i, x in enumerate(roles) if not ROLES[x][1] and i != seat]
        others, mine = [i for i in range(n) if i != seat], g.evil(seat)
        teams, weights = [], []
        for c in combinations(others, len(bad)):
            c = set(c)
            if any((i in c) != evil for i, evil in mirror) or any(i not in c for i, x in fact.items() if x == 'evil'):
                continue
            full, w = c | ({seat} if mine else set()), 1.0
            for x in s['results']:
                hit = len(full & set(x['team']))
                w *= 0 if x['fails'] > hit else 0.7 ** x['fails'] * 0.35 ** (hit - x['fails'])
            for h in s['history'] if w else ():
                dirty = bool(full & set(h['team']))
                for i in c:
                    w *= 0.62 if h['votes'][i] == dirty else 0.38
            if w:
                teams.append(c)
                weights.append(w)
        for _ in range(400):
            c = r.choices(teams, weights)[0]
            r.shuffle(bad)
            r.shuffle(good)
            a, b = iter(bad), iter(good)
            for i in others:
                g.players[i]['role'] = next(a) if i in c else next(b)
            if g.known(seat) == fact:
                return
        raise ValueError('湊不出符合情報的身分')


class Castle(Kit):
    KEEP = 10
    ROUNDS = 3

    def options(self, g, seat):
        return [{'x': x, 'y': y, 'r': t, 'man': m} for _, x, y, t, m in g.ranked(seat)]

    def deal(self, g, seat, r):
        r.shuffle(g.s['bag'])

    def play(self, g):                                       # 整局打完太慢、運氣成分也大：只往後看幾輪，再估沒完成的值幾分
        for _ in range(self.ROUNDS * len(g.players)):
            if self.over(g):
                return
            seat = g.pending['seats'][0]
            g.act(seat + 1, g.bot_action(seat))

    def value(self, g, seat):
        pts, left = [p['score'] for p in g.players], len(g.s['bag'])
        if not self.over(g):
            reg = g._regs(g.grid())
            for x in g._uniq(reg):
                if x['men']:
                    done = sum(reg[c]['open'] == 0 for c in x['cities'])
                    v = 3 * done + 1.2 * (len(x['cities']) - done) if x['k'] == 'field' else g._hope(x['k'], len(x['cells']), x['shield'], x['open'], left)
                    for i in g.leaders(x):
                        pts[i] += v
            pts = [v + 0.8 * min(p['men'], 4) * min(1, left / 20) for v, p in zip(pts, g.players)]
        gap = pts[seat] - max(v for i, v in enumerate(pts) if i != seat)
        return 0.5 + 0.5 * math.erf(gap / (3 + 3 * math.sqrt(left / len(g.players)))) + gap / 2000


class Island(Kit):
    KEEP = 24
    LIMIT = 1000
    SOFT = True

    def options(self, g, seat):
        from games.island import NV
        s, k, p = g.s, g.pending['kind'], g.players[seat]
        can = g.can(seat)
        if k == 'town0':
            return [{'spot': v} for v in sorted((v for v in range(NV) if g._open(v)), key=lambda v: -g._worth(seat, v))[:16]]
        if k in ('road0', 'roads'):
            return [{'edge': e} for e in can['roads']]
        if k == 'robber':
            hits = [(h, t) for h, who in can['hexes'] for t in who or [None]]
            hits.sort(key=lambda x: x[1] is None)
            return [{'hex': h, **({'target': t} if t is not None else {})} for h, t in hits]
        if k == 'discard':
            out, need = [], s['owe'][str(seat)]
            for _ in range(10):
                pool = [i for i, n in enumerate(p['res']) for _ in range(n)]
                cut = random.sample(pool, need)
                out.append({'cards': [cut.count(i) for i in range(5)]})
            return out
        dev = []
        for d in can['dev']:
            if d == 'plenty':
                bank = s['bank']
                dev += [{'dev': d, 'get': [(i == a) + (i == b) for i in range(5)]} for a in range(5) for b in range(a, 5) if bank[a] > (a == b) and bank[b] and sum(bank) >= 2]
            elif d == 'mono':
                dev += [{'dev': d, 'res': i} for i in range(5)]
            else:
                dev.append({'dev': d})
        if k == 'roll':
            return [{'roll': True}] + dev
        if s['offer']:
            yes = [int(i) for i, y in s['offer']['said'].items() if y and g.has(int(i), s['offer']['want'])]
            return [{'do': 'deal', 'with': i} for i in yes] + [{'do': 'cancel'}]
        out = [{'do': 'end'}] + [{'do': 'city', 'spot': v} for v in can['cities']] + [{'do': 'town', 'spot': v} for v in can['towns']]
        out += [{'do': 'card'}] if can['card'] else []
        rates = g.rates(seat)
        out += [{'do': 'bank', 'give': a, 'get': b} for a in range(5) if p['res'][a] >= rates[a] for b in range(5) if a != b and s['bank'][b]]
        return out + dev + [{'do': 'road', 'edge': e} for e in can['roads']]

    def deal(self, g, seat, r):
        from games.island import BANK
        s, others = g.s, [p for i, p in enumerate(g.players) if i != seat]
        me = g.players[seat]
        pool = [k for k in range(5) for _ in range(BANK - s['bank'][k] - me['res'][k])]
        o, sure = s['offer'], {}
        for i, p in enumerate(g.players):                    # 剛答應交易的人，手上一定有那些資源
            if o and i != seat and i != s['turn'] and o['said'].get(str(i)):
                sure[i] = [k for k, n in enumerate(o['want']) for _ in range(n)]
                for k in sure[i]:
                    pool.remove(k)
        held = [sure.get(i, []) for i in range(len(g.players)) if i != seat]
        for p, x, h in zip(others, held, regroup(pool, [sum(p['res']) - len(x) for p, x in zip(others, held)], r)):
            p['res'] = [(x + h).count(k) for k in range(5)]
        cards = s['deck'] + [c for p in others for c in p['dev'] + p['fresh']]
        *hands, s['deck'] = regroup(cards, [n for p in others for n in (len(p['dev']), len(p['fresh']))], r)
        for i, p in enumerate(others):
            p['dev'], p['fresh'] = hands[2 * i], hands[2 * i + 1]

    def value(self, g, seat):
        goal = int(g.s['options']['goal'])
        return super().value(g, seat) + 0.15 * g.score(seat) / goal


class Frontier:
    """荒野槍聲：介面不一樣，另外接。"""
    KEEP = 24
    LIMIT = 4000

    def load(self, state):
        from games.frontier_logic import Game
        g = Game.from_dict(state)
        g.logs = []
        mem = state.get('ai_mem')
        if mem:
            g._ai_mem = {'seq': mem['seq'], 'sus': {int(k): v for k, v in mem['sus'].items()},
                         'grudge': {int(k): {int(a): b for a, b in v.items()} for k, v in mem['grudge'].items()}}
        return g

    def base(self, g, uid):
        from games.frontier_ai import choose_action, observe
        observe(g)
        return choose_action(g, uid, g.legal_actions(uid))

    def options(self, g, uid):
        from games.frontier_ai import card_value
        from games.frontier_cards import CARDS_BY_ID
        me, seen, out = g._player(uid), set(), []

        def key(c):
            return CARDS_BY_ID[c].key if c in CARDS_BY_ID else c
        acts = g.legal_actions(uid)
        cheap = {c: card_value(g, me, c) for c in me['hand']}
        acts.sort(key=lambda a: cheap.get(a.get('cost_card_id'), 0))      # 要多付一張的，付最沒用的
        judge = g.pending['kind'] in ('mira_scry', 'joe_pick', 'horseshoe_pick', 'market_pick', 'owen_give')
        for a in acts:
            k = json.dumps(a) if judge else (a.get('action'), a.get('char'), key(a.get('card_id')), a.get('target'), a.get('target_zone'), a.get('target_equip_id'))
            if k not in seen:
                seen.add(k)
                out.append(a)
        if len(out) > self.KEEP:
            out = random.sample(out, self.KEEP)
        return out

    def deal(self, g, uid, r):
        me = g._player(uid)
        others = [p for p in g.players if p is not me]
        *hands, g.deck = regroup(g.deck + [c for p in others for c in p['hand']], [len(p['hand']) for p in others], r)
        for p, h in zip(others, hands):
            p['hand'] = h
        r.shuffle(g.event_deck) if len(g.event_deck) < 2 else g.event_deck.__setitem__(slice(1, None), r.sample(g.event_deck[1:], len(g.event_deck) - 1))
        hide = [p for p in others if not p['role_revealed'] and p['uid'] not in (me.get('peeked_roles') or [])]
        roles, sus = [p['role'] for p in hide], getattr(g, '_ai_mem', {}).get('sus', {})
        r.shuffle(hide)
        for p in hide:                                       # 打過警長的人比較像歹徒
            x = sus.get(p['uid'], 0)
            w = [math.exp({'outlaw': 0.6, 'deputy': -0.9, 'renegade': 0.0}.get(k, 0) * x) for k in roles]
            p['role'] = roles.pop(r.choices(range(len(roles)), w)[0])

    def act(self, g, uid, a):
        g.act(uid, a)

    def over(self, g):
        return g.phase == 'gameover'

    def play(self, g):
        for _ in range(self.LIMIT):
            if g.phase == 'gameover':
                return
            w = g.pending
            g.act(u := w['uid'] if w.get('uid') is not None else w['uids'][0], self.base(g, u))
        raise RuntimeError('模擬打不完')

    def value(self, g, uid):
        return float(uid in g.winner_uids)


_KITS = {'uno': Uno, 'bigtwo': BigTwo, 'harbor': Harbor, 'dusk': Dusk, 'castle': Castle, 'island': Island}
GAMES = (*_KITS, 'frontier')


def kit(name: str):
    if name == 'frontier':
        return Frontier()
    mod = __import__(f'games.{name}', fromlist=['x'])
    return _KITS[name](next(c for c in vars(mod).values() if isinstance(c, type) and getattr(c, 'KEY', '') == name))


# ══════════════ 模擬 ══════════════
def _worlds(job: tuple) -> list[list[Optional[float]]]:
    """一個行程的工作：從第 start 種發牌開始，每種發牌把每個走法各打完一次，直到時間到。"""
    name, text, seat, acts, start, step, end, count = job
    k, out, seed = kit(name), [], start
    while time.time() < end and (count is None or len(out) < count):
        row: list[Optional[float]] = []
        for a in acts:
            try:
                g = k.load(json.loads(text))
                r = random.Random(seed)
                k.deal(g, seat, r)
                g.rng = r
                random.seed(seed)
                k.act(g, seat, a)
                k.play(g)
                row.append(k.value(g, seat))
            except Exception as e:                           # 這種發牌打不下去就不算
                _worlds.fail = repr(e)
                row = []
                break
            if time.time() > end + 0.25 and out:
                row = []
                break
        out.append(row)
        seed += step
    return [x for x in out if x]


_worlds.fail = ''


def pick(name: str, state: dict, seat: int, seconds: float = SECONDS, pool=None, workers: int = 1, count: Optional[int] = None) -> dict:
    """想好一步。count = 每一輪每個行程只模擬幾種發牌(測試用，結果固定)。"""
    k, text = kit(name), json.dumps(state)
    g = k.load(json.loads(text))
    fix = getattr(k, 'fix', lambda a, *_: a)
    sure = k.decide(g, seat) if hasattr(k, 'decide') else None
    if sure:
        return sure
    base = fix(k.base(g, seat) if name == 'frontier' else g.bot_action(seat), g, seat)
    acts = [base]
    for a in k.options(k.load(json.loads(text)), seat):
        a = fix(a, g, seat)
        if a not in acts:
            acts.append(a)
    acts = acts[:k.KEEP + 1]
    pick.info = {'acts': len(acts), 'worlds': 0, 'base': True}
    if len(acts) == 1:
        return base
    alive, rows, start = list(range(len(acts))), {i: [] for i in range(len(acts))}, random.randrange(1 << 30)
    rounds = max(1, math.ceil(math.log2(len(acts))))
    stop = time.time() + seconds
    for n in range(rounds):                                  # 每一輪刷掉一半，時間留給還分不出高下的
        now = time.time()
        end = now + (stop - now) / (rounds - n)
        jobs = [(name, text, seat, [acts[i] for i in alive], start + w, workers, end, count) for w in range(workers)]
        got = [x for part in (pool.map(_worlds, jobs) if pool else map(_worlds, jobs)) for x in part]
        start += 1_000_003
        for x in got:
            for i, v in zip(alive, x):
                rows[i].append(v)
        pick.info['worlds'] += len(got)
        if not got:
            continue
        rank = sorted(alive, key=lambda i: -sum(rows[i]) / len(rows[i]))
        alive = sorted({0, *rank[:max(2, math.ceil(len(alive) / 2))]})
        if len(alive) <= 1:
            break
    best, edge = 0, 0.0
    for i in alive[1:]:
        d = [a - b for a, b in zip(rows[i], rows[0])]        # 同一種發牌比同一種發牌，運氣的影響會抵銷
        if len(d) < 10:                                      # 模擬太少，差別多半是運氣
            continue
        m = sum(d) / len(d)
        se = math.sqrt(sum((x - m) ** 2 for x in d) / (len(d) - 1) / len(d))
        if m > SURE * se and m > edge:
            best, edge = i, m
    pick.info.update(base=best == 0, edge=edge, fail=_worlds.fail)
    return acts[best]


# ══════════════ 棋類引擎 ══════════════
def _square(game: str, i: int) -> str:
    w, h = (8, 8) if game == 'chess' else (9, 10)
    return 'abcdefghi'[i % w] + str(h - i // w)


def to_uci(game: str, m: list) -> str:
    return _square(game, m[0]) + _square(game, m[1]) + ((m[2] or '') if len(m) > 2 else '')


def from_uci(game: str, text: str) -> dict:
    w, h = (8, 8) if game == 'chess' else (9, 10)
    cut = next((i for i in range(2, len(text)) if text[i].isalpha()), len(text))
    f, t = text[:cut], text[cut:]
    promo = t[-1] if t[-1].isalpha() else None
    t = t[:-1] if promo else t

    def index(s):
        return (h - int(s[1:])) * w + 'abcdefghi'.index(s[0])
    return {'f': index(f), 't': index(t), **({'p': promo} if promo else {})}


async def engine(game: str, moves: list, seconds: float) -> dict:
    exe = os.path.join(ENGINES, 'stockfish' if game == 'chess' else 'fairy-stockfish')
    p = await asyncio.create_subprocess_exec('nice', '-n', '10', exe, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        say = ['uci', f'setoption name Threads value {max(1, min(6, WORKERS))}', 'setoption name Hash value 128']
        say += ['setoption name UCI_Variant value xiangqi'] if game == 'xiangqi' else []
        say += ['position startpos' + (' moves ' + ' '.join(to_uci(game, m) for m in moves) if moves else ''), f'go movetime {int(seconds * 1000)}']
        p.stdin.write(('\n'.join(say) + '\n').encode())
        await p.stdin.drain()

        async def answer():
            while line := (await p.stdout.readline()).decode():
                if line.startswith('bestmove'):
                    return line.split()[1]
            raise RuntimeError('引擎沒有回答')
        got = await asyncio.wait_for(answer(), seconds + 8)
    finally:
        if p.returncode is None:
            p.kill()
        await p.wait()
    a = from_uci(game, got)
    from games.duel_ai import RULES
    pos = RULES[game]()
    for m in moves:
        pos.play(pos.parse(*m))
    m, me = pos.parse(a['f'], a['t'], a.get('p')), pos.turn
    if m not in pos.legal():
        raise RuntimeError(f'引擎走了不合法的 {got}')
    pos.play(m)
    end = pos.outcome()
    if end and end[0] == 1 - me:                             # 我們的長將規則會判輸的走法
        raise RuntimeError(f'引擎走 {got} 會被判負')
    return a


# ══════════════ 給房間用 ══════════════
def extra(name: str, g, seat: int) -> Optional[dict]:
    """還沒輪到也要做的事(抓沒喊 UNO 的、搶出、回覆交易)。同一步要每次都回傳一樣的。"""
    if g.phase == 'gameover' or not g.pending:
        return None
    if name == 'uno':
        if g.s['open'] is not None:
            return {'action': 'uno' if g.s['open'] == seat else 'catch'}
        rush = g.jumps(seat) if seat not in g.pending['seats'] else []
        if rush:
            left = len(g.players[seat]['hand']) - 1
            swap = min((i for i in range(len(g.players)) if i != seat), key=lambda i: (len(g.players[i]['hand']), i))
            return {'action': 'jump', 'card': rush[0], 'target': swap, **({'uno': True} if left == 1 else {})}
    if name == 'island':
        o = g.s['offer']
        if o and seat != g.s['turn'] and str(seat) not in o['said']:
            return {'action': 'yes' if g.has(seat, o['want']) and g._like(seat, g.s['turn'], o['want'], o['give']) else 'no', 'no': o['no']}
    return None


async def ask(name: str, g, seat: int, left: Optional[float] = None) -> dict:
    """代打的下一步。left = 這一步還剩幾秒。seat：荒野槍聲是 uid，其他是座位。"""
    room = max(0.3, (left - 3) / 2) if left is not None else 99
    if name in ('chess', 'xiangqi'):
        try:
            return await engine(name, list(g.s['moves']), min(2.0, room, *([left / 25] if left is not None and g.s['clock'] else [])))
        except Exception as e:
            log().warning(f'🎲 {name} 引擎不能用，改用內建的困難: {e!r}')
            from games import duel_ai
            return await duel_ai.ask(name, list(g.s['moves']), 'hard')
    if name not in GAMES:
        return await g.think(seat)
    state = g.to_dict()
    if name == 'frontier':
        state = {**state, 'ai_mem': getattr(g, '_ai_mem', None)}
    seconds = min(FULL.get(name, SECONDS), room)
    text = json.dumps([name, state, seat, seconds]).encode()      # 要在 await 之前：等的時候局面可能會變
    p = await asyncio.create_subprocess_exec(sys.executable, '-m', 'games.best', cwd=ROOT, stdin=asyncio.subprocess.PIPE,
                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, start_new_session=hasattr(os, 'fork'))
    try:
        out, err = await asyncio.wait_for(p.communicate(text), seconds + 12)
    finally:
        if p.returncode is None:
            _kill(p)
    if p.returncode:
        raise RuntimeError(f'代打想到一半掛了: {err.decode(errors="replace")[-400:]}')
    a, info = json.loads(out)
    log().info(f'🤖 代打 {name}: {info}')
    return a


def _kill(p):
    """連分出去的行程一起停。"""
    if hasattr(os, 'killpg'):
        try:
            os.killpg(p.pid, 9)
            return
        except ProcessLookupError:
            pass
    p.kill()


def log():
    import logging
    return logging.getLogger(__name__)


def main():
    if hasattr(os, 'nice'):
        os.nice(10)                                          # 讓音樂和 bot 優先
    name, state, seat, seconds = json.load(sys.stdin)
    if WORKERS > 1:
        import multiprocessing as mp
        kit(name)                                            # 先載入好再分出去
        with mp.get_context('fork').Pool(WORKERS) as pool:
            a = pick(name, state, seat, seconds, pool, WORKERS)
    else:
        a = pick(name, state, seat, seconds)
    print(json.dumps([a, pick.info]))


if __name__ == '__main__':
    main()
