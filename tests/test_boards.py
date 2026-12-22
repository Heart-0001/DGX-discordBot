"""霧港議會 / 暮影王庭 規則測試。"""
from __future__ import annotations

import json
import random

import pytest

from games.board_base import BoardError
from games.dusk import DuskGame, N_EVIL
from games.harbor import DISTRICTS, HarborGame, color


def mk(cls, n, seed=1, **opts):
    return cls([(100 + i, f'P{i}') for i in range(n)], opts, random.Random(seed))


def uid(g, seat):
    return g.players[seat]['uid']


def play_out(g, cls, check=None, limit=5000):
    rng = random.Random(7)
    for i in range(limit):
        if g.phase == 'gameover':
            return g
        seat = rng.choice(g.pending['seats'])
        g.act(uid(g, seat), g.bot_action(seat))
        for p in g.players + [{'uid': 9}]:
            json.dumps(g.view(p['uid']))
        if check:
            check(g)
        if i % 7 == 0:
            r = g.rng
            g = cls.from_dict(json.loads(json.dumps(g.to_dict())))
            g.rng = r
    raise AssertionError('沒有結束')


def harbor_total(g):
    s = g.s
    drawn = (s['turn'] or {}).get('drawn', [])
    ids = [c['id'] for c in s['deck'] + s['discard'] + drawn + [c for p in g.players for c in p['hand'] + p['city']]]
    assert len(ids) == len(set(ids)) == sum(d[3] for d in DISTRICTS.values())
    assert all(p['gold'] >= 0 for p in g.players)


@pytest.mark.parametrize('n', range(2, 9))
@pytest.mark.parametrize('seed', range(8))
def test_harbor_bots_finish(n, seed):
    g = play_out(mk(HarborGame, n, seed), HarborGame, harbor_total)
    assert g.winner_uids and g.s['round'] < 40
    assert max(x['total'] for x in g.s['scores']) == g.s['scores'][g.s['winners'][0]]['total']


@pytest.mark.parametrize('n', range(2, 9))
def test_harbor_timeouts_only(n):
    g = mk(HarborGame, n)
    for _ in range(60):
        g.timeout()
        harbor_total(g)


@pytest.mark.parametrize('n', range(2, 9))
def test_harbor_draft_counts(n):
    g = mk(HarborGame, n)
    while g.s['stage'] == 'draft':
        seat = g.pending['seats'][0]
        assert len(g.s['pool']) >= 2
        g.act(uid(g, seat), g.default_action(seat))
    roles = [r for p in g.players for r in p['roles']]
    assert len(roles) == len(set(roles)) == (n if n > 3 else 2 * n)


def set_turn(g, seat, rank, **kw):
    """直接擺成某人正在行動。"""
    others = [r for r in range(1, g.s['n_roles'] + 1) if r != rank]
    for i, p in enumerate(g.players):
        p['roles'], p['shown'] = ([rank], [rank]) if i == seat else ([others.pop()], [])
    g.s.update(stage='turns', rank=rank, killed=None, robbed=None, face_up=[],
               turn={'seat': seat, 'rank': rank, 'took': False, 'income': False, 'ability': False, 'built': 0,
                     'smithy': False, 'pawnshop': False, **kw})
    g.set_pending('turn', [seat], 90)


def give(g, seat, where, *keys):
    g.players[seat][where] = [{'id': 1000 + seat * 50 + i, 'key': k} for i, k in enumerate(keys)]
    return [c['id'] for c in g.players[seat][where]]


def test_harbor_build_rules():
    g = mk(HarborGame, 4)
    set_turn(g, 0, 5)
    ids = give(g, 0, 'hand', 'tavern', 'tavern', 'shrine')
    g.players[0]['gold'] = 5
    with pytest.raises(BoardError):
        g.act(uid(g, 0), {'action': 'build', 'card': ids[0]})      # 還沒拿資源
    g.act(uid(g, 0), {'action': 'gold'})
    with pytest.raises(BoardError):
        g.act(uid(g, 0), {'action': 'gold'})
    g.act(uid(g, 0), {'action': 'build', 'card': ids[0]})
    assert g.players[0]['gold'] == 6
    with pytest.raises(BoardError):
        g.act(uid(g, 0), {'action': 'build', 'card': ids[2]})      # 只能蓋 1 座
    set_turn(g, 0, 7, took=True)
    with pytest.raises(BoardError):
        g.act(uid(g, 0), {'action': 'build', 'card': ids[1]})      # 重複
    g.act(uid(g, 0), {'action': 'build', 'card': ids[2]})


