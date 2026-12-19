"""「荒野槍聲」純邏輯引擎測試。"""
from __future__ import annotations

import json
import random
from collections import Counter

import pytest

from games.frontier_cards import (
    CARDS_BY_ID,
    CHARS_BY_KEY,
    CHARACTERS,
    DECK_CARDS,
    ROLE_COUNTS,
    SPADE_EXPLODE_RANKS,
)
from games.frontier_logic import FrontierError, Game


# ── 輔助工具 ──
def _find_cards(key: str, *, suit: str | None = None, rank_in: set[str] | None = None, exclude: set[int] | None = None) -> list[int]:
    ex = exclude or set()
    return [
        c.id for c in DECK_CARDS
        if c.key == key
        and c.id not in ex
        and (suit is None or c.suit == suit)
        and (rank_in is None or c.rank in rank_in)
    ]


def _pick_card(key: str, *, suit: str | None = None, rank_in: set[str] | None = None, exclude: set[int] | None = None) -> int:
    cids = _find_cards(key, suit=suit, rank_in=rank_in, exclude=exclude)
    assert cids, f'找不到牌 key={key} suit={suit} rank_in={rank_in}'
    return cids[0]


def _make_players(n: int = 5) -> list[tuple[int, str]]:
    return [(100 + i, f'玩家{i}') for i in range(n)]


def _ready_game(n: int = 5, seed: int = 42, chars: dict[int, str] | None = None, roles: list[str] | None = None) -> Game:
    """建立一局已完成選角、停在警長（座位 0，如果指定 roles）出牌階段的遊戲。"""
    g = Game(_make_players(n), seed=seed)
    if roles:
        assert len(roles) == n
        for i, r in enumerate(roles):
            g.players[i]['role'] = r
            g.players[i]['role_revealed'] = (r == 'sheriff')
        g.turn_idx = roles.index('sheriff')
    for i, p in enumerate(g.players):
        ch = (chars or {}).get(i, 'bruno')
        g.char_choices[str(p['uid'])] = [ch, 'duke' if ch != 'duke' else 'lena']
    for p in g.players:
        g.act(p['uid'], {'action': 'choose_char', 'char': g.char_choices[str(p['uid'])][0]})
    return g


def _set_deck_top(g: Game, card_ids_top_first: list[int]):
    """把指定牌放到牌堆最頂（pop 順序 = 列表順序），並確保不與別處重複。"""
    used = set(card_ids_top_first)
    g.deck = [c for c in g.deck if c not in used]
    g.discard = [c for c in g.discard if c not in used]
    for p in g.players:
        p['hand'] = [c for c in p['hand'] if c not in used]
        p['equips'] = [c for c in p['equips'] if c not in used]
    for c in reversed(card_ids_top_first):
        g.deck.append(c)


def _clear_and_give(g: Game, p_idx: int, hand: list[int] | None = None, equips: list[int] | None = None):
    """清空指定玩家並塞入指定手牌/裝備，同時從他處移除重複 id。"""
    p = g.players[p_idx]
    h = list(hand or [])
    eq = list(equips or [])
    to_remove = set(h) | set(eq)
    g.deck = [c for c in g.deck if c not in to_remove]
    g.discard = [c for c in g.discard if c not in to_remove]
    for pl in g.players:
        pl['hand'] = [c for c in pl['hand'] if c not in to_remove]
        pl['equips'] = [c for c in pl['equips'] if c not in to_remove]
    p['hand'] = h
    p['equips'] = eq


def _to_play_of(g: Game, p_idx: int):
    """直接切到指定座位的出牌階段（便於單元測試）。"""
    g.phase = 'playing'
    g.turn_idx = p_idx
    g.bang_used_turn = 0
    g.lena_used_turn = False
    g.daisy_used_turn = []
    g.turn_skipped = False
    g._stack = []
    g._set_pending({'kind': 'play', 'uid': g.players[p_idx]['uid']})


def _start_turn_of(g: Game, p_idx: int):
    """直接開始指定座位的回合（從判定階段開始）。"""
    g.phase = 'playing'
    g.turn_idx = p_idx
    g.pending = None
    g._stack = [{'op': 'start_turn'}]
    g._advance()


# ── 1. 牌庫與花色比例 ──
def test_deck_composition_and_suits():
    assert len(DECK_CARDS) == 80
    assert len({c.id for c in DECK_CARDS}) == 80

    counts = Counter(c.key for c in DECK_CARDS)
    assert counts == {
        'bang': 25, 'dodge': 12, 'whiskey': 6, 'campfire': 1, 'stagecoach': 1,
        'mailbag': 2, 'market': 2, 'pilfer': 4, 'disarm': 4, 'barrage': 1,
        'raid': 2, 'duel': 3,
        'cover': 2, 'scope': 1, 'mustang': 2, 'jail': 3, 'keg': 1,
        'repeater': 2, 'revolver': 3, 'shotgun': 1, 'carbine': 1, 'rifle': 1,
    }
    suits = Counter(c.suit for c in DECK_CARDS)
    assert suits == {'♠': 20, '♥': 20, '♦': 20, '♣': 20}
    spade_2_9 = [c for c in DECK_CARDS if c.suit == '♠' and c.rank in SPADE_EXPLODE_RANKS]
    assert len(spade_2_9) == 8

    # 每種牌的花色分布盡量平均（max - min <= 1）
    for key in counts:
        sc = Counter(c.suit for c in DECK_CARDS if c.key == key)
        vals = [sc.get(s, 0) for s in ('♠', '♥', '♦', '♣')]
        assert max(vals) - min(vals) <= 1, f'{key} 花色不平均: {sc}'


