"""日本麻將(riichi)：四人或三人，規則照雀魂段位場(出處見 tools/BOARD_PROTOCOL.md)。牌理在 riichi_rules.py，電腦在 riichi_ai.py。

幾個人開局就打幾人的。三人：沒有二萬到八萬、不能吃、北可以拔出來當寶牌、自摸損(少一家付)。

座位 0 是起家，kyoku = 現在的莊家座位。步驟：turn(摸完牌或鳴完牌，輪到他)→ call(別人能不能榮 / 碰 / 槓 / 吃)→ … → end(看這一局的結果)。
"""
from __future__ import annotations

from typing import Any, Optional

from games import riichi_ai
from games import riichi_rules as R
from games.board_base import BoardError, BoardGame

START, TARGET = {4: 25000, 3: 35000}, {4: 30000, 3: 40000}
UMA = {4: (15, 5, -5, -15), 3: (15, 0, -15)}
CLOCKS = {'normal': (8, 20), 'fast': (5, 10), 'slow': (60, 0)}      # 每次動作的秒數、每一局另外的長考秒數(用掉就沒了)
T_END = 25
WIND_NAME = '東南西北'
PREFS = ('win', 'nocall', 'cut', 'north')    # 自動和牌、不鳴牌、摸切、自動拔北(三人才有)