def test_harbor_kill_and_steal():
    g = mk(HarborGame, 4)
    for p, r in zip(g.players, (1, 2, 6, 4)):
        p['roles'] = [r]
    g.s.update(stage='turns', rank=0, face_up=[], crown=0, steps=[])
    g._call_next()
    g.act(uid(g, 0), {'action': 'ability', 'role': 4})
    g.act(uid(g, 0), {'action': 'gold'})
    g.act(uid(g, 0), {'action': 'end'})
    assert g.s['turn']['seat'] == 1
    with pytest.raises(BoardError):
        g.act(uid(g, 1), {'action': 'ability', 'role': 4})         # 不能偷被盯上的
    g.act(uid(g, 1), {'action': 'ability', 'role': 6})
    g.act(uid(g, 1), {'action': 'gold'})
    g.act(uid(g, 1), {'action': 'end'})
    assert g.s['turn']['seat'] == 2                                # 總督被跳過
    assert g.players[1]['gold'] == 6 and g.players[2]['gold'] == 0
    assert g.view(uid(g, 0))['players'][3]['roles'] == []          # 別人還不知道總督是誰
    g.act(uid(g, 2), {'action': 'gold'})
    assert g.players[2]['gold'] == 3
    g.act(uid(g, 2), {'action': 'end'})
    assert g.s['round'] == 2 and g.s['crown'] == 3                 # 權杖還是交給被殺的總督


def test_harbor_destroy_rules():
    g = mk(HarborGame, 4)
    set_turn(g, 0, 8)
    g.players[0]['gold'] = 10
    a = give(g, 1, 'city', 'castle', 'battery', 'seawall')
    b = give(g, 2, 'city', 'tavern')
    give(g, 3, 'city', *['tavern', 'shrine', 'watchtower', 'manor', 'castle', 'palace', 'dock'])
    for p in g.players[1:]:
        p['roles'] = [1]
    g.players[2]['roles'] = [5]
    hits = {(h['seat'], h['card']): h['cost'] for h in g.destroy_targets(0)}
    assert hits == {(1, a[0]): 4, (1, a[2]): 5}                    # 砲台、祭司、蓋滿的城都不行
    g.s['killed'] = 5
    assert (2, b[0]) in {(h['seat'], h['card']) for h in g.destroy_targets(0)}
    g.act(uid(g, 0), {'action': 'ability', 'target': 1, 'card': a[0]})
    assert g.players[0]['gold'] == 6 and len(g.players[1]['city']) == 2


def test_harbor_score():
    g = mk(HarborGame, 4)
    give(g, 0, 'city', 'manor', 'shrine', 'tavern', 'ghostquarter')
    assert g.score_of(0)['colors'] == 0                            # 只有 3 色 + 幽靈
    give(g, 0, 'city', 'manor', 'shrine', 'tavern', 'watchtower', 'ghostquarter', 'vault', 'well')
    g.players[0]['gold'] = 3
    g.s['first_done'] = 0
    sc = g.score_of(0)
    assert sc == {'base': 18, 'colors': 3, 'finish': 4, 'wonder': 6, 'total': 31}


def test_harbor_view_hides():
    g = mk(HarborGame, 5)
    v = g.view(uid(g, 1 if g.pending['seats'][0] != 1 else 2))
    assert 'pool' not in v['pending'] and v['pending']['mine'] is False
    g.timeout()
    first = next(i for i, p in enumerate(g.players) if p['roles'])
    other = (first + 1) % 5
    assert g.view(uid(g, other))['players'][first]['roles'] == []
    assert g.view(12345)['hand'] == []


