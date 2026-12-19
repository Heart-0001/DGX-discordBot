"""「荒野槍聲」擴充模組測試（邊城擴充 + 事件牌堆 + 3／8 人局 + 牌數守恆）。"""
from __future__ import annotations

import json
import random
from collections import Counter

import pytest

from games.frontier_cards import (
    ALL_CARDS,
    ALL_CHARACTERS,
    DECK_CARDS,
    EVENTS,
    EVENTS_BY_KEY,
    EXP_CARDS,
    EXP_CHARACTERS,
    LAST_DUSK,
    ROLE_COUNTS,
)
from games.frontier_logic import FrontierError, Game


def _pick(key: str, *, suit: str | None = None, idx: int = 0) -> int:
    cids = [c.id for c in ALL_CARDS if c.key == key and (suit is None or c.suit == suit)]
    assert len(cids) > idx, f'找不到牌 {key} suit={suit} idx={idx}'
    return cids[idx]


def _players(n: int) -> list[tuple[int, str]]:
    return [(200 + i, f'P{i}') for i in range(n)]


def _ready(
    n: int = 5,
    *,
    seed: int = 100,
    exp_frontier: bool = True,
    exp_events: bool = False,
    chars: dict[int, str] | None = None,
    roles: list[str] | None = None,
) -> Game:
    g = Game(_players(n), seed=seed, exp_frontier=exp_frontier, exp_events=exp_events)
    if roles:
        for i, r in enumerate(roles):
            g.players[i]['role'] = r
            g.players[i]['role_revealed'] = g.is_three_player or (r == 'sheriff')
        starter_role = 'deputy' if g.is_three_player else 'sheriff'
        g.turn_idx = roles.index(starter_role)
        g.event_anchor_uid = g.players[g.turn_idx]['uid']
    for i, p in enumerate(g.players):
        ch = (chars or {}).get(i, 'bruno')
        g.char_choices[str(p['uid'])] = [ch, 'duke' if ch != 'duke' else 'lena']
    for p in g.players:
        g.act(p['uid'], {'action': 'choose_char', 'char': g.char_choices[str(p['uid'])][0]})
    return g


def _give(g: Game, idx: int, hand: list[int] | None = None, equips: list[int] | None = None, *, new_greens: list[int] | None = None):
    h = list(hand or [])
    eq = list(equips or [])
    used = set(h) | set(eq)
    g.deck = [c for c in g.deck if c not in used]
    g.discard = [c for c in g.discard if c not in used]
    for pl in g.players:
        pl['hand'] = [c for c in pl['hand'] if c not in used]
        pl['equips'] = [c for c in pl['equips'] if c not in used]
        pl['new_greens'] = [c for c in pl['new_greens'] if c not in used]
    g.players[idx]['hand'] = h
    g.players[idx]['equips'] = eq
    g.players[idx]['new_greens'] = list(new_greens or [])


def _to_play(g: Game, idx: int):
    g.phase = 'playing'
    g.turn_idx = idx
    g.bang_used_turn = 0
    g.extra_bang_quota = 0
    g.cards_played_turn = 0
    g.lena_used_turn = False
    g.daisy_used_turn = []
    g.turn_skipped = False
    g._stack = []
    g._set_pending({'kind': 'play', 'uid': g.players[idx]['uid']})


def _start_turn(g: Game, idx: int):
    g.phase = 'playing'
    g.turn_idx = idx
    g.pending = None
    g._stack = [{'op': 'start_turn'}]
    g._advance()


def _top_deck(g: Game, cards_top_first: list[int]):
    used = set(cards_top_first)
    g.deck = [c for c in g.deck if c not in used]
    g.discard = [c for c in g.discard if c not in used]
    for pl in g.players:
        pl['hand'] = [c for c in pl['hand'] if c not in used]
        pl['equips'] = [c for c in pl['equips'] if c not in used]
    for c in reversed(cards_top_first):
        g.deck.append(c)


def _count_total_cards(g: Game) -> int:
    total = len(g.deck) + len(g.discard)
    for p in g.players:
        total += len(p['hand']) + len(p['equips'])
    if g.pending:
        for k in ('cards', 'pool'):
            if isinstance(g.pending.get(k), list) and g.pending.get('kind') != 'horseshoe_pick':
                total += len(g.pending[k])
    for fr in g._stack:
        if fr.get('op') == 'market_next':
            total += len(fr.get('pool', []))
    return total