class RiichiGame(BoardGame):
    KEY = 'riichi'
    MIN, MAX = 3, 4
    OPTIONS = {'length': ('east', 'south'), 'clock': tuple(CLOCKS), 'red': True}
    ANYTIME = RACE = frozenset({'pref'})

    @classmethod
    def seating(cls, players, options, prev, rng):
        return rng.sample(players, len(players))

    @classmethod
    def from_dict(cls, d):
        g = super().from_dict(d)
        for p in g.players:                               # 三人麻將以前的存檔
            p.setdefault('north', [])
            p['pref'].setdefault('north', False)
        if g.pending and g.pending['kind'] == 'turn':
            g.pending['opts'].setdefault('north', False)
        for w in (g.s['result'] or {}).get('wins', []):
            w.setdefault('north', [])
        return g

    @property
    def n(self) -> int:
        return len(self.players)

    @property
    def three(self) -> bool:
        return self.n == 3

    # ── 開局 ──
    def setup(self):
        s = self.s
        for p in s['players']:
            p.update(score=START[self.n], pref=dict.fromkeys(PREFS, False))
        s.update(round=0, kyoku=0, honba=0, sticks=0, result=None, final=None, calls=0, say=None, deals=0)
        self._deal()

    def _deal(self, tiles: Optional[list[int]] = None):
        """發新的一局。tiles = 指定牌山(測試用)：前 13 × 人數張依座位配牌，再來是要摸的，最後 14 張是王牌(嶺上 4、寶牌 5、裡寶牌 5)。"""
        s = self.s
        if not tiles:
            tiles = [t for t in range(136) if not (self.three and 1 <= t >> 2 <= 7)]
            self.rng.shuffle(tiles)
        tiles = list(tiles)
        s.update(wall=tiles[13 * self.n:-14], rinshan=tiles[-14:-10], dora=tiles[-10:-5], ura=tiles[-5:], spare=[],
                 dora_n=1, late=0, last=None, declare=None, drawn=None, rin=False, ban=[], result=None, calls=0, deals=s['deals'] + 1)
        for i, p in enumerate(self.players):
            p.update(hand=sorted(tiles[i * 13:i * 13 + 13]), melds=[], river=[], riichi=0, ippatsu=False, virgin=True,
                     temp=False, perm=False, waits=[], safe=[], pao=[], north=[], bank=CLOCKS[s['options']['clock']][1])
            p['waits'] = self._waits(p)
            p['pref'].update(nocall=False, cut=False)         # 忘了關會很慘，每局重設
        self.log(f'── {self.title()} ──')
        self._draw(s['kyoku'])

    def title(self) -> str:
        s = self.s
        return f'{WIND_NAME[s["round"]]}{"一二三四"[s["kyoku"]]}局' + (f' {s["honba"]} 本場' if s['honba'] else '')

    # ── 共用 ──
    def _held(self, p: dict) -> list[int]:
        return R.counts([*p['hand'], *p['north'], *(t for m in p['melds'] for t in m['tiles'])])

    def _waits(self, p: dict) -> list[int]:
        return R.waits(R.counts(p['hand']), self._held(p)) if len(p['hand']) % 3 == 1 else []

    def wind(self, seat: int) -> int:
        return (seat - self.s['kyoku']) % self.n

    def _kans(self) -> list[int]:
        return [sum(m['type'] in R.KANS for m in p['melds']) for p in self.players]

    def furiten(self, seat: int) -> bool:
        p = self.players[seat]
        return p['temp'] or p['perm'] or any(x['t'] >> 2 in p['waits'] for x in p['river'])

    def _speak(self, seat: int, text: str):
        """喊牌的泡泡(碰、槓、立直…)。"""
        self.s['say'] = {'seq': ((self.s['say'] or {}).get('seq') or 0) + 1, 'seat': seat, 'text': text}
        self.log(f'{self.name(seat)}：{text}')

    def _eval(self, seat: int, win: int, tsumo: bool, chankan: bool = False, **over) -> Optional[dict]:
        """這張和不和得了。自摸時 win 已經在手上。"""
        s, p = self.s, self.players[seat]
        n = s['dora_n']
        ctx = {'tsumo': tsumo, 'seat': self.wind(seat), 'round': s['round'], 'riichi': p['riichi'], 'ippatsu': p['ippatsu'],
               'rinshan': tsumo and s['rin'], 'chankan': chankan, 'last': not s['wall'], 'first': tsumo and p['virgin'],
               'dora': s['dora'][:n], 'ura': s['ura'][:n], 'red': s['options']['red'], 'three': self.three, 'north': len(p['north']), **over}
        return R.evaluate(p['hand'] if tsumo else [*p['hand'], win], p['melds'], win, ctx)

    def _step(self, kind: str, seats: list[int], **extra):
        """倒數 = 每次的秒數 + 這一局剩下的長考時間。倒數大家都看得到，鳴牌時一律取另外三家最多的，才不會洩漏是誰在想。"""
        base = CLOCKS[self.s['options']['clock']][0]
        who = seats if kind == 'turn' else [i for i in range(self.n) if i != extra['frm']]
        self.set_pending(kind, seats, base + max(self.players[i]['bank'] for i in who), **extra)

    def _spend(self, seat: int):
        """超過基本秒數的部分從長考時間扣。"""
        if self.remaining is None or self.pending['kind'] == 'end':
            return
        p, base = self.players[seat], CLOCKS[self.s['options']['clock']][0]
        p['bank'] = max(0, round(p['bank'] - max(0, self.pending['timeout_sec'] - self.remaining - base)))

    # ── 摸牌、輪到誰 ──
    def _draw(self, seat: int, rinshan: bool = False):
        s, p = self.s, self.players[seat]
        if not rinshan and not s['wall']:
            self._exhausted()
            return
        t = s['rinshan'].pop(0) if rinshan else s['wall'].pop(0)
        if rinshan:
            (s['rinshan'] if self.three else s['spare']).append(s['wall'].pop())      # 王牌固定 14 張，從牌山尾巴補；三人會補不只四次，補進來的接著用
        p['hand'].append(t)
        s.update(drawn=t, rin=rinshan, ban=[], last=None if rinshan else s['last'])
        self._turn(seat)

    def _turn(self, seat: int):
        s, p = self.s, self.players[seat]
        drawn, hand = s['drawn'], p['hand']
        opts: dict[str, Any] = {'tsumo': False, 'discards': [t for t in hand if t >> 2 not in s['ban']], 'riichi': [], 'kans': [], 'nine': False, 'north': False}
        if drawn is not None:
            opts['tsumo'] = R.complete(R.counts(hand)) and self._eval(seat, drawn, True) is not None
            opts['kans'] = self._kan_opts(seat)
            norths = [drawn] if p['riichi'] else hand
            opts['north'] = self.three and bool(s['wall']) and any(t >> 2 == R.NORTH for t in norths)
            if p['riichi']:
                opts['discards'] = [drawn]
            else:
                opts['riichi'] = self._riichi_opts(p)
            opts['nine'] = p['virgin'] and len({t >> 2 for t in hand} & R.YAOCHU) >= 9
        self._step('turn', [seat], opts=opts)

    def _riichi_opts(self, p: dict) -> list[int]:
        s = self.s
        if any(m['type'] in R.OPEN for m in p['melds']) or p['score'] < 1000 or len(s['wall']) < 4:
            return []
        c, held, ok = R.counts(p['hand']), self._held(p), set()
        for k in {t >> 2 for t in p['hand']}:
            c[k] -= 1
            held[k] -= 1                                  # 打掉的那張不算：四張打掉一張，還是可以聽它(振聽)
            if R.waits(c, held):
                ok.add(k)
            c[k] += 1
            held[k] += 1
        return [t for t in p['hand'] if t >> 2 in ok]

    def _kan_opts(self, seat: int) -> list[dict]:
        s, p = self.s, self.players[seat]
        if not s['wall'] or sum(self._kans()) >= 4:
            return []
        c, out = R.counts(p['hand']), []
        for k in range(34):
            if c[k] == 4:
                if p['riichi']:
                    if k != s['drawn'] >> 2:
                        continue
                    c[k] -= 1
                    ok = R.kan_keeps_wait(c, k, [n - (i == k) for i, n in enumerate(self._held(p))])
                    c[k] += 1
                    if not ok:
                        continue
                out.append({'k': k, 'type': 'ankan'})
            elif c[k] == 1 and any(m['type'] == 'pon' and m['tiles'][0] >> 2 == k for m in p['melds']):
                out.append({'k': k, 'type': 'kakan'})
        return out

    def do_turn(self, seat: int, a: dict):
        s, p, opts = self.s, self.players[seat], self.pending['opts']
        do, tile = a.get('do'), a.get('tile')
        if do in ('discard', 'riichi'):
            if tile not in (opts['discards'] if do == 'discard' else opts['riichi']):
                raise BoardError('這張不能打（剛吃碰的不能馬上打同一組）' if tile in p['hand'] and do == 'discard' and not p['riichi'] else '不能打這張')
            self._spend(seat)
            self._discard(seat, tile, do == 'riichi')
        elif do == 'tsumo' and opts['tsumo']:
            self._speak(seat, '自摸')
            self._win([seat], s['drawn'], None)
        elif do == 'kan' and any(x['k'] == a.get('k') for x in opts['kans']):
            self._spend(seat)
            self._own_kan(seat, a['k'])
        elif do == 'north' and opts['north']:
            self._spend(seat)
            self._pull(seat)
        elif do == 'nine' and opts['nine']:
            self._speak(seat, '九種九牌')
            self._abort('九種九牌', [seat])
        else:
            raise BoardError('現在不能這樣做')

    def _pull(self, seat: int):
        """拔北：放到旁邊當寶牌，從嶺上補一張。不是槓，不翻新寶牌；別人聽北可以榮和，但不算搶槓。"""
        s, p = self.s, self.players[seat]
        tile = s['drawn'] if s['drawn'] >> 2 == R.NORTH else next(t for t in p['hand'] if t >> 2 == R.NORTH)
        p['hand'].remove(tile)
        p['hand'].sort()
        p['north'].append(tile)
        self._speak(seat, '拔北')
        s.update(drawn=None, last={'seat': seat, 'tile': tile})
        self._offer('north', seat, tile)

    # ── 打牌 ──
    def _discard(self, seat: int, tile: int, riichi: bool):
        s, p = self.s, self.players[seat]
        p['hand'].remove(tile)
        p['hand'].sort()
        p['river'].append({'t': tile, 'cut': tile == s['drawn'], 'riichi': riichi, 'called': False})
        p.update(temp=False, ippatsu=False)
        if riichi:
            p.update(riichi=2 if p['virgin'] else 1, ippatsu=True)
            s['declare'] = seat
            self._speak(seat, '立直')
        p['virgin'] = False
        p['waits'] = self._waits(p)
        s['dora_n'] += s['late']                          # 明槓、加槓的新寶牌這時候才翻
        s.update(late=0, drawn=None, rin=False, ban=[], last={'seat': seat, 'tile': tile})
        self._offer('discard', seat, tile)

    def _abortive(self) -> str:
        """打出這張之後(沒人榮和)是不是流局。"""
        s, ps, kans = self.s, self.players, self._kans()
        if sum(kans) == 4 and max(kans) < 4:
            return '四槓散了'
        if self.three:
            return ''                                     # 三人沒有四風連打；三家都立直照樣打下去
        if all(p['riichi'] for p in ps):
            return '四家立直'
        first = [p['river'][0]['t'] >> 2 for p in ps if len(p['river']) == 1]
        if not s['calls'] and len(first) == 4 and first[0] in range(27, 31) and len(set(first)) == 1:
            return '四風連打'
        return ''

    # ── 別人要不要這張 ──
    def _offer(self, why: str, frm: int, tile: int):
        """why = discard | kakan | ankan(只有國士能搶暗槓) | north(拔北)。"""
        s, k = self.s, tile >> 2
        rob, stop = why != 'discard', why != 'discard' or bool(self._abortive()) or not s['wall']
        if rob:
            self.players[frm]['waits'] = self._waits(self.players[frm])      # 拔北、槓完少了牌，聽牌提示要重算
        opts = []
        for i in range(1, self.n):
            seat = (frm + i) % self.n
            p, o = self.players[seat], {}
            if k in p['waits'] and not self.furiten(seat):
                got = self._eval(seat, tile, False, chankan=rob and why != 'north')
                if got and (why != 'ankan' or any(t.startswith('國士') for t, _ in got['yaku'])):
                    o['ron'] = True
            if not stop and not p['riichi'] and not p['pref']['nocall']:
                o.update(self._call_opts(p, tile, i == 1 and not self.three))
            if o:
                opts.append([seat, o])
        if opts:
            self._step('call', [i for i, _ in opts], opts=opts, got=[], why=why, frm=frm, tile=tile, soft=True)
        else:
            self._passed(why, frm, tile, [])

    def _call_opts(self, p: dict, tile: int, left: bool) -> dict[str, Any]:
        k, out = tile >> 2, {}
        same = [t for t in p['hand'] if t >> 2 == k]
        pick = {tuple(self._red(t) for t in pair): list(pair) for n, x in enumerate(same) for pair in [(x, y) for y in same[n + 1:]]}
        pon = [v for v in {tuple(sorted(key)): v for key, v in pick.items()}.values() if self._can_cut(p, v, [k])]
        if pon:
            out['pon'] = pon
        if len(same) == 3 and sum(self._kans()) < 4:
            out['kan'] = True
        if left and k < 27:
            chi = []
            for lo in range(max(k - 2, k // 9 * 9), min(k, k // 9 * 9 + 6) + 1):
                a, b = (x for x in (lo, lo + 1, lo + 2) if x != k)
                for x in self._variants(p, a):
                    for y in self._variants(p, b):
                        if self._can_cut(p, [x, y], self._swap(k, lo)):
                            chi.append([x, y])
            if chi:
                out['chi'] = chi
        return out

    def _red(self, t: int) -> bool:
        return t in R.RED and self.s['options']['red']

    def _variants(self, p: dict, k: int) -> list[int]:
        """這個牌種在手上有哪幾種(普通 / 紅五各一張就好)。"""
        return list({self._red(t): t for t in p['hand'] if t >> 2 == k}.values())

    @staticmethod
    def _swap(k: int, lo: int) -> list[int]:
        """吃完不能打的牌種：同一張，和同一組的另一頭(例：用 34 吃 2，不能打 5)。"""
        out = [k]
        if k == lo and k % 9 <= 5:
            out.append(k + 3)
        if k == lo + 2 and k % 9 >= 3:
            out.append(k - 3)
        return out

    @staticmethod
    def _can_cut(p: dict, use: list[int], ban: list[int]) -> bool:
        return any(t >> 2 not in ban for t in p['hand'] if t not in use)

    def do_call(self, seat: int, a: dict):
        pend = self.pending
        o, do = next(x for i, x in pend['opts'] if i == seat), a.get('do')
        if do == 'pass':
            got = {'do': 'pass'}
        elif do in ('ron', 'kan') and o.get(do):
            got = {'do': do}
        elif do in ('pon', 'chi') and a.get('tiles') in o.get(do, []):
            got = {'do': do, 'tiles': a['tiles']}
        else:
            raise BoardError('現在不能這樣做')
        self._spend(seat)
        pend['got'].append([seat, got])
        pend['seats'].remove(seat)
        self._settle()

    def _settle(self):
        """能決定結果就決定：榮和 > 碰 / 槓 > 吃。榮和要等所有能榮的人表態(可以好幾個人一起和)。"""
        pend = self.pending
        wait = [o for i, o in pend['opts'] if i in pend['seats']]
        got = {x['do']: (i, x) for i, x in pend['got']}
        if any(o.get('ron') for o in wait):
            return
        rons = [i for i, _ in pend['opts'] if [i, {'do': 'ron'}] in pend['got']]
        if rons:
            for i in rons:
                self._speak(i, '榮')
            self._miss(pend['tile'], pend['frm'], rons)
            self._undo(pend['why'], pend['frm'], pend['tile'])
            self._win(rons, pend['tile'], pend['frm'], pend['why'] in ('kakan', 'ankan'))
            return
        claim = got.get('pon') or got.get('kan')
        if not claim and any(o.get('pon') or o.get('kan') for o in wait):
            return
        if not claim and any(o.get('chi') for o in wait):
            return
        self._passed(pend['why'], pend['frm'], pend['tile'], list(claim or got.get('chi') or []))

    def _undo(self, why: str, frm: int, tile: int):
        """被榮和的那一步不成立：被搶的牌離開槓子，立直宣言收回。"""
        p = self.players[frm]
        if why == 'kakan':
            m = next(m for m in p['melds'] if m.get('added') == tile)
            m.update(type='pon', tiles=[t for t in m['tiles'] if t != tile])
            del m['added']
        elif why == 'ankan':
            m = next(m for m in p['melds'] if tile in m['tiles'])
            p['melds'].remove(m)
            p['hand'] = sorted([*p['hand'], *(t for t in m['tiles'] if t != tile)])
        elif why == 'north':
            p['north'].remove(tile)
        elif self.s['declare'] is not None:
            p['riichi'], self.s['declare'] = 0, None

    def _miss(self, tile: int, frm: int, winners: list[int], only: Optional[list[int]] = None):
        """聽的牌打出來沒和：下次自己打牌前都振聽；立直後就整局振聽。"""
        for i, p in enumerate(self.players):
            if i != frm and i not in winners and tile >> 2 in p['waits'] and (only is None or i in only):
                p['temp'] = True
                p['perm'] = p['perm'] or bool(p['riichi'])

    def _passed(self, why: str, frm: int, tile: int, claim: list):
        """沒人榮和：立直成立、檢查流局，然後讓人鳴牌或下一家摸牌。"""
        s = self.s
        asked = self.pending['opts'] if self.pending['kind'] == 'call' else []
        self._miss(tile, frm, [], [i for i, o in asked if o.get('ron')] if why == 'ankan' else None)
        for i, p in enumerate(self.players):
            if p['riichi'] and i != frm:
                p['safe'].append(tile >> 2)
        if why != 'discard':
            self._interrupt()
            s['dora_n'] += why == 'ankan'                 # 暗槓馬上翻；被搶槓就不成立，不翻
            self._draw(frm, rinshan=True)
            return
        if s['declare'] is not None:
            self.players[s['declare']]['score'] -= 1000
            s.update(sticks=s['sticks'] + 1, declare=None)
        name = self._abortive()
        if name:
            self._abort(name, list(range(self.n)) if name == '四家立直' else [])
        elif claim:
            self._call(claim[0], claim[1], frm, tile)
        else:
            self._draw((frm + 1) % self.n)

    def _interrupt(self):
        """有人鳴牌或槓：一發、第一巡都沒了。"""
        self.s['calls'] += 1
        for p in self.players:
            p.update(ippatsu=False, virgin=False)

    def _call(self, seat: int, a: dict, frm: int, tile: int):
        s, p, k = self.s, self.players[seat], tile >> 2
        self._interrupt()
        self.players[frm]['river'][-1]['called'] = True
        use = [t for t in p['hand'] if t >> 2 == k] if a['do'] == 'kan' else a['tiles']
        for t in use:
            p['hand'].remove(t)
        kind = 'minkan' if a['do'] == 'kan' else a['do']
        p['melds'].append({'type': kind, 'tiles': sorted([*use, tile]), 'called': tile, 'from': frm})
        p['waits'] = []
        self._speak(seat, {'chi': '吃', 'pon': '碰', 'minkan': '槓'}[kind])
        if kind != 'chi':
            self._check_pao(p, k, frm)
        if kind == 'minkan':
            s['dora_n'] += s['late']
            s['late'] = 1
            self._draw(seat, rinshan=True)
            return
        s.update(drawn=None, rin=False, last=None, ban=[k] if kind == 'pon' else self._swap(k, min(p['melds'][-1]['tiles']) >> 2))
        self._turn(seat)

    @staticmethod
    def _check_pao(p: dict, k: int, frm: int):
        """包牌：餵了第三組三元牌、第四組風牌的人要負責。"""
        have = {m['tiles'][0] >> 2 for m in p['melds'] if m['type'] != 'chi'}
        if k >= 31 and {31, 32, 33} <= have:
            p['pao'].append(['大三元', frm])
        elif 27 <= k <= 30 and {27, 28, 29, 30} <= have:
            p['pao'].append(['大四喜', frm])

    def _own_kan(self, seat: int, k: int):
        s, p = self.s, self.players[seat]
        tiles = sorted(t for t in p['hand'] if t >> 2 == k)      # 紅五排第一張，畫面靠這個露出來
        for t in tiles:
            p['hand'].remove(t)
        p['hand'].sort()
        s['dora_n'] += s['late']
        s.update(late=0, drawn=None)
        self._speak(seat, '槓')
        if len(tiles) == 4:
            p['melds'].append({'type': 'ankan', 'tiles': tiles, 'called': None, 'from': seat})
        else:
            m = next(m for m in p['melds'] if m['type'] == 'pon' and m['tiles'][0] >> 2 == k)
            m.update(type='kakan', tiles=sorted([*m['tiles'], *tiles]), added=tiles[0])
            s['late'] = 1
        s['last'] = {'seat': seat, 'tile': tiles[-1]}
        self._offer('ankan' if len(tiles) == 4 else 'kakan', seat, tiles[-1])

    # ── 一局結束 ──
    def _pay(self, seat: int, got: dict, frm: Optional[int], honba: int) -> list[int]:
        """這個人和了，四家各加減多少(不含立直棒)。"""
        s, d, dealer = self.s, [0] * self.n, seat == self.s['kyoku']
        others = [i for i in range(self.n) if i != seat]

        def move(i: int, n: int):
            d[i] -= n
            d[seat] += n
        full = dict(map(tuple, got['yaku'])) if got['yakuman'] else {}
        pao = [(who, 8000 * full[name]) for name, who in self.players[seat]['pao'] if name in full]
        rest = got['base'] - sum(b for _, b in pao)
        mult = 6 if dealer else 4
        if frm is None and self.three:
            mult = 4 if dealer else 3                     # 自摸損：北家那份沒有人付
        for who, b in pao:                                # 包牌：自摸全付，榮和跟放銃的人對分
            move(who, b * mult if frm is None or frm == who else b * mult // 2)
            if frm is not None and frm != who:
                move(frm, b * mult // 2)
        if frm is not None:
            if rest:
                move(frm, R.up100(rest * mult))
        elif rest:
            for i in others:
                move(i, R.up100(rest * (2 if dealer or i == s['kyoku'] else 1)))
        if pao:
            move(pao[0][0], (300 if frm is not None else 100 * len(others)) * honba)
        elif frm is not None:
            move(frm, 300 * honba)
        else:
            for i in others:
                move(i, 100 * honba)
        return d

    def _win(self, seats: list[int], tile: int, frm: Optional[int], chankan: bool = False):
        s = self.s
        delta, wins = [0] * self.n, []
        for n, seat in enumerate(seats):                  # 本場和立直棒只給離放銃的人最近的那位
            p = self.players[seat]
            got = self._eval(seat, tile, frm is None, chankan)
            d = self._pay(seat, got, frm, s['honba'] if not n else 0)
            gain = d[seat]
            if not n:
                d[seat] += 1000 * s['sticks']
            delta = [x + y for x, y in zip(delta, d)]
            hand = sorted(t for t in p['hand'] if frm is not None or t != tile)
            wins.append({'seat': seat, 'hand': hand, 'melds': p['melds'], 'north': p['north'], 'tile': tile, 'yaku': got['yaku'], 'han': got['han'], 'fu': got['fu'],
                         'limit': got['limit'], 'yakuman': got['yakuman'], 'gain': gain, 'riichi': bool(p['riichi']), 'pao': [w for _, w in p['pao']]})
            self.log(f'🀄 {self.name(seat)} {"自摸" if frm is None else "榮和 " + self.name(frm)}：{got["limit"] or str(got["han"]) + " 翻 " + str(got["fu"]) + " 符"}，{gain} 點')
        s['sticks'] = 0
        self._result({'type': 'win', 'wins': wins, 'from': frm, 'tenpai': []}, delta, s['kyoku'] in seats, won=True)

    def _abort(self, name: str, show: list[int]):
        self.log(f'流局：{name}')
        self._result({'type': 'abort', 'name': name, 'tenpai': show}, [0] * self.n, True, abort=True)

    def _exhausted(self):
        """牌摸完了：沒聽牌的賠聽牌的，一共 3000(三人 2000)。流局滿貫照自摸滿貫收。"""
        s, n = self.s, self.n
        delta, pot = [0] * n, 1000 * (n - 1)
        ten = [i for i, p in enumerate(self.players) if p['waits']]
        lucky = [i for i, p in enumerate(self.players) if p['river'] and all(x['t'] >> 2 in R.YAOCHU and not x['called'] for x in p['river'])]
        for seat in lucky:
            d = self._pay(seat, {'base': 2000, 'yakuman': 0, 'yaku': []}, None, 0)
            delta = [x + y for x, y in zip(delta, d)]
        if not lucky and 0 < len(ten) < n:
            delta = [pot // len(ten) if i in ten else -pot // (n - len(ten)) for i in range(n)]
        self.log('流局' + (f'滿貫：{"、".join(map(self.name, lucky))}' if lucky else f'：{"、".join(map(self.name, ten)) or "沒有人"}聽牌'))
        self._result({'type': 'draw', 'name': '流局滿貫' if lucky else '流局', 'tenpai': ten, 'nagashi': lucky}, delta, s['kyoku'] in ten)

    def _result(self, res: dict, delta: list[int], stay: bool, won: bool = False, abort: bool = False):
        """記分，決定下一局。stay = 連莊；沒有人和就算流局，本場照加。"""
        s = self.s
        before = [p['score'] for p in self.players]
        for p, d in zip(self.players, delta):
            p['score'] += d
        n = s['dora_n']
        ura = any(w['riichi'] for w in res.get('wins', []))
        s['result'] = {**res, 'title': self.title(), 'delta': delta, 'before': before, 'dora': s['dora'][:n], 'ura': s['ura'][:n] if ura else [],
                       'last': self._ends(stay, abort)}
        s['next'] = {'stay': stay, 'honba': 0 if won and not stay else s['honba'] + 1}
        people = [i for i in range(self.n) if not self.is_bot(i)] or [0]
        self.set_pending('end', people, T_END, soft=True)

    def _ends(self, stay: bool, abort: bool) -> bool:
        """打完這一局整場就結束？"""
        s, scores = self.s, [p['score'] for p in self.players]
        if min(scores) < 0:
            return True                                   # 被飛
        final = 0 if s['options']['length'] == 'east' else 1
        top, target, end = max(scores), TARGET[self.n], self.n - 1      # end = 每一圈最後一局的莊家
        if s['round'] < final or (s['round'] == final and s['kyoku'] < end):
            return False
        if s['round'] > final:                            # 延長戰：有人到 30000(三人 40000)就結束，最多打一圈
            return (top >= target and not abort) or (not stay and s['kyoku'] == end)
        if stay:                                          # 最後一局莊家連莊：莊家第一而且點數夠就不用再打
            return not abort and top >= target and scores.index(top) == end
        return top >= target

    def do_end(self, seat: int, a: dict):
        if a.get('do') != 'ready':
            raise BoardError('現在不能這樣做')
        self.pending['seats'].remove(seat)
        if self.pending['seats']:
            return
        s, nxt = self.s, self.s['next']
        if s['result']['last']:
            self._final()
            return
        s['honba'] = nxt['honba']
        if not nxt['stay']:
            s['kyoku'] = (s['kyoku'] + 1) % self.n
            s['round'] += s['kyoku'] == 0
        self._deal()

    def _final(self):
        s, ps = self.s, self.players
        order = sorted(range(self.n), key=lambda i: (-ps[i]['score'], i))       # 同分：離起家近的在前
        ps[order[0]]['score'] += 1000 * s['sticks']                        # 剩下的立直棒歸第一名
        s['sticks'] = 0
        s['final'] = [{'seat': i, 'score': ps[i]['score'], 'points': round((ps[i]['score'] - START[self.n]) / 1000 + UMA[self.n][n], 1)} for n, i in enumerate(order)]
        self.finish([order[0]], f'{self.name(order[0])} 拿下第一，{ps[order[0]]["score"]} 點')

    def points(self) -> dict[int, float]:
        return {self.players[x['seat']]['uid']: x['points'] for x in self.s['final']}

    # ── 隨時可以按的開關 ──
    def any_pref(self, seat: int, a: dict):
        if a.get('name') not in PREFS or not isinstance(a.get('on'), bool):
            raise BoardError('沒有這個設定')
        self.players[seat]['pref'][a['name']] = a['on']

    def bot_extra(self) -> Optional[tuple[int, dict[str, Any]]]:
        """立直後沒得選就自動摸切；開了自動和牌 / 不鳴牌 / 摸切的人也由這裡代按。"""
        pend = self.pending
        if not pend or pend['kind'] == 'end':
            return None
        return next(((i, a) for i in pend['seats'] if (a := self._auto(i))), None)

    def _auto(self, seat: int) -> Optional[dict[str, Any]]:
        pend, p = self.pending, self.players[seat]
        if self.is_bot(seat) or pend['kind'] == 'end':
            return None
        if pend['kind'] == 'turn':
            o, drawn = pend['opts'], self.s['drawn']
            if o['tsumo']:
                return {'do': 'tsumo'} if p['pref']['win'] else None
            if o['north'] and p['pref']['north'] and not o['nine']:
                return {'do': 'north'}
            if drawn is not None and ((p['riichi'] and not o['north'] and not o['kans']) or (p['pref']['cut'] and drawn in o['discards'])):
                return {'do': 'discard', 'tile': drawn}
            return None
        if next(x for i, x in pend['opts'] if i == seat).get('ron'):
            return {'do': 'ron'} if p['pref']['win'] else None
        return {'do': 'pass'} if p['pref']['nocall'] else None

    # ── 電腦 ──
    def bot_wait(self) -> Optional[float]:
        kind = self.pending['kind']
        if kind == 'turn':
            return 0.6 if self.bot_extra() else 1.1
        return 0.4

    def bot_action(self, seat: int) -> dict[str, Any]:
        return riichi_ai.choose(self, seat)

    def default_action(self, seat: int) -> dict[str, Any]:
        """逾時：能和就和，不然打剛摸的那張、不鳴牌。"""
        pend = self.pending
        if pend['kind'] == 'end':
            return {'do': 'ready'}
        if pend['kind'] == 'call':
            o = next(x for i, x in pend['opts'] if i == seat)
            return {'do': 'ron' if o.get('ron') else 'pass'}
        o = pend['opts']
        if o['tsumo']:
            return {'do': 'tsumo'}
        return {'do': 'discard', 'tile': self.s['drawn'] if self.s['drawn'] in o['discards'] else o['discards'][-1]}

    def timeout(self):
        """時間到不寫進紀錄(不鳴牌、看結果都會走到這裡)。"""
        if self.phase == 'gameover' or not self.pending:
            return
        seq = self.step_seq
        for seat in list(self.pending['seats']):
            if self.step_seq != seq or self.phase == 'gameover':
                return
            if self.pending['kind'] != 'end':
                self.players[seat]['bank'] = 0
            self.remaining = None
            self.act(self.players[seat]['uid'], self.default_action(seat))

    # ── 視角 ──
    def seen(self, seat: int) -> list[int]:
        """這個人看得到的牌(自己的手牌、所有副露、牌河、寶牌指示牌)每種幾張。"""
        s = self.s
        tiles = [*self.players[seat]['hand'], *s['dora'][:s['dora_n']]]
        for p in self.players:
            tiles += p['north'] + [t for m in p['melds'] for t in m['tiles']] + [x['t'] for x in p['river'] if not x['called']]
        c = R.counts(tiles)
        if self.three:
            c[1:8] = [4] * 7                              # 沒有這些牌，當成全部看過
        return c

    def _wait_info(self, seat: int, waits: list[int], seen: list[int], hand: list[int]) -> list[dict]:
        """聽的每一張：還剩幾張、榮和有沒有役。"""
        p = self.players[seat]
        out = []
        for k in waits:
            got = R.evaluate([*hand, 4 * k + 3], p['melds'], 4 * k + 3, {'tsumo': False, 'seat': self.wind(seat), 'round': self.s['round'], 'riichi': p['riichi'], 'three': self.three})
            out.append({'k': k, 'left': 4 - seen[k], 'ok': got is not None})
        return out

    def _hints(self, seat: int) -> dict[str, Any]:
        """聽牌提示：waits = 現在聽什麼；cuts = 打哪一種會聽什麼。"""
        p, seen = self.players[seat], self.seen(seat)
        if len(p['hand']) % 3 == 1:
            return {'waits': self._wait_info(seat, p['waits'], seen, p['hand']), 'furiten': bool(p['waits']) and self.furiten(seat), 'cuts': {}}
        cuts, held, river = {}, self._held(p), {x['t'] >> 2 for x in p['river']}
        mine = self.pending and self.pending['kind'] == 'turn' and seat in self.pending['seats']
        for t in self.pending['opts']['discards'] if mine else []:
            k = t >> 2
            if k in cuts:
                continue
            hand = [x for x in p['hand'] if x != t]
            held[k] -= 1
            w = R.waits(R.counts(hand), held)
            held[k] += 1
            if w:
                cuts[k] = {'waits': self._wait_info(seat, w, seen, hand), 'furiten': p['perm'] or bool(set(w) & (river | {k}))}
        return {'waits': [], 'furiten': False, 'cuts': cuts}

    def view(self, uid: int) -> dict[str, Any]:
        s, me, pend = self.s, self.seat_of(uid), self.pending
        res = s['result']
        open_ = {w['seat'] for w in res.get('wins', [])} | set(res['tenpai']) if res else set()
        kind = pend['kind'] if pend else None
        mine = bool(pend) and me in pend['seats'] and not self._auto(me)      # 會自動代按的那一步不用叫他
        opts = None
        if mine and kind == 'turn':
            opts = pend['opts']
        elif mine and kind == 'call':
            opts = {**next(o for i, o in pend['opts'] if i == me), 'tile': pend['tile'], 'from': pend['frm'], 'why': pend['why']}
        return {
            'key': self.KEY, 'phase': self.phase, 'step_seq': self.step_seq, 'me': me, 'options': s['options'], 'deals': s['deals'],
            'title': self.title(), 'round': s['round'], 'kyoku': s['kyoku'], 'honba': s['honba'], 'sticks': s['sticks'],
            'left': len(s['wall']), 'dora': s['dora'][:s['dora_n']], 'last': s['last'], 'say': s['say'],
            'players': [{'uid': str(p['uid']), 'name': p['name'], 'seat': i, 'bot': self.is_bot(i), 'wind': WIND_NAME[self.wind(i)], 'score': p['score'],
                         'n': len(p['hand']), 'hand': p['hand'] if i == me or i in open_ else None, 'melds': p['melds'], 'north': p['north'], 'river': p['river'], 'riichi': bool(p['riichi']),
                         'active': kind == 'turn' and i in pend['seats']} for i, p in enumerate(self.players)],
            'drawn': s['drawn'] if kind == 'turn' and me in pend['seats'] else None,
            'hints': self._hints(me) if me is not None and kind not in (None, 'end') else None,
            'prefs': self.players[me]['pref'] if me is not None else None,
            # 誰能鳴牌是祕密，所以只說「等別人」；等看結果的名單可以公開
            'pending': {'kind': kind, 'mine': mine, 'opts': opts, 'base': CLOCKS[s['options']['clock']][0],
                        'seats': pend['seats'] if kind != 'call' else []} if pend else None,
            'result': res, 'final': s['final'], 'event': s['event'], 'winners': s['winners'], 'win_text': s['win_text'],
        }
