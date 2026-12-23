"""大老二(bigtwo)：照神來也的規則。牌型、大小、計分在 bigtwo_rules.py，電腦在 bigtwo_ai.py。

座位照出牌順序排，下一個人坐在右手邊(逆時針)。不滿 4 人也是每人 13 張，沒發出去的牌不用，梅花 3 一定會發到。
"""
from __future__ import annotations

import asyncio
from typing import Any, Optional

from games import bigtwo_ai
from games.bigtwo_rules import BOMB, CLUB3, NAMES, SINGLE, Hand, beats, bonus, classify, combos, hints, label, worth
from games.board_base import BoardError, BoardGame, keep_seats

T_PLAY, T_SWAP = 40, 25
HAND = 13
MAX_SWAP = 3


class BigTwoGame(BoardGame):
    KEY = 'bigtwo'
    MIN, MAX = 2, 4
    OPTIONS = {'guard': True, 'swap': False}
    seating = classmethod(keep_seats)

    def setup(self):
        s, n = self.s, len(self.players)
        deck = list(range(52))
        self.rng.shuffle(deck)
        at = deck.index(CLUB3)
        if at >= n * HAND:
            to = self.rng.randrange(n * HAND)
            deck[at], deck[to] = deck[to], deck[at]
        for i, p in enumerate(self.players):
            p.update(hand=sorted(deck[i * HAND:(i + 1) * HAND]), passed=False, give=None, got=[])
        # table = 現在要壓的牌；trick = 這一輪每個人做了什麼；gone = 出過的牌
        s.update(table=None, trick=[], gone=[], result=None)
        if s['options']['swap']:
            self.set_pending('swap', range(n), T_SWAP)
        else:
            self._begin()

    def _begin(self):
        first = next(i for i, p in enumerate(self.players) if CLUB3 in p['hand'])
        self.log(f'🃏 {self.name(first)} 有梅花 3，先出')
        self._turn(first)

    def _turn(self, seat: int):
        self.set_pending('play', [seat], T_PLAY)

    # ── 換牌(選用) ──
    def _cards(self, seat: int, v: Any) -> list[int]:
        if not isinstance(v, list) or any(type(c) is not int for c in v) or len(set(v)) != len(v) or not set(v) <= set(self.players[seat]['hand']):
            raise BoardError('選的牌不對，請重選')
        return sorted(v)

    def do_swap(self, seat: int, a: dict):
        give = self._cards(seat, a.get('cards'))
        if len(give) > MAX_SWAP:
            raise BoardError(f'最多換 {MAX_SWAP} 張')
        self.players[seat]['give'] = give
        self.pending['seats'].remove(seat)
        if not self.pending['seats']:
            self._swap()

    def _swap(self):
        """收集大家放出來的牌再發回去，張數不變。同一個人的牌排在一起，整排往後移「放最多張的人」那麼多格，就不會拿回自己的。"""
        order = [i for i, p in enumerate(self.players) if p['give']]
        self.rng.shuffle(order)
        pool = [(i, c) for i in order for c in self.rng.sample(self.players[i]['give'], len(self.players[i]['give']))]
        step = max((len(p['give']) for p in self.players), default=0)
        for p in self.players:
            p['hand'] = [c for c in p['hand'] if c not in p['give']]
        for k, (i, _) in enumerate(pool):
            p, c = self.players[i], pool[(k + step) % len(pool)][1]
            p['hand'] = sorted([*p['hand'], c])
            if c not in p['give']:
                p['got'].append(c)
        self.log('🔄 換牌：' + ('、'.join(f'{p["name"]} {len(p["give"])} 張' for p in self.players if p['give']) or '沒有人要換'))
        self._begin()

    # ── 出牌 ──
    def _next(self, seat: int) -> int:
        """這一輪還能出牌的下一個人。"""
        n = len(self.players)
        return next(j for j in ((seat + k) % n for k in range(1, n + 1)) if not self.players[j]['passed'])

    def _table(self) -> Optional[Hand]:
        t = self.s['table']
        return classify(t['cards']) if t else None

    def guarded(self, seat: int) -> bool:
        """頂大：下一個能出牌的人只剩 1 張。"""
        nxt = self._next(seat)
        return self.s['options']['guard'] and nxt != seat and len(self.players[nxt]['hand']) == 1

    def why_not(self, seat: int, play: Optional[Hand]) -> str:
        """這一手不能出的原因；空字串 = 可以出。"""
        if play is None:
            return '這幾張湊不成牌型'
        kind, _, cards = play
        table = self._table()
        if not self.s['gone'] and CLUB3 not in cards:
            return '第一手要有梅花 3'
        if not beats(play, table):
            return f'這一輪要出{NAMES[table[0]]}' if kind != table[0] and kind not in BOMB else '要比桌上的大'
        if kind == SINGLE and self.guarded(seat) and cards[0] != self.players[seat]['hand'][-1]:
            return '下家剩 1 張，單張要出最大的'
        return ''

    def why_no_pass(self, seat: int) -> str:
        table = self._table()
        if table is None:
            return '輪到你先出，不能 PASS'
        if table[0] == SINGLE and self.guarded(seat) and self.players[seat]['hand'][-1] > table[2][0]:
            return '下家剩 1 張，壓得過就要出'
        return ''

    def legal(self, seat: int) -> list[Hand]:
        return [h for h in combos(self.players[seat]['hand']) if not self.why_not(seat, h)]

    def do_play(self, seat: int, a: dict):
        s, p = self.s, self.players[seat]
        if a.get('pass') is True:
            why = self.why_no_pass(seat)
            if why:
                raise BoardError(why)
            p['passed'] = True
            s['trick'].append({'seat': seat, 'cards': []})
            nxt = self._next(seat)
            if nxt == s['table']['seat']:                # 其他人都 PASS 了：最後出牌的人自由出
                s['table'] = None
                for q in self.players:
                    q['passed'] = False
            self._turn(nxt)
            return
        play = classify(self._cards(seat, a.get('cards')))
        why = self.why_not(seat, play)
        if why:
            raise BoardError(why)
        kind, _, cards = play
        if s['table'] is None:
            s['trick'] = []                              # 上一輪的牌留在桌上，到新的一輪出牌才收掉
        s['table'] = {'seat': seat, 'kind': kind, 'cards': list(cards)}
        s['trick'].append({'seat': seat, 'cards': list(cards), 'kind': kind})
        s['gone'] += cards
        p['hand'] = [c for c in p['hand'] if c not in cards]
        self.log(f'{p["name"]}：{NAMES[kind]} {" ".join(map(label, cards))}')
        if p['hand']:
            self._turn(self._next(seat))
        else:
            self._end(seat, play)

    def _end(self, seat: int, play: Hand):
        extra, rows = bonus(play), []
        for i, p in enumerate(self.players):
            if i != seat:
                pts, why = worth(p['hand'])
                rows.append({'seat': i, 'left': len(p['hand']), 'why': [[t, k] for t, k in why], 'points': -pts * (2 if extra else 1)})
        gain = -sum(r['points'] for r in rows)
        self.s['result'] = {'seat': seat, 'bonus': extra, 'gain': gain, 'rows': rows}
        self.finish([seat], f'{self.name(seat)} 出完了，贏 {gain} 分')

    def points(self) -> dict[int, int]:
        r = self.s['result']
        return {self.players[x['seat']]['uid']: x['points'] for x in [*r['rows'], {'seat': r['seat'], 'points': r['gain']}]}

    # ── 視角 ──
    def view(self, uid: int) -> dict[str, Any]:
        s, me = self.s, self.seat_of(uid)
        over, p = self.phase == 'gameover', self.pending
        kind = p['kind'] if p else None
        mine = bool(p and me in p['seats'])
        hand = self.players[me]['hand'] if me is not None else []
        turn = mine and kind == 'play'
        every = combos(hand) if not over else []
        legal = [h for h in every if not self.why_not(me, h)] if turn else []
        ok = {h[2] for h in legal}
        said: dict[int, dict] = {t['seat']: t for t in s['trick']}
        out: dict[str, Any] = {
            'key': self.KEY, 'phase': self.phase, 'step_seq': self.step_seq, 'me': me, 'options': s['options'],
            'players': [{'uid': str(q['uid']), 'name': q['name'], 'seat': i, 'bot': self.is_bot(i), 'n': len(q['hand']), 'passed': q['passed'],
                         'active': bool(p and i in p['seats']), 'said': said.get(i), 'hand': q['hand'] if over else None}
                        for i, q in enumerate(self.players)],
            'hand': hand, 'got': self.players[me]['got'] if me is not None and not s['gone'] else [],
            'table': s['table'], 'trick': s['trick'],
            # 手牌組得出來的每一手：[牌型, 牌, 現在能不能出]；前端不用懂規則
            'combos': [[h[0], h[2], h[2] in ok] for h in every], 'hints': hints(hand, legal),
            'pending': {'kind': kind, 'seats': p['seats'], 'mine': mine} if p else None,
            'event': s['event'], 'winners': s['winners'], 'win_text': s['win_text'], 'result': s['result'], 'logs': s['logs'][-30:],
        }
        if turn:
            out['pending'].update(free=s['table'] is None, first=not s['gone'], guard=self.guarded(me), no_pass=self.why_no_pass(me))
        if kind == 'swap' and me is not None:
            out['pending']['give'] = self.players[me]['give']
        return out

    # ── 電腦 ──
    def bot_wait(self) -> float:
        fresh = self.s['table'] is None and self.s['trick']      # 一輪剛結束：多停一下讓人看清楚
        return 1.9 if fresh else 1.1

    def bot_action(self, seat: int) -> dict[str, Any]:
        hand = self.players[seat]['hand']
        if self.pending['kind'] == 'swap':
            return {'cards': bigtwo_ai.discard(hand)}
        s, n = self.s, len(self.players)
        others = [(len(q['hand']), q['passed'], s['table'] is not None and s['table']['seat'] == j)
                  for j, q in (((seat + k) % n, self.players[(seat + k) % n]) for k in range(1, n))]
        cards = bigtwo_ai.choose(hand, self.legal(seat), not self.why_no_pass(seat), s['gone'], others)
        return {'cards': list(cards)} if cards else {'pass': True}

    async def think(self, seat: int) -> dict[str, Any]:
        return await asyncio.to_thread(self.bot_action, seat)

    def default_action(self, seat: int) -> dict[str, Any]:
        """神來也的代打：單張就出最小的，不是單張就 PASS；自由出牌也出最小的單張。"""
        if self.pending['kind'] == 'swap':
            return {'cards': []}
        one = next((h for h in self.legal(seat) if h[0] == SINGLE), None)
        return {'cards': list(one[2])} if one else {'pass': True}