# ── 資料表檢查 ──
def test_exp_tables_and_suits():
    assert len(EXP_CARDS) == 25
    assert len(ALL_CARDS) == 105
    assert len(EXP_CHARACTERS) == 8
    assert len(ALL_CHARACTERS) == 24
    assert len(EVENTS) == 16
    assert LAST_DUSK.key == 'last_dusk'
    suits = Counter(c.suit for c in EXP_CARDS)
    assert suits['♥'] == 6  # 24% ≈ 25%
    assert max(suits.values()) - min(suits.values()) <= 1
    assert ROLE_COUNTS[8] == (1, 2, 3, 2)


# ── 3 人局與 8 人局 ──
def test_three_player_roles_and_three_win_cases():
    # 1) 親手殺死指定目標立刻獲勝（副警長 → 叛徒）
    g = _ready(3, roles=['deputy', 'outlaw', 'renegade'])
    assert g.is_three_player and all(p['role_revealed'] for p in g.players)
    assert g.current_uid == g.players[0]['uid']
    _to_play(g, 0)
    b = _pick('bang')
    _give(g, 0, hand=[b])
    _give(g, 2, hand=[])
    g.players[2]['hp'] = 1
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b, 'target': g.players[2]['uid']})
    assert g.winner == 'deputy' and g.winner_uids == [g.players[0]['uid']]

    # 2) 目標被別人殺死 → 改為最後存活者獲勝
    g2 = _ready(3, roles=['deputy', 'outlaw', 'renegade'])
    g2._kill_player(g2.players[0], g2.players[2]['uid'])  # 叛徒殺了副警長（非其目標）
    assert g2.winner is None
    g2._kill_player(g2.players[1], g2.players[2]['uid'])  # 最後只剩叛徒
    assert g2.winner == 'renegade' and g2.winner_uids == [g2.players[2]['uid']]

    # 3) 目標被火藥桶炸死（source=None）→ 剩兩人不結束，直到最後存活
    g3 = _ready(3, roles=['deputy', 'outlaw', 'renegade'])
    g3._kill_player(g3.players[2], None)
    assert g3.winner is None
    g3._kill_player(g3.players[1], g3.players[0]['uid'])
    assert g3.winner == 'deputy' and g3.winner_uids == [g3.players[0]['uid']]


def test_eight_player_two_renegades_win_rules():
    g = Game(_players(8), seed=88, exp_frontier=True)
    counts = Counter(p['role'] for p in g.players)
    assert (counts['sheriff'], counts['deputy'], counts['outlaw'], counts['renegade']) == (1, 2, 3, 2)

    roles = ['sheriff', 'deputy', 'deputy', 'outlaw', 'outlaw', 'outlaw', 'renegade', 'renegade']
    # 兩名叛徒同時存活時殺死警長 → 歹徒勝
    g1 = _ready(8, roles=roles)
    for i in (1, 2, 3, 4, 5):
        g1.players[i]['alive'] = False
    g1._kill_player(g1.players[0], g1.players[6]['uid'])
    assert g1.winner == 'outlaw'

    # 僅剩 1 名叛徒存活 → 只有那位叛徒獲勝
    g2 = _ready(8, roles=roles)
    for i in (1, 2, 3, 4, 5, 7):
        g2.players[i]['alive'] = False
    g2._kill_player(g2.players[0], g2.players[6]['uid'])
    assert g2.winner == 'renegade' and g2.winner_uids == [g2.players[6]['uid']]


