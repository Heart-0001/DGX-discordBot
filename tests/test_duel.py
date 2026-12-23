"""象棋 / 西洋棋：盤面規則、記譜、對局流程、電腦。"""
from __future__ import annotations

import asyncio
import json
import random
import time

import pytest

from games import duel_ai
from games.board_base import BoardError
from games.chess_rules import Chess
from games.duel import ChessGame, XiangqiGame
from games.xiangqi_rules import Xiangqi


def perft(p, d):
    if d == 1:
        return len(p.legal())
    n = 0
    for m in p.pseudo():
        if p.try_push(m):
            n += perft(p, d - 1)
            p.pop()
    return n


# 公開的走法數量(perft)，跟別的引擎對得起來才算規則正確
PERFT = [
    (Chess, 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -', [20, 400, 8902]),
    (Chess, 'r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq -', [48, 2039, 97862]),
    (Chess, '8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - -', [14, 191, 2812, 43238]),
    (Chess, 'r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq -', [6, 264, 9467]),
    (Chess, 'rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ -', [44, 1486, 62379]),
    (Xiangqi, 'rnbakabnr/9/1c5c1/p1p1p1p1p/9/9/P1P1P1P1P/1C5C1/9/RNBAKABNR w', [44, 1920, 79666]),
    (Xiangqi, 'r1ba1a3/4kn3/2n1b4/pNp1p1p1p/4c4/6P2/P1P2R2P/1CcC5/9/2BAKAB2 w', [38, 1128, 43929]),
    (Xiangqi, '1cbak4/9/n2a5/2p1p3p/5cp2/2n2N3/6PCP/3AB4/2C6/3A1K1N1 w', [7, 281, 8620]),
    (Xiangqi, 'CRN1k1b2/3ca4/4ba3/9/2nr5/9/9/4B4/4A4/4KA3 w', [28, 516, 14808]),
    (Xiangqi, '2b1ka3/9/b3N4/4n4/9/9/9/4C4/2p6/2BK5 w', [21, 195, 3883, 48060]),
]


@pytest.mark.parametrize('cls,fen,want', PERFT)
def test_perft(cls, fen, want):
    p = cls.from_fen(fen)
    before = (p.cells(), p.key, p.score, p.turn)
    assert [perft(p, i + 1) for i in range(len(want))] == want
    assert (p.cells(), p.key, p.score, p.turn) == before


@pytest.mark.parametrize('cls', [Chess, Xiangqi])
def test_random_games_keep_state(cls):
    """亂下：增量分數 / 雜湊跟重算一樣、edits 跟盤面一致、退得回去、一定會結束。"""
    for seed in range(6):
        rng, p = random.Random(seed), cls()
        trail = [(p.cells(), p.key, p.score)]
        for _ in range(3000):
            m = rng.choice(p.legal())
            c = list(p.cells())
            for i, x in p.edits(m):
                c[i] = x
            p.play(m)
            assert ''.join(c) == p.cells()
            now = (p.cells(), p.key, p.score)
            p._reset_sums() if cls is Chess else p.prepare()
            assert now == (p.cells(), p.key, p.score)
            trail.append(now)
            if p.outcome():
                break
        assert p.outcome()
        while p.moves_played:
            assert (p.cells(), p.key, p.score) == trail.pop()
            p.unplay()
        assert p.cells() == cls.START


def walk(p, *names):
    """照記譜走。"""
    for n in names:
        m = next((x for x in p.legal() if p.notation(x) == n), None)
        assert m, (n, sorted(p.notation(x) for x in p.legal()))
        p.play(m)
    return p


# ── 西洋棋 ──
def test_chess_endings():
    assert walk(Chess(), 'f3', 'e5', 'g4', 'Qh4#').outcome() == (1, '將死')
    assert walk(Chess.from_fen('7k/8/8/6Q1/8/8/8/K7 w - -'), 'Qg6').outcome() == (None, '無子可動（逼和）')
    assert walk(Chess.from_fen('8/8/8/8/8/2k5/1p6/K1B5 w - -'), 'Bxb2+', 'Kb3').outcome()[1] == '雙方子力都不夠將死'
    p = walk(Chess(), *['Nf3', 'Nf6', 'Ng1', 'Ng8'] * 2)
    assert p.outcome() == (None, '同一個局面出現三次')
    p = Chess.from_fen('7k/8/8/8/8/8/R7/K7 w - - 99')
    assert p.outcome() is None and walk(p, 'Ra3').outcome()[1].startswith('50 回合')


def test_chess_special_moves():
    p = walk(Chess(), 'e4', 'Nf6', 'e5', 'd5')
    m = next(x for x in p.legal() if p.notation(x) == 'exd6')
    assert p.captured(m) == 'p' and len(p.edits(m)) == 3              # 吃過路兵：三格有變
    p.play(m)
    p = walk(Chess.from_fen('r3k2r/8/8/8/8/8/8/R3K2R w KQkq -'), 'O-O', 'O-O-O')
    assert p.cells().startswith('..kr...r') and p.cells().endswith('R....RK.')
    p = Chess.from_fen('1n5k/P7/8/8/8/8/8/K7 w - -')
    assert {p.notation(x) for x in p.legal()} >= {'a8=Q', 'a8=N', 'axb8=Q+', 'axb8=B'}
    p = Chess.from_fen('4r2k/8/8/8/8/8/8/R3K2R w KQ -')               # 被將軍、或經過會被吃的格子都不能易位
    assert not {'O-O', 'O-O-O'} & {p.notation(x) for x in p.legal()}
    p = Chess.from_fen('1k3r2/8/8/8/8/8/8/R3K2R w KQ -')
    assert {'O-O', 'O-O-O'} & {p.notation(x) for x in p.legal()} == {'O-O-O'}
    assert {'Rad1', 'Rfd1'} <= {p.notation(x) for p in [Chess.from_fen('7k/8/8/8/8/8/8/R4RK1 w - -')] for x in p.legal()}


# ── 象棋 ──
def test_xiangqi_notation():
    walk(Xiangqi(), '炮二平五', '馬8進7', '傌二進三', '車9平8', '俥一平二', '卒7進1', '俥二進六', '馬2進3', '兵七進一', '士4進5',
         '仕六進五', '象3進5', '相七進九')
    p = Xiangqi.from_fen('4k4/9/9/4R4/9/9/4R4/4C4/9/3K5 w')            # 同一直線：前後
    names = {p.notation(x) for x in p.legal()}
    assert {'前俥進一', '後俥平四', '後俥退'} & names == {'前俥進一', '後俥平四'} and '炮五平四' in names
    p = Xiangqi.from_fen('3k5/4P4/4P4/4P4/9/9/9/9/9/5K3 w')
    assert {'前兵平六', '中兵平六', '後兵平六'} <= {p.notation(x) for x in p.legal()}
    p = Xiangqi.from_fen('3k5/9/2P1P4/2P1P4/9/9/9/9/9/5K3 w')          # 兩條直線都疊兵：從右到左、從前到後編號
    assert {'一兵進一', '二兵平四', '三兵進一', '四兵平八'} <= {p.notation(x) for x in p.legal()}
    p = Xiangqi.from_fen('3k5/9/9/9/2n6/9/2n6/9/9/5K3 b')              # 黑方的「前」是往下
    assert '前馬進4' in {p.notation(x) for x in p.legal()} and '後馬退4' in {p.notation(x) for x in p.legal()}


def test_xiangqi_rules():
    p = Xiangqi.from_fen('4k4/9/9/9/9/9/9/9/4R4/4K4 w')                # 中間只隔一子：移開會將帥對臉
    assert not any(p.notation(x).startswith('俥五平') for x in p.legal())
    # 無子可動 = 輸(黑將往中間會對臉、往前被俥吃)
    assert walk(Xiangqi.from_fen('3k5/9/9/9/9/9/9/9/4R4/4K4 w'), '俥五進七').outcome() == (0, '困斃（無子可動）')
    assert walk(Xiangqi.from_fen('4k4/R8/9/9/9/9/9/9/9/3K1R3 w'), '俥四進九').outcome() is None      # 還可以吃掉俥
    assert walk(Xiangqi.from_fen('3k5/R8/9/9/9/9/9/9/9/4K3R w'), '俥一進九').outcome() == (0, '將死')
    assert walk(Xiangqi.from_fen('4k4/9/9/9/4p4/9/9/9/9/3K1C3 w'), '炮四平五').outcome() is None
    p = Xiangqi.from_fen('3ak4/9/9/9/9/9/9/9/4p4/4KA3 w')
    assert '帥五進一' not in {p.notation(x) for x in p.legal()}              # 吃掉卒就會將帥對臉
    assert walk(p, '仕四進五').outcome() == (None, '雙方都沒有進攻的子')


def test_xiangqi_repetition():
    loop = ['俥五平六', '將4平5', '俥六平五', '將5平4'] * 2
    p = walk(Xiangqi.from_fen('3k5/9/9/9/9/4R4/9/9/9/5K3 w'), *loop[:-1])
    assert p.outcome() is None
    assert walk(p, loop[-1]).outcome() == (1, '長將判負')               # 紅方每步都將軍 → 紅方輸
    p = walk(Xiangqi(), *['傌二進三', '馬2進3', '傌三退二', '馬3退2'] * 2)
    assert p.outcome() == (None, '同一個局面出現三次')


# ── 對局流程 ──
A, B = 5001, 5002


def duel(cls=XiangqiGame, a=A, b=B, **opts):
    return cls([(a, '小明'), (b, '阿凱')], opts, random.Random(1))


def go(g, seat, name):
    pos = g._pos
    m = next(x for x in pos.legal() if pos.notation(x) == name)
    g.act(g.players[seat]['uid'], {'action': 'move', **pos.out(m)})


def test_flow_and_views():
    g = duel()
    with pytest.raises(BoardError):
        g.act(B, {'action': 'move', 'f': 0, 't': 9})                   # 還沒輪到
    with pytest.raises(BoardError):
        g.act(A, {'action': 'move', 'f': 64, 't': 0})
    for bad in ({}, {'f': 'x', 't': None}, {'f': -1, 't': 3}, {'f': 900, 't': 3}, None, []):
        with pytest.raises(BoardError):
            g.act(A, bad)
    go(g, 0, '炮二平五')
    go(g, 1, '馬8進7')
    a, b, w = g.view(A), g.view(B), g.view(999)
    assert a['legal'] and a['pending']['mine'] and not b['legal'] and not w['legal'] and w['me'] is None
    assert [m['n'] for m in w['moves']] == ['炮二平五', '馬8進7'] and w['cells'] == a['cells']
    cells = list(a['start'])                                           # 前端就是這樣回放的
    for m in a['moves']:
        for i, c in m['e']:
            cells[i] = c
    assert ''.join(cells) == a['cells']
    g2 = XiangqiGame.from_dict(json.loads(json.dumps(g.to_dict())))
    assert g2.view(A) == json.loads(json.dumps(a), object_hook=lambda d: {int(k) if k.isdigit() else k: v for k, v in d.items()})
    go(g2, 0, '傌二進三')


def test_resign_and_draw():
    g = duel()
    g.act(B, {'action': 'resign'})                                     # 不用等輪到自己
    assert g.winner_uids == [A] and '認輸' in g.s['win_text'] and g.view(A)['result']['winner'] == 0
    with pytest.raises(BoardError):
        g.act(A, {'action': 'draw'})
    g = duel(ChessGame)
    seq = g.step_seq
    g.act(B, {'action': 'draw'})
    assert g.step_seq == seq and g.view(A)['offer'] == {'kind': 'draw', 'seat': 1}
    with pytest.raises(BoardError):
        g.act(B, {'action': 'answer', 'accept': True})                 # 不能自己同意自己
    g.act(A, {'action': 'answer', 'accept': False})
    assert g.phase == 'playing' and not g.s['offer']
    with pytest.raises(BoardError):
        g.act(B, {'action': 'draw'})                                   # 同一步不能一直問
    go(g, 0, 'e4')
    g.act(B, {'action': 'draw'})
    g.act(A, {'action': 'draw'})                                       # 對方也提 = 同意
    assert g.phase == 'gameover' and g.s['winners'] == [] and g.view(A)['result']['winner'] is None
    g = duel()
    g.act(A, {'action': 'draw'})
    go(g, 0, '炮二平五')                                               # 走下一步，請求就失效
    assert not g.s['offer']


def test_undo():
    g = duel()
    with pytest.raises(BoardError):
        g.act(A, {'action': 'undo'})
    go(g, 0, '炮二平五')
    with pytest.raises(BoardError):
        g.act(B, {'action': 'undo'})
    g.act(A, {'action': 'undo'})                                       # 對方還沒走：退一步
    seq = g.step_seq
    g.act(B, {'action': 'answer', 'accept': True})
    assert not g.s['moves'] and g._pos.turn == 0 and g.step_seq == seq + 1
    for i, n in enumerate(['炮二平五', '馬8進7', '傌二進三', '車9平8']):
        go(g, i % 2, n)
    g.act(A, {'action': 'undo'})                                       # 對方走過了：退兩步
    g.act(B, {'action': 'answer', 'accept': True})
    assert [m['n'] for m in g.s['hist']] == ['炮二平五', '馬8進7'] and g._pos.turn == 0
    assert g._pos.cells() == XiangqiGame.from_dict(json.loads(json.dumps(g.to_dict())))._pos.cells()
    g = duel(b=3)                                                      # 跟電腦下：直接退
    go(g, 0, '炮二平五')
    g.act(A, {'action': 'undo'})
    assert not g.s['moves'] and not g.s['offer']
    g.act(A, {'action': 'draw'})                                       # 剛開局電腦不會答應
    assert g.phase == 'playing' and not g.s['offer']


def test_clock_and_timeout():
    g = duel(clock='5')
    assert g.pending['timeout_sec'] == 300
    g.remaining = 250.4                                                # 想了 50 秒
    go(g, 0, '炮二平五')
    assert g.s['clock'] == [253, 300] and g.pending['timeout_sec'] == 300
    g.remaining = 299
    go(g, 1, '馬8進7')
    assert g.pending['timeout_sec'] == 253
    g.timeout()
    assert g.winner_uids == [B] and '時間到' in g.s['win_text']
    g = duel(ChessGame)
    assert g.s['clock'] is None and g.pending['timeout_sec'] > 600
    g._pos = Chess.from_fen('k7/8/8/8/8/8/8/K6Q w - -')
    g.timeout()
    assert g.s['winners'] == []                                        # 對方只剩國王，超時算和局


def test_promotion_needs_choice():
    g = duel(ChessGame)
    g._pos = Chess.from_fen('7k/P7/8/8/8/8/8/K7 w - -')
    with pytest.raises(BoardError):
        g.act(A, {'action': 'move', 'f': 8, 't': 0})
    assert g.view(A)['legal'][8] == [0]
    g.act(A, {'action': 'move', 'f': 8, 't': 0, 'p': 'q'})
    assert g._pos.cells()[0] == 'Q'


def test_options_and_seating():
    o = XiangqiGame.norm_options({'clock': '99', 'level': 'hard', 'first': ['x']})
    assert o == {'clock': 'none', 'level': 'hard', 'first': 'swap'}
    two, rng = [(A, 'a'), (B, 'b')], random.Random(0)
    assert XiangqiGame.seating(two, {'first': 'host'}, None, rng) == two
    assert XiangqiGame.seating(two, {'first': 'guest'}, None, rng) == two[::-1]
    g = duel()
    for _ in range(4):                                                 # 再來一局就換邊
        assert XiangqiGame.seating(two, {'first': 'swap'}, g, rng)[0][0] == g.players[1]['uid']
    assert {XiangqiGame.seating(two, {'first': 'swap'}, None, rng)[0][0] for _ in range(20)} == {A, B}
    assert '2 人' in XiangqiGame.check(1, o) and not XiangqiGame.check(2, o)


# ── 電腦 ──
def test_ai_finds_mate(monkeypatch):
    monkeypatch.setitem(duel_ai.RULES, 'chess', lambda: Chess.from_fen('6k1/5ppp/8/8/8/8/8/K2R4 w - -'))
    monkeypatch.setitem(duel_ai.RULES, 'xiangqi', lambda: Xiangqi.from_fen('3k5/R8/9/9/9/9/9/9/9/4K3R w'))
    for lv in duel_ai.LEVELS:
        assert duel_ai.choose('chess', [], lv) == {'f': 59, 't': 3}
        p = Xiangqi.from_fen('3k5/R8/9/9/9/9/9/9/9/4K3R w')
        p.play(p.parse(*duel_ai.choose('xiangqi', [], lv).values()))
        assert p.outcome()[0] == 0
    # 兩步殺：先送后再悶殺
    monkeypatch.setitem(duel_ai.RULES, 'chess', lambda: Chess.from_fen('5r1k/6pp/7N/8/8/1Q6/6PP/6K1 w - -'))
    p = Chess.from_fen('5r1k/6pp/7N/8/8/1Q6/6PP/6K1 w - -')
    assert p.notation(p.parse(*duel_ai.choose('chess', [], 'hard', seconds=3).values())) == 'Qg8+'


def test_ai_avoids_perpetual_loss(monkeypatch):
    """再將下去就長將判負的時候要換一步。"""
    class P(Xiangqi):
        def __init__(self):
            super().__init__(Xiangqi.from_fen('3k5/9/9/9/9/4R4/9/9/9/5K3 w').cells(), 0)
    monkeypatch.setitem(duel_ai.RULES, 'xiangqi', P)
    p, moves = P(), []
    for n in ['俥五平六', '將4平5', '俥六平五', '將5平4', '俥五平六', '將4平5']:
        m = next(x for x in p.legal() if p.notation(x) == n)
        moves.append([*p.out(m).values(), None])
        p.play(m)
    m = p.parse(*duel_ai.choose('xiangqi', moves, 'normal').values())
    p.play(m)
    assert p.outcome() is None or p.outcome()[0] == 0


@pytest.mark.parametrize('game', ['chess', 'xiangqi'])
def test_ai_plays_legal_moves(game):
    """弱的一方亂走，電腦要贏；每一步都要合法。"""
    rng, p, moves = random.Random(3), duel_ai.RULES[game](), []
    for i in range(400):
        if p.outcome():
            break
        if i % 2:
            m = rng.choice(p.legal())
        else:
            x = duel_ai.choose(game, moves, 'normal', rng, seconds=0.15)
            m = p.parse(x['f'], x['t'], x.get('p'))
            assert m in p.legal()
        o = p.out(m)
        moves.append([o['f'], o['t'], o.get('p')])
        p.play(m)
    assert p.outcome()[0] == 0


def test_ai_subprocess_and_time():
    t = time.time()
    m = asyncio.run(duel_ai.ask('xiangqi', [[64, 67, None]], 'normal'))
    p = Xiangqi()
    p.play(p.parse(64, 67))
    assert p.parse(m['f'], m['t']) in p.legal() and time.time() - t < 10
    with pytest.raises(RuntimeError):
        asyncio.run(duel_ai.ask('xiangqi', [[1, 2, None], ['bad']], 'easy'))


@pytest.mark.parametrize('game', ['chess', 'xiangqi'])
def test_ai_stops_anywhere(game):
    """想到一半時間到，不管停在哪都要給得出合法走法。"""
    rng, p, moves = random.Random(5), duel_ai.RULES[game](), []
    for i in range(60):
        x = duel_ai.choose(game, moves, 'hard', rng, seconds=0.002 * (i % 12))
        m = p.parse(x['f'], x['t'], x.get('p'))
        assert m in p.legal()
        moves.append([x['f'], x['t'], x.get('p')])
        p.play(m)
        if p.outcome():
            break
