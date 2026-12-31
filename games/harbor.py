"""「霧港議會」：選角色 + 蓋城市的策略卡牌遊戲(2–8 人)。規則文字見 activity/src/board_rules.js。"""
from __future__ import annotations

from typing import Any, Optional

from games.board_base import BoardError, BoardGame

T_DRAFT, T_TURN, T_KEEP = 45, 90, 30

COLORS = {'noble': '貴族', 'faith': '信仰', 'trade': '商業', 'war': '軍事', 'wonder': '奇觀'}

ROLES = {
    1: ('夜刃', '🗡️', '指定一個角色，他這一輪會被跳過。'),
    2: ('扒手', '🧤', '指定一個角色，輪到他時偷走他全部的金幣。不能偷夜刃或被夜刃盯上的角色。'),
    3: ('幻術師', '🎩', '跟一位玩家交換整副手牌，或把任意張手牌換成新牌。'),
    4: ('總督', '👑', '拿到議長權杖，下一輪先選角色。每座貴族建築收 1 金幣。'),
    5: ('祭司', '🕯️', '這一輪砲手長不能拆你的建築。每座信仰建築收 1 金幣。'),
    6: ('船商', '⚓', '拿資源後多拿 1 金幣。每座商業建築收 1 金幣。'),
    7: ('工匠', '📐', '拿資源後多抽 2 張牌，這一輪最多蓋 3 座。'),
    8: ('砲手長', '💣', '付「造價 − 1」金幣拆掉別人一座建築。每座軍事建築收 1 金幣。'),
    9: ('書記官', '🪶', '這一輪坐在總督旁邊的話，拿 3 金幣。'),
}
ROLE_COLOR = {4: 'noble', 5: 'faith', 6: 'trade', 8: 'war'}

# key: (名稱, 顏色, 造價, 張數, emoji, 說明)
DISTRICTS: dict[str, tuple[str, str, int, int, str, str]] = {
    'manor': ('莊園', 'noble', 3, 5, '🏡', ''),
    'castle': ('城堡', 'noble', 4, 4, '🏰', ''),
    'palace': ('宮殿', 'noble', 5, 3, '🏯', ''),
    'shrine': ('神龕', 'faith', 1, 3, '🪔', ''),
    'chapel': ('禮拜堂', 'faith', 2, 3, '⛪', ''),
    'abbey': ('修院', 'faith', 3, 3, '📿', ''),
    'cathedral': ('大教堂', 'faith', 5, 2, '🕍', ''),
    'tavern': ('酒館', 'trade', 1, 5, '🍺', ''),
    'fishmarket': ('魚市', 'trade', 2, 4, '🐟', ''),
    'shop': ('商行', 'trade', 2, 3, '🧵', ''),
    'dock': ('碼頭', 'trade', 3, 3, '🪝', ''),
    'harbor': ('大港', 'trade', 4, 3, '🚢', ''),
    'guildhall': ('公會大廳', 'trade', 5, 2, '🏛️', ''),
    'watchtower': ('瞭望塔', 'war', 1, 3, '🗼', ''),
    'prison': ('監牢', 'war', 2, 3, '⛓️', ''),
    'barracks': ('兵營', 'war', 3, 3, '🛡️', ''),
    'fortress': ('要塞', 'war', 5, 2, '🏯', ''),
    'ghostquarter': ('幽靈街區', 'wonder', 2, 1, '👻', '結算「五色齊全」時可當任何一種顏色。'),
    'battery': ('舊砲台', 'wonder', 3, 1, '🧨', '不能被砲手長拆掉。'),
    'smithy': ('鍛造坊', 'wonder', 5, 1, '⚒️', '每回合一次：付 2 金幣抽 3 張牌。'),
    'pawnshop': ('當鋪', 'wonder', 5, 1, '⚖️', '每回合一次：棄 1 張手牌換 2 金幣。'),
    'observatory': ('觀星塔', 'wonder', 4, 1, '🔭', '抽牌時看 3 張(原本 2 張)。'),
    'library': ('藏書閣', 'wonder', 6, 1, '📚', '抽牌時看到的牌全部留下。'),
    'academy': ('祕法學院', 'wonder', 6, 1, '🔮', '角色收入時可當任何一種顏色。'),
    'lighthouse': ('巨燈塔', 'wonder', 6, 1, '🗽', '結算時多 2 分。'),
    'vault': ('金庫', 'wonder', 5, 1, '💰', '結算時每 1 金幣多 1 分。'),
    'maproom': ('海圖室', 'wonder', 5, 1, '🗺️', '結算時每張手牌多 1 分。'),
    'seawall': ('防波長城', 'wonder', 6, 1, '🧱', '砲手長拆你其他建築要多付 1 金幣。'),
    'quarry': ('採石場', 'wonder', 5, 1, '⛏️', '可以蓋跟自己城裡重複的建築。'),
    'factory': ('機械工廠', 'wonder', 5, 1, '⚙️', '你蓋其他奇觀便宜 1 金幣。'),
    'well': ('許願井', 'wonder', 5, 1, '🪙', '結算時你城裡每座奇觀(含自己)多 1 分。'),
    'almshouse': ('濟貧院', 'wonder', 4, 1, '🥣', '回合結束時沒有金幣的話，拿 1 金幣。'),
    'garden': ('空中花園', 'wonder', 6, 1, '🌿', '回合結束時沒有手牌的話，抽 2 張。'),
}


