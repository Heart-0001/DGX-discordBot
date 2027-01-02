"""西洋棋教練：盤面判斷、評等、攔下失誤、房間裡誰能問。引擎用假的(真的 Stockfish 只有 DGX 有，最後一個測試會跑)。"""
import asyncio

import pytest

from games import coach, coach_talk, openings
from games.chess_rules import Chess
from games.duel import ChessGame, XiangqiGame

A, BOT = 5000001, 1


def sq(name):
    return 21 + (8 - int(name[1])) * 10 + 'abcdefgh'.index(name[0])


def moves(text):
    pos, out = Chess(), []
    for san in text.split():
        m = openings.find(pos, san)
        o = pos.out(m)
        out.append([o['f'], o['t'], o.get('p')])
        pos.play(m)
    return out


def line(pv, cp=0, mate=None):
    return {'pv': pv.split(), 'cp': coach.MATE * (1 if mate > 0 else -1) if mate else cp, 'mate': mate}


def test_openings_are_legal_and_named():
    assert len(openings.book()) > 200
    assert openings.opening(moves('e4 e5 Nf3 Nc6 Bc4')) == (True, '義大利開局')
    assert openings.opening(moves('Nf3 Nc6 e4 e5 Bc4'))[1] == '義大利開局'          # 順序不同、局面一樣
    assert openings.opening(moves('e4 e5 Nf3 Nc6 Bc4 h5')) == (False, '義大利開局')
    assert openings.opening([]) == (False, None)


def test_see():
    b = Chess.from_fen('4k3/8/2p5/3n4/4P3/8/8/3RK3 w - - 0 1').b
    assert coach.see(b, sq('d5'), 0) == 3 - 0                       # 兵吃馬，兵吃回來，車再吃兵 → 至少賺 3
    assert coach.see(b, sq('d5'), 0, sq('d1')) == 3 - 5 + 1 or coach.see(b, sq('d5'), 0, sq('d1')) < 3
    b = Chess.from_fen('4k3/8/2p5/3p4/8/8/8/3QK3 w - - 0 1').b
    assert coach.see(b, sq('d5'), 0) == 0                           # 皇后不會去吃有人顧的兵
    b = Chess.from_fen('8/8/8/3k4/4n3/5K2/8/4R3 w - - 0 1').b
    assert coach.loose(b, 1) == {sq('e4'): 3}                       # 國王顧不住有兩個人在打的馬


def test_fork_and_pin():
    b = Chess.from_fen('r3k3/2N5/8/8/8/8/8/4K3 b - - 0 1').b
    assert coach.fork(b, sq('c7')) == [sq('e8'), sq('a8')]
    b = Chess.from_fen('r2qk3/2N5/8/8/8/8/8/4K3 b - - 0 1').b
    assert coach.fork(b, sq('c7')) == []                            # 皇后會把馬吃掉，不算
    b = Chess.from_fen('4k3/8/2n5/1B6/8/8/8/4K3 b - - 0 1').b
    assert coach.pinned(b, sq('b5')) == (sq('c6'), sq('e8'))


def test_settle_restores_board():
    pos = Chess.from_fen('4k3/8/8/3q4/4P3/8/8/4K3 w - - 0 1')
    before = pos.cells()
    assert coach.settle(pos, ['e4d5', 'e8d7'], 0) == 1
    assert pos.cells() == before and not pos.stack


def test_hanging_queen_is_a_blunder():
    m = moves('e4 e5 Qh5 Nc6 Qxh7')
    x = coach.judge(m, [line('f1c4 g7g6', 20), line('g1f3', 0)], [line('h8h7 g1f3', 800)])
    assert x['grade'] == 'blunder' and x['bad'][0][0] == 'hang'
    t = coach_talk.compose(x, 0, 's')
    assert '皇后走到 h7，對手的城堡可以直接吃' in t['text'] and '主教 c4' in t['better'] and t['mood'] == 'shock'
    other = coach_talk.compose(x, 1, 's', None, {'kind': 'win'})
    assert '對手' in other['text'] or '你的城堡' in other['text']
    assert other['warn'] and '「' not in other['warn']              # 對手走錯：只給方向，不給答案
    assert coach_talk.compose(x, 0, 's') == t                       # 同一步每次講的都一樣
    watch = coach_talk.compose(x, None, 's')
    assert '你' not in watch['text']