# ── 所有新棕色牌 / 新藍色牌 / 綠色牌 ──
def test_new_brown_cards_punch_sidestep_cost_cards():
    g = _ready(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play(g, 0)
    pu, ss = _pick('punch'), _pick('sidestep')
    sn, ms, he, br = _pick('snipe'), _pick('moonshine'), _pick('heist'), _pick('brawl')
    cost1, cost2, cost3, cost4 = _pick('bang', idx=0), _pick('bang', idx=1), _pick('bang', idx=2), _pick('bang', idx=3)
    _give(g, 0, hand=[pu, sn, ms, he, br, cost1, cost2, cost3, cost4])
    _give(g, 1, hand=[ss])
    _give(g, 2, hand=[_pick('dodge', idx=0)], equips=[_pick('mustang')])
    _give(g, 3, hand=[_pick('dodge', idx=1)])
    g.players[0]['hp'] = 2

    # 拳擊 + 側翻（閃身且抽 1 張），不佔開火額度
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': pu, 'target': g.players[1]['uid']})
    assert g.bang_used_turn == 0 and g.pending['kind'] == 'respond_dodge'
    g.act(g.players[1]['uid'], {'action': 'dodge', 'card_id': ss})
    assert len(g.players[1]['hand']) == 1

    # 💰 遠距狙擊（距離 2 無視射程，不給成本必須丟錯）
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': sn, 'target': g.players[2]['uid']})
    hp2 = g.players[2]['hp']
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': sn, 'target': g.players[2]['uid'], 'cost_card_id': cost1})
    # target 2 有 dodge，讓他吃傷
    g.act(g.players[2]['uid'], {'action': 'take_hit'})
    assert g.players[2]['hp'] == hp2 - 1

    # 💰 烈酒回 2 血
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': ms, 'cost_card_id': cost2})
    assert g.players[0]['hp'] == 4

    # 💰 突擊搶劫無視距離搶手牌
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': he, 'target': g.players[2]['uid'], 'cost_card_id': cost3})
    assert len(g.players[2]['hand']) == 0

    # 💰 大亂鬥：玩家 1 有手牌自動棄、玩家 2 剩裝備自動棄、玩家 3 有手牌自動棄
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': br, 'cost_card_id': cost4})
    assert len(g.players[1]['hand']) == 0 and len(g.players[2]['equips']) == 0 and len(g.players[3]['hand']) == 0


def test_brawl_pick_when_both_hand_and_equip():
    g = _ready(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play(g, 0)
    br, cost = _pick('brawl'), _pick('bang')
    eq = _pick('cover')
    _give(g, 0, hand=[br, cost])
    _give(g, 1, hand=[_pick('dodge')], equips=[eq])
    _give(g, 2, hand=[])
    _give(g, 3, hand=[])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': br, 'cost_card_id': cost})
    assert g.pending['kind'] == 'brawl_pick'
    g.act(g.players[0]['uid'], {'action': 'brawl_pick', 'target_zone': 'equip', 'target_equip_id': eq})
    assert eq not in g.players[1]['equips'] and eq in g.discard


def test_green_cards_all_eight_and_blue_cellar_bipod():
    g = _ready(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play(g, 0)
    sm, bk, ip, ct = _pick('spare_mag'), _pick('boot_knife'), _pick('iron_plate'), _pick('canteen')
    pg, hs, ls, sb = _pick('pigeon'), _pick('horseshoe'), _pick('lasso'), _pick('smoke_bomb')
    cellar, bipod, mustang, scope = _pick('cellar'), _pick('bipod'), _pick('mustang'), _pick('scope')

    # 地窖 + 快馬疊加，狙擊架 + 望遠鏡疊加
    _give(g, 1, equips=[mustang, cellar])
    _give(g, 0, equips=[scope, bipod])
    assert g.distance(g.players[0]['uid'], g.players[2]['uid']) == 1
    assert g.distance(g.players[2]['uid'], g.players[1]['uid']) == 3

    # 放下綠牌本回合不能用
    _give(g, 0, hand=[sm])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': sm})
    assert sm in g.players[0]['new_greens']
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'use_green', 'card_id': sm})

    # 下一回合開始解鎖：備用彈匣 / 信鴿 / 綁腿匕首 / 套索 / 水壺 / 煙霧彈
    _give(g, 0, hand=[_pick('bang', idx=0), _pick('bang', idx=1)], equips=[sm, pg, bk, ls, ct, sb])
    _give(g, 2, hand=[], equips=[cellar])
    g.players[0]['hp'] = 2
    g.act(g.players[0]['uid'], {'action': 'use_green', 'card_id': sm})
    assert g.extra_bang_quota == 1
    g.act(g.players[0]['uid'], {'action': 'use_green', 'card_id': pg})
    assert len(g.players[0]['hand']) == 4
    g.act(g.players[0]['uid'], {'action': 'use_green', 'card_id': ls, 'target': g.players[2]['uid'], 'target_equip_id': cellar})
    assert cellar in g.players[0]['hand']
    g.act(g.players[0]['uid'], {'action': 'use_green', 'card_id': ct})
    assert g.players[0]['hp'] == 3
    g.act(g.players[0]['uid'], {'action': 'use_green', 'card_id': sb})
    assert g.players[0]['smoke_active'] is True and g.distance(g.players[2]['uid'], g.players[0]['uid']) == 4
    _give(g, 1, hand=[], equips=[])
    hp1 = g.players[1]['hp']
    g.act(g.players[0]['uid'], {'action': 'use_green', 'card_id': bk, 'target': g.players[1]['uid']})
    assert g.players[1]['hp'] == hp1 - 1

    # 舊鐵板抵銷開火
    _to_play(g, 0)
    b = _pick('bang', idx=2)
    _give(g, 0, hand=[b])
    _give(g, 1, hand=[], equips=[ip])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b, 'target': g.players[1]['uid']})
    assert g.pending['kind'] == 'respond_dodge' and ip in g.pending['card_ids']
    g.act(g.players[1]['uid'], {'action': 'dodge', 'card_id': ip})
    assert g.players[1]['hp'] == hp1 - 1 and ip in g.discard

    # 幸運馬蹄鐵：判定翻 2 選 1（選擇紅心救牢房）
    jail = _pick('jail')
    _give(g, 1, equips=[jail, hs])
    _top_deck(g, [_pick('bang', suit='♣'), _pick('mailbag', suit='♥')])
    _start_turn(g, 1)
    assert g.pending['kind'] == 'judge_horseshoe'
    g.act(g.players[1]['uid'], {'action': 'use_horseshoe'})
    assert g.pending['kind'] == 'horseshoe_pick'
    heart = next(c for c in g.pending['cards'] if c == _pick('mailbag', suit='♥'))
    g.act(g.players[1]['uid'], {'action': 'pick', 'card_id': heart})
    assert g.pending['kind'] == 'play' and g.pending['uid'] == g.players[1]['uid']


