"""日本麻將(games/riichi*.py)：牌理、算分、罕見情況、整場自動對打。"""
from __future__ import annotations

import json
import random

import pytest

from games import riichi_rules as R
from games.board_base import BoardError
from games.riichi import RiichiGame

HONOR = {c: 27 + i for i, c in enumerate('ESWNPFC')}          # 東南西北白發中


def kinds(text):
    """'123m 0p EE' → 牌種；0 = 紅五(另外處理)。"""
    out = []
    for part in text.split():
        if part[-1] in 'mps':
            out += [('mps'.index(part[-1]) * 9 + (4 if c == '0' else int(c) - 1), c == '0') for c in part[:-1]]
        else:
            out += [(HONOR[c], False) for c in part]
    return out


class Box:
    """發牌用：同一種牌依序拿不同張。"""
    def __init__(self):
        self.left = {k: [4 * k + i for i in ((0, 1, 2, 3) if 4 * k not in R.RED else (1, 2, 3, 0))] for k in range(34)}

    def take(self, text):
        out = []
        for k, red in kinds(text):
            out.append(self.left[k].pop() if red else self.left[k].pop(0))
        return out


def worth(hand, win, melds=(), tsumo=False, seat=1, rnd=0, **ctx):
    box = Box()
    m = [{'type': t, 'tiles': box.take(x)} for t, x in melds]
    h = box.take(hand)
    w = box.take(win)[0]
    return R.evaluate([*h, w], m, w, {'tsumo': tsumo, 'seat': seat, 'round': rnd, **ctx})


@pytest.mark.parametrize('hand,win,kw,want', [
    ('234m 456p 678s 34s 55p', '5s', {'riichi': 1}, ({'立直', '平和', '斷么九'}, 3, 30)),
    ('234m 456p 678s 34s 55p', '5s', {'tsumo': True}, ({'門前清自摸和', '平和', '斷么九'}, 3, 20)),
    ('1133557799m 11p 3s', '3s', {}, ({'七對子'}, 2, 25)),
    ('123m 456m 789m 99p 23s', '1s', {}, ({'平和', '一氣通貫'}, 3, 30)),
    ('123m 123p 13s 789s EE', '2s', {}, ({'三色同順', '混全帶么九'}, 4, 40)),
    ('223344m 667788p 5s', '5s', {'riichi': 1}, ({'立直', '二盃口', '斷么九'}, 5, 40)),
    ('234m 55m 33p 678s', '3p', {'melds': [('pon', 'PPP')]}, ({'役牌 白'}, 1, 30)),
    ('55m 345p 34s', '2s', {'melds': [('chi', '234m'), ('chi', '678p')]}, ({'斷么九'}, 1, 30)),
    ('EE 234m 456p 67s', '8s', {'seat': 0, 'riichi': 1, 'melds': [('ankan', '1111s')]}, ({'立直'}, 1, 70)),
])
def test_yaku(hand, win, kw, want):
    got = worth(hand, win, **kw)
    assert ({t for t, _ in got['yaku']}, got['han'], got['fu']) == want


@pytest.mark.parametrize('hand,win,kw,names,times', [
    ('19m 19p 19s ESWNPFC', 'E', {}, ['國士無雙十三面'], 2),
    ('119m 19p 19s ESWNPF', 'C', {}, ['國士無雙'], 1),
    ('1112345678999m', '5m', {}, ['純正九蓮寶燈'], 2),
    ('1112345677899m', '9m', {'tsumo': True}, ['九蓮寶燈'], 1),
    ('111m 222p 333s 444s 7m', '7m', {}, ['四暗刻單騎'], 2),
    ('111m 222p 333s 44s 77m', '7m', {'tsumo': True}, ['四暗刻'], 1),
    ('PPP FFF CC EEE SS', 'C', {}, ['字一色', '大三元'], 2),
    ('EEE SSS WWW NNN P', 'P', {}, ['字一色', '四暗刻單騎', '大四喜'], 5),
    ('223344s 666s FF 88s', '8s', {}, ['綠一色'], 1),
])
def test_yakuman(hand, win, kw, names, times):
    got = worth(hand, win, **kw)
    assert sorted(t for t, _ in got['yaku']) == sorted(names) and got['yakuman'] == times


def test_no_yaku_and_limits():
    assert worth('234m 456p 789s 34s EE', '5s') is None                      # 有寶牌也不能沒役
    assert R.basic(4, 30) == (1920, '') and R.basic(3, 60) == (1920, '')     # 不切上
    assert [R.basic(h, 30)[0] for h in (5, 6, 8, 11, 13)] == [2000, 3000, 4000, 6000, 8000]


def test_riichi_kan_must_keep_waits():
    def ok(hand, k):
        box = Box()
        c = R.counts(box.take(hand))
        kind = kinds(k)[0][0]
        return R.kan_keeps_wait(c, kind, [n + (i == kind) for i, n in enumerate(c)])
    assert ok('111m 234p 567p 34s EE', '1m')
    assert not ok('111m 23m 456p 567s EE', '1m')        # 111 也可以拆成 11 + 123
    assert not ok('3334m 456p 567s EEE', '3m')          # 槓掉 333 會少聽