# ── 暮影王庭 ──
@pytest.mark.parametrize('n', range(5, 11))
@pytest.mark.parametrize('seed', range(15))
def test_dusk_bots_finish(n, seed):
    g = play_out(mk(DuskGame, n, seed, mirror=n >= 7), DuskGame)
    assert g.winner_uids and sum(g.evil(i) for i in range(n)) == N_EVIL[n]


def test_dusk_options_check():
    assert DuskGame.check(5, DuskGame.norm_options({'overlord': True}))
    assert not DuskGame.check(7, DuskGame.norm_options({'overlord': True, 'mirror': True}))
    assert DuskGame.check(6, DuskGame.norm_options({'mirror': True}))
    assert DuskGame.check(4, DuskGame.norm_options({}))


def test_dusk_knowledge():
    g = mk(DuskGame, 10, overlord=True, lonewolf=True)
    at = {p['role']: i for i, p in enumerate(g.players)}
    assert set(g.known(at['seer'])) == {at['assassin'], at['phantom'], at['lonewolf']}
    assert set(g.known(at['oathkeeper'])) == {at['seer'], at['phantom']}
    assert set(g.known(at['assassin'])) == {at['phantom'], at['overlord']}
    assert g.known(at['lonewolf']) == {} == g.known(at['knight'])
    v = g.view(uid(g, at['knight']))
    assert [p['role'] for p in v['players'] if p['role']] == ['knight']
    assert all(p['tag'] is None for p in v['players'])


def ready(g):
    for i in list(g.pending['seats']):
        g.act(uid(g, i), {})


def run_quest(g, team, fails=0):
    g.act(uid(g, g.s['leader']), {'team': team})
    for i in range(len(g.players)):
        g.act(uid(g, i), {'approve': True})
    for i in team:
        bad = g.evil(i) and fails > 0
        fails -= bad
        g.act(uid(g, i), {'success': not bad})


def test_dusk_five_rejects():
    g = mk(DuskGame, 5)
    ready(g)
    for _ in range(5):
        g.act(uid(g, g.s['leader']), {'team': [0, 1]})
        seq = g.step_seq
        for i in range(5):
            assert g.step_seq == seq
            if i:
                assert 'my_vote' in g.view(uid(g, i))['pending'] and not g.view(uid(g, i))['pending'].get('votes')
            g.act(uid(g, i), {'approve': i < 2})
    assert g.phase == 'gameover' and g.s['evil_won']


def test_dusk_assassin_and_good_cannot_fail():
    for hit in (True, False):
        g = mk(DuskGame, 5)
        ready(g)
        good = [i for i in range(5) if not g.evil(i)]
        g.act(uid(g, g.s['leader']), {'team': good[:2]})
        for i in range(5):
            g.act(uid(g, i), {'approve': True})
        with pytest.raises(BoardError):
            g.act(uid(g, good[0]), {'success': False})
        for i in good[:2]:
            g.act(uid(g, i), {'success': True})
        run_quest(g, good)
        run_quest(g, good[:2])
        assert g.pending['kind'] == 'assassin'
        seer = next(i for i in good if g.players[i]['role'] == 'seer')
        tgt = seer if hit else next(i for i in good if i != seer)
        g.act(uid(g, g.pending['seats'][0]), {'target': tgt})
        assert g.phase == 'gameover' and g.s['evil_won'] is hit


def test_dusk_fourth_quest_needs_two_fails():
    g = mk(DuskGame, 7)
    ready(g)
    good = [i for i in range(7) if not g.evil(i)]
    bad = [i for i in range(7) if g.evil(i)]
    run_quest(g, good[:2])
    run_quest(g, good[:2] + bad[:1], 1)
    run_quest(g, good[:2] + bad[:1], 1)
    run_quest(g, good[:3] + bad[:1], 1)
    assert [r['ok'] for r in g.s['results']] == [True, False, False, True]


def test_rules_page_data_is_fresh():
    from scripts.gen_board_rules import OUT, build
    with open(OUT, encoding='utf-8') as f:
        assert f.read() == build(), '牌表過期，請重跑 python scripts/gen_board_rules.py'