def test_characters_count():
    assert len(CHARACTERS) == 16
    assert len({c.key for c in CHARACTERS}) == 16
    assert len({c.name for c in CHARACTERS}) == 16


# ── 2. 人數、身分與開局 ──
@pytest.mark.parametrize('n', [4, 5, 6, 7])
def test_role_distribution_and_opening(n):
    g = Game(_make_players(n), seed=123 + n)
    counts = Counter(p['role'] for p in g.players)
    s, d, o, r = ROLE_COUNTS[n]
    assert (counts['sheriff'], counts['deputy'], counts['outlaw'], counts['renegade']) == (s, d, o, r)
    sheriff = g.current_player
    assert sheriff['role'] == 'sheriff' and sheriff['role_revealed']
    for p in g.players:
        if p['role'] != 'sheriff':
            assert not p['role_revealed']
    # 全員選角
    for p in g.players:
        choice = g.char_choices[str(p['uid'])][0]
        g.act(p['uid'], {'action': 'choose_char', 'char': choice})
    assert g.phase == 'playing'
    for p in g.players:
        expected = CHARS_BY_KEY[p['char']].hp + (1 if p['role'] == 'sheriff' else 0)
        assert p['hp'] == expected and p['max_hp'] == expected
        # 警長在全員選角後已立刻進入第一回合抽牌階段
        if p['role'] != 'sheriff':
            assert len(p['hand']) == expected
        elif g.pending and g.pending['kind'] == 'play':
            assert len(p['hand']) == expected + 2


def test_invalid_player_count():
    with pytest.raises(FrontierError):
        Game(_make_players(3), seed=1)
    with pytest.raises(FrontierError):
        Game(_make_players(8), seed=1)


# ── 3. 距離與射程 ──
def test_distance_dead_mustang_scope_grant():
    g = _ready_game(5, chars={0: 'grant', 1: 'bruno', 2: 'bruno', 3: 'bruno', 4: 'bruno'})
    u = [p['uid'] for p in g.players]
    assert g.distance(u[0], u[1]) == 1
    assert g.distance(u[0], u[2]) == 2
    assert g.distance(u[0], u[4]) == 1

    # 葛蘭特沒裝備武器時預設射程仍是 1
    assert g.attack_range(u[0]) == 1
    # 裝備左輪（射程 2）→ 葛蘭特變成 3
    _clear_and_give(g, 0, equips=[_pick_card('revolver')])
    assert g.attack_range(u[0]) == 3

    # 死人跳過：座位 1 死亡後，0 到 2 距離變 1
    g.players[1]['alive'] = False
    assert g.distance(u[0], u[2]) == 1

    # 快馬 +1、望遠鏡 -1、最低為 1
    _clear_and_give(g, 2, equips=[_pick_card('mustang')])
    assert g.distance(u[0], u[2]) == 2
    _clear_and_give(g, 0, equips=[_pick_card('scope'), _pick_card('revolver')])
    assert g.distance(u[0], u[2]) == 1
    # 0 看 4 原本 1，望遠鏡 -1 仍保持最低 1
    assert g.distance(u[0], u[4]) == 1


def test_pilfer_range_ignores_weapon_but_uses_scope_mustang():
    g = _ready_game(5, roles=['sheriff', 'deputy', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    pilfer_id = _pick_card('pilfer')
    rifle_id = _pick_card('rifle')
    _clear_and_give(g, 0, hand=[pilfer_id], equips=[rifle_id])
    _clear_and_give(g, 2, hand=[_pick_card('bang')])
    # 長管步槍射程 5，但順手牽羊不能打距離 2
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': pilfer_id, 'target': g.players[2]['uid'], 'target_zone': 'hand'})
    # 裝望遠鏡讓距離降為 1 後就可以順手牽羊
    g.players[0]['equips'].append(_pick_card('scope'))
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': pilfer_id, 'target': g.players[2]['uid'], 'target_zone': 'hand'})
    assert len(g.players[0]['hand']) == 1 and len(g.players[2]['hand']) == 0


# ── 4. 棕色牌與藍色牌效果 ──
def test_bang_limit_and_repeater_and_dodge():
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    b1, b2 = _find_cards('bang')[:2]
    d1 = _pick_card('dodge')
    _clear_and_give(g, 0, hand=[b1, b2])
    _clear_and_give(g, 1, hand=[d1])
    hp_before = g.players[1]['hp']

    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b1, 'target': g.players[1]['uid']})
    assert g.pending['kind'] == 'respond_dodge' and g.pending['uid'] == g.players[1]['uid']
    g.act(g.players[1]['uid'], {'action': 'dodge', 'card_id': d1})
    assert g.players[1]['hp'] == hp_before

    # 無連發短槍：同回合不能再出第二張開火
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b2, 'target': g.players[1]['uid']})

    # 裝備連發短槍 → 可無限開火
    rep = _pick_card('repeater')
    g.players[0]['hand'].append(rep)
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': rep})
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b2, 'target': g.players[1]['uid']})
    assert g.players[1]['hp'] == hp_before - 1


def test_weapon_replace_and_unique_equip():
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    rev = _pick_card('revolver')
    shot = _pick_card('shotgun')
    m1, m2 = _find_cards('mustang')[:2]
    _clear_and_give(g, 0, hand=[rev, shot, m1, m2])

    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': rev})
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': shot})
    assert shot in g.players[0]['equips'] and rev not in g.players[0]['equips'] and rev in g.discard

    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': m1})
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': m2})