# ── 牌局：指定牌山 ──
def table(hands, draws='', top='', length='east', seat0=0, **opts):
    """hands = 每一家的手牌(三份 = 三人麻將；None = 隨便補)，draws = 接下來依序摸的牌，top = 嶺上牌。"""
    n = len(hands)
    g = RiichiGame([(i + 1001, f'P{i}') for i in range(n)], {'length': length, **opts}, random.Random(3))
    box = Box()
    if n == 3:
        for k in range(1, 8):
            del box.left[k]                                # 三人沒有二萬到八萬
    fixed = [box.take(h) if h else None for h in hands]
    nxt, rin = box.take(draws), box.take(top)
    rest = [t for v in box.left.values() for t in v]
    random.Random(5).shuffle(rest)
    fixed = [h if h is not None else [rest.pop() for _ in range(13)] for h in fixed]
    assert all(len(h) == 13 for h in fixed)
    while len(rin) < 4:
        rin.append(rest.pop())
    dead = [rest.pop() for _ in range(10)]
    g._deal([*sum(fixed, []), *nxt, *rest, *rin, *dead])
    return g


def do(g, seat, **a):
    g.act(1001 + seat, a)


def cut(g, seat, name):
    k = kinds(name)[0][0]
    t = next(t for t in reversed(g.players[seat]['hand']) if t >> 2 == k)
    do(g, seat, do='discard', tile=t)


def use(g, seat, *names):
    """找出用這幾張的吃 / 碰選項。"""
    want = sorted(kinds(n)[0][0] for n in names)
    o = next(o for i, o in g.pending['opts'] if i == seat)
    return next(x for x in o.get('pon', []) + o.get('chi', []) if sorted(t >> 2 for t in x) == want)


JUNK = '147m 258p 369s ESWN'
JUNK2 = '258m 369p 147s ESWN'


def test_double_ron_sticks_to_nearest():
    g = table([JUNK, '234m 456p 678s 34s 99m', '234m 456p 678s 34s 88p', None], '5s')
    g.s.update(honba=1, sticks=2)
    cut(g, 0, '5s')
    assert g.pending['kind'] == 'call' and [i for i, o in g.pending['opts'] if o.get('ron')] == [1, 2]
    do(g, 2, do='ron')
    assert g.pending['kind'] == 'call'                    # 還要等 1 號表態
    do(g, 1, do='ron')
    r = g.s['result']
    assert [w['seat'] for w in r['wins']] == [1, 2] and [r['delta'][i] for i in (1, 2)] == [r['wins'][0]['gain'] + 2000, r['wins'][1]['gain']]
    assert sum(r['delta']) == 2000 and r['delta'][0] == -(r['wins'][0]['gain'] + r['wins'][1]['gain'])


def test_furiten_after_passing_until_own_discard():
    g = table(['55s 5s 147m 258p 369p E', '234m 456p 678s 34s 55p', None, None], '1p')
    seat1 = g.players[1]
    cut(g, 0, '5s')
    assert next(o for i, o in g.pending['opts'] if i == 1).get('ron')
    while g.pending['kind'] == 'call':
        do(g, g.pending['seats'][0], do='pass')
    assert seat1['temp'] and g.furiten(1)
    do(g, 1, do='discard', tile=g.s['drawn'])
    assert not seat1['temp']
    seat1['river'].append({'t': 4 * 19, 'cut': True, 'riichi': False, 'called': True})    # 自己打過 2 索(聽 2、5 索)，被別人鳴走也算
    assert g.furiten(1)


def test_swap_calling_ban():
    g = table([JUNK, '34m 5m 777p 999p 888s F', None, None], '2m')
    cut(g, 0, '2m')
    do(g, 1, do='chi', tiles=use(g, 1, '3m', '4m'))
    assert {t >> 2 for t in g.players[1]['hand']} - {t >> 2 for t in g.pending['opts']['discards']} == {4}       # 用 34 吃 2，不能打 5
    with pytest.raises(BoardError, match='同一組'):
        cut(g, 1, '5m')


def test_kan_dora_timing_and_rinshan():
    g = table(['1111m 234p 567p 5s EE', None, None, None], '9s', '8s 5s')
    n = g.s['dora_n']
    do(g, 0, do='kan', k=0)
    assert g.s['dora_n'] == n + 1 and len(g.s['wall']) == 136 - 52 - 14 - 1 - 1         # 暗槓馬上翻
    g = table(['1m 258p 369s ESWN 58m', '111m 234p 567p 34s EE', None, None], '9p', '5s')
    cut(g, 0, '1m')
    do(g, 1, do='kan')
    assert g.s['dora_n'] == 1 and g.s['late'] == 1        # 大明槓打牌後才翻
    assert not g.pending['opts']['tsumo'] or [y for y, _ in g._eval(1, g.s['drawn'], True)['yaku']] == ['嶺上開花']
    cut(g, 1, 'E')
    assert g.s['dora_n'] == 2


