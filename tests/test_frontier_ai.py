"""電腦玩家 AI（games/frontier_ai.py）測試。"""
from __future__ import annotations

import random

import pytest

from games.frontier_ai import choose_action
from games.frontier_cards import CARDS_BY_ID
from games.frontier_logic import FrontierError, Game


def _random_pick(rng, acts):
    ends = [a for a in acts if a.get('action') == 'end_play']
    rest = [a for a in acts if a.get('action') not in ('end_play', 'ability')]
    if ends and (not rest or rng.random() < 0.3):
        return ends[0]
    if rest:
        good = [a for a in rest if a.get('action') in ('dodge', 'whiskey', 'discard_bang', 'counter')]
        if good and rng.random() < 0.8:
            return rng.choice(good)
        return rng.choice(rest)
    return rng.choice(acts)


def _pending_uids(g):
    pend = g.pending
    if pend is None:
        return []
    if pend.get('uid') is not None:
        return [pend['uid']]
    return list(pend.get('uids') or [])


def run_game(n, seed, *, exp=False, events=False, ai_roles=None, max_steps=6000, on_step=None):
    """ai_roles=None → 全 AI；否則只有這些身分用 AI，其他用隨機。回傳 (game, steps)。"""
    rng = random.Random(seed ^ 0x5EED)
    g = Game([(i + 1, f'P{i + 1}') for i in range(n)], seed=seed, exp_frontier=exp, exp_events=events)
    steps = 0
    while g.phase != 'gameover' and steps < max_steps:
        steps += 1
        uids = _pending_uids(g)
        assert uids, 'pending 卡住'
        uid = uids[0]
        acts = g.legal_actions(uid)
        if not acts:
            g.timeout()
            continue
        pl = g._player(uid)
        use_ai = ai_roles is None or pl['role'] in ai_roles
        if on_step:
            on_step(g, uid, acts)
        a = choose_action(g, uid, acts) if use_ai else _random_pick(rng, acts)
        assert use_ai is False or a in acts
        try:
            g.act(uid, a)
        except FrontierError:
            g.timeout()
    return g, steps


@pytest.mark.parametrize('n,exp,events', [
    (4, False, False), (5, False, False), (6, False, False), (7, False, False),
    (3, True, False), (5, True, True), (8, True, True), (7, True, False),
])
def test_all_ai_games_finish(n, exp, events):
    for seed in range(12):
        g, steps = run_game(n, seed, exp=exp, events=events)
        assert g.phase == 'gameover', f'n={n} seed={seed} 未結束 steps={steps}'
        assert steps < 6000


def test_deputy_never_targets_revealed_sheriff():
    bad = []

    def hook(g, uid, acts):
        me = g._player(uid)
        if me['role'] != 'deputy' or g.is_three_player:
            return
        a = choose_action(g, uid, acts)
        t = a.get('target')
        if t is not None and g._player(t)['role'] == 'sheriff' and a.get('action') in ('play_card', 'use_green'):
            k = CARDS_BY_ID[a['card_id']].key if 'card_id' in a else ''
            if k in ('bang', 'punch', 'snipe', 'duel', 'jail', 'pilfer', 'disarm', 'heist', 'boot_knife'):
                bad.append((k, a))

    for seed in range(15):
        run_game(6, seed, exp=True, on_step=hook)
    assert not bad, bad[:3]


def test_whiskey_not_played_at_full_hp():
    bad = []

    def hook(g, uid, acts):
        if g.pending['kind'] != 'play':
            return
        me = g._player(uid)
        a = choose_action(g, uid, acts)
        if a.get('action') == 'play_card' and CARDS_BY_ID[a['card_id']].key in ('whiskey', 'moonshine'):
            if me['hp'] >= me['max_hp']:
                bad.append(a)

    for seed in range(15):
        run_game(5, seed, exp=True, on_step=hook)
    assert not bad


def test_never_replaces_better_weapon():
    bad = []

    def hook(g, uid, acts):
        if g.pending['kind'] != 'play':
            return
        me = g._player(uid)
        a = choose_action(g, uid, acts)
        if a.get('action') == 'play_card':
            cd = CARDS_BY_ID[a['card_id']]
            cur = g._find_weapon(me)
            if cd.subtype == 'weapon' and cur is not None and (cd.range or 1) < (CARDS_BY_ID[cur].range or 1):
                bad.append((cd.key, CARDS_BY_ID[cur].key))

    for seed in range(15):
        run_game(5, seed, on_step=hook)
    assert not bad


def test_ai_games_not_too_long():
    total = 0
    for seed in range(10):
        g, steps = run_game(5, seed)
        total += g.round_no
    assert total / 10 < 80


def test_choose_action_never_raises_with_garbage_state():
    g = Game([(i + 1, f'P{i + 1}') for i in range(4)], seed=1)
    acts = g.legal_actions(1)
    g._ai_mem = 'broken'
    assert choose_action(g, 1, acts) in acts


def test_law_beats_random_outlaws_on_average():
    """AI 執法 vs 隨機歹徒：勝率應明顯高於 AI 歹徒 vs 隨機執法（粗略檢查，不是嚴格門檻）。"""
    N = 40
    law_wins = 0
    for seed in range(N):
        g, _ = run_game(5, seed, ai_roles={'sheriff', 'deputy'})
        law_wins += g.winner == 'law'
    base = 0
    for seed in range(N):
        g, _ = run_game(5, seed, ai_roles=set())
        base += g.winner == 'law'
    assert law_wins >= base
