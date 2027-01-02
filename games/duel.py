"""兩人對弈：象棋(xiangqi)、西洋棋(chess)。座位 0 = 先手(紅方 / 白方)。

西洋棋跟電腦下可以開教練(games/coach.py)。
盤面規則在 xiangqi_rules.py / chess_rules.py；這裡管輪流、計時、棋譜、悔棋 / 求和 / 認輸；電腦在 duel_ai.py(另開行程)。
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from games import coach, duel_ai
from games.board_base import BoardError, BoardGame
from games.chess_rules import Chess
from games.xiangqi_rules import Xiangqi

log = logging.getLogger(__name__)

T_MOVE = 900                 # 不計時的局：一步最多想這麼久，免得人走了棋局永遠卡著
CLOCKS = {'5': (300, 3), '10': (600, 5), '20': (1200, 10)}      # 選項 → (每人秒數, 每走一步加幾秒)
ASKS = {'draw': '和棋', 'undo': '悔棋'}


class DuelGame(BoardGame):
    MIN = MAX = 2
    COUNT_BOTS = False
    ANYTIME = frozenset({'resign', 'draw', 'undo', 'answer'})
    OPTIONS = {'clock': ('none', *CLOCKS), 'first': ('swap', 'host', 'guest'), 'level': ('normal', 'easy', 'hard')}
    RULES: type = Chess
    SIDES = ('先手', '後手')
    coached = False              # 教練在旁邊看(只有西洋棋、跟電腦下的時候)

    @classmethod
    def seating(cls, players, options, prev, rng):
        """players[0] 是房主。輪流先走：第一局隨機，同兩個人再來一局就交換。"""
        if options['first'] == 'host':
            return players
        if options['first'] == 'guest':
            return players[::-1]
        if prev and {p['uid'] for p in prev.players} == {u for u, _ in players}:
            return sorted(players, key=lambda p: -prev.seat_of(p[0]))
        return players if rng.random() < 0.5 else players[::-1]

    def setup(self):
        s = self.s
        clock = None if self.coached else CLOCKS.get(s['options']['clock'])
        s.update(moves=[], hist=[], offer=None, asked=[], result=None, clock=[clock[0]] * 2 if clock else None)
        self._pos = self.RULES()
        self._next()

    @classmethod
    def from_dict(cls, d):
        g = super().from_dict(d)
        g._pos = cls.RULES()
        for x in d['moves']:
            g._pos.play(g._pos.parse(*x))
        return g

    def _next(self):
        s, seat = self.s, self._pos.turn
        self.set_pending('move', [seat], s['clock'][seat] if s['clock'] else T_MOVE)

    # ── 走棋 ──
    def do_move(self, seat: int, a: dict):
        s, pos = self.s, self._pos
        m = pos.parse(a.get('f'), a.get('t'), a.get('p'))
        if m is None or m not in pos.legal():
            raise BoardError('不能這樣走')
        o = pos.out(m)
        entry = {**o, 'n': pos.notation(m), 'e': pos.edits(m), 'x': pos.captured(m)}
        pos.play(m)
        entry['c'] = pos.in_check()
        s['moves'].append([o['f'], o['t'], o.get('p')])
        s['hist'].append(entry)
        s.update(offer=None, asked=[])
        if s['clock']:
            left = self.remaining if self.remaining is not None else self.pending['timeout_sec']
            s['clock'][seat] = max(1, round(left)) + CLOCKS[s['options']['clock']][1]
        end = pos.outcome()
        if end:
            self._end(*end)
        else:
            self._next()

    def _end(self, winner: Optional[int], why: str):
        self.s.update(result={'winner': winner, 'why': why}, offer=None)
        if winner is None:
            self.finish([], f'和局：{why}')
            self.announce('🤝', '和局', why)
        else:
            self.finish([winner], f'{self.name(winner)}（{self.SIDES[winner]}）獲勝：{why}')
            self.announce('🏆', f'{self.SIDES[winner]}獲勝', f'{self.name(winner)}，{why}', 'gold')

    def timeout(self):
        if self.phase == 'gameover' or not self.pending:
            return
        seat = self.pending['seats'][0]
        if self._pos.bare(1 - seat):
            self._end(None, f'{self.name(seat)} 時間到，但對方的子不夠贏')
        else:
            self._end(1 - seat, f'{self.name(seat)} 時間到')

    # ── 隨時可以做的事 ──
    def any_resign(self, seat: int, a: dict):
        self._end(1 - seat, f'{self.name(seat)} 認輸')

    def any_draw(self, seat: int, a: dict):
        self._ask('draw', seat)

    def any_undo(self, seat: int, a: dict):
        if not self.can_undo(seat):
            raise BoardError('你還沒走過，沒有可以悔的棋')
        self._ask('undo', seat)

    def any_answer(self, seat: int, a: dict):
        o = self.s['offer']
        if not o or o['seat'] == seat:
            raise BoardError('現在沒有要回覆的請求')
        self._reply(a.get('accept') is True)

    def _ask(self, kind: str, seat: int):
        s = self.s
        if s['offer']:
            if s['offer']['kind'] == kind and s['offer']['seat'] != seat:
                self._reply(True)            # 對方也剛好提了一樣的
                return
            raise BoardError('先等上一個請求回覆')
        if f'{kind}{seat}' in s['asked']:
            raise BoardError(f'這一步已經問過{ASKS[kind]}了，下一步再問')
        s['asked'].append(f'{kind}{seat}')
        s['offer'] = {'kind': kind, 'seat': seat}
        if self.is_bot(1 - seat):
            self._reply(kind == 'undo' or self._bot_wants_draw(1 - seat))

    def _reply(self, yes: bool):
        s, o = self.s, self.s['offer']
        s['offer'] = None
        if not yes:
            self.announce('✋', f'{self.name(1 - o["seat"])} 不同意{ASKS[o["kind"]]}')
        elif o['kind'] == 'draw':
            self._end(None, '雙方同意和棋')
        else:
            self._back(2 if self._pos.turn == o['seat'] else 1)          # 退到又輪到他走
            self.announce('↩️', f'{self.name(o["seat"])} 悔棋')
            self._next()

    def _back(self, n: int):
        for _ in range(n):
            self._pos.unplay()
            self.s['moves'].pop()
            self.s['hist'].pop()
        self.s.update(asked=[], ok=None)

    def can_undo(self, seat: int) -> bool:
        return self.phase != 'gameover' and len(self.s['moves']) >= (2 if self._pos.turn == seat else 1)

    def _bot_wants_draw(self, seat: int) -> bool:
        edge = -self._pos.score if seat else self._pos.score
        return edge < -80 or (len(self.s['moves']) >= 80 and edge < 60)

    # ── 視角：盤面全公開，觀戰的人(me = None)看到的一樣，只是沒有 legal ──
    def view(self, uid: int) -> dict[str, Any]:
        s, me, pos = self.s, self.seat_of(uid), self._pos
        live = self.phase != 'gameover'
        kind, now = (self.pending['kind'], self.pending['seats']) if live else ('', [])
        mine = me in now
        legal: dict[int, list[int]] = {}
        if mine and kind == 'move':
            for m in pos.legal():
                x = pos.out(m)
                to = legal.setdefault(x['f'], [])
                if x['t'] not in to:
                    to.append(x['t'])
        return {
            'key': self.KEY, 'phase': self.phase, 'step_seq': self.step_seq, 'me': me, 'options': s['options'],
            'players': [{'uid': str(p['uid']), 'name': p['name'], 'seat': i, 'side': self.SIDES[i], 'bot': self.is_bot(i),
                         'active': i in now, 'left': s['clock'][i] if s['clock'] else None}
                        for i, p in enumerate(self.players)],
            'start': pos.START, 'cells': pos.cells(), 'turn': pos.turn, 'moves': s['hist'], 'legal': legal,
            'offer': s['offer'], 'can_undo': me is not None and self.can_undo(me), 'result': s['result'],
            'pending': {'kind': kind, 'seats': now, 'mine': mine} if live else None, 'coach': s['options'].get('coach') if self.coached else None,
            'event': s['event'], 'winners': s['winners'], 'win_text': s['win_text'],
        }

    # ── 電腦 ──
    async def think(self, seat: int) -> dict[str, Any]:
        return await duel_ai.ask(self.KEY, list(self.s['moves']), self.s['options']['level'])

    def default_action(self, seat: int) -> dict[str, Any]:
        return self._pos.out(self.rng.choice(self._pos.legal()))

    bot_action = default_action


class XiangqiGame(DuelGame):
    KEY = 'xiangqi'
    RULES = Xiangqi
    SIDES = ('紅方', '黑方')


class ChessGame(DuelGame):
    KEY = 'chess'
    RULES = Chess
    SIDES = ('白方', '黑方')
    OPTIONS = {**DuelGame.OPTIONS, 'coach': ('off', 'stop', 'talk')}      # stop = 走錯先攔下來問要不要重想；talk = 只講評

    @property
    def coached(self) -> bool:
        return self.s['options'].get('coach', 'off') != 'off' and sum(self.is_bot(i) for i in (0, 1)) == 1

    async def think(self, seat: int) -> dict[str, Any]:
        s = self.s
        if not (self.coached and s['options']['coach'] == 'stop' and self.is_bot(seat) and s['moves'] and s.get('ok') != len(s['moves'])):
            return await super().think(seat)
        move = asyncio.ensure_future(super().think(seat))                # 一邊想下一步，一邊讓教練看真人剛剛那步
        try:
            try:
                x = await asyncio.wait_for(coach.note(s['moves']), 10)
            except Exception as e:
                log.warning(f'🐴 教練看不了這步，照常下: {e!r}')
                x = None
            move.add_done_callback(coach.quiet)
            return {'action': 'halt'} if x and x['grade'] in coach.BAD else await move
        finally:
            move.cancel()

    def do_move(self, seat: int, a: dict):
        if a.get('action') == 'halt' and self.coached and self.is_bot(seat):
            self.set_pending('halt', [1 - seat], T_MOVE)
            return
        super().do_move(seat, a)

    def do_halt(self, seat: int, a: dict):
        """教練喊停：again = 收回剛剛那步重想；其他 = 就這樣走。"""
        if a.get('again') is True:
            self._back(1)
        else:
            self.s['ok'] = len(self.s['moves'])
        self._next()

    def timeout(self):
        if self.pending and self.pending['kind'] == 'halt':
            self.do_halt(self.pending['seats'][0], {})
        else:
            super().timeout()