def test_added_kan_can_be_robbed():
    g = table(['5m 258p 369s ESWN 9m 1p', '55m 5m 123p 789p 11s 9s 4p', '46m 456p 678s 234s 88s', None], '9p')
    cut(g, 0, '5m')
    while g.pending['kind'] == 'call':
        i = g.pending['seats'][0]
        do(g, i, **({'do': 'pon', 'tiles': use(g, 1, '5m', '5m')} if i == 1 else {'do': 'pass'}))
    cut(g, 1, '9s')
    while not (g.pending['kind'] == 'turn' and g.pending['seats'] == [1]):
        i = g.pending['seats'][0]
        if g.pending['kind'] == 'turn':
            do(g, i, do='discard', tile=g.s['drawn'])
        else:
            do(g, i, do='pass')
    g.players[2].update(temp=False)
    g.players[2]['river'].clear()
    do(g, 1, do='kan', k=4)
    assert g.pending['kind'] == 'call' and g.pending['why'] == 'kakan'
    do(g, 2, do='ron')
    w = g.s['result']['wins'][0]
    assert w['seat'] == 2 and '搶槓' in [y for y, _ in w['yaku']] and g.s['result']['from'] == 1


def test_only_kokushi_robs_closed_kan():
    g = table(['9999s 234m 234p 567p', '19m 19p 1s ESWNPFC C', '234m 456p 678s 78s 55p', None], 'E')
    do(g, 0, do='kan', k=26)
    assert g.pending['kind'] == 'call' and g.pending['seats'] == [1]
    do(g, 1, do='ron')
    assert g.s['result']['wins'][0]['yaku'] == [['國士無雙', 1]]


def test_pao_big_dragons():
    """餵第三組三元牌的人：自摸全付；別人放銃就對分，本場也算他的。"""
    for tsumo in (True, False):
        g = table([None] * 4)
        g.s['honba'] = 1
        p = g.players[1]
        p['virgin'] = False
        box = Box()
        dragons = [box.take(x) for x in ('PPP', 'FFF', 'CCC')]
        p['melds'] = [{'type': 'pon', 'tiles': d, 'called': d[0], 'from': 2} for d in dragons]
        p['hand'] = sorted(box.take('234m 5m') + (box.take('5m') if tsumo else []))
        g._check_pao(p, 33, 2)
        assert p['pao'] == [['大三元', 2]]
        five = box.take('5m')[0] if not tsumo else p['hand'][-1]
        g._win([1], five, None if tsumo else 3)
        assert g.s['result']['delta'] == ([0, 32300, -32300, 0] if tsumo else [0, 32300, -16300, -16000])


@pytest.mark.parametrize('name', ['四風連打', '四家立直', '四槓散了', '九種九牌'])
def test_abortive_draws(name):
    if name == '四風連打':
        g = table(['E 147m 258p 369s 1p 5m 7s', 'E 147m 258p 369s 2p 6m 8s', 'E 258m 369p 147s 1p 5m 7s', 'E 258m 369p 147s 2p 6m 8s'], '3m 4p 9s 3p')
        for i in range(4):
            cut(g, i, 'E')
            while g.pending['kind'] == 'call':
                do(g, g.pending['seats'][0], do='pass')
    elif name == '九種九牌':
        g = table(['19m 19p 19s ESW 2345m', None, None, None], '7p')
        do(g, 0, do='nine')
        assert g.s['result']['tenpai'] == [0]
    elif name == '四家立直':
        g = table(['222m 456p 678s 34s EE', '333m 456p 678s 34s SS', '444m 456p 678s 34s WW', '777m 123p 123s 78p NN'], '9m 9m 9m 9m')
        for i in range(4):
            do(g, i, do='riichi', tile=g.s['drawn'])
            while g.pending['kind'] == 'call':
                do(g, g.pending['seats'][0], do='pass')
        assert g.s['sticks'] == 4 and [p['score'] for p in g.players] == [24000] * 4
    else:
        g = table(['1111m 2222m 3333p 5s', '1111s 567m 567p 89p E', None, None], '9s', '9m 7p 8p 6p')
        for k in (0, 1, 11):
            do(g, 0, do='kan', k=k)
        cut(g, 0, '5s')
        while g.pending['kind'] == 'call':
            do(g, g.pending['seats'][0], do='pass')
        do(g, 1, do='kan', k=18)
        do(g, 1, do='discard', tile=g.s['drawn'])
        while g.pending['kind'] == 'call':
            do(g, g.pending['seats'][0], do='pass')
    r = g.s['result']
    assert r['type'] == 'abort' and r['name'] == name and r['delta'] == [0] * 4 and not r['last']
    finish_hand(g)
    assert (g.s['kyoku'], g.s['honba']) == (0, 1)         # 莊家連莊，本場加一


def finish_hand(g):
    while g.pending and g.pending['kind'] == 'end':
        do(g, g.pending['seats'][0], do='ready')


