"""UNO：照 Mattel 說明書的規則，再加幾個可以開關的常見玩法。出處在 tools/BOARD_PROTOCOL.md。

一張牌 = 0..107，COLOR / VALUE 查顏色和內容。
步驟：turn 出牌或抽牌 → drawn 抽到能出的，出或留 → dare 被 +4，質疑、收下或再疊；color 只有開局翻到萬用牌才有。
只剩 1 張沒喊 UNO 的人記在 open，下一個人動作之前都抓得到。
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Optional

from games.board_base import BoardError, BoardGame, keep_seats

COLORS = {'r': '紅', 'y': '黃', 'g': '綠', 'b': '藍'}
_FACES = [(c, v) for c in COLORS for v in ['0', *[x for x in [*map(str, range(1, 10)), 'skip', 'rev', '+2'] for _ in range(2)]]]
_FACES += [('w', 'wild')] * 4 + [('w', '+4')] * 4
COLOR, VALUE = [f[0] for f in _FACES], [f[1] for f in _FACES]
NAMES = {'skip': '跳過', 'rev': '迴轉', 'wild': '萬用牌'}
T_TURN, T_DRAWN, T_DARE = 30, 15, 20
HAND = 7


def face(card: int) -> list:
    return [card, COLOR[card], VALUE[card]]


def label(card: int) -> str:
    return COLORS.get(COLOR[card], '') + NAMES.get(VALUE[card], VALUE[card])


def worth(card: int) -> int:
    return int(VALUE[card]) if VALUE[card].isdigit() else 50 if COLOR[card] == 'w' else 20


class UnoGame(BoardGame):
    KEY = 'uno'
    MIN, MAX = 2, 10
    ANYTIME = RACE = frozenset({'uno', 'catch', 'jump'})
    OPTIONS = {'stack': ('no', 'same', 'any'), 'seven0': False, 'jump': False, 'until': False, 'dare': True}
    seating = classmethod(keep_seats)

    def setup(self):
        s, n = self.s, len(self.players)
        deck = list(range(len(COLOR)))
        self.rng.shuffle(deck)
        for p in self.players:
            p.update(hand=[deck.pop() for _ in range(HAND)], uno=False)
        # draw = 疊著還沒抽的張數；acts = 最近發生的事(前端演動畫)；extra = 電腦沒輪到也要做的事
        s.update(deck=deck, discard=[], color='', dir=1, draw=0, open=None, dare=None, extra=None, acts=[], stuck=0, result=None)
        dealer = self.rng.randrange(n)
        while VALUE[deck[-1]] == '+4':                       # 翻到 +4：放回去重翻
            deck.insert(self.rng.randrange(len(deck)), deck.pop())
        top = deck.pop()
        s['discard'].append(top)
        s['color'] = COLOR[top] if COLOR[top] in COLORS else ''
        self.log(f'🎴 翻開第一張：{label(top)}')
        # 第一張當作是發牌的人(dealer)出的
        v = VALUE[top]
        if v == 'wild':
            self.set_pending('color', [self._step(dealer)], T_DARE)
        elif v == 'rev':
            s['dir'] = -1 if n > 2 else 1
            self._turn(dealer)
        elif v == '+2':
            s['draw'] = 2
            self._turn(self._step(dealer))
        else:
            self._turn(self._step(dealer, 2 if v == 'skip' else 1))
        self._plan()

    # ── 小工具 ──
    def _step(self, seat: int, k: int = 1) -> int:
        return (seat + k * self.s['dir']) % len(self.players)

    def _note(self, seat: int, do: str, **kw):
        acts = self.s['acts']
        acts.append({'id': acts[-1]['id'] + 1 if acts else 1, 'seat': seat, 'do': do, **kw})
        del acts[:-12]

    def _draw(self, seat: int, n: int) -> list[int]:
        """抽牌；牌堆沒了就把棄牌洗回去(留最上面那張)，全部的牌都在大家手上就抽不到那麼多。"""
        s, p, got = self.s, self.players[seat], []
        while len(got) < n:
            if not s['deck']:
                s['deck'], s['discard'] = s['discard'][:-1], s['discard'][-1:]
                self.rng.shuffle(s['deck'])
                if not s['deck']:
                    break
            got.append(s['deck'].pop())
        if got:
            p['hand'] += got
            p['uno'] = False
            if s['open'] == seat:
                s['open'] = None
        return got

    def fits(self, card: int) -> bool:
        """這張現在能不能接在最上面。"""
        s, top = self.s, VALUE[self.s['discard'][-1]]
        if s['draw']:                                        # 有人疊著罰牌：只能再疊上去
            return VALUE[card] == top or (self.s['options']['stack'] == 'any' and top == '+2' and VALUE[card] == '+4') if s['options']['stack'] != 'no' else False
        return COLOR[card] in ('w', s['color']) or VALUE[card] == top

    def _turn(self, seat: int):
        s = self.s
        if s['draw'] and not any(map(self.fits, self.players[seat]['hand'])):
            self._punish(seat)
            seat = self._step(seat)
        self.set_pending('turn', [seat], T_TURN)

    def _punish(self, seat: int, extra: int = 0):
        n, self.s['draw'] = self.s['draw'] + extra, 0
        got = self._draw(seat, n)
        self._note(seat, 'hit', n=len(got))
        self.log(f'{self.name(seat)} 被罰抽 {len(got)} 張')

    def _card(self, seat: int, v: Any) -> int:
        if type(v) is not int or v not in self.players[seat]['hand']:
            raise BoardError('你沒有這張牌')
        return v

    # ── 輪到你 ──
    def do_turn(self, seat: int, a: dict):
        if 'card' in a:
            card = self._card(seat, a['card'])
            if not self.fits(card):
                raise BoardError(f'要疊 {VALUE[self.s["discard"][-1]]}，不然就抽 {self.s["draw"]} 張' if self.s['draw'] else '這張接不上去')
            self._play(seat, card, a)
        elif a.get('draw') is True:
            self._take(seat)
        else:
            raise BoardError('請出牌或抽牌')

    def _take(self, seat: int):
        s = self.s
        s['open'] = None
        if s['draw']:
            self._punish(seat)
            self._turn(self._step(seat))
            return
        got = self._draw(seat, 1)
        while s['options']['until'] and got and not self.fits(got[-1]):
            more = self._draw(seat, 1)
            if not more:
                break
            got += more
        self._note(seat, 'draw', n=len(got))
        self.log(f'{self.name(seat)} 抽 {len(got)} 張')
        s['stuck'] = 0 if got else s['stuck'] + 1
        if got and self.fits(got[-1]):
            self.set_pending('drawn', [seat], T_DRAWN, card=got[-1])
        elif s['stuck'] >= len(self.players):                # 沒牌可抽、也沒有人要出：分數最少的贏
            self._end(min(range(len(self.players)), key=lambda i: sum(map(worth, self.players[i]['hand']))))
        else:
            self._turn(self._step(seat))

    def do_drawn(self, seat: int, a: dict):
        if a.get('keep') is True:
            self.s['open'] = None
            self._turn(self._step(seat))
        elif a.get('card') == self.pending['card'] and type(a['card']) is int:
            self._play(seat, a['card'], a)
        else:
            raise BoardError('只能出剛抽到的那張，或是留著')

    def do_color(self, seat: int, a: dict):
        self.s['color'] = self._color(a)
        self._note(seat, 'color', color=self.s['color'])
        self.log(f'{self.name(seat)} 選{COLORS[self.s["color"]]}色')
        self._turn(seat)

    @staticmethod
    def _color(a: dict) -> str:
        c = a.get('color')
        if not isinstance(c, str) or c not in COLORS:
            raise BoardError('選一個顏色')
        return c

    def _play(self, seat: int, card: int, a: dict, do: str = 'play'):
        """出一張牌，連同它的效果。前面幾行會檢查參數，過了才開始改狀態。"""
        s, p, n, v = self.s, self.players[seat], len(self.players), VALUE[card]
        left = [c for c in p['hand'] if c != card]
        color = COLOR[card] if COLOR[card] in COLORS else self._color(a) if left or 'color' in a else s['color'] or 'r'
        swap = s['options']['seven0'] and left and v in '07'
        target = self.seat_arg(a.get('target')) if swap and v == '7' else None
        if target == seat:
            raise BoardError('選別人來換')
        before, called = s['color'], p['uno'] or a.get('uno') is True
        p['hand'] = left
        s['discard'].append(card)
        s.update(color=color, open=None, stuck=0, dare=None)
        self._note(seat, do, card=face(card), color=color)
        self.log(f'{p["name"]} {"搶" if do == "jump" else ""}出{label(card)}' + (f'，選{COLORS[color]}色' if COLOR[card] == 'w' else ''))
        if v == 'rev' and n > 2:
            s['dir'] = -s['dir']
        if swap:
            self._pass_hands(seat, target)
        p['uno'] = called and len(p['hand']) == 1
        if len(p['hand']) == 1 and not p['uno']:
            s['open'] = seat
        nxt = self._step(seat, 2 if v == 'skip' or (v == 'rev' and n == 2) else 1)
        fresh = not s['draw']
        s['draw'] += {'+2': 2, '+4': 4}.get(v, 0)
        if v == '+4' and fresh and s['options']['dare']:
            # 手上有「出牌前的顏色」還出 +4 = 違規，下一家可以質疑
            s['dare'] = {'seat': seat, 'bad': any(COLOR[c] == before for c in left), 'color': before}
            self.set_pending('dare', [nxt], T_DARE)
        elif left:
            self._turn(nxt)
        else:                                                # 最後一張是罰牌：下一家抽完才結算
            if s['draw']:
                self._punish(nxt)
            self._end(seat)

    def _pass_hands(self, seat: int, target: Optional[int]):
        ps, n = self.players, len(self.players)
        if target is None:                                   # 0：每個人把手牌傳給下一家
            hands = [p['hand'] for p in ps]
            for i in range(n):
                ps[self._step(i)]['hand'] = hands[i]
            self._note(seat, 'rotate')
            self.log('🔄 大家把手牌傳給下一家')
        else:
            ps[seat]['hand'], ps[target]['hand'] = ps[target]['hand'], ps[seat]['hand']
            self._note(seat, 'swap', to=target)
            self.log(f'🔄 {self.name(seat)} 跟 {self.name(target)} 換手牌')
        for p in ps:
            p['uno'] = False

    # ── 被 +4 ──
    def do_dare(self, seat: int, a: dict):
        s, d = self.s, self.s['dare']
        who, done = d['seat'], not self.players[d['seat']]['hand']
        if 'card' in a:
            card = self._card(seat, a['card'])
            if done or not self.fits(card):
                raise BoardError('這張接不上去')
            self._play(seat, card, a)
            return
        if a.get('dare') is not True and a.get('accept') is not True:
            raise BoardError('要質疑還是收下？')
        s.update(dare=None, open=None)
        if a.get('dare') is True:
            self._note(seat, 'dare', to=who, ok=d['bad'])
            self.log(f'🔍 {self.name(seat)} 質疑 {self.name(who)}：' + (f'手上有{COLORS[d["color"]]}色，抓到了' if d['bad'] else '沒有違規'))
            if d['bad']:
                self._punish(who)
                self._turn(seat)                             # 沒被罰到的人照常出牌
                return
        self._punish(seat, 2 if a.get('dare') is True else 0)
        if done:
            self._end(who)
        else:
            self._turn(self._step(seat))

    # ── 隨時可以做的事 ──
    def can_uno(self, seat: int) -> bool:
        """剩 1 張忘了喊；或輪到自己、剩 2 張而且出得掉。"""
        p, w = self.players[seat], self.pending
        if self.s['open'] == seat:
            return True
        return len(p['hand']) == 2 and not p['uno'] and w['kind'] in ('turn', 'drawn') and seat in w['seats'] and bool(self.can(seat))

    def any_uno(self, seat: int, a: dict):
        if not self.can_uno(seat):
            raise BoardError('來不及了，或現在不用喊 UNO')
        self.players[seat]['uno'] = True
        if self.s['open'] == seat:
            self.s['open'] = None
        self._note(seat, 'uno')
        self.log(f'📣 {self.name(seat)}：UNO！')

    def any_catch(self, seat: int, a: dict):
        who = self.s['open']
        if who is None or who == seat:
            raise BoardError('來不及了，沒有人可以抓')
        self.s['open'] = None
        self._note(seat, 'catch', to=who)
        self.log(f'🫵 {self.name(seat)} 抓到 {self.name(who)} 沒喊 UNO，罰抽 2 張')
        self._note(who, 'hit', n=len(self._draw(who, 2)))

    def any_jump(self, seat: int, a: dict):
        card = self._card(seat, a.get('card'))
        if card not in self.jumps(seat):
            raise BoardError('慢了一步，要跟最上面那張一模一樣才能搶')
        self._play(seat, card, a, 'jump')

    def jumps(self, seat: int) -> list[int]:
        """搶出：跟最上面那張顏色、數字都一樣(萬用牌不能搶)。正在抽牌、質疑的時候不行。"""
        top = self.s['discard'][-1]
        if not self.s['options']['jump'] or self.pending['kind'] != 'turn' or COLOR[top] == 'w':
            return []
        return [c for c in self.players[seat]['hand'] if (COLOR[c], VALUE[c]) == (COLOR[top], VALUE[top])]

    def can(self, seat: int) -> list[int]:
        """這一步可以出的牌。"""
        w, hand = self.pending, self.players[seat]['hand']
        if seat not in w['seats'] or w['kind'] == 'color':
            return []
        if w['kind'] == 'drawn':
            return [w['card']]
        if w['kind'] == 'dare' and not self.players[self.s['dare']['seat']]['hand']:
            return []
        return [c for c in hand if self.fits(c)]

    # ── 結束 ──
    def _end(self, seat: int):
        rows = [{'seat': i, 'left': len(p['hand']), 'points': sum(map(worth, p['hand']))} for i, p in enumerate(self.players) if i != seat]
        gain, stuck = sum(r['points'] for r in rows), bool(self.players[seat]['hand'])
        self.s.update(result={'seat': seat, 'gain': gain, 'rows': rows, 'stuck': stuck}, open=None, extra=None)
        self.finish([seat], f'沒有牌可以抽了，{self.name(seat)} 手牌分數最少，得 {gain} 分' if stuck else f'{self.name(seat)} 出完了，得 {gain} 分')

    def points(self) -> dict[int, int]:
        r = self.s['result']
        return {p['uid']: r['gain'] if i == r['seat'] else 0 for i, p in enumerate(self.players)}

    # ── 視角 ──
    def view(self, uid: int) -> dict[str, Any]:
        s, me, w = self.s, self.seat_of(uid), self.pending
        over = self.phase == 'gameover'
        hand = sorted(self.players[me]['hand']) if me is not None else []
        mine = bool(w and me in w['seats'])
        out: dict[str, Any] = {
            'key': self.KEY, 'phase': self.phase, 'step_seq': self.step_seq, 'me': me, 'options': s['options'],
            'players': [{'uid': str(p['uid']), 'name': p['name'], 'seat': i, 'bot': self.is_bot(i), 'n': len(p['hand']), 'uno': p['uno'],
                         'active': bool(w and i in w['seats']), 'hand': [face(c) for c in sorted(p['hand'])] if over else None}
                        for i, p in enumerate(self.players)],
            'hand': [face(c) for c in hand], 'top': face(s['discard'][-1]), 'color': s['color'], 'dir': s['dir'], 'left': len(s['deck']),
            'draw': s['draw'], 'acts': s['acts'], 'can': self.can(me) if mine else [], 'jump': self.jumps(me) if w and me is not None and not mine else [],
            'uno': bool(w and me is not None and self.can_uno(me)), 'open': s['open'],
            'pending': {'kind': w['kind'], 'seats': w['seats'], 'mine': mine} if w else None,
            'event': s['event'], 'winners': s['winners'], 'win_text': s['win_text'], 'result': s['result'], 'logs': s['logs'][-40:],
        }
        if mine and w['kind'] == 'drawn':
            out['pending']['card'] = w['card']
        if w and w['kind'] == 'dare':
            out['pending'].update(by=s['dare']['seat'], color=s['dare']['color'])
        return out

    # ── 電腦 ──
    def act(self, uid: int, action: Any):
        super().act(uid, action)
        self._plan()

    def _plan(self):
        """電腦要不要抓人 / 搶出，在這一步開始時就決定好。"""
        s, r = self.s, self.rng
        s['extra'] = None
        if self.phase == 'gameover':
            return
        bots = [i for i in range(len(self.players)) if self.is_bot(i)]
        if s['open'] is not None:
            bots = [i for i in bots if i != s['open']]
            if bots and r.random() < 0.5:
                s['extra'] = {'seat': r.choice(bots), 'action': {'action': 'catch'}, 'wait': 2.8}
            return
        rush = [(i, self.jumps(i)[0]) for i in bots if self.jumps(i) and i not in self.pending['seats']]
        if rush and r.random() < 0.7:
            i, card = r.choice(rush)
            s['extra'] = {'seat': i, 'action': {'action': 'jump', 'card': card, **self._with(i, card)}, 'wait': 0.9}

    def bot_extra(self) -> Optional[tuple[int, dict[str, Any]]]:
        x = self.s['extra']
        return (x['seat'], x['action']) if x else None

    def bot_wait(self) -> float:
        if self.s['extra']:
            return self.s['extra']['wait']
        if self.s['open'] is not None:
            return 3.2                                       # 留時間給人喊 UNO、抓人
        return 0.8 if self.pending['kind'] == 'drawn' else 1.3

    def _with(self, seat: int, card: int) -> dict[str, Any]:
        """出這張要一起決定的事：選顏色(手上最多的)、跟誰換(牌最少的)、有沒有記得喊 UNO。"""
        left, out = [c for c in self.players[seat]['hand'] if c != card], {}
        if COLOR[card] == 'w':
            n = Counter(COLOR[c] for c in left if COLOR[c] != 'w')
            out['color'] = max(COLORS, key=lambda c: (n[c], self.rng.random()))
        if VALUE[card] == '7' and self.s['options']['seven0'] and left:
            out['target'] = min((i for i in range(len(self.players)) if i != seat), key=lambda i: (len(self.players[i]['hand']), self.rng.random()))
        if len(left) == 1:
            out['uno'] = self.rng.random() < 0.9
        return out

    def _taste(self, seat: int, card: int) -> float:
        """這張現在出有多划算。"""
        ps, hand, v = self.players, self.players[seat]['hand'], VALUE[card]
        left = [c for c in hand if c != card]
        nxt = len(ps[self._step(seat)]['hand'])
        score = sum(COLOR[c] == COLOR[card] for c in left) * 0.5 + worth(card) * 0.05
        if v in ('+2', 'skip', 'rev'):
            score += 4 if nxt <= 2 else 0
        if COLOR[card] == 'w':
            score = 5 if nxt <= 2 and v == '+4' else -4 + (len(hand) <= 3) * 3     # 萬用牌留著救急
            if v == '+4' and self.s['options']['dare'] and any(COLOR[c] == self.s['color'] for c in left):
                score -= 6                                   # 違規的 +4 偶爾才唬
        if self.s['options']['seven0'] and left and v in '07':
            get = min(len(p['hand']) for p in ps if p is not ps[seat]) if v == '7' else len(ps[self._step(seat, -1)]['hand'])
            score += 2.5 * (len(left) - get)
        return score + self.rng.random() * 1.5

    def bot_action(self, seat: int) -> dict[str, Any]:
        kind, can = self.pending['kind'], self.can(seat)
        if kind == 'color':
            n = Counter(COLOR[c] for c in self.players[seat]['hand'])
            return {'color': max(COLORS, key=lambda c: n[c])}
        if kind == 'dare':
            if can:
                return {'card': can[0], **self._with(seat, can[0])}
            held = len(self.players[self.s['dare']['seat']]['hand'])
            return {'dare': True} if self.rng.random() < min(0.4, 0.05 * held) else {'accept': True}
        if not can:
            return {'draw': True}
        best = max(can, key=lambda c: self._taste(seat, c))
        if kind == 'drawn' and self._taste(seat, best) < -8:
            return {'keep': True}
        return {'card': best, **self._with(seat, best)}

    def default_action(self, seat: int) -> dict[str, Any]:
        """逾時：抽一張就結束，被罰就收下。"""
        return {'turn': {'draw': True}, 'drawn': {'keep': True}, 'dare': {'accept': True}}.get(self.pending['kind']) or self.bot_action(seat)
