"""拓荒島：卡坦島基本版的玩法，名稱和美術自己做。規則出處在 tools/BOARD_PROTOCOL.md。

資源一律是長度 5 的清單 [木, 磚, 羊, 麥, 礦]。路口 0..53、路段 0..71、地形 0..18 的座標在 GEO(也輸出給前端)。
步驟：開局 town0 → road0(蛇形兩輪)；每回合 roll → (discard → robber) → main；鋪路卡是 roads。
別人回覆交易用 any_yes / any_no，不會換步驟；電腦的回覆在出價當下就決定好(offer.bots)。
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Optional

from games.board_base import BoardError, BoardGame, keep_seats

RES = ('木材', '磚塊', '羊毛', '小麥', '礦石')
WOOD, BRICK, SHEEP, WHEAT, ORE = range(5)
DESERT = 5
LAND = [WOOD] * 4 + [BRICK] * 3 + [SHEEP] * 4 + [WHEAT] * 4 + [ORE] * 3 + [DESERT]
CHIPS = [2, 3, 3, 4, 4, 5, 5, 6, 6, 8, 8, 9, 9, 10, 10, 11, 11, 12]
PORTS = [None] * 4 + [0, 1, 2, 3, 4]                    # None = 什麼都能 3 換 1；數字 = 那種資源 2 換 1
COST = {'road': [1, 1, 0, 0, 0], 'town': [1, 1, 1, 1, 0], 'city': [0, 0, 0, 2, 3], 'card': [0, 0, 1, 1, 1]}
DEV = ['knight'] * 14 + ['vp'] * 5 + ['road'] * 2 + ['plenty'] * 2 + ['mono'] * 2
DEV_NAMES = {'knight': '巡守', 'vp': '勝利點', 'road': '鋪路', 'plenty': '豐收', 'mono': '壟斷'}
MAX_ROAD, MAX_TOWN, MAX_CITY, BANK, MAX_OFFER = 15, 5, 4, 19, 8
T_SETUP, T_ROLL, T_PICK, T_MAIN = 60, 30, 45, 120


def _geo():
    """六角形尖角朝上。x 的單位 = 半個格寬，y 的單位 = 半個邊長，全部是整數，相鄰格子的頂點會剛好重疊。"""
    hexes = [(2 * q + r, 3 * r, q, r) for r in range(-2, 3) for q in range(-2, 3) if abs(q + r) <= 2]
    ring = ((0, -2), (1, -1), (1, 1), (0, 2), (-1, 1), (-1, -1))                    # 從上面的角開始順時針
    spots = sorted({(x + a, y + b) for x, y, *_ in hexes for a, b in ring}, key=lambda p: (p[1], p[0]))
    at = {p: i for i, p in enumerate(spots)}
    corners = [[at[x + a, y + b] for a, b in ring] for x, y, *_ in hexes]
    count = Counter(tuple(sorted((c[i], c[(i + 1) % 6]))) for c in corners for i in range(6))
    edges = sorted(count)
    idx = {e: i for i, e in enumerate(edges)}
    # 海岸線順時針走一圈，港口照標準外框的間隔(3、4、3 重複三次)
    order = [(0, -2), (1, -2), (2, -2), (2, -1), (2, 0), (1, 1), (0, 2), (-1, 2), (-2, 2), (-2, 1), (-2, 0), (-1, -1)]
    pos = {(q, r): i for i, (_, _, q, r) in enumerate(hexes)}
    coast = []
    for n, qr in enumerate(order):
        start = (5, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5)[n]                              # 這塊從哪一邊開始靠海
        for k in range(3 if n % 2 == 0 else 2):
            c, i = corners[pos[qr]], (start + k - 1) % 6
            coast.append((idx[tuple(sorted((c[i], c[(i + 1) % 6])))], pos[qr]))
    ports = [coast[i] for i in (1, 4, 8, 11, 14, 18, 21, 24, 28)]
    return hexes, spots, corners, edges, idx, coast, ports


_HEX, _SPOT, CORNERS, EDGES, _EDGE_AT, _COAST, _PORT = _geo()
GEO = {'hex': [[x, y] for x, y, *_ in _HEX], 'spot': [list(p) for p in _SPOT], 'edge': [list(e) for e in EDGES],
       'port': [list(p) for p in _PORT]}                 # port = [路段, 靠哪塊地形]
NV, NE = len(_SPOT), len(EDGES)
AT_SPOT = [[h for h in range(19) if v in CORNERS[h]] for v in range(NV)]              # 路口旁邊的地形
LINKS = [[(e, a + b - v) for e, (a, b) in enumerate(EDGES) if v in (a, b)] for v in range(NV)]     # 路口 → (路段, 另一頭)
NEAR = [[h for h in range(19) if h != i and set(CORNERS[h]) & set(CORNERS[i])] for i in range(19)]
PIPS = [0, 0, 1, 2, 3, 4, 5, 0, 5, 4, 3, 2, 1]


def text(res: list[int]) -> str:
    return '、'.join(f'{n} {RES[i]}' for i, n in enumerate(res) if n)


class IslandGame(BoardGame):
    KEY = 'island'
    MIN, MAX = 2, 4
    OPTIONS = {'goal': ('10', '8', '12'), 'kind': False}         # kind = 對手公開分數不到 3 分時，盜賊不能找他
    ANYTIME = RACE = frozenset({'yes', 'no'})
    seating = classmethod(keep_seats)

    def setup(self):
        s, r, n = self.s, self.rng, len(self.players)
        land = LAND[:]
        r.shuffle(land)
        while True:                                              # 6 和 8 不能相鄰，一樣的數字也不要貼在一起
            chips = CHIPS[:]
            r.shuffle(chips)
            it = iter(chips)
            nums = [0 if t == DESERT else next(it) for t in land]
            if not any(nums[j] and (nums[i] == nums[j] or {nums[i], nums[j]} <= {6, 8}) for i in range(19) for j in NEAR[i]):
                break
        ports, deck = PORTS[:], DEV[:]
        r.shuffle(ports)
        r.shuffle(deck)
        for p in self.players:
            p.update(res=[0] * 5, dev=[], fresh=[], knights=0)
        first = r.randrange(n)
        order = [(first + i) % n for i in range(n)]
        s.update(land=land, nums=nums, ports=ports, robber=land.index(DESERT), roads=[None] * NE, spots=[None] * NV,     # spots[v] = [座位, 1 或 2]
                 bank=[BANK] * 5, deck=deck, dice=None, rolls=[0] * 13, order=order + order[::-1], last=None, turn=first, played=False,
                 rolled=False, longest=None, army=None, offer=None, offers=0, owe={}, free=0, stole=None, acts=[], result=None)
        self.log(f'🎲 {self.name(first)} 先放')
        self.set_pending('town0', [first], T_SETUP)

    # ── 小工具 ──
    def _note(self, seat: int, do: str, **kw):
        acts = self.s['acts']
        acts.append({'id': acts[-1]['id'] + 1 if acts else 1, 'seat': seat, 'do': do, **kw})
        del acts[:-14]

    def built(self, seat: int, kind: int) -> list[int]:
        return [v for v, x in enumerate(self.s['spots']) if x and x == [seat, kind]]

    def roads_of(self, seat: int) -> list[int]:
        return [e for e, x in enumerate(self.s['roads']) if x == seat]

    def score(self, seat: int, secret: bool = True) -> int:
        s = self.s
        return (len(self.built(seat, 1)) + 2 * len(self.built(seat, 2)) + 2 * (s['longest'] == seat) + 2 * (s['army'] == seat)
                + (self.players[seat]['dev'].count('vp') + self.players[seat]['fresh'].count('vp') if secret else 0))

    def has(self, seat: int, cost: list[int]) -> bool:
        return all(a >= b for a, b in zip(self.players[seat]['res'], cost))

    def _pay(self, seat: int, cost: list[int], back: int = 1):
        """付給銀行；back = -1 是從銀行拿。"""
        for i, c in enumerate(cost):
            self.players[seat]['res'][i] -= c * back
            self.s['bank'][i] += c * back

    def rates(self, seat: int) -> list[int]:
        out = [4] * 5
        for (e, _), kind in zip(_PORT, self.s['ports']):
            if any(self.s['spots'][v] and self.s['spots'][v][0] == seat for v in EDGES[e]):
                out = [min(x, 3) for x in out] if kind is None else [2 if i == kind else x for i, x in enumerate(out)]
        return out

    def _open(self, v: int) -> bool:
        """這個路口和隔壁路口都沒有房子。"""
        return self.s['spots'][v] is None and all(self.s['spots'][u] is None for _, u in LINKS[v])

    def town_spots(self, seat: int) -> list[int]:
        if len(self.built(seat, 1)) >= MAX_TOWN:
            return []
        return [v for v in range(NV) if self._open(v) and any(self.s['roads'][e] == seat for e, _ in LINKS[v])]

    def road_spots(self, seat: int) -> list[int]:
        s = self.s
        if len(self.roads_of(seat)) >= MAX_ROAD:
            return []

        def joins(v):                                            # 別人的房子會擋住，不能從那裡接過去
            x = s['spots'][v]
            return x[0] == seat if x else any(s['roads'][e] == seat for e, _ in LINKS[v])
        return [e for e in range(NE) if s['roads'][e] is None and any(map(joins, EDGES[e]))]

    def road_length(self, seat: int) -> int:
        s = self.s
        mine = {e for e, x in enumerate(s['roads']) if x == seat}

        def walk(v, used):
            if used and s['spots'][v] and s['spots'][v][0] != seat:
                return len(used)
            return max([len(used), *(walk(u, used | {e}) for e, u in LINKS[v] if e in mine and e not in used)])
        return max((walk(v, frozenset()) for v in {v for e in mine for v in EDGES[e]}), default=0)

    def _longest(self):
        s, old = self.s, self.s['longest']
        size = [self.road_length(i) for i in range(len(self.players))]
        top = max(size)
        best = [i for i, x in enumerate(size) if x == top] if top >= 5 else []
        s['longest'] = old if old in best else best[0] if len(best) == 1 else None
        if s['longest'] != old:
            if s['longest'] is None:
                self.log('🛤️ 最長道路沒有人拿')
            else:
                self.log(f'🛤️ {self.name(s["longest"])} 拿到最長道路（{top} 段）')
                self.announce('🛤️', f'{self.name(s["longest"])} 拿到最長道路', f'連續 {top} 段，+2 分')

    # ── 開局 ──
    def _int(self, a: dict, key: str, allowed: list[int], why: str) -> int:
        v = a.get(key)
        if type(v) is not int or v not in allowed:
            raise BoardError(why)
        return v

    def do_town0(self, seat: int, a: dict):
        s = self.s
        v = self._int(a, 'spot', [v for v in range(NV) if self._open(v)], '這裡不能蓋，房子之間至少要隔一個路口')
        s['spots'][v], s['last'] = [seat, 1], v
        self._note(seat, 'town', at=v)
        if len(s['order']) <= len(self.players):                 # 第二間：拿旁邊的資源
            got = [0] * 5
            for h in AT_SPOT[v]:
                if s['land'][h] != DESERT:
                    got[s['land'][h]] += 1
            self._pay(seat, got, -1)
            self.log(f'{self.name(seat)} 蓋第二個村莊' + (f'，拿到 {text(got)}' if any(got) else ''))
            self._note(seat, 'get', res=got)
        else:
            self.log(f'{self.name(seat)} 蓋第一個村莊')
        self.set_pending('road0', [seat], T_SETUP)

    def do_road0(self, seat: int, a: dict):
        s = self.s
        e = self._int(a, 'edge', [e for e, _ in LINKS[s['last']]], '道路要接在剛蓋的村莊旁邊')
        s['roads'][e] = seat
        self._note(seat, 'road', at=e)
        s['order'].pop(0)
        if s['order']:
            self.set_pending('town0', [s['order'][0]], T_SETUP)
        else:
            self._begin(s['turn'])

    # ── 回合 ──
    def _begin(self, seat: int):
        s = self.s
        s.update(turn=seat, played=False, rolled=False, offer=None, offers=0, free=0, stole=None)
        for p in self.players:
            p['dev'] += p['fresh']
            p['fresh'] = []
        if not self._won(seat):
            self.set_pending('roll', [seat], T_ROLL)

    def _won(self, seat: int) -> bool:
        """只有輪到自己時才算贏。"""
        if seat != self.s['turn'] or self.score(seat) < int(self.s['options']['goal']):
            return False
        rows = [{'seat': i, 'towns': len(self.built(i, 1)), 'cities': len(self.built(i, 2)), 'vp': (p['dev'] + p['fresh']).count('vp'),
                 'road': 2 * (self.s['longest'] == i), 'army': 2 * (self.s['army'] == i), 'total': self.score(i)} for i, p in enumerate(self.players)]
        self.s.update(result={'rows': rows, 'rolls': self.s['rolls']}, offer=None, free=0)
        self.finish([seat], f'{self.name(seat)} 先拿到 {self.score(seat)} 分')
        return True

    def _main(self):
        """留在自己的回合，等下一個動作。"""
        seat = self.s['turn']
        if not self._won(seat):
            self.set_pending('main' if self.s['rolled'] else 'roll', [seat], T_MAIN if self.s['rolled'] else T_ROLL)

    def do_roll(self, seat: int, a: dict):
        if a.get('dev') is not None:                             # 發展卡擲骰前後都能用
            self._play_dev(seat, a)
            return
        if a.get('roll') is not True:
            raise BoardError('先擲骰子')
        s = self.s
        d = [self.rng.randint(1, 6), self.rng.randint(1, 6)]
        n = sum(d)
        s.update(dice=d, rolled=True, stole=None)
        s['rolls'][n] += 1
        self._note(seat, 'roll', dice=d)
        self.log(f'🎲 {self.name(seat)} 擲出 {n}')
        if n != 7:
            self._produce(n)
            self._main()
            return
        s['owe'] = {str(i): sum(p['res']) // 2 for i, p in enumerate(self.players) if sum(p['res']) > 7}
        if s['owe']:
            self.set_pending('discard', [int(i) for i in s['owe']], T_PICK)
        else:
            self.set_pending('robber', [seat], T_PICK)

    def _produce(self, n: int):
        s = self.s
        due = [[0] * 5 for _ in self.players]
        for h in range(19):
            if s['nums'][h] == n and h != s['robber']:
                for v in CORNERS[h]:
                    if s['spots'][v]:
                        due[s['spots'][v][0]][s['land'][h]] += s['spots'][v][1]
        for k in range(5):
            need = [i for i, d in enumerate(due) if d[k]]
            if sum(due[i][k] for i in need) > s['bank'][k]:      # 不夠發：只有一個人要拿就全給他，不然大家都沒有
                for i in need:
                    due[i][k] = s['bank'][k] if len(need) == 1 else 0
                self.log(f'銀行的{RES[k]}不夠發')
        for i, d in enumerate(due):
            if any(d):
                self._pay(i, d, -1)
                self._note(i, 'get', res=d)
                self.log(f'{self.name(i)} 拿到 {text(d)}')

    def _five(self, raw: Any, why: str = '資源格式錯誤') -> list[int]:
        if not isinstance(raw, list) or len(raw) != 5 or not all(type(x) is int and 0 <= x <= 95 for x in raw):
            raise BoardError(why)
        return raw

    def do_discard(self, seat: int, a: dict):
        s, need = self.s, self.s['owe'][str(seat)]
        cards = self._five(a.get('cards'))
        if sum(cards) != need or not self.has(seat, cards):
            raise BoardError(f'要丟掉 {need} 張')
        self._pay(seat, cards)
        self._note(seat, 'discard', n=need)
        self.log(f'{self.name(seat)} 丟掉 {text(cards)}')
        del s['owe'][str(seat)]
        self.pending['seats'].remove(seat)
        if not self.pending['seats']:
            self.set_pending('robber', [s['turn']], T_PICK)

    # ── 盜賊 ──
    def victims(self, seat: int, h: int) -> list[int]:
        return sorted({x[0] for v in CORNERS[h] if (x := self.s['spots'][v]) and x[0] != seat and sum(self.players[x[0]]['res'])})

    def robber_spots(self, seat: int) -> list[int]:
        s = self.s
        out = [h for h in range(19) if h != s['robber']]
        if s['options']['kind']:
            ok = [h for h in out if all(not (x := s['spots'][v]) or x[0] == seat or self.score(x[0], False) >= 3 for v in CORNERS[h])]
            return ok or out
        return out

    def do_robber(self, seat: int, a: dict):
        s = self.s
        h = self._int(a, 'hex', self.robber_spots(seat), '盜賊要換一塊地' if a.get('hex') == s['robber'] else '盜賊不能放這裡')
        who = self.victims(seat, h)
        target = a.get('target')
        if target is None and len(who) == 1:
            target = who[0]
        if who and (type(target) is not int or target not in who):
            raise BoardError('選一個人偷')
        s['robber'] = h
        self._note(seat, 'robber', at=h)
        if who:
            pool = [k for k, n in enumerate(self.players[target]['res']) for _ in range(n)]
            k = self.rng.choice(pool)
            self.players[target]['res'][k] -= 1
            self.players[seat]['res'][k] += 1
            s['stole'] = {'seat': seat, 'to': target, 'res': k}
            self._note(seat, 'steal', to=target)
            self.log(f'🦹 {self.name(seat)} 移動盜賊，偷了 {self.name(target)} 一張')
        else:
            self.log(f'🦹 {self.name(seat)} 移動盜賊')
        self._main()

    # ── 自己的回合 ──
    def do_main(self, seat: int, a: dict):
        s, do = self.s, a.get('do')
        if a.get('dev') is not None:
            self._play_dev(seat, a)
        elif do in ('road', 'town', 'city', 'card'):
            if not self.has(seat, COST[do]):
                raise BoardError(f'資源不夠，要 {text(COST[do])}')
            getattr(self, f'_buy_{do}')(seat, a)
            s['offer'] = None                                    # 資源變了，剛才的出價作廢
            self._main()
        elif do == 'bank':
            give, get = a.get('give'), a.get('get')
            if type(give) is not int or type(get) is not int or not (0 <= give < 5 and 0 <= get < 5) or give == get:
                raise BoardError('選要換的資源')
            rate = self.rates(seat)[give]
            if self.players[seat]['res'][give] < rate:
                raise BoardError(f'要 {rate} 張{RES[give]}才能換')
            if not s['bank'][get]:
                raise BoardError(f'銀行沒有{RES[get]}了')
            self._pay(seat, [rate * (i == give) - (i == get) for i in range(5)])
            s['offer'] = None
            self._note(seat, 'bank', give=give, get=get, n=rate)
            self.log(f'{self.name(seat)} 用 {rate} {RES[give]}跟銀行換 1 {RES[get]}')
            self._main()
        elif do == 'offer':
            self._offer(seat, a)
        elif do == 'deal':
            self._deal(seat, a)
        elif do == 'cancel':
            if not s['offer']:
                raise BoardError('現在沒有出價')
            s['offer'] = None
            self._main()
        elif do == 'end':
            self._begin((seat + 1) % len(self.players))
        else:
            raise BoardError('不支援的動作')

    def _put_road(self, seat: int, a: dict):
        e = self._int(a, 'edge', self.road_spots(seat), '道路要接在自己的道路或房子旁邊')
        self.s['roads'][e] = seat
        self._note(seat, 'road', at=e)
        self.log(f'{self.name(seat)} 鋪一段道路')
        self._longest()

    def _buy_road(self, seat: int, a: dict):
        if len(self.roads_of(seat)) >= MAX_ROAD:
            raise BoardError('道路用完了')
        self._put_road(seat, a)
        self._pay(seat, COST['road'])

    def _buy_town(self, seat: int, a: dict):
        if len(self.built(seat, 1)) >= MAX_TOWN:
            raise BoardError('村莊用完了，先把村莊升級成城鎮')
        v = self._int(a, 'spot', self.town_spots(seat), '這裡不能蓋：要接著自己的道路，而且隔壁路口沒有房子')
        self.s['spots'][v] = [seat, 1]
        self._pay(seat, COST['town'])
        self._note(seat, 'town', at=v)
        self.log(f'🏠 {self.name(seat)} 蓋了一個村莊')
        self._longest()                                          # 可能把別人的路截斷

    def _buy_city(self, seat: int, a: dict):
        if len(self.built(seat, 2)) >= MAX_CITY:
            raise BoardError('城鎮用完了')
        v = self._int(a, 'spot', self.built(seat, 1), '選一個自己的村莊')
        self.s['spots'][v] = [seat, 2]
        self._pay(seat, COST['city'])
        self._note(seat, 'city', at=v)
        self.log(f'🏰 {self.name(seat)} 把村莊升級成城鎮')

    def _buy_card(self, seat: int, a: dict):
        if not self.s['deck']:
            raise BoardError('發展卡買完了')
        self.players[seat]['fresh'].append(self.s['deck'].pop())
        self._pay(seat, COST['card'])
        self._note(seat, 'card')
        self.log(f'🂠 {self.name(seat)} 買了一張發展卡')

    # ── 發展卡 ──
    def _play_dev(self, seat: int, a: dict):
        s, p, kind = self.s, self.players[seat], a['dev']
        if not isinstance(kind, str) or kind not in DEV_NAMES or kind == 'vp':
            raise BoardError('勝利點卡不用打出來，會自動計分' if kind == 'vp' else '沒有這種卡')
        if kind not in p['dev']:
            raise BoardError('這張是這回合才買的，下回合才能用' if kind in p['fresh'] else '你沒有這張卡')
        if s['played']:
            raise BoardError('一回合只能用一張發展卡')
        if kind == 'plenty':
            if not any(s['bank']):
                raise BoardError('銀行沒有資源了')
            get = self._five(a.get('get'))
            if sum(get) != min(2, sum(s['bank'])) or any(x > y for x, y in zip(get, s['bank'])):
                raise BoardError('選 2 張銀行還有的資源')
        if kind == 'mono' and (type(a.get('res')) is not int or not 0 <= a['res'] < 5):
            raise BoardError('選一種資源')
        if kind == 'road' and not self.road_spots(seat):
            raise BoardError('沒有地方可以鋪路')
        p['dev'].remove(kind)
        s.update(played=True, offer=None, stole=None)
        self._note(seat, 'dev', kind=kind)
        if kind == 'knight':
            p['knights'] += 1
            self.log(f'🛡️ {p["name"]} 派出巡守（第 {p["knights"]} 次）')
            if p['knights'] >= 3 and (s['army'] is None or (s['army'] != seat and p['knights'] > self.players[s['army']]['knights'])):
                s['army'] = seat
                self.log(f'🛡️ {p["name"]} 拿到最大巡守隊')
                self.announce('🛡️', f'{p["name"]} 拿到最大巡守隊', f'派出 {p["knights"]} 次，+2 分')
            if not self._won(seat):
                self.set_pending('robber', [seat], T_PICK)
        elif kind == 'road':
            s['free'] = 2
            self.log(f'🛤️ {p["name"]} 用鋪路卡，免費鋪 2 段')
            self.set_pending('roads', [seat], T_PICK)
        elif kind == 'plenty':
            self._pay(seat, get, -1)
            self._note(seat, 'get', res=get)
            self.log(f'🌾 {p["name"]} 用豐收卡，拿到 {text(get)}')
            self._main()
        else:
            k, got = a['res'], 0
            for q in self.players:
                if q is not p:
                    got += q['res'][k]
                    p['res'][k] += q['res'][k]
                    q['res'][k] = 0
            self._note(seat, 'mono', res=k, n=got)
            self.log(f'📦 {p["name"]} 壟斷{RES[k]}，拿到 {got} 張')
            self.announce('📦', f'{p["name"]} 壟斷{RES[k]}', f'大家手上的都交出來，共 {got} 張')
            self._main()

    def do_roads(self, seat: int, a: dict):
        s = self.s
        if a.get('skip') is True:
            s['free'] = 0
        else:
            self._put_road(seat, a)
            s['free'] -= 1
        if s['free'] and self.road_spots(seat):
            if not self._won(seat):
                self.set_pending('roads', [seat], T_PICK)
        else:
            s['free'] = 0
            self._main()

    # ── 跟其他人交易 ──
    def _offer(self, seat: int, a: dict):
        s, give, want = self.s, self._five(a.get('give')), self._five(a.get('want'))
        if not any(give) or not any(want):
            raise BoardError('兩邊都要有東西，不能用送的')
        if s['offers'] >= MAX_OFFER:                             # 出價會重設倒數，不能一直拖
            raise BoardError(f'一回合最多出價 {MAX_OFFER} 次')
        if any(x and y for x, y in zip(give, want)):
            raise BoardError('不能換同一種資源')
        if not self.has(seat, give):
            raise BoardError('你的資源不夠')
        s['offers'] += 1
        s['offer'] = {'no': s['offers'], 'give': give, 'want': want, 'said': {}, 'bots': {}}
        for i in range(len(self.players)):
            if i != seat and self.is_bot(i):
                s['offer']['bots'][str(i)] = self._like(i, seat, want, give)
        self._note(seat, 'offer')
        self.log(f'🤝 {self.name(seat)} 想用 {text(give)} 換 {text(want)}')
        self._main()

    def _say(self, seat: int, a: dict, yes: bool):
        o = self.s['offer']
        if not o or seat == self.s['turn'] or type(a.get('no')) is not int or a['no'] != o['no']:
            raise BoardError('這筆交易已經結束了')
        if yes and not self.has(seat, o['want']):
            raise BoardError('你的資源不夠')
        o['said'][str(seat)] = yes
        self._note(seat, 'yes' if yes else 'no')

    def any_yes(self, seat: int, a: dict):
        self._say(seat, a, True)

    def any_no(self, seat: int, a: dict):
        self._say(seat, a, False)

    def _deal(self, seat: int, a: dict):
        s, o = self.s, self.s['offer']
        who = self.seat_arg(a.get('with'))
        if not o or not o['said'].get(str(who)):
            raise BoardError('對方還沒答應')
        if not self.has(seat, o['give']) or not self.has(who, o['want']):
            raise BoardError('資源不夠了')
        me, you = self.players[seat]['res'], self.players[who]['res']
        for i in range(5):
            me[i] += o['want'][i] - o['give'][i]
            you[i] += o['give'][i] - o['want'][i]
        s['offer'] = None
        self._note(seat, 'deal', to=who, give=o['give'], want=o['want'])
        self.log(f'🤝 {self.name(seat)} 用 {text(o["give"])} 跟 {self.name(who)} 換 {text(o["want"])}')
        self._main()

    # ── 視角 ──
    def can(self, seat: int) -> dict[str, Any]:
        """現在能做的事；前端只看這個。"""
        s, w, p = self.s, self.pending, self.players[seat]
        k, out = w['kind'], {'roads': [], 'towns': [], 'cities': [], 'card': False, 'dev': [], 'hexes': []}
        if k == 'town0':
            out['towns'] = [v for v in range(NV) if self._open(v)]
        elif k == 'road0':
            out['roads'] = [e for e, _ in LINKS[s['last']]]
        elif k == 'roads':
            out['roads'] = self.road_spots(seat)
        elif k == 'robber':
            out['hexes'] = [[h, self.victims(seat, h)] for h in self.robber_spots(seat)]
        elif k == 'main':
            if self.has(seat, COST['road']):
                out['roads'] = self.road_spots(seat)
            if self.has(seat, COST['town']):
                out['towns'] = self.town_spots(seat)
            if self.has(seat, COST['city']) and len(self.built(seat, 2)) < MAX_CITY:
                out['cities'] = self.built(seat, 1)
            out['card'] = bool(s['deck']) and self.has(seat, COST['card'])
        if k in ('roll', 'main') and not s['played']:
            out['dev'] = [d for d in ('knight', 'road', 'plenty', 'mono') if d in p['dev']
                          and (d != 'road' or self.road_spots(seat)) and (d != 'plenty' or any(s['bank']))]
        return out

    def view(self, uid: int) -> dict[str, Any]:
        s, me, w = self.s, self.seat_of(uid), self.pending
        over = self.phase == 'gameover'
        mine = bool(w and me in w['seats'])
        o, stole = s['offer'], s['stole']
        out: dict[str, Any] = {
            'key': self.KEY, 'phase': self.phase, 'step_seq': self.step_seq, 'me': me, 'options': s['options'], 'goal': int(s['options']['goal']),
            'players': [{'uid': str(p['uid']), 'name': p['name'], 'seat': i, 'bot': self.is_bot(i), 'active': bool(w and i in w['seats']),
                         'n': sum(p['res']), 'dev': len(p['dev']) + len(p['fresh']), 'knights': p['knights'], 'road': self.road_length(i),
                         'points': self.score(i, over or i == me), 'left': [MAX_ROAD - len(self.roads_of(i)), MAX_TOWN - len(self.built(i, 1)), MAX_CITY - len(self.built(i, 2))]}
                        for i, p in enumerate(self.players)],
            'land': s['land'], 'nums': s['nums'], 'ports': s['ports'], 'robber': s['robber'],
            'roads': [[e, x] for e, x in enumerate(s['roads']) if x is not None], 'spots': [[v, *x] for v, x in enumerate(s['spots']) if x],
            'bank': s['bank'], 'deck': len(s['deck']), 'dice': s['dice'], 'turn': s['turn'], 'rolled': s['rolled'], 'free': s['free'],
            'longest': s['longest'], 'army': s['army'], 'acts': s['acts'],
            'res': self.players[me]['res'] if me is not None else None, 'dev': self.players[me]['dev'] if me is not None else [],
            'fresh': self.players[me]['fresh'] if me is not None else [], 'rates': self.rates(me) if me is not None else [4] * 5,
            'offer': {'no': o['no'], 'seat': s['turn'], 'give': o['give'], 'want': o['want'], 'said': [[int(i), y] for i, y in o['said'].items()],
                      'can': me is not None and me != s['turn'] and self.has(me, o['want'])} if o else None,
            'stole': stole if stole and me in (stole['seat'], stole['to']) else None,
            'pending': {'kind': w['kind'], 'seats': w['seats'], 'mine': mine} if w else None,
            'can': self.can(me) if mine else None, 'played': s['played'],
            'event': s['event'], 'winners': s['winners'], 'win_text': s['win_text'], 'result': s['result'], 'logs': s['logs'][-50:],
        }
        if mine and w['kind'] == 'discard':
            out['pending']['need'] = s['owe'][str(me)]
        return out

    # ── 電腦 ──
    def bot_extra(self) -> Optional[tuple[int, dict[str, Any]]]:
        o = self.s['offer']
        if self.phase == 'gameover' or not o:
            return None
        i = next((i for i in o['bots'] if i not in o['said']), None)
        if i is None:
            return None
        yes = o['bots'][i] and self.has(int(i), o['want'])
        return int(i), {'action': 'yes' if yes else 'no', 'no': o['no']}

    def bot_wait(self) -> Optional[float]:
        w, o = self.pending, self.s['offer']
        if o:
            if self.bot_extra():
                return 0.9
            waiting = any(not self.is_bot(i) and i != self.s['turn'] and str(i) not in o['said'] and sum(self.players[i]['res']) >= sum(o['want']) for i in range(len(self.players)))
            return 8 if waiting else 1                           # 電腦出價：真人還沒回答就等一下(只看張數，等多久才不會洩漏手牌)
        return {'roll': 1.0, 'main': 1.1, 'discard': 0.6, 'roads': 0.8}.get(w['kind'], 1.4)

    def _worth(self, seat: int, v: int, own: bool = True) -> float:
        """路口的產量：點數越常出越好，手上還缺的資源加分。"""
        s, have = self.s, [0] * 5
        for u, x in enumerate(s['spots']):
            if x and x[0] == seat:
                for h in AT_SPOT[u]:
                    if s['land'][h] != DESERT:
                        have[s['land'][h]] += PIPS[s['nums'][h]] * x[1]
        score, seen = 0.0, set()
        for h in AT_SPOT[v]:
            k = s['land'][h]
            if k == DESERT:
                continue
            pip = PIPS[s['nums'][h]]
            score += pip * (1.0 if not own else 1.5 if not have[k] and k not in seen else 1.0 if have[k] < 5 else 0.75)
            seen.add(k)
        for (e, _), kind in zip(_PORT, s['ports']):
            if v in EDGES[e]:
                score += 1.2 if kind is None else 0.25 * have[kind]
        return score

    def _goal_cost(self, seat: int) -> Optional[tuple[str, list[int]]]:
        """接下來最想蓋什麼。"""
        if self.built(seat, 1) and len(self.built(seat, 2)) < MAX_CITY and (self.players[seat]['res'][ORE] >= 2 or not self.town_spots(seat)):
            return 'city', COST['city']
        if self.town_spots(seat):
            return 'town', COST['town']
        if self._road_to(seat) is not None:
            return 'road', COST['road']
        return ('card', COST['card']) if self.s['deck'] else None

    def _road_to(self, seat: int) -> Optional[int]:
        """往最值得的空地鋪路，回傳下一段；兩段之內沒有好地方就 None。"""
        s = self.s
        if len(self.built(seat, 1)) >= MAX_TOWN:
            return None
        best = None
        for e in self.road_spots(seat):
            for v in EDGES[e]:
                x = s['spots'][v]
                if x and x[0] != seat:
                    continue
                if self._open(v) and not any(s['roads'][f] == seat for f, _ in LINKS[v]):
                    best = max(best or (0, 0), (self._worth(seat, v) + 3, e))
                for f, u in LINKS[v]:
                    if f != e and s['roads'][f] is None and self._open(u):
                        best = max(best or (0, 0), (self._worth(seat, u), e))
        return best[1] if best and best[0] >= 5 else None

    def _like(self, seat: int, by: int, give: list[int], get: list[int]) -> bool:
        """電腦要不要答應：付得起、對方沒有快贏、換完離自己想蓋的東西更近。"""
        if not self.has(seat, give) or self.score(by, False) >= int(self.s['options']['goal']) - 2:
            return False
        goal = self._goal_cost(seat)
        res = self.players[seat]['res']
        after = [r - g + t for r, g, t in zip(res, give, get)]

        def short(r):
            return sum(max(0, c - x) for c, x in zip(goal[1], r)) if goal else 0
        if short(after) != short(res):
            return short(after) < short(res)
        return sum(get) > sum(give)

    def _steal_from(self, seat: int) -> dict[str, Any]:
        s, best = self.s, None
        for h in self.robber_spots(seat):
            pip, hurt = PIPS[s['nums'][h]], 0.0
            for v in CORNERS[h]:
                x = s['spots'][v]
                if x:
                    hurt += -3 * pip * x[1] if x[0] == seat else pip * x[1] * (1 + self.score(x[0], False) / 5)
            who = self.victims(seat, h)
            t = max(who, key=lambda i: (self.score(i, False), sum(self.players[i]['res']))) if who else None
            hurt += 2 if who else 0
            cand = (hurt + self.rng.random() * 0.5, h, t)
            best = max(best, cand, key=lambda c: c[0]) if best else cand
        return {'hex': best[1], **({'target': best[2]} if best[2] is not None else {})}

    def bot_action(self, seat: int) -> dict[str, Any]:
        s, p, k, r = self.s, self.players[seat], self.pending['kind'], self.rng
        if k == 'town0':
            return {'spot': max((v for v in range(NV) if self._open(v)), key=lambda v: self._worth(seat, v) + r.random() * 0.6)}
        if k == 'road0':
            def ahead(link):
                return max([self._worth(seat, x) for _, x in LINKS[link[1]] if x != s['last'] and self._open(x)] or [0]) + r.random()
            return {'edge': max(LINKS[s['last']], key=ahead)[0]}
        if k == 'roll':
            blocked = any((x := s['spots'][v]) and x[0] == seat for v in CORNERS[s['robber']])
            return {'dev': 'knight'} if blocked and 'knight' in p['dev'] and not s['played'] else {'roll': True}
        if k == 'discard':
            goal, left, cards = self._goal_cost(seat), p['res'][:], [0] * 5
            for _ in range(s['owe'][str(seat)]):
                i = max((i for i in range(5) if left[i]), key=lambda i: left[i] - (goal[1][i] * 1.5 if goal else 0))
                left[i] -= 1
                cards[i] += 1
            return {'cards': cards}
        if k == 'robber':
            return self._steal_from(seat)
        if k == 'roads':
            e = self._road_to(seat)
            return {'edge': e if e is not None else r.choice(self.road_spots(seat))}
        return self._bot_main(seat)

    def _bot_main(self, seat: int) -> dict[str, Any]:
        s, p, can, r = self.s, self.players[seat], self.can(seat), self.rng
        o = s['offer']
        if o:                                                    # 自己剛才的出價：有人答應就成交，不然收回
            yes = [int(i) for i, y in o['said'].items() if y and self.has(int(i), o['want'])]
            if yes:
                return {'do': 'deal', 'with': min(yes, key=lambda i: (self.score(i, False), r.random()))}
            return {'do': 'cancel'}
        if can['cities']:
            return {'do': 'city', 'spot': max(can['cities'], key=lambda v: self._worth(seat, v, False))}
        if can['towns']:
            return {'do': 'town', 'spot': max(can['towns'], key=lambda v: self._worth(seat, v))}
        goal = self._goal_cost(seat)
        need = [max(0, c - x) for c, x in zip(goal[1], p['res'])] if goal else [0] * 5
        dev = can['dev']
        if 'road' in dev and self._road_to(seat) is not None:
            return {'dev': 'road'}
        if 'plenty' in dev and 0 < sum(need) <= 2 and all(n <= b for n, b in zip(need, s['bank'])):
            get = need[:]
            while sum(get) < min(2, sum(s['bank'])):
                i = max((i for i in range(5) if s['bank'][i] > get[i]), key=lambda i: PIPS[6] - p['res'][i])
                get[i] += 1
            return {'dev': 'plenty', 'get': get}
        if 'mono' in dev:
            out = [sum(q['res'][i] for q in self.players if q is not p) for i in range(5)]
            i = max(range(5), key=lambda i: out[i] + 2 * bool(need[i]))
            if out[i] >= 4 or (need[i] and out[i] >= need[i] and sum(need) == need[i]):
                return {'dev': 'mono', 'res': i}
        if 'knight' in dev and (p['knights'] >= 1 or any((x := s['spots'][v]) and x[0] == seat for v in CORNERS[s['robber']]) or p['dev'].count('knight') > 1):
            return {'dev': 'knight'}
        if can['roads'] and not (goal and goal[0] == 'city' and sum(need) <= 1):
            e = self._road_to(seat)
            race = s['longest'] != seat and self.road_length(seat) >= max(4, max(self.road_length(i) for i in range(len(self.players)) if i != seat) - 1)
            if e is not None and (goal is None or goal[0] == 'road' or not self.town_spots(seat)):
                return {'do': 'road', 'edge': e}
            if race and goal and goal[0] in ('card', 'road'):
                return {'do': 'road', 'edge': self._longer(seat, can['roads'])}
        if can['card'] and (goal is None or goal[0] == 'card' or sum(p['res']) > 7 or sum(need) >= 3):
            return {'do': 'card'}
        if goal and any(need):                                   # 缺的先跟銀行換，換不起再問人
            rates, extra = self.rates(seat), [x - c for x, c in zip(p['res'], goal[1])]
            want = max((i for i in range(5) if need[i]), key=lambda i: need[i])
            pay = [i for i in range(5) if extra[i] >= rates[i] and i != want]
            if pay and s['bank'][want] and (sum(extra[i] // rates[i] for i in pay) >= sum(need) or sum(p['res']) > 7):
                return {'do': 'bank', 'give': min(pay, key=lambda i: rates[i]), 'get': want}
            spare = [i for i in range(5) if extra[i] >= 1 and i != want]
            if spare and sum(need) <= 2 and not s['offers'] and r.random() < 0.4 and any(sum(q['res']) for q in self.players if q is not p):
                i = max(spare, key=lambda i: extra[i])
                n = 2 if extra[i] >= 3 and sum(need) == 1 else 1
                return {'do': 'offer', 'give': [n * (j == i) for j in range(5)], 'want': [int(j == want) for j in range(5)]}
        return {'do': 'end'}

    def _longer(self, seat: int, roads: list[int]) -> int:
        """鋪哪一段會讓路變最長。"""
        def size(e):
            self.s['roads'][e] = seat
            n = self.road_length(seat)
            self.s['roads'][e] = None
            return n
        return max(roads, key=size)

    def default_action(self, seat: int) -> dict[str, Any]:
        """逾時：該做的照電腦的做，自己的回合就直接結束。"""
        k = self.pending['kind']
        return {'roll': {'roll': True}, 'main': {'do': 'end'}, 'roads': {'skip': True}}.get(k) or self.bot_action(seat)