def test_exhaustive_draw_and_nagashi():
    g = table([JUNK, '234m 456p 678s 34s 55p', JUNK2, None])
    g.s['wall'] = []
    g.players[3].update(waits=[], river=[{'t': 0, 'cut': True, 'riichi': False, 'called': True}])
    g._draw(1)
    assert g.s['result']['delta'] == [-1000, 3000, -1000, -1000] and g.s['result']['tenpai'] == [1]
    g = table([JUNK, None, JUNK2, None])
    g.s['wall'] = []
    g.players[2]['river'] = [{'t': t, 'cut': True, 'riichi': False, 'called': False} for t in (0, 35, 110)]
    g._draw(1)
    assert g.s['result']['delta'] == [-4000, -2000, 8000, -2000] and g.s['result']['name'] == '流局滿貫'


def test_game_end_rules():
    def ends(scores, rnd, kyoku, stay, abort=False, length='east'):
        g = RiichiGame([(i + 1001, 'P') for i in range(4)], {'length': length})
        g.s.update(round=rnd, kyoku=kyoku)
        for p, x in zip(g.players, scores):
            p['score'] = x
        return g._ends(stay, abort)
    assert ends([-100, 40000, 30000, 30100], 0, 0, False) and not ends([0, 40000, 30000, 30000], 0, 0, False)      # 剛好 0 分不算被飛
    assert ends([31000, 25000, 24000, 20000], 0, 3, False) and not ends([29000, 25000, 24000, 22000], 0, 3, False)  # 沒人到 30000 就延長
    assert ends([20000, 20000, 20000, 40000], 0, 3, True) and not ends([40000, 20000, 20000, 20000], 0, 3, True)    # 莊家第一才收場
    assert not ends([35000, 35000, 10000, 20000], 0, 3, False, length='south')
    assert ends([20000, 30000, 25000, 25000], 1, 0, False) and ends([25000] * 4, 1, 3, False)
    assert not ends([20000, 20000, 20000, 40000], 0, 3, True, abort=True)


def test_calls_need_no_leak_and_prefs():
    g = table([JUNK, None, 'PP 234m 456p 678s 9s 1m', None], 'P')
    g.any_pref(2, {'name': 'nocall', 'on': True})
    g.any_pref(3, {'name': 'win', 'on': True})
    cut(g, 0, 'P')
    assert g.pending['kind'] == 'turn' and g.pending['seats'] == [1]          # 開了不鳴牌就不會問，也不會停頓
    g = table([JUNK, '147m 258p 369s EEE S', 'PP 234m 456p 678s 9s 1m', None], 'P')
    cut(g, 0, 'P')
    assert g.pending['seats'] == [2]
    for uid in (1001, 1002, 1004, 77):
        v = json.dumps(g.view(uid), ensure_ascii=False)
        assert g.view(uid)['pending']['seats'] == [] and '"pon"' not in v     # 誰能碰是祕密
    assert g.view(1003)['pending']['opts']['pon']


def test_prefs_reset_each_hand():
    g = table([JUNK] + [None] * 3)
    for name in ('win', 'nocall', 'cut'):
        g.any_pref(1, {'name': name, 'on': True})
    g._deal()
    assert g.players[1]['pref'] == {'win': True, 'nocall': False, 'cut': False, 'north': False}


def test_view_hides_hands_and_wall():
    g = table([None] * 4)
    for i in range(4):
        v = g.view(1001 + i)
        assert [p['hand'] is not None for p in v['players']] == [j == i for j in range(4)]
        text = json.dumps(v)
        assert 'wall' not in v and '"ura"' not in text and '"waits": null' not in text and 'pref"' not in json.dumps(v['players'])
    assert all(p['hand'] is None for p in g.view(9)['players'])               # 觀戰的人


def test_riichi_plays_itself():
    g = table(['234m 456p 678s 34s 55p', None, None, None], '9m')
    do(g, 0, do='riichi', tile=g.s['drawn'])
    while not (g.pending['kind'] == 'turn' and g.pending['seats'] == [0]):
        i = g.pending['seats'][0]
        if g.pending['kind'] == 'end':
            return
        do(g, i, **g.default_action(i))
    if not g.pending['opts']['tsumo'] and not g.pending['opts']['kans']:
        assert g.bot_extra() == (0, {'do': 'discard', 'tile': g.s['drawn']}) and not g.view(1001)['pending']['mine']


@pytest.mark.parametrize('seed', range(4))
def test_full_games(seed):
    rng = random.Random(seed)
    g = RiichiGame([(1001, '人')] + [(i, f'電腦{i}') for i in (1, 2, 3)], {'length': rng.choice(['east', 'south'])}, rng)
    n = 0
    while g.phase != 'gameover':
        n += 1
        x = g.bot_extra()
        seat = x[0] if x else g.pending['seats'][0]
        if n % 97 == 0:
            g = RiichiGame.from_dict(json.loads(json.dumps(g.to_dict())))
            g.rng = rng
        if g.players[seat]['uid'] == 1001 and rng.random() < 0.3:
            g.timeout()
        else:
            g.act(g.players[seat]['uid'], x[1] if x else g.bot_action(seat))
        assert sum(p['score'] for p in g.players) + 1000 * g.s['sticks'] == 100000
        assert n < 6000
    assert abs(sum(g.points().values())) < 0.01 and len(g.winner_uids) == 1
    json.dumps(g.view(1001))