def test_mates():
    m = moves('e4 e5 Bc4 Nc6 Qh5 Nf6 Qxf7#')
    x = coach.judge(m, [line('h5f7', mate=1), line('h5f3', 30)], [])
    assert x['grade'] == 'best' and x['good'][0][0] == 'mate' and x['mate'] == 0
    x = coach.judge(m[:6], [line('g7g6', 10), line('d8e7', 0)], [line('h5f7', mate=1)])
    assert x['grade'] == 'blunder' and x['bad'] == [('mated', '{B}走「皇后吃 f7」就將死了')]
    x = coach.judge([*m[:6], *[[62, 45, None]]], [line('h5f7', mate=1), line('h5f3', 30)], [line('f6h5', 800)])
    assert x['grade'] == 'miss' and '1 步將死' in x['bad'][0][1]


def test_every_grade_has_lines():
    assert set(coach_talk.MINE) == set(coach_talk.THEIRS) == set(coach_talk.GRADES) == set(coach_talk.MOOD)


# ── 對局 ──
def game(**opts):
    return ChessGame([(A, 'Heart'), (BOT, '電腦1')], {'coach': 'stop', 'clock': '5', **opts})


def push(g, san):
    o = g._pos.out(openings.find(g._pos, san))
    g.act(g.players[g._pos.turn]['uid'], {'action': 'move', **o})


def patch(monkeypatch, grade):
    async def note(m, *_):
        return {'grade': grade(m) if callable(grade) else grade}

    async def ask(key, m, level):
        await asyncio.sleep(0)
        return {'f': 12, 't': 28}
    monkeypatch.setattr(coach, 'note', note)
    monkeypatch.setattr('games.duel_ai.ask', ask)


def test_halt_flow(monkeypatch):
    patch(monkeypatch, 'blunder')
    g = game()
    assert g.coached and g.s['clock'] is None
    push(g, 'e4')
    a = asyncio.run(g.think(1))
    assert a == {'action': 'halt'}
    with pytest.raises(Exception):
        g.act(A, a)                                                 # 真人不能自己喊停
    g.act(BOT, a)
    v = g.view(A)
    assert v['pending'] == {'kind': 'halt', 'seats': [0], 'mine': True} and v['legal'] == {} and v['coach'] == 'stop'
    g = ChessGame.from_dict(g.to_dict())                            # 重開機還在
    g.act(A, {'action': 'halt', 'again': True})
    assert g.s['moves'] == [] and g.view(A)['legal'] and g.pending['seats'] == [0]
    push(g, 'e4')
    g.act(BOT, {'action': 'halt'})
    g.act(A, {'action': 'halt'})
    assert g.pending == {**g.pending, 'kind': 'move', 'seats': [1]} and asyncio.run(g.think(1)) == {'f': 12, 't': 28}
    g.act(BOT, {'f': 12, 't': 28})
    g.act(A, {'action': 'undo'})                                    # 悔棋後同一手再走錯，還是要攔
    push(g, 'd4')
    assert asyncio.run(g.think(1)) == {'action': 'halt'}
    g.act(BOT, {'action': 'halt'})
    g.timeout()
    assert g.phase == 'playing' and g.pending['seats'] == [1]       # 沒回答不會判輸


def test_halt_then_undo_or_resign(monkeypatch):
    patch(monkeypatch, 'miss')
    g = game()
    push(g, 'e4')
    g.act(BOT, {'action': 'halt'})
    g.act(A, {'action': 'undo'})
    assert g.s['moves'] == [] and g.pending['kind'] == 'move'
    push(g, 'e4')
    g.act(BOT, {'action': 'halt'})
    g.act(A, {'action': 'resign'})
    assert g.phase == 'gameover'


def test_good_move_and_broken_engine_just_play(monkeypatch):
    patch(monkeypatch, 'best')
    g = game()
    push(g, 'e4')
    assert asyncio.run(g.think(1)) == {'f': 12, 't': 28}

    async def boom(*_):
        raise RuntimeError('沒有引擎')
    monkeypatch.setattr(coach, 'note', boom)
    assert asyncio.run(g.think(1)) == {'f': 12, 't': 28}