def color(c: dict) -> str:
    return DISTRICTS[c['key']][1]


def price(c: dict) -> int:
    return DISTRICTS[c['key']][2]


def cname(c: dict) -> str:
    return DISTRICTS[c['key']][0]


def card_view(c: dict) -> dict[str, Any]:
    n, col, cost, _, emoji, desc = DISTRICTS[c['key']]
    return {'id': c['id'], 'key': c['key'], 'name': n, 'color': col, 'color_name': COLORS[col],
            'cost': cost, 'emoji': emoji, 'desc': desc}


class HarborGame(BoardGame):
    KEY = 'harbor'
    MIN, MAX = 2, 8

    # ── 開局 ──
    def setup(self):
        s, n = self.s, len(self.players)
        self.rng.shuffle(self.players)
        deck, i = [], 0
        for key, d in DISTRICTS.items():
            for _ in range(d[3]):
                i += 1
                deck.append({'id': i, 'key': key})
        self.rng.shuffle(deck)
        s.update(deck=deck, discard=[], round=0, crown=self.rng.randrange(n), target=8 if n <= 3 else 7,
                 n_roles=9 if n == 8 else 8, first_done=None, scores=None)
        for p in self.players:
            p.update(gold=2, hand=[], city=[], roles=[], shown=[])
            p['hand'] = self._draw(4)
        self.log(f'🏛️ 霧港議會開始！先蓋滿 {s["target"]} 座建築就進入最後一輪')
        self._start_round()

    def _draw(self, k: int) -> list[dict]:
        s, out = self.s, []
        while len(out) < k:
            if not s['deck']:
                if not s['discard']:
                    break
                s['deck'], s['discard'] = s['discard'], []
                self.rng.shuffle(s['deck'])
            out.append(s['deck'].pop())
        return out

    def _bottom(self, cards: list[dict]):
        self.s['deck'][:0] = cards

    def _has(self, seat: int, key: str) -> bool:
        return any(c['key'] == key for c in self.players[seat]['city'])

    # ── 選角色 ──
    def _start_round(self):
        s, n = self.s, len(self.players)
        s['round'] += 1
        s.update(killed=None, robbed=None, rank=0, turn=None, stage='draft')
        for p in self.players:
            p['roles'], p['shown'], p['saw'] = [], [], []
        pool = list(range(1, s['n_roles'] + 1))
        self.rng.shuffle(pool)
        up = []
        for _ in range({4: 2, 5: 1}.get(n, 0)):
            r = next(x for x in pool if x != 4)      # 總督不會被公開移除
            pool.remove(r)
            up.append(r)
        s['face_up'] = sorted(up)
        s['face_down'] = pool.pop()
        s['pool'] = sorted(pool)
        s['crown0'] = s['crown']                             # 這一輪從誰開始選
        order = [(s['crown'] + i) % n for i in range(n)]
        if n == 2:
            a, b = order
            s['steps'] = [[a, 1], [b, 2], [a, 2], [b, 2]]    # 2 = 選 1 張再蓋掉 1 張
        elif n == 3:
            s['steps'] = [[x, 1] for x in order + order]
        else:
            s['steps'] = [[x, 1] for x in order]
        self.log(f'── 第 {s["round"]} 輪：{self.name(s["crown"])} 持議長權杖，先選角色 ──')
        if up:
            self.log('🚫 本輪公開移除：' + '、'.join(ROLES[r][0] for r in s['face_up']))
        self._next_draft()

    def _next_draft(self):
        s = self.s
        if not s['steps']:
            s['pool'] = []
            s['stage'] = 'turns'
            self._call_next()
            return
        seat, mode = s['steps'].pop(0)
        if not s['steps'] and len(self.players) >= 7:        # 最後一位可以連蓋住的那張一起挑
            s['pool'] = sorted(s['pool'] + [s['face_down']])
        self.set_pending('draft', [seat], T_DRAFT, mode=mode)

    def do_draft(self, seat: int, a: dict):
        s = self.s
        r, d = a.get('role'), a.get('discard')
        if r not in s['pool']:
            raise BoardError('這個角色不能選')
        if self.pending['mode'] == 2:
            if d not in s['pool'] or d == r:
                raise BoardError('還要再選一個角色蓋掉')
        self.players[seat]['saw'] = [x for x in s['pool'] if x != r]      # 選的時候看到的其他角色(只給代打推理用，不送到畫面)
        if self.pending['mode'] == 2:
            s['pool'].remove(d)
        s['pool'].remove(r)
        self.players[seat]['roles'].append(r)
        self.players[seat]['roles'].sort()
        self._next_draft()

    # ── 依序叫角色 ──
    def _holder(self, rank: int) -> Optional[int]:
        return next((i for i, p in enumerate(self.players) if rank in p['roles']), None)

    def _call_next(self):
        s = self.s
        while True:
            s['rank'] += 1
            r = s['rank']
            if r > s['n_roles']:
                self._end_round()
                return
            seat = self._holder(r)
            if seat is None or r == s['killed']:
                self.log(f'{ROLES[r][1]} {ROLES[r][0]}…沒有人回應')    # 不透露是不是被夜刃盯上
                continue
            break
        p = self.players[seat]
        p['shown'].append(r)
        self.log(f'{ROLES[r][1]} {p["name"]} 是{ROLES[r][0]}！')
        if r == s['robbed']:
            thief = self.players[self._holder(2)]
            got, p['gold'] = p['gold'], 0
            thief['gold'] += got
            self.log(f'🧤 {thief["name"]} 偷走 {p["name"]} 的 {got} 金幣')
            self.announce('🧤', f'{p["name"]} 被偷了！', f'{thief["name"]} 拿走 {got} 金幣', 'bad')
        else:
            self.announce(ROLES[r][1], f'{p["name"]}：{ROLES[r][0]}', ROLES[r][2])
        if r == 4:
            s['crown'] = seat
        if r == 9:
            gov, n = self._holder(4), len(self.players)
            if gov is not None and (gov - seat) % n in (1, n - 1):
                p['gold'] += 3
                self.log(f'🪶 {p["name"]} 坐在總督旁邊，拿 3 金幣')
        s['turn'] = {'seat': seat, 'rank': r, 'took': False, 'income': False, 'ability': False, 'built': 0,
                     'smithy': False, 'pawnshop': False}
        self.set_pending('turn', [seat], T_TURN)

    def _end_round(self):
        s = self.s
        s['turn'] = None
        if s['killed']:
            v = self._holder(s['killed'])
            if v is not None:
                self.players[v]['shown'].append(s['killed'])
                self.log(f'🗡️ 被夜刃盯上的是 {self.name(v)}（{ROLES[s["killed"]][0]}）')
                if s['killed'] == 4:
                    s['crown'] = v
        if s['first_done'] is not None:
            self._score()
        else:
            self._start_round()

    # ── 回合 ──
    def build_cost(self, seat: int, c: dict) -> int:
        off = 1 if color(c) == 'wonder' and self._has(seat, 'factory') else 0
        return price(c) - off

    def build_problem(self, seat: int, c: dict) -> str:
        t, p = self.s['turn'], self.players[seat]
        if not t or t['seat'] != seat:
            return '還沒輪到你'
        if not t['took']:
            return '要先拿金幣或抽牌'
        if t['built'] >= (3 if t['rank'] == 7 else 1):
            return '這一輪不能再蓋了'
        if any(x['key'] == c['key'] for x in p['city']) and not self._has(seat, 'quarry'):
            return '城裡已經有一座了'
        if p['gold'] < self.build_cost(seat, c):
            return '金幣不夠'
        return ''

    def income_amount(self, seat: int, rank: int) -> int:
        col = ROLE_COLOR.get(rank)
        if not col:
            return 0
        return sum(1 for c in self.players[seat]['city'] if color(c) == col or c['key'] == 'academy')

    def destroy_cost(self, owner: int, c: dict) -> int:
        return price(c) - 1 + (1 if c['key'] != 'seawall' and self._has(owner, 'seawall') else 0)

    def destroy_targets(self, seat: int) -> list[dict]:
        out, gold = [], self.players[seat]['gold']
        for i, p in enumerate(self.players):
            if i == seat or len(p['city']) >= self.s['target'] or (5 in p['roles'] and self.s['killed'] != 5):
                continue
            for c in p['city']:
                if c['key'] != 'battery' and self.destroy_cost(i, c) <= gold:
                    out.append({'seat': i, 'card': c['id'], 'cost': self.destroy_cost(i, c)})
        return out

    def role_targets(self, seat: int, rank: int) -> list[int]:
        s = self.s
        out = [r for r in range(2, s['n_roles'] + 1) if r not in self.players[seat]['roles'] and r not in s['face_up']]
        return [r for r in out if r != s['killed']] if rank == 2 else out

    def _hand_card(self, seat: int, cid: Any) -> dict:
        c = next((x for x in self.players[seat]['hand'] if x['id'] == cid), None)
        if c is None:
            raise BoardError('手上沒有這張牌')
        return c

    def do_turn(self, seat: int, a: dict):
        s, t, p = self.s, self.s['turn'], self.players[seat]
        kind = a.get('action')
        if kind in ('gold', 'cards'):
            if t['took']:
                raise BoardError('這一輪已經拿過資源了')
            if kind == 'gold':
                p['gold'] += 2
                self.log(f'💰 {p["name"]} 拿 2 金幣')
            else:
                drawn = self._draw(3 if self._has(seat, 'observatory') else 2)
                if not drawn:
                    raise BoardError('牌庫沒有牌了，請拿金幣')
                if self._has(seat, 'library') or len(drawn) == 1:
                    p['hand'] += drawn
                    self.log(f'🃏 {p["name"]} 抽了 {len(drawn)} 張牌')
                else:
                    t['drawn'] = drawn
                    self.set_pending('keep', [seat], T_KEEP)
                    return
            self._after_take(seat)
        elif kind == 'income':
            amt = self.income_amount(seat, t['rank'])
            if t['income'] or not amt:
                raise BoardError('現在沒有角色收入可以拿')
            t['income'] = True
            p['gold'] += amt
            self.log(f'🪙 {p["name"]} 收 {amt} 金幣（{COLORS[ROLE_COLOR[t["rank"]]]}建築）')
        elif kind == 'ability':
            if t['ability'] or t['rank'] not in (1, 2, 3, 8):
                raise BoardError('現在沒有能力可以用')
            self._ability(seat, a)
            t['ability'] = True
        elif kind == 'build':
            c = self._hand_card(seat, a.get('card'))
            why = self.build_problem(seat, c)
            if why:
                raise BoardError(why)
            p['gold'] -= self.build_cost(seat, c)
            p['hand'].remove(c)
            p['city'].append(c)
            t['built'] += 1
            self.log(f'🏗️ {p["name"]} 蓋了 {cname(c)}（{len(p["city"])}/{s["target"]}）')
            if len(p['city']) >= s['target'] and s['first_done'] is None:
                s['first_done'] = seat
                self.log(f'🔔 {p["name"]} 第一個蓋滿城市，這是最後一輪！')
                self.announce('🔔', '最後一輪！', f'{p["name"]} 第一個蓋滿 {s["target"]} 座建築', 'gold')
        elif kind == 'smithy':
            if not self._has(seat, 'smithy') or t['smithy']:
                raise BoardError('現在不能用鍛造坊')
            if p['gold'] < 2:
                raise BoardError('金幣不夠')
            t['smithy'] = True
            p['gold'] -= 2
            p['hand'] += self._draw(3)
            self.log(f'⚒️ {p["name"]} 用鍛造坊抽 3 張牌')
        elif kind == 'pawnshop':
            if not self._has(seat, 'pawnshop') or t['pawnshop']:
                raise BoardError('現在不能用當鋪')
            c = self._hand_card(seat, a.get('card'))
            t['pawnshop'] = True
            p['hand'].remove(c)
            s['discard'].append(c)
            p['gold'] += 2
            self.log(f'⚖️ {p["name"]} 當掉 1 張牌換 2 金幣')
        elif kind == 'end':
            if not t['took']:
                raise BoardError('要先拿金幣或抽牌')
            if self._has(seat, 'almshouse') and p['gold'] == 0:
                p['gold'] = 1
                self.log(f'🥣 {p["name"]} 的濟貧院給 1 金幣')
            if self._has(seat, 'garden') and not p['hand']:
                p['hand'] += self._draw(2)
                self.log(f'🌿 {p["name"]} 的空中花園抽 2 張牌')
            self._call_next()
            return
        else:
            raise BoardError('不支援的動作')
        self.set_pending('turn', [seat], T_TURN)

    def _after_take(self, seat: int):
        t, p = self.s['turn'], self.players[seat]
        t['took'] = True
        if t['rank'] == 6:
            p['gold'] += 1
            self.log(f'⚓ {p["name"]} 是船商，多拿 1 金幣')
        elif t['rank'] == 7:
            p['hand'] += self._draw(2)
            self.log(f'📐 {p["name"]} 是工匠，多抽 2 張牌')

    def do_keep(self, seat: int, a: dict):
        t, p = self.s['turn'], self.players[seat]
        c = next((x for x in t['drawn'] if x['id'] == a.get('card')), None)
        if c is None:
            raise BoardError('請選一張牌留下')
        p['hand'].append(c)
        self._bottom([x for x in t['drawn'] if x is not c])
        del t['drawn']
        self.log(f'🃏 {p["name"]} 抽牌，留下 1 張')
        self._after_take(seat)
        self.set_pending('turn', [seat], T_TURN)

    def _ability(self, seat: int, a: dict):
        s, p, rank = self.s, self.players[seat], self.s['turn']['rank']
        if rank in (1, 2):
            r = a.get('role')
            if r not in self.role_targets(seat, rank):
                raise BoardError('不能指定這個角色')
            if rank == 1:
                s['killed'] = r
                self.log(f'🗡️ {p["name"]} 盯上了{ROLES[r][0]}')
                self.announce('🗡️', f'夜刃盯上了{ROLES[r][0]}', '他這一輪會被跳過', 'bad')
            else:
                s['robbed'] = r
                self.log(f'🧤 {p["name"]} 打算偷{ROLES[r][0]}')
                self.announce('🧤', f'扒手打算偷{ROLES[r][0]}', '輪到他時會失去全部金幣', 'bad')
        elif rank == 3:
            if a.get('target') is not None:
                o = self.seat_arg(a['target'])
                if o == seat:
                    raise BoardError('不能跟自己換')
                q = self.players[o]
                p['hand'], q['hand'] = q['hand'], p['hand']
                self.log(f'🎩 {p["name"]} 跟 {q["name"]} 交換手牌（{len(q["hand"])} 張換 {len(p["hand"])} 張）')
                self.announce('🎩', '手牌互換！', f'{p["name"]} ⇄ {q["name"]}')
            else:
                ids = a.get('cards')
                if not isinstance(ids, list) or not ids or len(set(map(str, ids))) != len(ids):
                    raise BoardError('請選要換掉的牌')
                cards = [self._hand_card(seat, i) for i in ids]
                p['hand'] = [c for c in p['hand'] if c not in cards]
                p['hand'] += self._draw(len(cards))
                self._bottom(cards)
                self.log(f'🎩 {p["name"]} 換掉 {len(cards)} 張牌')
        else:
            o = self.seat_arg(a.get('target'))
            hit = next((x for x in self.destroy_targets(seat) if x['seat'] == o and x['card'] == a.get('card')), None)
            if hit is None:
                raise BoardError('不能拆這座建築')
            q = self.players[o]
            c = next(x for x in q['city'] if x['id'] == hit['card'])
            q['city'].remove(c)
            s['discard'].append(c)
            p['gold'] -= hit['cost']
            self.log(f'💣 {p["name"]} 花 {hit["cost"]} 金幣拆掉 {q["name"]} 的{cname(c)}')
            self.announce('💣', f'{q["name"]} 的{cname(c)}被拆了', f'{p["name"]} 付了 {hit["cost"]} 金幣', 'bad')

    # ── 結算 ──
    def score_of(self, seat: int) -> dict[str, int]:
        p, s = self.players[seat], self.s
        city = p['city']
        keys = [c['key'] for c in city]
        rest = {color(c) for c in city if c['key'] != 'ghostquarter'}
        out = {'base': sum(price(c) for c in city), 'colors': 0, 'finish': 0, 'wonder': 0}
        if len(rest) == 5 or (len(rest) == 4 and 'ghostquarter' in keys):
            out['colors'] = 3
        if len(city) >= s['target']:
            out['finish'] = 4 if s['first_done'] == seat else 2
        out['wonder'] = ((2 if 'lighthouse' in keys else 0) + (p['gold'] if 'vault' in keys else 0)
                         + (len(p['hand']) if 'maproom' in keys else 0)
                         + (sum(1 for c in city if color(c) == 'wonder') if 'well' in keys else 0))
        out['total'] = sum(out.values())
        return out

    def _score(self):
        s = self.s
        s['scores'] = [self.score_of(i) for i in range(len(self.players))]
        rank = [(x['total'], self.players[i]['gold']) for i, x in enumerate(s['scores'])]
        best = max(rank)
        win = [i for i, x in enumerate(rank) if x == best]
        self.finish(win, f'{"、".join(self.name(i) for i in win)} 以 {best[0]} 分獲勝！')

    # ── 視角 ──
    def view(self, uid: int) -> dict[str, Any]:
        s, me = self.s, self.seat_of(uid)
        over = self.phase == 'gameover'
        pend, t = self.pending, s['turn']
        mine = bool(pend and me in pend['seats'])
        players = []
        for i, p in enumerate(self.players):
            see = over or i == me
            players.append({
                'uid': str(p['uid']), 'name': p['name'], 'seat': i, 'gold': p['gold'], 'hand_count': len(p['hand']),
                'city': [card_view(c) for c in p['city']], 'roles': list(p['roles'] if see else p['shown']),
                'shown': list(p['shown']), 'n_roles': len(p['roles']), 'crown': i == s['crown'],
                'active': bool(pend and i in pend['seats']), 'score': self.score_of(i)['base'],
            })
        out = {
            'key': self.KEY, 'phase': self.phase, 'step_seq': self.step_seq, 'round': s['round'], 'stage': s['stage'],
            'target': s['target'], 'rank': s['rank'], 'killed': s['killed'], 'robbed': s['robbed'], 'face_up': s['face_up'],
            'roles': [{'rank': r, 'name': v[0], 'emoji': v[1], 'desc': v[2], 'color': ROLE_COLOR.get(r)}
                      for r, v in ROLES.items() if r <= s['n_roles']],
            'deck': len(s['deck']), 'players': players, 'me': me, 'last_round': s['first_done'] is not None,
            'hand': [], 'pending': None, 'logs': s['logs'][-40:], 'event': s['event'],
            'winners': s['winners'], 'win_text': s['win_text'], 'scores': s['scores'],
        }
        if me is not None:
            p = self.players[me]
            out['hand'] = [{**card_view(c), 'pay': self.build_cost(me, c), 'why': self.build_problem(me, c)} for c in p['hand']]
        if pend:
            pv: dict[str, Any] = {'kind': pend['kind'], 'seats': pend['seats'], 'mine': mine}
            if mine and pend['kind'] == 'draft':
                pv.update(pool=s['pool'], mode=pend['mode'])
            elif mine and pend['kind'] == 'keep':
                pv['drawn'] = [card_view(c) for c in t['drawn']]
            elif mine:
                r = t['rank']
                ab = None
                if not t['ability']:
                    if r in (1, 2):
                        ab = {'roles': self.role_targets(me, r)}
                    elif r == 3:
                        ab = {'swap': [i for i in range(len(self.players)) if i != me]}
                    elif r == 8:
                        ab = {'destroy': self.destroy_targets(me)}
                pv.update(rank=r, took=t['took'], ability=ab, build_left=(3 if r == 7 else 1) - t['built'],
                          income=0 if t['income'] else self.income_amount(me, r),
                          smithy=self._has(me, 'smithy') and not t['smithy'] and self.players[me]['gold'] >= 2,
                          pawnshop=self._has(me, 'pawnshop') and not t['pawnshop'] and bool(self.players[me]['hand']))
            out['pending'] = pv
        return out

    # ── 逾時 / 電腦 ──
    def default_action(self, seat: int) -> dict[str, Any]:
        k = self.pending['kind']
        if k == 'draft':
            pick = self.rng.sample(self.s['pool'], min(2, len(self.s['pool'])))
            return {'role': pick[0], 'discard': pick[1] if self.pending['mode'] == 2 else None}
        if k == 'keep':
            return {'card': self.s['turn']['drawn'][0]['id']}
        return {'action': 'end' if self.s['turn']['took'] else 'gold'}

    def timeout(self):
        """選角色只處理那一步；回合逾時就把整個回合收掉，不要讓大家再等一輪。"""
        t = self.s['turn']
        super().timeout()
        while t is not None and self.phase != 'gameover' and self.s['turn'] is t:
            seat = t['seat']
            self.act(self.players[seat]['uid'], self.default_action(seat))

    def bot_action(self, seat: int) -> dict[str, Any]:
        s, p, k = self.s, self.players[seat], self.pending['kind']
        rng = self.rng
        cols = [color(c) for c in p['city']]
        fresh = [c for c in p['hand'] if not any(x['key'] == c['key'] for x in p['city'])]
        if k == 'draft':
            def want(r):
                v = {1: 2.0, 2: 2.0, 3: 0.8, 4: 1.5, 5: 1.2, 6: 2.2, 7: 1.8, 8: 1.2, 9: 1.2}[r]
                v += 0.9 * self.income_amount(seat, r)
                if r == 3 and not fresh:
                    v += 2.5
                if r == 7 and p['gold'] >= 4 and len(fresh) >= 2:
                    v += 2.5
                if r == 5 and len(p['city']) >= s['target'] - 2:
                    v += 1.5
                if r in (1, 8) and max(len(q['city']) for q in self.players) >= s['target'] - 1:
                    v += 1.5
                return v + rng.random() * 1.5
            pool = sorted(s['pool'], key=want, reverse=True)
            return {'role': pool[0], 'discard': pool[1] if len(pool) > 1 else None}
        if k == 'keep':
            have = {c['key'] for c in p['city'] + p['hand']}
            best = max(s['turn']['drawn'], key=lambda c: (c['key'] not in have, color(c) not in cols, -abs(price(c) - p['gold'] - 1)))
            return {'card': best['id']}
        t = s['turn']
        r = t['rank']
        if not t['ability']:
            if r in (1, 2):
                opts = self.role_targets(seat, r)
                w = {2: 1, 3: 1, 4: 2, 5: 1.5, 6: 3, 7: 3, 8: 2, 9: 1}
                if opts:
                    return {'action': 'ability', 'role': rng.choices(opts, [w[x] for x in opts])[0]}
            if r == 3:
                o = max((i for i in range(len(self.players)) if i != seat), key=lambda i: len(self.players[i]['hand']))
                if len(self.players[o]['hand']) >= len(p['hand']) + 2:
                    return {'action': 'ability', 'target': o}
                dup = [c['id'] for c in p['hand'] if c not in fresh]
                if dup:
                    return {'action': 'ability', 'cards': dup}
            if r == 8 and t['took']:
                lead = max(len(q['city']) for q in self.players)
                hits = [h for h in self.destroy_targets(seat)
                        if h['cost'] == 0 or (len(self.players[h['seat']]['city']) >= max(4, lead) and h['cost'] <= 2)]
                if hits:
                    h = max(hits, key=lambda x: (len(self.players[x['seat']]['city']), -x['cost']))
                    return {'action': 'ability', 'target': h['seat'], 'card': h['card']}
        if not t['income'] and self.income_amount(seat, r):
            return {'action': 'income'}
        if not t['took']:
            low = min((self.build_cost(seat, c) for c in fresh), default=None)
            if low is None or (len(fresh) == 1 and p['gold'] >= low + 2):
                return {'action': 'cards' if s['deck'] or s['discard'] else 'gold'}
            return {'action': 'gold'}
        can = [c for c in p['hand'] if not self.build_problem(seat, c)]
        if can:
            c = max(can, key=lambda x: (price(x) + (1.5 if color(x) not in cols else 0), rng.random()))
            return {'action': 'build', 'card': c['id']}
        if self._has(seat, 'smithy') and not t['smithy'] and p['gold'] >= 4 and len(p['hand']) < 2:
            return {'action': 'smithy'}
        dup = [c for c in p['hand'] if c not in fresh]
        if self._has(seat, 'pawnshop') and not t['pawnshop'] and dup:
            return {'action': 'pawnshop', 'card': dup[0]['id']}
        return {'action': 'end'}