def test_rules_page_examples():
    """規則頁每個役的例子真的是那個役，翻數也對；牌理會給的役名在規則頁都找得到。"""
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    page = (root / 'activity/src/board_rules_riichi.js').read_text(encoding='utf-8')
    rows = re.findall(r"^  \['(\S+)', (\d), (?:\d, )?'[^']*', '([^']*)', '([^']*)'\],$", page, re.M)
    assert len(rows) == 18
    for name, han, hand, win in rows:
        got = worth(hand, win, seat=2, tsumo=name in ('門前清自摸和', '四暗刻'), riichi=name == '立直')
        assert any(t.startswith(name) and n == int(han) for t, n in got['yaku']), (name, got)
    names = re.findall(r"\('([一-龥]+)', [\d(]", (root / 'games/riichi_rules.py').read_text(encoding='utf-8'))
    assert len(names) > 30 and not [n for n in names if n not in page and n not in ('寶牌', '役牌')]


def test_soft_steps_do_not_count_as_away(tmp_path, monkeypatch):
    """沒按要不要碰、沒按下一局不算掛網；輪到他打牌一直沒打才算。"""
    import asyncio
    import time

    from cogs import boards
    from tests.test_frontier_cog import CID, GID, FakeAct, FakeBot, FakeWS
    monkeypatch.setattr(boards, 'DATA_FILE', str(tmp_path / 'd.json'))
    monkeypatch.setattr(boards, 'STATS_FILE', str(tmp_path / 's.json'))
    monkeypatch.setattr(boards, 'BOT_DELAY', 30)

    async def run():
        cog = boards.BoardsCog(FakeBot(FakeAct()))
        cog.bot.guild.voice_map.update({1001 + i: CID for i in range(4)})
        for i in range(4):
            await cog.op(FakeWS(), GID, CID, {'id': 1001 + i, 'name': f'P{i}'}, {'id': 1, 'op': 'join', 'game': 'riichi'})
        await cog.op(FakeWS(), GID, CID, {'id': 1001, 'name': 'P0'}, {'id': 1, 'op': 'start', 'game': 'riichi'})
        key = ('riichi', CID, 1)
        room = cog.rooms[key]
        for wall, soft in ((table([JUNK, None, 'PP 234m 456p 678s 9s 1m', None], 'P'), True), (table([JUNK] + [None] * 3), False)):
            g = room['game'] = wall
            room['away'], room['deadline'] = {}, time.time()
            if soft:
                cut(g, 0, 'P')
            assert bool(g.pending.get('soft')) == soft
            await cog._timeout(key, g, g.step_seq, 0)
            assert bool(room['away']) != soft
        await cog.cog_unload()
    asyncio.run(run())


# ── agy 獨立檢查找到的(tools/mj_review/REPORT.md)，2026-12-24 ──
def test_can_wait_on_the_fourth_tile_just_discarded():
    g = table(['1223334m 123p 456p', None, None, None], '3m')
    three = [t for t in g.players[0]['hand'] if t >> 2 == 2]
    assert len(three) == 4 and set(three) <= set(g.pending['opts']['riichi'])
    assert g._hints(0)['cuts'][2]['furiten'] and [w['k'] for w in g._hints(0)['cuts'][2]['waits']] == [2]
    cut(g, 0, '3m')
    assert g.players[0]['waits'] == [2] and g.furiten(0)


def test_deadline_does_not_tell_who_can_call():
    def ask(who):
        hands = [JUNK, None, None, None]
        hands[who] = 'PP 234m 456p 678s 9s 1m'
        g = table(hands, 'P')
        for p, bank in zip(g.players, (20, 3, 20, 15)):
            p['bank'] = bank
        cut(g, 0, 'P')
        assert g.pending['seats'] == [who]
        return g
    assert len({ask(i).pending['timeout_sec'] for i in (1, 2, 3)}) == 1
    g = ask(2)
    g.timeout()
    assert g.players[2]['bank'] == 0 and g.players[1]['bank'] == 3 and g.players[3]['bank'] == 15      # 只扣真的在想的人


def test_red_five_shows_in_closed_kan():
    g = table(['555m 234p 567p 888s E', None, None, None], '0m')
    do(g, 0, do='kan', k=4)
    assert g.players[0]['melds'][0]['tiles'] == [16, 17, 18, 19]