def test_whiskey_campfire_stagecoach_mailbag_market_disarm():
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    g.players[0]['hp'] = 2
    g.players[1]['hp'] = 2
    wh = _pick_card('whiskey')
    cf = _pick_card('campfire')
    sc = _pick_card('stagecoach')
    mb = _pick_card('mailbag')
    _clear_and_give(g, 0, hand=[wh, cf, sc, mb])

    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': wh})
    assert g.players[0]['hp'] == 3
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': cf})
    assert g.players[0]['hp'] == 4 and g.players[1]['hp'] == 3
    before = len(g.players[0]['hand'])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': sc})
    assert len(g.players[0]['hand']) == before - 1 + 3
    before = len(g.players[0]['hand'])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': mb})
    assert len(g.players[0]['hand']) == before - 1 + 2

    # 市集
    mk = _pick_card('market')
    g.players[0]['hand'].append(mk)
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': mk})
    assert g.pending['kind'] == 'market_pick' and len(g.pending['pool']) == 4
    while g.pending and g.pending['kind'] == 'market_pick':
        g.act(g.pending['uid'], {'action': 'pick', 'card_id': g.pending['pool'][0]})
    assert g.pending['kind'] == 'play'

    # 繳械指定裝備
    dis = _pick_card('disarm')
    eq = _pick_card('cover')
    g.players[0]['hand'].append(dis)
    _clear_and_give(g, 2, equips=[eq])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': dis, 'target': g.players[2]['uid'],
                                'target_zone': 'equip', 'target_equip_id': eq})
    assert eq not in g.players[2]['equips'] and eq in g.discard


def test_barrage_raid_duel():
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    bar = _pick_card('barrage')
    raid = _pick_card('raid')
    duel = _pick_card('duel')
    b_p0, b_p1, b_p2 = _find_cards('bang')[:3]
    _clear_and_give(g, 0, hand=[bar, raid, duel, b_p0])
    _clear_and_give(g, 1, hand=[b_p1])
    _clear_and_give(g, 2, hand=[b_p2])
    _clear_and_give(g, 3, hand=[])

    # 掃射不佔開火額度
    hp_before = [p['hp'] for p in g.players]
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': bar})
    assert g.bang_used_turn == 0
    assert [p['hp'] for p in g.players] == [hp_before[0], hp_before[1] - 1, hp_before[2] - 1, hp_before[3] - 1]

    # 馬賊突襲：1 與 2 棄開火，3 沒開火扣 1 血
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': raid})
    assert g.pending['kind'] == 'respond_raid' and g.pending['uid'] == g.players[1]['uid']
    g.act(g.players[1]['uid'], {'action': 'discard_bang', 'card_id': b_p1})
    assert g.pending['kind'] == 'respond_raid' and g.pending['uid'] == g.players[2]['uid']
    g.act(g.players[2]['uid'], {'action': 'take_hit'})
    assert g.players[2]['hp'] == hp_before[2] - 2
    assert g.players[3]['hp'] == hp_before[3] - 2

    # 對決：2 先出開火 → 0 出開火 → 2 沒了扣 1 血
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': duel, 'target': g.players[2]['uid']})
    assert g.pending['kind'] == 'respond_duel' and g.pending['uid'] == g.players[2]['uid']
    g.act(g.players[2]['uid'], {'action': 'discard_bang', 'card_id': b_p2})
    assert g.pending['kind'] == 'respond_duel' and g.pending['uid'] == g.players[0]['uid']
    g.act(g.players[0]['uid'], {'action': 'discard_bang', 'card_id': b_p0})
    assert g.players[2]['hp'] == hp_before[2] - 3


def test_cover_and_auto_dodge():
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    b1, b2 = _find_cards('bang')[:2]
    cov = _pick_card('cover')
    rep = _pick_card('repeater')
    heart = _pick_card('mailbag', suit='♥')
    d1 = _pick_card('dodge')
    _clear_and_give(g, 0, hand=[b1, b2], equips=[rep])
    _clear_and_give(g, 1, hand=[d1], equips=[cov])
    g.set_auto_dodge(g.players[1]['uid'], True)
    _set_deck_top(g, [heart, _pick_card('bang', suit='♣')])
    hp1 = g.players[1]['hp']

    # 掩體紅心 → 擋下，不消耗閃身
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b1, 'target': g.players[1]['uid']})
    assert g.players[1]['hp'] == hp1 and d1 in g.players[1]['hand']
    # 第二發掩體黑牌失敗 → 自動閃身觸發
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b2, 'target': g.players[1]['uid']})
    assert g.players[1]['hp'] == hp1 and d1 not in g.players[1]['hand']


def test_keg_explode_pass_and_order_before_jail():
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    keg = _pick_card('keg')
    jail = _pick_card('jail')
    safe_card = _pick_card('whiskey', suit='♥')
    boom_card = _pick_card('bang', suit='♠', rank_in={'2', '3', '4', '5'})

    # 火藥桶沒爆 → 傳給左手邊，之後才判定牢房（紅心照常行動）
    _clear_and_give(g, 1, equips=[keg, jail])
    _set_deck_top(g, [safe_card, _pick_card('bang', suit='♥')])
    _start_turn_of(g, 1)
    assert keg in g.players[2]['equips'] and keg not in g.players[1]['equips']
    assert jail not in g.players[1]['equips'] and g.pending['kind'] == 'play'

    # 火藥桶爆炸扣 3 血且若死亡就不判牢房（直接跳到下一位）
    g.players[1]['hp'] = 2
    _clear_and_give(g, 1, equips=[keg, jail])
    _set_deck_top(g, [boom_card])
    _start_turn_of(g, 1)
    assert not g.players[1]['alive']
    assert g.current_uid == g.players[2]['uid']