def test_coach_only_against_computer():
    g = ChessGame([(A, 'A'), (A + 1, 'B')], {'coach': 'stop', 'clock': '5'})
    assert not g.coached and g.s['clock'] and g.view(A)['coach'] is None
    assert not game(coach='off').coached
    assert 'coach' not in XiangqiGame.norm_options({})
    old = game(coach='off').to_dict()
    old['options'].pop('coach')
    assert not ChessGame.from_dict(old).coached                     # 以前存的棋局


@pytest.mark.skipif(not coach.ready(), reason='這台沒有 Stockfish')
def test_real_engine():
    async def go():
        m = moves('e4 e5 Qh5 Nc6 Qxh7')
        x, h = await asyncio.gather(coach.note(m), coach.look(moves('e4 e5 Bc4 Nc6 Qh5 Nf6')))
        return x, coach.hint(moves('e4 e5 Bc4 Nc6 Qh5 Nf6'), h), await coach.danger(moves('e4 e5 Bc4 Nc6 Qh5'))
    x, h, t = asyncio.run(go())
    assert x['grade'] == 'blunder' and h['kind'] == 'mate' and h['say'] == '皇后吃 f7' and t['mate'] == 1



# ── agy 審查抓到的(2027-01-02) ──
def at(name):
    return (8 - int(name[1])) * 10 + 21 + 'abcdefgh'.index(name[0])


def good(fen, uci, **kw):
    pos = Chess.from_fen(fen)
    m = coach.move_of(uci, pos)
    assert m, uci
    return dict(coach.good_points(pos, m, coach.prior(pos), line(uci, **kw)))


def test_settle_never_takes_own_piece():
    pos = Chess.from_fen('rnbqk2r/pppp1ppp/5n2/2b1p1N1/2B1P3/5Q2/PPPP1PPP/RNB1K2R w KQkq - 0 1')
    assert coach.settle(pos, ['c4f7', 'e8e7'], 0) == coach.balance(pos.b, 0) + 1


def test_settle_long_forcing_line_counts_what_was_lost():
    pos = Chess.from_fen('4k3/8/8/8/8/8/4q3/R3K2R w - - 0 1')
    pos = Chess.from_fen('7k/8/8/8/8/8/q7/K6R w - - 0 1')
    pv = ['a1a2', 'h8g7'] + ['h1g1', 'g7h7', 'g1h1', 'h7g7'] * 5
    assert coach.settle(pos, pv, 0) == 5


def test_pinned_pieces_do_not_protect_or_take():
    b = Chess.from_fen('4k3/8/8/3r4/b7/2N5/8/4K3 w - - 0 1').b          # a4 的主教沒釘住 c3
    assert coach.see(b, at('d5'), 0) == 5
    b = Chess.from_fen('4k3/8/8/b2r4/8/2N5/8/4K3 w - - 0 1').b          # a5 的主教釘住 c3
    assert coach.see(b, at('d5'), 0) == 0 and coach.see(b, at('d5'), 0, at('c3')) == coach.NOPE
    x = good('3qk3/8/8/b2R4/8/2N5/8/4K3 b - - 0 1', 'd8d5')
    assert x['win'] == '白吃一座城堡'


def test_fork_can_be_traded_away():
    fork = '4k3/{}/2r5/4N3/3P2b1/8/8/4K3 b - - 0 1'
    assert coach.fork(Chess.from_fen(fork.format('8')).b, at('e5')) == [at('c6'), at('g4')]
    assert coach.fork(Chess.from_fen(fork.format('3n4')).b, at('e5')) == []


def test_promotion_capture_is_a_win_not_a_trade():
    x = good('r2r2k1/4P3/8/8/8/8/8/4K3 w - - 0 1', 'e7d8q')
    assert x['win'] == '用士兵換{B}一座城堡，這筆划算' and 'trade' not in x