def test_robbed_kans_never_happened():
    g = table(['9999s 234m 234p 567p', '19m 19p 1s ESWNPFC C', None, None], 'E')
    do(g, 0, do='kan', k=26)
    assert g.s['dora_n'] == 1
    do(g, 1, do='ron')
    p, r = g.players[0], g.s['result']
    assert len(r['dora']) == 1 and not p['melds'] and len(p['hand']) == 13 and r['wins'][0]['tile'] not in p['hand']
    g = table(['5m 258p 369s ESWN 9m 1p', '55m 5m 123p 789p 11s 9s 4p', '46m 456p 678s 234s 88s', None], '9p')
    cut(g, 0, '5m')
    do(g, 2, do='pass')
    do(g, 1, do='pon', tiles=use(g, 1, '5m', '5m'))
    g.players[2].update(temp=False)
    g.s['drawn'] = g.players[1]['hand'][-1]
    g._own_kan(1, 4)
    do(g, 2, do='ron')
    m, r = g.players[1]['melds'][0], g.s['result']
    assert m['type'] == 'pon' and len(m['tiles']) == 3 and 'added' not in m and r['wins'][0]['tile'] not in m['tiles'] and len(r['dora']) == 1


def test_ron_on_the_riichi_tile_cancels_riichi():
    g = table(['234m 456p 678s 34s 55p', '234m 456p 678s 78s 88p', None, None], '9s')
    do(g, 0, do='riichi', tile=g.s['drawn'])
    assert g.players[0]['riichi']
    do(g, 1, do='ron')
    assert not g.view(1002)['players'][0]['riichi'] and g.s['sticks'] == 0 and g.s['result']['before'][0] == 25000


def test_no_duplicate_choices_without_red_fives():
    for red, n in ((False, 1), (True, 2)):
        g = table([JUNK, '05m 5m 179p 258s ESWN', None, None], '5m', red=red)
        cut(g, 0, '5m')
        assert len(g.pending['opts'][0][1]['pon']) == n


def test_two_auto_winners_are_never_asked():
    g = table([JUNK, '234m 456p 678s 34s 99m', '234m 456p 678s 34s 88p', None], '5s')
    for i in (1, 2):
        g.any_pref(i, {'name': 'win', 'on': True})
    cut(g, 0, '5s')
    assert not g.view(1002)['pending']['mine'] and not g.view(1003)['pending']['mine']


# ── 三人麻將 ──
TEN = '234p 567p 678s 34s 55s'                               # 聽 2、5 索，平和
OFF = '19m 147p 258p 369s EW'                                # 離聽牌很遠，沒有北
OFF2 = '19m 258p 369p 147s SW'


def names(w):
    return [y for y, _ in w['yaku']]


def passes(g):
    while g.pending['kind'] == 'call':
        do(g, g.pending['seats'][0], do='pass')


def test_three_setup():
    g = RiichiGame([(i + 1, 'x') for i in range(3)], {}, random.Random(1))
    tiles = [*g.s['wall'], *g.s['rinshan'], *g.s['dora'], *g.s['ura'], *(t for p in g.players for t in p['hand'])]
    assert len(tiles) == len(set(tiles)) == 108 and not any(1 <= t >> 2 <= 7 for t in tiles)
    assert len(g.s['wall']) == 108 - 39 - 14 - 1 and [p['score'] for p in g.players] == [35000] * 3
    assert R.dora_of(0, True) == 8 and R.dora_of(32, True) == 0 and R.dora_of(0) == 1
    assert [RiichiGame.check(n, {}) == '' for n in (2, 3, 4, 5)] == [False, True, True, False]
    assert R.shanten(R.counts([0, 32, 33]), 3, True) == 1 and R.waits(R.counts(Box().take('19m 99m')), None) == [0]


def test_three_no_chi_but_pon():
    g = table([OFF, '23p 9p 456p 789s 1s EEW', '11p 99m 258s 369s FFC'], '4s')
    cut(g, 0, '1p')
    assert [(i, sorted(o)) for i, o in g.pending['opts']] == [(2, ['pon'])]       # 下家有 23 筒也不能吃
    do(g, 2, do='pon', tiles=use(g, 2, '1p', '1p'))
    assert not g.pending['opts']['north'] and g.players[2]['melds'][0]['from'] == 0


def test_pull_north():
    g = table(['19m 147p 258p 369s NN', OFF2, None], '1s', '1p N')
    wall, last = len(g.s['wall']), g.s['wall'][-1]
    g.players[1]['ippatsu'] = True
    assert g.pending['opts']['north']
    do(g, 0, do='north')
    p = g.players[0]
    assert len(p['north']) == 1 and len(p['hand']) == 14 and g.s['drawn'] >> 2 == 9 and g.s['dora_n'] == 1
    assert len(g.s['wall']) == wall - 1 and last in g.s['rinshan'] and len(g.s['rinshan']) == 4
    assert not g.players[1]['ippatsu'] and not any(x['virgin'] for x in g.players)
    do(g, 0, do='north')
    do(g, 0, do='north')                                     # 補到的北可以再拔
    assert len(p['north']) == 3 and len(p['hand']) == 14 and p['river'] == [] and len(g.s['wall']) == wall - 3
    assert len(g.view(1002)['players'][0]['north']) == 3