def test_jail_cannot_target_sheriff_or_rex():
    g = _ready_game(4, chars={0: 'bruno', 1: 'rex', 2: 'bruno', 3: 'bruno'},
                    roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 2)
    j = _pick_card('jail')
    _clear_and_give(g, 2, hand=[j])
    with pytest.raises(FrontierError):
        g.act(g.players[2]['uid'], {'action': 'play_card', 'card_id': j, 'target': g.players[0]['uid']})
    with pytest.raises(FrontierError):
        g.act(g.players[2]['uid'], {'action': 'play_card', 'card_id': j, 'target': g.players[1]['uid']})
    g.act(g.players[2]['uid'], {'action': 'play_card', 'card_id': j, 'target': g.players[3]['uid']})
    assert j in g.players[3]['equips']


# ── 5. 瀕死、擊殺獎懲、勝利條件 ──
def test_dying_whiskey_and_two_players_disabled():
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    b = _pick_card('bang')
    w = _pick_card('whiskey')
    _clear_and_give(g, 0, hand=[b])
    _clear_and_give(g, 1, hand=[w])
    g.players[1]['hp'] = 1

    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b, 'target': g.players[1]['uid']})
    assert g.pending['kind'] == 'dying' and g.pending['uid'] == g.players[1]['uid']
    g.act(g.players[1]['uid'], {'action': 'whiskey', 'card_id': w})
    assert g.players[1]['alive'] and g.players[1]['hp'] == 1

    # 只剩 2 人時威士忌無效（直接死）
    g.players[2]['alive'] = False
    g.players[3]['alive'] = False
    b2 = _find_cards('bang')[1]
    w2 = _find_cards('whiskey')[1]
    _to_play_of(g, 0)
    _clear_and_give(g, 0, hand=[b2])
    _clear_and_give(g, 1, hand=[w2])
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': w2})
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b2, 'target': g.players[1]['uid']})
    assert not g.players[1]['alive'] and g.winner == 'law'


def test_kill_outlaw_draw3_and_sheriff_kills_deputy_drops_all():
    g = _ready_game(5, roles=['sheriff', 'deputy', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    b1, b2 = _find_cards('bang')[:2]
    rep = _pick_card('repeater')
    _clear_and_give(g, 0, hand=[b1, b2], equips=[rep])
    _clear_and_give(g, 4, hand=[])  # 1 血旁觀
    g.players[1]['hp'] = 1
    _clear_and_give(g, 1, hand=[])
    g.players[4]['hp'] = 1

    # 警長殺副警長 → 手牌與裝備全棄光
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b1, 'target': g.players[1]['uid']})
    assert g.players[0]['hand'] == [] and g.players[0]['equips'] == []

    # 殺歹徒抽 3 張
    b3 = _find_cards('bang')[2]
    _to_play_of(g, 0)
    _clear_and_give(g, 0, hand=[b3], equips=[_pick_card('rifle')])
    g.players[2]['hp'] = 1
    _clear_and_give(g, 2, hand=[])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b3, 'target': g.players[2]['uid']})
    assert len(g.players[0]['hand']) == 3


def test_win_conditions_three_types():
    # 1) 警長陣營勝（死去的副警長也算贏）
    g1 = _ready_game(5, roles=['sheriff', 'deputy', 'outlaw', 'outlaw', 'renegade'])
    g1.players[1]['alive'] = False
    g1.players[2]['alive'] = False
    g1.players[3]['alive'] = False
    g1._kill_player(g1.players[4], g1.players[0]['uid'])
    assert g1.winner == 'law' and g1.players[1]['uid'] in g1.winner_uids

    # 2) 叛徒單挑勝
    g2 = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    g2.players[1]['alive'] = False
    g2.players[2]['alive'] = False
    g2._kill_player(g2.players[0], g2.players[3]['uid'])
    assert g2.winner == 'renegade' and g2.winner_uids == [g2.players[3]['uid']]

    # 3) 非單挑時警長死亡 → 歹徒勝（即使歹徒都死了）
    g3 = _ready_game(5, roles=['sheriff', 'deputy', 'outlaw', 'outlaw', 'renegade'])
    g3.players[2]['alive'] = False
    g3.players[3]['alive'] = False
    g3._kill_player(g3.players[0], g3.players[4]['uid'])
    assert g3.winner == 'outlaw' and set(g3.winner_uids) == {g3.players[2]['uid'], g3.players[3]['uid']}