# ── 8 名新角色 ──
def test_new_chars_all_eight():
    # 卡洛斯：裝備快馬或地窖抽 1
    g = _ready(4, chars={0: 'carlos'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play(g, 0)
    _give(g, 0, hand=[_pick('mustang'), _pick('cellar')])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': _pick('mustang')})
    assert len(g.players[0]['hand']) == 2
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': _pick('cellar')})
    assert len(g.players[0]['hand']) == 2

    # 葛蕾絲：他人死亡回 1 血
    g = _ready(4, chars={1: 'grace'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    g.players[1]['hp'] = 2
    g._kill_player(g.players[2], g.players[0]['uid'])
    assert g.players[1]['hp'] == 3

    # 歐巴：拳擊距離 2 且需 2 張閃身
    g = _ready(4, chars={0: 'oba'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play(g, 0)
    _give(g, 0, hand=[_pick('punch')])
    _give(g, 2, hand=[_pick('dodge', idx=0), _pick('dodge', idx=1)])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': _pick('punch'), 'target': g.players[2]['uid']})
    assert g.pending['kind'] == 'respond_dodge' and g.pending['dodges_left'] == 2
    g.act(g.players[2]['uid'], {'action': 'dodge', 'card_id': _pick('dodge', idx=0)})
    assert g.pending['kind'] == 'respond_dodge' and g.pending['dodges_left'] == 1
    g.act(g.players[2]['uid'], {'action': 'dodge', 'card_id': _pick('dodge', idx=1)})
    assert g.pending['kind'] == 'play'

    # 諾拉：偷看身分（只有自己看得到）
    g = _ready(4, chars={0: 'nora'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play(g, 0)
    g.act(g.players[0]['uid'], {'action': 'ability', 'target': g.players[3]['uid']})
    v_nora = g.view(g.players[0]['uid'])
    v_other = g.view(g.players[1]['uid'])
    assert v_nora['players'][3]['role'] == 'renegade' and v_nora['players'][3]['peeked'] is True
    assert v_other['players'][3]['role'] is None

    # 費茲：💰 免成本
    g = _ready(4, chars={0: 'fitz'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play(g, 0)
    g.players[0]['hp'] = 2
    _give(g, 0, hand=[_pick('moonshine')])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': _pick('moonshine')})
    assert g.players[0]['hp'] == 4

    # 漢克：綠牌放下當回合可用
    g = _ready(4, chars={0: 'hank'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play(g, 0)
    _give(g, 0, hand=[_pick('pigeon')])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': _pick('pigeon')})
    assert _pick('pigeon') not in g.players[0]['new_greens']
    g.act(g.players[0]['uid'], {'action': 'use_green', 'card_id': _pick('pigeon')})
    assert len(g.players[0]['hand']) == 2

    # 米拉：看頂 2 放頂或底
    g = _ready(4, chars={0: 'mira'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    c1, c2 = _pick('bang', idx=0), _pick('bang', idx=1)
    _top_deck(g, [c1, c2])
    _start_turn(g, 0)
    assert g.pending['kind'] == 'mira_scry' and g.pending['cards'] == [c1, c2]
    g.act(g.players[0]['uid'], {'action': 'mira_scry', 'top': [c2], 'bottom': [c1]})
    assert g.deck[0] == c1

    # 米拉：放牌堆底順序應與列表一致（bottom[0] 在最底端）
    g_m = _ready(4, chars={0: 'mira'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    m1, m2 = _pick('bang', idx=0), _pick('bang', idx=1)
    _top_deck(g_m, [m1, m2])
    _start_turn(g_m, 0)
    assert g_m.pending['kind'] == 'mira_scry'
    g_m.act(g_m.players[0]['uid'], {'action': 'mira_scry', 'top': [], 'bottom': [m1, m2]})
    assert g_m.deck[0] == m1 and g_m.deck[1] == m2

    g_m2 = _ready(4, chars={0: 'mira'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _top_deck(g_m2, [m1, m2])
    _start_turn(g_m2, 0)
    # 放頂後立即進入抽牌階段抽 2 張，確認 m1 先被抽到、m2 第二張被抽到
    g_m2.act(g_m2.players[0]['uid'], {'action': 'mira_scry', 'top': [m1, m2], 'bottom': []})
    assert g_m2.players[0]['hand'][-2:] == [m1, m2]

    # 塔德：牢房失敗仍抽 1 張
    g = _ready(4, chars={1: 'todd'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _give(g, 1, hand=[], equips=[_pick('jail')])
    _top_deck(g, [_pick('bang', suit='♣'), _pick('mailbag')])
    _start_turn(g, 1)
    assert len(g.players[1]['hand']) == 1 and g.current_uid == g.players[2]['uid']


# ── 所有 17 種事件牌 ──
def test_all_events_effects():
    g = _ready(4, exp_events=True, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    # 確認最後的黃昏固定在事件牌堆最底
    assert g.event_deck[0] == LAST_DUSK.key and len(g.event_deck) == 13

    # sandstorm / railroad
    g.active_event = 'sandstorm'
    assert g.distance(g.players[0]['uid'], g.players[1]['uid']) == 2
    g.active_event = 'railroad'
    assert g.distance(g.players[0]['uid'], g.players[1]['uid']) == 1

    # gold_rush
    g.active_event = 'gold_rush'
    _give(g, 0, hand=[])
    _start_turn(g, 0)
    assert len(g.players[0]['hand']) == 3

    # drought
    g.active_event = 'drought'
    _to_play(g, 0)
    _give(g, 0, hand=[_pick('whiskey')])
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': _pick('whiskey')})

    # curfew
    g.active_event = 'curfew'
    _to_play(g, 0)
    g.cards_played_turn = 3
    _give(g, 0, hand=[_pick('mailbag')])
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': _pick('mailbag')})

    # fiesta
    g.active_event = 'fiesta'
    _to_play(g, 0)
    g.bang_used_turn = 5
    assert g._bang_unlimited(g.players[0]) is True

    # truce
    g.active_event = 'truce'
    _to_play(g, 0)
    _give(g, 0, hand=[_pick('duel')])
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': _pick('duel'), 'target': g.players[1]['uid']})

    # carnival
    g.active_event = 'carnival'
    g.players[0]['hp'] = 2
    _start_turn(g, 0)
    assert g.players[0]['hp'] == 3

    # bounty
    g.active_event = 'bounty'
    _give(g, 0, hand=[])
    g._kill_player(g.players[3], g.players[0]['uid'])  # 殺叛徒也抽 2
    assert len(g.players[0]['hand']) == 2

    # night_raid
    g = _ready(4, exp_events=True, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    g.active_event = 'night_raid'
    _give(g, 1, equips=[_pick('mustang'), _pick('revolver')])
    assert g.distance(g.players[0]['uid'], g.players[1]['uid']) == 1
    assert g.attack_range(g.players[1]['uid']) == 2  # 武器照算

    # supply_wagon
    g = _ready(4, exp_events=True, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    for i in range(4):
        _give(g, i, hand=[])
    g.event_deck = ['supply_wagon']
    g._flip_next_event()
    assert all(len(p['hand']) == 1 for p in g.players)

    # fog
    g.active_event = 'fog'
    _to_play(g, 0)
    _give(g, 0, hand=[_pick('duel')])
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': _pick('duel'), 'target': g.players[2]['uid']})

    # headwind（逆時針輪流）
    g.active_event = 'headwind'
    assert g._next_alive_idx(0) == 3

    # ammo_shortage
    g.active_event = 'ammo_shortage'
    _to_play(g, 0)
    _give(g, 0, hand=[_pick('bang')])
    _give(g, 1, hand=[_pick('dodge', idx=0), _pick('dodge', idx=1)])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': _pick('bang'), 'target': g.players[1]['uid']})
    assert g.pending['kind'] == 'respond_dodge' and g.pending['dodges_left'] == 2

    # heatwave（布魯諾上限 +2，熱浪 -1 → 3 + 2 - 1 = 4）
    g.active_event = 'heatwave'
    g.players[0]['hp'] = 3
    assert g._hand_limit(g.players[0]) == 4
    g.players[0]['char'] = 'duke'
    assert g._hand_limit(g.players[0]) == 2

    # calm_day
    g.active_event = 'calm_day'
    assert g._event_hook('distance_mod', 0) == 0

    # last_dusk（每人回合開始扣 1 血）
    g.active_event = 'last_dusk'
    hp0 = g.players[0]['hp']
    _start_turn(g, 0)
    assert g.players[0]['hp'] == hp0 - 1


def test_exp_serialize_roundtrip():
    g = _ready(5, exp_frontier=True, exp_events=True, seed=999)
    raw = json.dumps(g.to_dict())
    g2 = Game.from_dict(json.loads(raw))
    assert g2.to_dict() == g.to_dict()


# ── 200 局擴充隨機模擬 + 牌數守恆 ──
def test_200_exp_random_games_and_card_conservation():
    rng = random.Random(2027)
    combos = [(True, False), (False, True), (True, True), (False, False)]
    for seed in range(200):
        exp_f, exp_e = combos[seed % len(combos)]
        n = rng.randint(3, 8) if exp_f else rng.randint(4, 7)
        g = Game(_players(n), seed=seed, exp_frontier=exp_f, exp_events=exp_e)
        expected_total = len(ALL_CARDS) if exp_f else len(DECK_CARDS)
        steps = 0
        while g.phase != 'gameover':
            steps += 1
            assert steps < 5000, f'seed={seed} n={n} exp=({exp_f},{exp_e}) 超過 5000 步'
            assert _count_total_cards(g) == expected_total, (
                f'牌數不守恆 seed={seed} step={steps} kind={g.pending and g.pending["kind"]} '
                f'got={_count_total_cards(g)} expected={expected_total}'
            )
            pend = g.pending
            assert pend is not None
            if pend['kind'] == 'choose_char':
                uid = pend['uids'][0]
                g.act(uid, rng.choice(g.legal_actions(uid)))
                continue
            uid = pend['uid']
            acts = g.legal_actions(uid)
            assert acts
            if pend['kind'] == 'play' and len(acts) > 1:
                non_end = [a for a in acts if a['action'] != 'end_play']
                chosen = rng.choice(non_end) if rng.random() < 0.85 else {'action': 'end_play'}
            else:
                # 避免水壺/煙霧彈無限先發之外的動作
                chosen = rng.choice(acts)
            g.act(uid, chosen)
        assert g.winner is not None
        assert _count_total_cards(g) == expected_total


# ── 水壺／煙霧彈隨時可用（含非回合玩家、別人連鎖中） ──
def test_instant_greens_usable_anytime_offturn():
    g = _ready(4, chars={0: 'bruno', 1: 'bruno', 2: 'bruno', 3: 'hank'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    ct, sb = _pick('canteen', idx=0), _pick('smoke_bomb')
    ct2 = _pick('canteen', idx=1)
    pg, sm = _pick('pigeon'), _pick('spare_mag')

    _to_play(g, 0)
    g.players[2]['hp'] = 2
    _give(g, 2, hand=[], equips=[ct, sb, pg, sm])
    _give(g, 3, hand=[], equips=[ct2], new_greens=[ct2])  # 漢克剛放下也立即可用
    seq_before = g.step_seq
    pend_before = dict(g.pending)

    # 非回合玩家在別人出牌階段可隨時用水壺與煙霧彈，且不改變 pending / step_seq
    assert set(g.view(g.players[2]['uid'])['my_instant_greens']) == {ct, sb}
    assert ct2 in g.view(g.players[3]['uid'])['my_instant_greens']
    g.act(g.players[2]['uid'], {'action': 'use_green', 'card_id': ct})
    assert g.players[2]['hp'] == 3 and ct in g.discard
    assert g.pending == pend_before and g.step_seq == seq_before

    g.act(g.players[2]['uid'], {'action': 'use_green', 'card_id': sb})
    assert g.players[2]['smoke_active'] is True and sb in g.discard
    assert g.pending == pend_before and g.step_seq == seq_before

    # 其他綠牌（信鴿、備用彈匣）在別人回合仍被阻擋
    with pytest.raises(FrontierError):
        g.act(g.players[2]['uid'], {'action': 'use_green', 'card_id': pg})
    with pytest.raises(FrontierError):
        g.act(g.players[2]['uid'], {'action': 'use_green', 'card_id': sm})

    # 漢克剛放下的水壺在別人回合也能立刻用
    g.players[3]['hp'] = 2
    g.act(g.players[3]['uid'], {'action': 'use_green', 'card_id': ct2})
    assert g.players[3]['hp'] == 3

    # 非漢克剛放下的水壺在別人回合不能用
    g.players[2]['hp'] = 2
    _give(g, 2, equips=[ct], new_greens=[ct])
    assert ct not in g.view(g.players[2]['uid'])['my_instant_greens']
    with pytest.raises(FrontierError):
        g.act(g.players[2]['uid'], {'action': 'use_green', 'card_id': ct})

    # 別人被攻擊連鎖中（respond_dodge），第三名非被攻擊者仍可用水壺／煙霧彈，不打斷連鎖
    b = _pick('bang')
    _give(g, 0, hand=[b])
    _give(g, 1, hand=[_pick('dodge')])
    _give(g, 2, equips=[ct, sb])
    g.players[2]['hp'] = 2
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b, 'target': g.players[1]['uid']})
    assert g.pending['kind'] == 'respond_dodge' and g.pending['uid'] == g.players[1]['uid']
    pend_atk = dict(g.pending)
    seq_atk = g.step_seq

    g.act(g.players[2]['uid'], {'action': 'use_green', 'card_id': ct})
    g.act(g.players[2]['uid'], {'action': 'use_green', 'card_id': sb})
    assert g.players[2]['hp'] == 3 and g.players[2]['smoke_active'] is True
    assert g.pending == pend_atk and g.step_seq == seq_atk

    # 陣亡玩家不能用
    _give(g, 2, equips=[ct])
    g.players[2]['alive'] = False
    with pytest.raises(FrontierError):
        g.act(g.players[2]['uid'], {'action': 'use_green', 'card_id': ct})

    # 乾旱或只剩 2 人時水壺依然無效
    g.players[2]['alive'] = True
    g.active_event = 'drought'
    with pytest.raises(FrontierError):
        g.act(g.players[2]['uid'], {'action': 'use_green', 'card_id': ct})

    g.active_event = None
    g.players[3]['alive'] = False
    g.players[1]['alive'] = False
    assert g.alive_count() == 2
    with pytest.raises(FrontierError):
        g.act(g.players[2]['uid'], {'action': 'use_green', 'card_id': ct})


# ── 自動閃身在需要 2 張時不白白浪費 ──
def test_auto_dodge_requires_enough_true_dodges():
    d1, d2 = _pick('dodge', idx=0), _pick('dodge', idx=1)
    ss = _pick('sidestep')
    ip = _pick('iron_plate')
    blue = _pick('mustang')
    b = _pick('bang')
    pu = _pick('punch')

    # 1) 彈藥短缺需要 2 張，只有 1 張真閃身 → 不自動出，跳出 respond_dodge，選擇吃傷保留閃身
    g = _ready(4, exp_events=True, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    g.active_event = 'ammo_shortage'
    _to_play(g, 0)
    _give(g, 0, hand=[b])
    _give(g, 1, hand=[d1])
    g.set_auto_dodge(g.players[1]['uid'], True)
    hp1 = g.players[1]['hp']
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b, 'target': g.players[1]['uid']})
    assert g.pending['kind'] == 'respond_dodge' and g.pending['dodges_left'] == 2
    assert d1 in g.players[1]['hand']
    g.act(g.players[1]['uid'], {'action': 'take_hit'})
    assert g.players[1]['hp'] == hp1 - 1 and d1 in g.players[1]['hand']

    # 2) 蒙特 1 張閃身 + 1 張藍牌（非真閃身）需 2 張 → 不自動出
    g2 = _ready(4, chars={1: 'monte'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    g2.active_event = 'ammo_shortage'
    _to_play(g2, 0)
    _give(g2, 0, hand=[b])
    _give(g2, 1, hand=[d1, blue])
    g2.set_auto_dodge(g2.players[1]['uid'], True)
    g2.act(g2.players[0]['uid'], {'action': 'play_card', 'card_id': b, 'target': g2.players[1]['uid']})
    assert g2.pending['kind'] == 'respond_dodge' and g2.pending['dodges_left'] == 2
    assert d1 in g2.players[1]['hand']

    # 3) 1 張閃身 + 1 張未就緒舊鐵板 需 2 張 → 不自動出
    g3 = _ready(4, exp_events=True, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    g3.active_event = 'ammo_shortage'
    _to_play(g3, 0)
    _give(g3, 0, hand=[b])
    _give(g3, 1, hand=[d1], equips=[ip], new_greens=[ip])
    g3.set_auto_dodge(g3.players[1]['uid'], True)
    g3.act(g3.players[0]['uid'], {'action': 'play_card', 'card_id': b, 'target': g3.players[1]['uid']})
    assert g3.pending['kind'] == 'respond_dodge' and g3.pending['dodges_left'] == 2
    assert d1 in g3.players[1]['hand']

    # 4) 歐巴拳擊需 2 張，有 2 張真閃身 → 自動出 2 張擋下
    g4 = _ready(4, chars={0: 'oba'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play(g4, 0)
    _give(g4, 0, hand=[pu])
    _give(g4, 1, hand=[d1, d2])
    g4.set_auto_dodge(g4.players[1]['uid'], True)
    g4.act(g4.players[0]['uid'], {'action': 'play_card', 'card_id': pu, 'target': g4.players[1]['uid']})
    assert g4.pending['kind'] == 'play' and d1 not in g4.players[1]['hand'] and d2 not in g4.players[1]['hand']

    # 5) 1 張閃身 + 1 張側翻（或可用舊鐵板）總數 = 2 >= 2 → 自動出 1 張閃身，剩下讓玩家決定
    g5 = _ready(4, chars={0: 'oba'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play(g5, 0)
    _give(g5, 0, hand=[pu])
    _give(g5, 1, hand=[d1, ss])
    g5.set_auto_dodge(g5.players[1]['uid'], True)
    g5.act(g5.players[0]['uid'], {'action': 'play_card', 'card_id': pu, 'target': g5.players[1]['uid']})
    assert g5.pending['kind'] == 'respond_dodge' and g5.pending['dodges_left'] == 1
    assert d1 not in g5.players[1]['hand'] and ss in g5.players[1]['hand']

    g6 = _ready(4, chars={0: 'oba'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play(g6, 0)
    _give(g6, 0, hand=[pu])
    _give(g6, 1, hand=[d1], equips=[ip])
    g6.set_auto_dodge(g6.players[1]['uid'], True)
    g6.act(g6.players[0]['uid'], {'action': 'play_card', 'card_id': pu, 'target': g6.players[1]['uid']})
    assert g6.pending['kind'] == 'respond_dodge' and g6.pending['dodges_left'] == 1
    assert d1 not in g6.players[1]['hand'] and ip in g6.players[1]['equips']