def test_pull_more_than_four_times():
    """拔北加槓可能補超過四張：從牌山尾巴補進來的接著用。"""
    g = table(['NNNN 1111p 9999p 5s', None, None], '5s')
    for _ in range(4):
        do(g, 0, do='north')
    do(g, 0, do='kan', k=9)
    do(g, 0, do='kan', k=17)
    p = g.players[0]
    assert len(p['north']) == 4 and len(p['melds']) == 2 and len(p['hand']) == 8 and len(g.s['rinshan']) == 4
    tiles = [*g.s['wall'], *g.s['rinshan'], *g.s['dora'], *g.s['ura'], *p['north'], *(t for m in p['melds'] for t in m['tiles']), *(t for x in g.players for t in x['hand'])]
    assert len(tiles) == len(set(tiles)) == 108


def test_north_is_dora_not_yaku():
    base = {'tsumo': False, 'seat': 1, 'round': 0, 'three': True}
    box = Box()
    meld = [{'type': 'pon', 'tiles': box.take('222p')}]
    h = box.take('456p 678s 99s 34s')
    win = box.take('5s')[0]
    assert R.evaluate([*h, win], meld, win, {**base, 'north': 3}) is None        # 只有北不能和
    box = Box()
    h, win = box.take(TEN), box.take('2s')[0]
    got = R.evaluate([*h, win], [], win, {**base, 'riichi': 1, 'north': 2, 'dora': [4 * 29]})
    assert ['拔北', 2] in got['yaku'] and ['寶牌', 2] in got['yaku']               # 指示牌是西：每張北再加一翻
    box = Box()
    h, win = box.take('NNN 234p 567p 34s 55s'), box.take('2s')[0]
    assert R.evaluate([*h, win], [], win, {**base, 'seat': 2}) is None            # 北刻子不是役


def test_rinshan_after_north():
    g = table(['234p 567p 678s 34s 5s N', OFF, OFF2], '5s', '2s')
    do(g, 0, do='north')
    do(g, 0, do='tsumo')
    r = g.s['result']
    w = r['wins'][0]
    assert '嶺上開花' in names(w) and ['拔北', 1] in w['yaku'] and '天和' not in names(w)
    assert r['delta'][1] == r['delta'][2] == -r['delta'][0] // 2                 # 兩家付，沒有第三家


def test_ron_on_pulled_north():
    g = table(['19m 147p 258p 369s EN', '234p 567p 678s 555s N', '111p 999p 111s 99s NN'], '4p')
    do(g, 0, do='north')
    assert [i for i, _ in g.pending['opts']] == [2]                               # 1 號只有單騎、沒有役
    assert g.view(1001)['pending']['seats'] == [] and '"ron"' not in json.dumps(g.view(1002))
    do(g, 2, do='ron')
    r = g.s['result']
    w = r['wins'][0]
    assert r['from'] == 0 and '搶槓' not in names(w) and '四暗刻' not in names(w) and '三暗刻' in names(w)
    assert g.players[0]['north'] == [] and '拔北' not in names(w)
    g = table(['19m 147p 258p 369s EN', '234p 567p 678s 555s N', '111p 999p 111s 99s NN'], '4p')
    do(g, 0, do='north')
    do(g, 2, do='pass')
    assert g.pending['seats'] == [0] and g.players[2]['temp'] and g.furiten(2) and g.furiten(1)


def test_riichi_only_pulls_the_drawn_north():
    g = table([TEN, OFF, OFF2], '9p 1p 1p N')
    t = next(t for t in g.pending['opts']['riichi'] if t >> 2 == 17)
    do(g, 0, do='riichi', tile=t)
    passes(g)
    for seat in (1, 2):
        do(g, seat, do='discard', tile=g.s['drawn'])
        passes(g)
    assert g.players[0]['ippatsu'] and g.pending['seats'] == [0] and g.pending['opts']['north']
    assert g._auto(0) is None                                                     # 有得選，不會自己打掉
    g.any_pref(0, {'name': 'north', 'on': True})
    assert g._auto(0) == {'do': 'north'}
    do(g, 0, do='north')
    assert not g.players[0]['ippatsu'] and g.players[0]['riichi'] and len(g.players[0]['north']) == 1


def test_three_payments():
    g = table([None] * 3)
    pay = lambda seat, base, frm, honba=0: g._pay(seat, {'base': base, 'yakuman': 0, 'yaku': []}, frm, honba)
    assert pay(1, 2000, None) == [-4000, 6000, -2000] and pay(0, 2000, None) == [8000, -4000, -4000]
    assert pay(1, 2000, None, 1) == [-4100, 6200, -2100] and pay(1, 2000, 2, 1) == [0, 8300, -8300]
    g.players[1]['pao'] = [['大三元', 2]]
    big = {'base': 8000, 'yakuman': 1, 'yaku': [['大三元', 1]]}
    assert g._pay(1, big, None, 1) == [0, 24200, -24200] and g._pay(1, big, 0, 1) == [-16000, 32300, -16300]