def test_take_back_is_only_said_when_even():
    talk = []
    m = moves('e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Bg5 e6 f4 Qb6 Qd2 Qxb2 Rb1 Qa3 e5 dxe5 fxe5 Nfd7 Bc4 Bb4 Rb3 Qa5 O-O O-O Nxe6 fxe6 Bxe6+')
    for n in (30, 31):
        pos = Chess()
        for x in m[:n - 1]:
            pos.play(pos.parse(*x))
        mv = pos.parse(*m[n - 1])
        talk.append(dict(coach.good_points(pos, mv, coach.prior(pos), line(coach.to_uci('chess', m[n - 1])))))
    assert talk[0]['win'] == '用一個士兵換到一個騎士，這筆划算' and talk[1]['retake'] == '至少拿回一個士兵'
    pos = Chess()
    for x in moves('e4 a6 e5 d5 exd6'):
        pos.play(pos.parse(*x))
    assert coach.prior(pos)[2] == 1                                      # 吃過路兵也算吃到兵
    assert dict(coach.good_points(pos, coach.move_of('c7d6', pos), coach.prior(pos), line('c7d6')))['retake'].startswith('把士兵吃回來')


def test_threat_from_a_piece_that_is_about_to_be_taken():
    assert 'threat' not in good('4k3/8/3p4/4P3/3N1P2/8/8/4K3 b - - 0 1', 'd6e5')
    assert 'threat' in good('4k3/8/3p4/4P3/3N4/8/8/4K3 b - - 0 1', 'd6e5')


def test_castling_is_not_a_sacrifice():
    pos = Chess.from_fen('4k3/8/8/8/8/8/6nr/4K2R w K - 0 1')
    for m in pos.legal():
        if pos.b[m[0]] & 7 == 6:
            assert not coach.sacrifice(pos, m, line('e1g1'), 0)


def test_hopeless_or_winning_positions_still_get_stopped():
    m = moves('e4 e5 Qh5 Nc6 Bc4 Nf6')                                   # 已經輸定了也一樣：直接送一步將死要攔
    x = coach.judge(m, [line('d8e7', -2500), line('g7g6', -2600)], [line('h5f7', mate=1)])
    assert x['grade'] in coach.BAD


def test_mate_counts_what_is_left():
    m = moves('e4 e5 Bc4 Nc6 Qh5')
    x = coach.judge(m, [line('d1h5', mate=3), line('d2d3', 30)], [line('g8f6', mate=-2)])
    assert x['mate'] == 2 and x['good'][0][1].startswith('2 步之內')
    m = moves('e4 e5 Bc4 Nc6 Qh5 Nf6')
    assert coach.judge(m, [line('d8e7', -20), line('g7g6', -25)], [line('h5f7', mate=1)])['mate'] == 1


def test_black_scores_read_like_the_chip():
    m = moves('e4 e5 Nf3 h6')
    x = {**coach.judge(m, [line('b8c6', 300), line('g8f6', 250)], [line('f3e5', -150)]), 'bad': [], 'habit': None, 'grade': 'inaccuracy'}
    t = coach_talk.compose(x, None)
    assert '−3.0 變成 −1.5' in t['text'] and t['cp'] == -150


def test_memo_forgets_background_failures():
    async def go():
        memo, n = coach.Memo(5), []

        async def make():
            n.append(1)
            await asyncio.sleep(.01)
            if len(n) == 1:
                raise RuntimeError('壞了')
            return 7
        w = asyncio.ensure_future(memo.get('a', make))
        await asyncio.sleep(0)
        w.cancel()                                                       # 問的人先走了，之後才失敗
        await asyncio.sleep(.03)
        assert await memo.get('a', make) == 7
    asyncio.run(go())


# ── 房間 ──
from tests.test_boards_cog import CID, A as U1, B as U2, call, cog  # noqa: E402,F401


async def ask(c, uid, **kw):
    from tests.test_frontier_cog import GID, FakeWS
    ws = FakeWS()
    await c.op(ws, GID, CID, {'id': uid, 'name': 'x'}, {'id': 9, 'op': 'coach', 'game': kw.pop('game', 'chess'), **kw})
    for _ in range(400):
        if ws.sent:
            return ws.sent[-1]
        await asyncio.sleep(.01)
    raise AssertionError('沒有回覆')