# ── 6. 16 個角色能力測試 ──
def test_char_grant_weapon_bonus():
    g = _ready_game(4, chars={0: 'grant'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    assert g.attack_range(g.players[0]['uid']) == 1
    _clear_and_give(g, 0, equips=[_pick_card('shotgun')])
    assert g.attack_range(g.players[0]['uid']) == 4


def test_char_lena_cycle_once():
    g = _ready_game(4, chars={0: 'lena'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    c1, c2 = _find_cards('bang')[:2]
    _clear_and_give(g, 0, hand=[c1, c2])
    g.act(g.players[0]['uid'], {'action': 'ability', 'card_id': c1})
    assert c1 in g.discard and len(g.players[0]['hand']) == 2
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'ability', 'card_id': c2})


def test_char_duke_draw_on_bang_dodged():
    g = _ready_game(4, chars={0: 'duke'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    b = _pick_card('bang')
    d = _pick_card('dodge')
    _clear_and_give(g, 0, hand=[b])
    _clear_and_give(g, 1, hand=[d])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b, 'target': g.players[1]['uid']})
    g.act(g.players[1]['uid'], {'action': 'dodge', 'card_id': d})
    assert len(g.players[0]['hand']) == 1


def test_char_martha_whiskey_any_target():
    g = _ready_game(4, chars={0: 'martha'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    w = _pick_card('whiskey')
    _clear_and_give(g, 0, hand=[w])
    g.players[2]['hp'] = 2
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': w, 'target': g.players[2]['uid']})
    assert g.players[2]['hp'] == 3


def test_char_joe_peek3_keep1_order2():
    g = _ready_game(4, chars={0: 'joe'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    t1, t2, t3 = _find_cards('bang')[:3]
    _set_deck_top(g, [t1, t2, t3])
    g.turn_idx = 0
    g._stack = [{'op': 'start_turn'}]
    g._advance()
    assert g.pending['kind'] == 'joe_choice'
    g.act(g.players[0]['uid'], {'action': 'peek3'})
    assert g.pending['kind'] == 'joe_pick' and g.pending['cards'] == [t1, t2, t3]
    g.act(g.players[0]['uid'], {'action': 'joe_pick', 'keep_id': t2, 'top_order': [t3, t1]})
    assert t2 in g.players[0]['hand']
    assert g.deck[-1] == t3 and g.deck[-2] == t1


def test_char_daisy_counter_bang():
    g = _ready_game(4, chars={1: 'daisy'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    b0, b1 = _find_cards('bang')[:2]
    _clear_and_give(g, 0, hand=[b0])
    _clear_and_give(g, 1, hand=[b1])
    hp0 = g.players[0]['hp']
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b0, 'target': g.players[1]['uid']})
    assert g.pending['kind'] == 'daisy_counter' and g.pending['uid'] == g.players[1]['uid']
    g.act(g.players[1]['uid'], {'action': 'counter', 'card_id': b1})
    assert g.players[0]['hp'] == hp0 - 1


def test_char_bruno_hand_limit_plus2():
    g = _ready_game(4, chars={0: 'bruno'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    g.players[0]['hp'] = 2
    _clear_and_give(g, 0, hand=_find_cards('bang')[:4])
    g.act(g.players[0]['uid'], {'action': 'end_play'})
    # 上限 2 + 2 = 4，不需要棄牌
    assert g.current_uid == g.players[1]['uid']


def test_char_ann_refill_to_2():
    g = _ready_game(4, chars={0: 'ann'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _clear_and_give(g, 0, hand=[])
    _start_turn_of(g, 0)
    # 小安補到 2 張 + 正常抽 2 張 = 4 張
    assert len(g.players[0]['hand']) == 4


def test_char_vera_first_bang_ignores_cover():
    g = _ready_game(4, chars={0: 'vera'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    b1, b2 = _find_cards('bang')[:2]
    cov = _pick_card('cover')
    rep = _pick_card('repeater')
    heart = _pick_card('mailbag', suit='♥')
    _clear_and_give(g, 0, hand=[b1, b2], equips=[rep])
    _clear_and_give(g, 1, hand=[], equips=[cov])
    _set_deck_top(g, [heart])
    hp1 = g.players[1]['hp']
    # 第一發無視掩體 → 直接扣血
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b1, 'target': g.players[1]['uid']})
    assert g.players[1]['hp'] == hp1 - 1
    # 第二發可判定掩體（紅心擋下）
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b2, 'target': g.players[1]['uid']})
    assert g.players[1]['hp'] == hp1 - 1


def test_char_howard_heal_if_no_bang():
    g = _ready_game(4, chars={0: 'howard'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    g.players[0]['hp'] = 2
    _clear_and_give(g, 0, hand=[])
    g.act(g.players[0]['uid'], {'action': 'end_play'})
    assert g.players[0]['hp'] == 3


def test_char_monte_blue_as_dodge():
    g = _ready_game(4, chars={1: 'monte'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    b = _pick_card('bang')
    blue = _pick_card('revolver')
    _clear_and_give(g, 0, hand=[b])
    _clear_and_give(g, 1, hand=[blue])
    hp1 = g.players[1]['hp']
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b, 'target': g.players[1]['uid']})
    assert g.pending['kind'] == 'respond_dodge' and blue in g.pending['card_ids']
    g.act(g.players[1]['uid'], {'action': 'dodge', 'card_id': blue})
    assert g.players[1]['hp'] == hp1 and blue in g.discard


def test_char_elise_reroll_spade():
    g = _ready_game(4, chars={1: 'elise'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    jail = _pick_card('jail')
    spade = _pick_card('bang', suit='♠')
    heart = _pick_card('mailbag', suit='♥')
    _clear_and_give(g, 1, equips=[jail])
    _set_deck_top(g, [spade, heart])
    _start_turn_of(g, 1)
    assert g.pending['kind'] == 'judge_reroll' and g.pending['uid'] == g.players[1]['uid']
    g.act(g.players[1]['uid'], {'action': 'reroll'})
    # 重判翻到紅心 → 牢房解開，正常抽牌進 play
    assert g.pending['kind'] == 'play' and g.pending['uid'] == g.players[1]['uid']


def test_char_taka_immune_raid_and_draw():
    g = _ready_game(4, chars={1: 'taka'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    raid = _pick_card('raid')
    _clear_and_give(g, 0, hand=[raid])
    _clear_and_give(g, 1, hand=[])
    hp1 = g.players[1]['hp']
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': raid})
    assert g.players[1]['hp'] == hp1 and len(g.players[1]['hand']) == 1


def test_char_lulu_draw_on_whiskey_and_campfire():
    g = _ready_game(4, chars={2: 'lulu'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    wh = _pick_card('whiskey')
    cf = _pick_card('campfire')
    _clear_and_give(g, 0, hand=[wh, cf])
    _clear_and_give(g, 2, hand=[])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': wh})
    assert len(g.players[2]['hand']) == 1
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': cf})
    assert len(g.players[2]['hand']) == 2  # 營火只抽 1 張


def test_char_rex_no_jail_and_draw_on_equip_lost():
    g = _ready_game(4, chars={1: 'rex'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    j = _pick_card('jail')
    dis = _pick_card('disarm')
    eq = _pick_card('mustang')
    _clear_and_give(g, 0, hand=[j, dis])
    _clear_and_give(g, 1, hand=[], equips=[eq])
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': j, 'target': g.players[1]['uid']})
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': dis, 'target': g.players[1]['uid'],
                                'target_zone': 'equip', 'target_equip_id': eq})
    assert len(g.players[1]['hand']) == 1


def test_char_owen_draw3_give1():
    g = _ready_game(4, chars={0: 'owen'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _clear_and_give(g, 0, hand=[])
    _clear_and_give(g, 2, hand=[])
    c1, c2, c3 = _find_cards('bang')[:3]
    _set_deck_top(g, [c1, c2, c3])
    _start_turn_of(g, 0)
    assert g.pending['kind'] == 'owen_give'
    # 別人視角看不到這 3 張
    other_v = g.view(g.players[1]['uid'])
    assert 'cards' not in other_v['pending']
    g.act(g.players[0]['uid'], {'action': 'owen_give', 'card_id': c2, 'target': g.players[2]['uid']})
    assert g.players[2]['hand'] == [c2] and sorted(g.players[0]['hand']) == sorted([c1, c3])


# ── 7. 棄牌、逾時、隱私、序列化、重現性 ──
def test_discard_and_timeout_defaults():
    g = _ready_game(4, chars={0: 'duke'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    g.players[0]['hp'] = 2
    h = _find_cards('bang')[:4]
    _clear_and_give(g, 0, hand=h)
    g.act(g.players[0]['uid'], {'action': 'end_play'})
    assert g.pending['kind'] == 'discard' and g.pending['need'] == 2
    # 逾時自動棄最後抽到的 2 張
    g.timeout()
    assert g.players[0]['hand'] == h[:2]
    assert g.current_uid == g.players[1]['uid']

    # 選角逾時
    g2 = Game(_make_players(4), seed=9)
    g2.timeout()
    assert g2.phase == 'playing'


def test_view_privacy_no_leaks():
    g = _ready_game(5, roles=['sheriff', 'deputy', 'outlaw', 'outlaw', 'renegade'])
    me = g.players[2]
    other = g.players[3]
    v = g.view(me['uid'])
    assert len(v['my_hand']) == len(me['hand'])
    assert v['my_role'] == 'outlaw'
    for pv in v['players']:
        assert 'hand' not in pv
        if pv['uid'] == str(other['uid']):
            assert pv['role'] is None and pv['role_name'] is None


def test_serialize_roundtrip_and_seed_reproducibility():
    g1 = Game(_make_players(5), seed=777)
    g2 = Game(_make_players(5), seed=777)
    assert g1.to_dict() == g2.to_dict()

    # 進行到一半序列化再還原，之後動作結果完全一致
    for p in g1.players:
        ch = g1.char_choices[str(p['uid'])][0]
        g1.act(p['uid'], {'action': 'choose_char', 'char': ch})
        g2.act(p['uid'], {'action': 'choose_char', 'char': ch})

    raw = json.dumps(g1.to_dict())
    g1_rt = Game.from_dict(json.loads(raw))
    assert g1_rt.to_dict() == g2.to_dict()

    # 再跑一步比較
    g1_rt.timeout()
    g2.timeout()
    assert g1_rt.to_dict() == g2.to_dict()


# ── 8. 200 局隨機模擬 ──
def test_200_random_games_finish_cleanly():
    rng = random.Random(2026)
    winners = Counter()
    for seed in range(200):
        n = 4 + (seed % 4)
        g = Game(_make_players(n), seed=seed)
        steps = 0
        while g.phase != 'gameover':
            steps += 1
            assert steps < 4000, f'seed={seed} n={n} 超過 4000 步未結束'
            pend = g.pending
            assert pend is not None
            if pend['kind'] == 'choose_char':
                uid = pend['uids'][0]
                acts = g.legal_actions(uid)
                g.act(uid, rng.choice(acts))
                continue
            uid = pend['uid']
            acts = g.legal_actions(uid)
            assert acts
            if pend['kind'] == 'play' and len(acts) > 1:
                # 高機率優先出牌避免無意義空轉，仍保留機率結束出牌
                play_acts = [a for a in acts if a['action'] != 'end_play']
                chosen = rng.choice(play_acts) if rng.random() < 0.85 else {'action': 'end_play'}
            else:
                chosen = rng.choice(acts)
            g.act(uid, chosen)
        assert g.winner in ('law', 'outlaw', 'renegade')
        assert g.winner_uids
        winners[g.winner] += 1
    assert len(winners) == 3  # 確認三種勝方都在模擬中出現


# ── 9. FIX1 回歸測試 ──
def test_elise_all_five_keg_spade_timeout_advances():
    """五人全伊莉絲、火藥桶判定翻出黑桃後 timeout() 必須正常推進，不能卡在 judge_reroll。"""
    g = _ready_game(5, chars={i: 'elise' for i in range(5)},
                    roles=['sheriff', 'deputy', 'outlaw', 'outlaw', 'renegade'])
    keg = _pick_card('keg')
    spade_safe = _pick_card('bang', suit='♠', rank_in={'10', 'J', 'A'})
    _clear_and_give(g, 1, equips=[keg])
    _set_deck_top(g, [spade_safe])
    _start_turn_of(g, 1)

    assert g.pending['kind'] == 'judge_reroll' and g.pending['uid'] == g.players[1]['uid']
    prev_seq = g.step_seq
    g.timeout()
    assert g.pending is not None and g.pending['kind'] != 'judge_reroll'
    assert g.pending['kind'] == 'play' and g.pending['uid'] == g.players[1]['uid']
    assert g.step_seq != prev_seq
    # 火藥桶沒爆，已傳給左手邊
    assert keg in g.players[2]['equips'] and keg not in g.players[1]['equips']


def test_timeout_all_pending_kinds():
    """覆蓋所有 13 種 pending 狀態的 timeout()，確認都能清掉原本的 pending 並正常推進。"""
    # 1. choose_char
    g = Game(_make_players(4), seed=11)
    assert g.pending['kind'] == 'choose_char'
    g.timeout()
    assert g.phase == 'playing' and g.pending['kind'] != 'choose_char'

    # 2. judge_reroll (掩體翻黑桃)
    g = _ready_game(4, chars={1: 'elise'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    b = _pick_card('bang')
    cov = _pick_card('cover')
    spade = _pick_card('bang', suit='♠', rank_in={'10', 'J', 'A'})
    _clear_and_give(g, 0, hand=[b])
    _clear_and_give(g, 1, hand=[], equips=[cov])
    _set_deck_top(g, [spade])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b, 'target': g.players[1]['uid']})
    assert g.pending['kind'] == 'judge_reroll'
    hp1 = g.players[1]['hp']
    g.timeout()
    assert g.pending['kind'] == 'play' and g.pending['uid'] == g.players[0]['uid']
    assert g.players[1]['hp'] == hp1 - 1

    # 3. joe_choice
    g = _ready_game(4, chars={0: 'joe'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _clear_and_give(g, 0, hand=[])
    _start_turn_of(g, 0)
    assert g.pending['kind'] == 'joe_choice'
    g.timeout()
    assert g.pending['kind'] == 'play' and len(g.players[0]['hand']) == 2

    # 4. joe_pick
    g = _ready_game(4, chars={0: 'joe'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _clear_and_give(g, 0, hand=[])
    _start_turn_of(g, 0)
    g.act(g.players[0]['uid'], {'action': 'peek3'})
    assert g.pending['kind'] == 'joe_pick'
    g.timeout()
    assert g.pending['kind'] == 'play' and len(g.players[0]['hand']) == 1

    # 5. owen_give
    g = _ready_game(4, chars={0: 'owen'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _clear_and_give(g, 0, hand=[])
    _clear_and_give(g, 1, hand=[])
    _start_turn_of(g, 0)
    assert g.pending['kind'] == 'owen_give'
    g.timeout()
    assert g.pending['kind'] == 'play' and len(g.players[0]['hand']) == 2 and len(g.players[1]['hand']) == 1

    # 6. play
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    _clear_and_give(g, 0, hand=[])
    g.timeout()
    assert g.current_uid == g.players[1]['uid']

    # 7. respond_dodge
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    b, d = _pick_card('bang'), _pick_card('dodge')
    _clear_and_give(g, 0, hand=[b])
    _clear_and_give(g, 1, hand=[d])
    hp1 = g.players[1]['hp']
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b, 'target': g.players[1]['uid']})
    assert g.pending['kind'] == 'respond_dodge'
    g.timeout()
    assert g.pending['kind'] == 'play' and g.players[1]['hp'] == hp1 - 1

    # 8. respond_raid
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    r, b = _pick_card('raid'), _pick_card('bang')
    _clear_and_give(g, 0, hand=[r])
    _clear_and_give(g, 1, hand=[b])
    _clear_and_give(g, 2, hand=[])
    _clear_and_give(g, 3, hand=[])
    hp1 = g.players[1]['hp']
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': r})
    assert g.pending['kind'] == 'respond_raid'
    g.timeout()
    assert g.pending['kind'] == 'play' and g.players[1]['hp'] == hp1 - 1

    # 9. respond_duel
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    duel, b = _pick_card('duel'), _pick_card('bang')
    _clear_and_give(g, 0, hand=[duel])
    _clear_and_give(g, 1, hand=[b])
    hp1 = g.players[1]['hp']
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': duel, 'target': g.players[1]['uid']})
    assert g.pending['kind'] == 'respond_duel'
    g.timeout()
    assert g.pending['kind'] == 'play' and g.players[1]['hp'] == hp1 - 1

    # 10. dying
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    b, w = _pick_card('bang'), _pick_card('whiskey')
    _clear_and_give(g, 0, hand=[b])
    _clear_and_give(g, 1, hand=[w])
    g.players[1]['hp'] = 1
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b, 'target': g.players[1]['uid']})
    assert g.pending['kind'] == 'dying'
    g.timeout()
    assert not g.players[1]['alive'] and g.pending['kind'] == 'play'

    # 11. daisy_counter
    g = _ready_game(4, chars={1: 'daisy'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    b0, b1 = _find_cards('bang')[:2]
    _clear_and_give(g, 0, hand=[b0])
    _clear_and_give(g, 1, hand=[b1])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b0, 'target': g.players[1]['uid']})
    assert g.pending['kind'] == 'daisy_counter'
    g.timeout()
    assert g.pending['kind'] == 'play' and g.pending['uid'] == g.players[0]['uid']

    # 12. market_pick
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    mk = _pick_card('market')
    _clear_and_give(g, 0, hand=[mk])
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': mk})
    assert g.pending['kind'] == 'market_pick'
    first_pool = g.pending['pool'][0]
    g.timeout()
    assert first_pool in g.players[0]['hand']
    assert g.pending['kind'] == 'market_pick' and g.pending['uid'] == g.players[1]['uid']

    # 13. discard
    g = _ready_game(4, chars={0: 'duke'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    g.players[0]['hp'] = 2
    h = _find_cards('bang')[:4]
    _clear_and_give(g, 0, hand=h)
    g.act(g.players[0]['uid'], {'action': 'end_play'})
    assert g.pending['kind'] == 'discard'
    g.timeout()
    assert g.players[0]['hand'] == h[:2] and g.current_uid == g.players[1]['uid']


@pytest.mark.parametrize('bad', ['²', '٣', '1' * 25, True, False, -1, 1.5, {}])
def test_to_int_rejects_invalid_inputs(bad):
    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    b = _pick_card('bang')
    _clear_and_give(g, 0, hand=[b])
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': bad, 'target': g.players[1]['uid']})
    with pytest.raises(FrontierError):
        g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': b, 'target': bad})
    with pytest.raises(FrontierError):
        g.act(bad, {'action': 'end_play'})


def test_step_seq_choose_char_stable_and_play_advances():
    g = Game(_make_players(4), seed=55)
    seq0 = g.step_seq
    p0 = g.players[0]
    g.act(p0['uid'], {'action': 'choose_char', 'char': g.char_choices[str(p0['uid'])][0]})
    # 還有人沒選完 → step_seq 不變，避免重設其他人的 30 秒倒數
    assert g.step_seq == seq0

    g = _ready_game(4, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    _to_play_of(g, 0)
    mb = _pick_card('mailbag')
    _clear_and_give(g, 0, hand=[mb])
    before = g.step_seq
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': mb})
    # 出牌階段仍停在 play，但 step_seq 必須遞增以重設 90 秒倒數
    assert g.pending['kind'] == 'play' and g.step_seq > before


def test_fix3_negative_hp_log_clamped_to_zero():
    """火藥桶 3 傷導致內部 hp=-2 時，日誌顯示目前血量 0/max，喝威士忌回到 -1 時也顯示 0/max。"""
    g = _ready_game(4, chars={1: 'duke'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    keg = _pick_card('keg')
    boom = _pick_card('bang', suit='♠', rank_in={'5'})
    whs = _find_cards('whiskey')[:3]
    g.players[1]['hp'] = 1
    _clear_and_give(g, 1, hand=whs, equips=[keg])
    _set_deck_top(g, [boom])
    _start_turn_of(g, 1)

    assert g.players[1]['hp'] == -2
    assert g.pending['kind'] == 'dying' and g.pending['needed'] == 3
    joined = '\n'.join(g.logs)
    assert f'目前血量 0/{g.players[1]["max_hp"]}。' in joined
    assert '-2/' not in joined

    g.act(g.players[1]['uid'], {'action': 'whiskey', 'card_id': whs[0]})
    assert g.players[1]['hp'] == -1
    joined = '\n'.join(g.logs)
    assert f'血量回到 0/{g.players[1]["max_hp"]}。' in joined
    assert '-1/' not in joined


def test_fix3_empty_deck_and_discard_draw_log():
    """牌堆與棄牌堆都空時，抽牌與郵包/馬車日誌應寫「牌堆已空，沒有牌可抽」，不可寫「抽了 0 張」。"""
    g = _ready_game(4, chars={0: 'duke', 1: 'duke'}, roles=['sheriff', 'outlaw', 'outlaw', 'renegade'])
    mb = _pick_card('mailbag')
    sc = _pick_card('stagecoach')
    _clear_and_give(g, 0, hand=[mb, sc])
    g.deck.clear()
    g.discard.clear()

    # 觸發回合抽牌（牌堆與棄牌堆皆空）
    _start_turn_of(g, 0)
    assert any('牌堆已空，沒有牌可抽' in line for line in g.logs)
    assert not any('抽了 0 張' in line or '抽 0 張' in line for line in g.logs)

    # 打出郵包與馬車（剛進棄牌堆的牌會先被洗回抽起來，所以先再清空棄牌堆）
    g.discard.clear()
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': mb})
    g.deck.clear()
    g.discard.clear()
    g.act(g.players[0]['uid'], {'action': 'play_card', 'card_id': sc})
    joined = '\n'.join(g.logs)
    assert '抽了 0 張' not in joined and '抽 0 張' not in joined
    assert joined.count('牌堆已空，沒有牌可抽') >= 1