def test_three_noten_and_nagashi():
    for ten, want in (([0], [2000, -1000, -1000]), ([0, 2], [1000, -2000, 1000]), ([], [0, 0, 0]), ([0, 1, 2], [0, 0, 0])):
        g = table([None] * 3)
        for i, p in enumerate(g.players):
            p.update(waits=[9] if i in ten else [], river=[{'t': 60, 'cut': True, 'riichi': False, 'called': False}])
        g._exhausted()
        assert g.s['result']['delta'] == want
    g = table([None] * 3)
    for i, p in enumerate(g.players):
        p.update(waits=[], river=[{'t': 120 if i == 1 else 60, 'cut': True, 'riichi': False, 'called': False}])
    g._exhausted()
    assert g.s['result']['name'] == '流局滿貫' and g.s['result']['delta'] == [-4000, 6000, -2000]


def test_three_ends():
    def ends(scores, rnd, kyoku, stay=False):
        g = table([None] * 3)
        g.s.update(round=rnd, kyoku=kyoku)
        for p, x in zip(g.players, scores):
            p['score'] = x
        return g._ends(stay, False)
    assert not ends([45000, 30000, 30000], 0, 1) and ends([45000, 30000, 30000], 0, 2)
    assert not ends([39000, 33000, 33000], 0, 2) and ends([39000, 33000, 33000], 1, 2)       # 延長最多一圈
    assert ends([30000, 30000, 45000], 0, 2, True) and not ends([45000, 30000, 30000], 0, 2, True)
    g = table([None] * 3)
    for p, x in zip(g.players, (30000, 45000, 30000)):
        p['score'] = x
    g._final()
    assert g.points() == {1002: 25.0, 1001: -5.0, 1003: -20.0}


def test_three_riichi_does_not_abort():
    g = table([None] * 3)
    for p in g.players:
        p['riichi'] = 1
        p['river'] = [{'t': 108, 'cut': True, 'riichi': False, 'called': False}]
    assert g._abortive() == ''


@pytest.mark.parametrize('seed', range(6))
def test_three_full_games(seed):
    rng = random.Random(seed)
    g = RiichiGame([(i + 1, f'B{i}') for i in range(3)], {'length': ('east', 'south')[seed % 2]}, rng)
    for _ in range(6000):
        if g.phase == 'gameover':
            break
        assert sum(p['score'] for p in g.players) + 1000 * g.s['sticks'] == 105000
        g = RiichiGame.from_dict(json.loads(json.dumps(g.to_dict()))) if rng.random() < .02 else g
        seat = g.pending['seats'][0]
        g.act(g.players[seat]['uid'], g.bot_action(seat))
        for uid in (1, 2, 3, 99):
            g.view(uid)
    assert g.phase == 'gameover' and abs(sum(g.points().values())) < .01


def test_old_four_player_save_still_loads():
    def old(g):
        d = json.loads(json.dumps(g.to_dict()))
        for p in d['players']:
            del p['north'], p['pref']['north']
        if d['pending']['kind'] == 'turn':
            del d['pending']['opts']['north']
        for w in (d['result'] or {}).get('wins', []):
            del w['north']
        return RiichiGame.from_dict(d)
    g = old(table([None] * 4))
    g.view(1001)
    assert g.bot_extra() is None and g.bot_action(0)
    do(g, 0, do='discard', tile=g.s['drawn'])
    g = table(['234p 567p 678s 34s 55s', None, None, None], '2s')
    do(g, 0, do='tsumo')
    assert old(g).view(1001)['result']['wins'][0]['north'] == []


def test_hints_are_fresh_while_others_decide():
    """拔北、加槓之後等別人要不要榮，自己看到的聽牌提示要照現在的手牌算(agy 找到的)。"""
    g = table(['234p 567p 678s 34s 5s N', '111p 999p 111s 99s NN', None], '5s')
    do(g, 0, do='north')
    assert g.pending['kind'] == 'call' and [w['k'] for w in g.view(1001)['hints']['waits']] == [19, 22, 25]
    g = table(['234p 567p 678s 99s NN', '111p 999p 111s 99s NN', None], '1p'.replace('1p', '3p'))
    do(g, 0, do='north')
    assert g.pending['kind'] == 'call' and not (g.view(1001)['hints'] or {}).get('waits')


def test_bot_counts_waits_after_the_cut():
    """手上四張打一張立直，聽的牌包含打掉的那種，也算得出來。"""
    g = table(['222p 34p 456s 789s 55s', OFF.replace('258p', '368p'), None], '2p')
    t = next(t for t in g.players[0]['hand'] if t >> 2 == 10)
    held = [v - (k == 10) for k, v in enumerate(g._held(g.players[0]))]
    assert R.waits(R.counts([x for x in g.players[0]['hand'] if x != t]), held) == [10, 13, 22]
    g.pending['opts']['tsumo'] = False                     # 這手其實已經和了；只看立直那一步算不算得出來
    assert g.bot_action(0)['do'] == 'riichi'