def fake_engine(monkeypatch):
    async def search(m, seconds, lines=3, at=''):
        pos = Chess.from_fen(at) if at else Chess()
        for x in m:
            pos.play(pos.parse(*x))
        return [{'pv': [coach.to_uci('chess', list(pos.out(x).values()))], 'cp': 20 - i, 'mate': None} for i, x in enumerate(pos.legal()[:lines])]
    monkeypatch.setattr(coach, 'search', search)
    monkeypatch.setattr(coach, 'ready', lambda: True)
    for k in ('_looks', '_notes', '_threats'):
        monkeypatch.setattr(coach, k, coach.Memo(500))


def test_room_humans_cannot_ask_until_over(cog, monkeypatch):  # noqa: F811
    fake_engine(monkeypatch)

    async def go():
        await call(cog, U1, 'join', 'chess')
        await call(cog, U2, 'join', 'chess')
        await call(cog, U1, 'options', 'chess', options={'coach': 'stop', 'first': 'host'})
        await call(cog, U1, 'start', 'chess')
        g = cog.rooms[('chess', CID, 1)]['game']
        for uid, san in ((U1, 'e4'), (U2, 'e5'), (U1, 'Nf3')):
            g.act(uid, {'action': 'move', **g._pos.out(openings.find(g._pos, san))})
        for q in ({'what': 'note', 'ply': 3, 'last': [62, 45]}, {'what': 'hint', 'ply': 3, 'last': [62, 45]}, {'what': 'review', 'ply': 3, 'last': [62, 45]}, {'what': 'try', 'ply': 3, 'last': [62, 45]}):
            r = await ask(cog, U2, **q)
            assert not r['ok'] and '真人' in r['error']              # 下到一半問 = 開外掛
        g.act(U2, {'action': 'resign'})
        r = await ask(cog, U1, what='review', ply=len(cog.rooms[('chess', CID, 1)]['game'].s['moves']), last=[62, 45])
        assert r['ok'] and len(r['data']['notes']) == 3 and r['data']['sides'][0]['acc'] is not None
        r = await ask(cog, U1, what='try', ply=3, last=[62, 45])
        assert r['data']['legal'][62]
        r = await ask(cog, U1, what='try', ply=3, last=[62, 45], f=57, t=42)
        assert r['ok'] and r['data']['say'] == '騎士 c3' and [42, 'N'] in r['data']['edits']
        for q in ({'f': 57, 't': 0}, {'f': 'x', 't': []}):
            assert not (await ask(cog, U1, what='try', ply=3, last=[62, 45], **q))['ok']
        for q in ({'ply': 99}, {'ply': -1}, {'ply': True}, {'ply': 3, 'last': [1, 2]}, {'ply': None}):
            assert not (await ask(cog, U1, **{'what': 'note', 'last': [62, 45], **q}))['ok']
        assert not (await ask(cog, 777777, what='review', ply=len(cog.rooms[('chess', CID, 1)]['game'].s['moves']), last=[62, 45]))['ok']       # 不在語音
        assert not (await ask(cog, U1, what='review', ply=3, last=[62, 45], game='uno'))['ok']
        assert len(g.s['moves']) == 3                                  # 只讀
        await cog.cog_unload()
    asyncio.run(go())


def test_room_coached_game(cog, monkeypatch):  # noqa: F811
    fake_engine(monkeypatch)

    async def go():
        await call(cog, U1, 'join', 'chess')
        await call(cog, U1, 'add_bot', 'chess')
        await call(cog, U1, 'options', 'chess', options={'coach': 'talk', 'first': 'host'})
        r = await call(cog, U1, 'start', 'chess')
        assert r['data']['game']['coach'] == 'talk'
        h = await ask(cog, U1, what='hint', ply=0, last=None)
        assert h['ok'] and h['data']['first'] and h['data']['full']
        assert not (await ask(cog, U2, what='hint', ply=0, last=None))['ok']      # 觀戰的不能幫忙問提示
        g = cog.rooms[('chess', CID, 1)]['game']
        g.act(U1, {'action': 'move', **g._pos.out(openings.find(g._pos, 'e4'))})
        for uid in (U1, U2):
            n = await ask(cog, uid, what='note', ply=1, last=[52, 36])
            assert n['ok'] and n['data']['grade'] == 'book'
        assert not (await ask(cog, U1, what='review', ply=len(cog.rooms[('chess', CID, 1)]['game'].s['moves']), last=[62, 45]))['ok']
        await cog.cog_unload()
    asyncio.run(go())
