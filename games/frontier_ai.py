"""荒野槍聲：電腦玩家決策（簡單啟發式，不搜尋、不偷看隱藏資訊）。

入口：choose_action(game, uid, acts) -> dict（一定回傳 acts 裡的某個元素；內部出錯就退回安全選項）。

只使用公開資訊：自己的身分與手牌、已公開的身分（警長 / 陣亡者 / 3 人局全公開 / 偵探偷看過的）、
場上血量與裝備、game.last_play 觀察到的出牌行為（誰打了誰），存在 game._ai_mem（不進存檔）。
"""
from __future__ import annotations

import random
from typing import Any, Optional

from games.frontier_cards import CARDS_BY_ID, CHARS_BY_KEY, THREE_PLAYER_TARGETS, is_heart, is_keg_boom

Act = dict[str, Any]

# 對目標有敵意的出牌（觀察用）；值是權重
_HOSTILE_KEYS = {'bang': 1.0, 'punch': 1.0, 'snipe': 1.0, 'duel': 1.0, 'jail': 1.0, 'boot_knife': 1.0,
                 'heist': 0.5, 'disarm': 0.5, 'pilfer': 0.5}


# ───────────────────────── 觀察記憶 ─────────────────────────
def _mem(game) -> dict:
    m = getattr(game, '_ai_mem', None)
    if m is None:
        m = {'seq': 0, 'sus': {}, 'grudge': {}}
        try:
            game._ai_mem = m
        except Exception:
            pass
    return m


def observe(game) -> None:
    """讀 last_play，更新「誰像歹徒」(sus>0) 與「誰打過誰」(grudge)。可重複呼叫。"""
    lp = getattr(game, 'last_play', None)
    if not lp:
        return
    m = _mem(game)
    seq = int(lp.get('seq') or 0)
    if seq <= m['seq']:
        return
    m['seq'] = seq
    try:
        cid = lp.get('card_id')
        key = CARDS_BY_ID[cid].key if cid in CARDS_BY_ID else None
        w = _HOSTILE_KEYS.get(key or '')
        a, t = lp.get('by_uid'), lp.get('target_uid')
        if not w or a is None or t is None or a == t:
            return
        tp = game._player(t)
        sus = m['sus']
        if not game.is_three_player:
            if tp['role'] == 'sheriff':
                sus[a] = min(4.0, sus.get(a, 0) + 2.0 * w)
            elif tp['role_revealed']:
                pass
            elif sus.get(t, 0) >= 2:
                sus[a] = max(-3.0, sus.get(a, 0) - 1.0 * w)
            elif sus.get(t, 0) <= -1:
                sus[a] = min(4.0, sus.get(a, 0) + 0.5 * w)
        g = m['grudge'].setdefault(t, {})
        g[a] = g.get(a, 0) + w
    except Exception:
        return


# ───────────────────────── 敵意 / 友善度 ─────────────────────────
def _clamp(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _known_role(me: dict, t: dict) -> Optional[str]:
    if t['role_revealed'] or t['uid'] in (me.get('peeked_roles') or []):
        return t['role']
    return None


def enmity(game, me: dict, t: dict) -> float:
    """-1 = 隊友，+1 = 敵人。只用公開資訊。"""
    if t['uid'] == me['uid']:
        return -1.0
    if game.alive_count() <= 2:
        return 1.0
    role = me['role']
    if game.is_three_player:
        if t['role'] == THREE_PLAYER_TARGETS.get(role):
            return 1.0
        if THREE_PLAYER_TARGETS.get(t['role']) == role:
            return 0.5   # 想殺我的人
        return 0.2
    m = _mem(game)
    sus = m['sus'].get(t['uid'], 0.0)
    grudge = m['grudge'].get(me['uid'], {}).get(t['uid'], 0.0)
    known = _known_role(me, t)
    law = role in ('sheriff', 'deputy')
    if known:
        if law:
            if known == 'outlaw':
                return 1.0
            if known == 'renegade':
                return 0.7
            return -1.0   # sheriff / deputy
        if role == 'outlaw':
            return {'sheriff': 1.0, 'deputy': 0.7, 'outlaw': -1.0, 'renegade': 0.2}[known]
        if known == 'sheriff':
            return -0.4
        return {'outlaw': 0.8, 'deputy': 0.6, 'renegade': 0.4}.get(known, 0.4)
    pressure = min(0.3, 0.05 * max(0, game.round_no - 1))   # 僵局時逐漸願意打不明目標
    if law:
        return _clamp(0.2 + pressure + 0.4 * sus + 0.35 * grudge, -0.8, 1.0)
    if role == 'outlaw':
        base = 0.3 + 0.5 * min(1.0, grudge)
        if sus > 0:
            base = -0.3 * min(sus, 3) - 0.1 + 0.4 * min(1.0, grudge)    # 打警長的人多半是同夥
        elif sus < 0:
            base = 0.4 + 0.2 * min(-sus, 2)
        return _clamp(base, -0.9, 1.0)
    # renegade
    if sus > 0:
        return _clamp(0.6 + 0.1 * sus + 0.2 * grudge)
    return _clamp(0.35 + 0.2 * grudge + (0.05 if sus < 0 else 0))


# ───────────────────────── 牌價值 ─────────────────────────
def _weapon_value(cid: Optional[int], bangs: int) -> float:
    if cid is None:
        return 1.0
    cd = CARDS_BY_ID[cid]
    v = float(cd.range or 1)
    if cd.key == 'repeater' and bangs >= 2:
        v += 0.5
    return v


def _n(p: dict, key: str) -> int:
    return sum(1 for c in p['hand'] if CARDS_BY_ID[c].key == key)


def card_value(game, p: dict, cid: int) -> float:
    cd = CARDS_BY_ID[cid]
    k = cd.key
    hurt = p['hp'] < p['max_hp']
    if k in ('dodge', 'sidestep'):
        return 8.0
    if k == 'whiskey':
        return 9.0 if hurt else 6.0
    if k == 'bang':
        return 6.0 if _n(p, 'bang') <= 3 else 3.0
    if k in ('stagecoach', 'mailbag'):
        return 6.0
    if k in ('cover', 'mustang', 'cellar'):
        return 1.0 if game._has_equip(p, k) else 5.0
    if k in ('scope', 'bipod'):
        return 1.0 if game._has_equip(p, k) else 3.0
    if cd.subtype == 'weapon':
        cur = game._find_weapon(p)
        return 4.0 if _weapon_value(cid, 0) > _weapon_value(cur, 0) else 1.0
    if k == 'keg':
        return 1.0
    if k == 'jail':
        return 4.0
    if k in ('duel', 'pilfer', 'disarm', 'heist'):
        return 4.5
    if k in ('barrage', 'raid', 'campfire', 'punch', 'snipe'):
        return 4.0
    if k == 'moonshine':
        return 5.0 if hurt else 3.0
    return 3.0


def _equip_value(cid: Any) -> float:
    if cid not in CARDS_BY_ID:
        return 0.0
    cd = CARDS_BY_ID[cid]
    k = cd.key
    if k in ('jail', 'keg'):
        return -9.0
    if cd.subtype == 'weapon':
        return 1.0 + float(cd.range or 1)
    return {'cover': 4.0, 'mustang': 3.5, 'cellar': 3.0, 'scope': 2.5, 'bipod': 2.0}.get(k, 2.0)


def _key(cid: Any) -> str:
    return CARDS_BY_ID[cid].key if cid in CARDS_BY_ID else ''


# ───────────────────────── 出牌階段 ─────────────────────────
def _score_play(game, me: dict, a: Act, ctx: dict) -> float:
    name = a.get('action')
    hp, mhp = me['hp'], me['max_hp']
    hurt = hp < mhp
    bangs = ctx['bangs']
    if name == 'end_play':
        return 0.0
    if name == 'ability':
        if 'card_id' in a:
            junk = card_value(game, me, a['card_id'])
            return (4.0 - junk) * 0.4 if junk <= 3.0 else -1.0
        return 3.0   # 偷看身分
    if name == 'use_green':
        k = _key(a['card_id'])
        t = a.get('target')
        tp = game._player(t) if t is not None else None
        if k == 'canteen':
            return 7.0 if hurt else -1.0
        if k == 'pigeon':
            return 6.0
        if k == 'spare_mag':
            return 5.0 if (game.bang_used_turn >= game._bang_quota(me) and bangs >= 1 and ctx['bang_targets']) else -1.0
        if k == 'boot_knife':
            e = enmity(game, me, tp) if tp else 0
            return 5.0 + e if e >= 0.5 else -1.0
        if k == 'lasso' and tp is not None:
            e = enmity(game, me, tp)
            ev = _equip_value(a.get('target_equip_id'))
            return 3.0 + ev * 0.5 if (e >= 0.3 and ev >= 2.0) else -1.0
        return -1.0
    if name != 'play_card':
        return -1.0
    cid = a['card_id']
    cd = CARDS_BY_ID[cid]
    k = cd.key
    cost_pen = 0.0
    if 'cost_card_id' in a:
        cost_pen = 0.3 * card_value(game, me, a['cost_card_id'])
        if len(me['hand']) <= 2:
            return -1.0
    t = a.get('target')
    tp = game._player(t) if t is not None else None
    e = enmity(game, me, tp) if tp is not None else 0.0
    others = [o for o in game.alive_players() if o['uid'] != me['uid']]

    if k in ('stagecoach', 'mailbag'):
        return 9.0
    if k in ('bang', 'punch', 'snipe'):
        if tp is None or e < 0.25:
            return -1.0
        if k == 'bang' and e < 0.6 and bangs <= 1 and len(me['hand']) <= hp:
            return -1.0    # 留一張回應決鬥 / 突襲
        s = 5.0 + 4.0 * e + (3.0 if tp['hp'] <= 1 else 0.0)
        if k == 'punch':
            s += 0.8
        if k == 'snipe':
            s -= 1.0
        return s - cost_pen
    if k in ('whiskey', 'moonshine'):
        if t is not None and t != me['uid']:
            return -1.0
        if not hurt:
            return -1.0
        if k == 'moonshine':
            return (6.0 - cost_pen) if mhp - hp >= 2 else -1.0
        if hp <= 1:
            return 9.0
        if hp <= 2 or _n(me, 'whiskey') >= 2 or len(me['hand']) > game._hand_limit(me):
            return 5.0
        return -1.0
    if k == 'campfire':
        net = 0.0
        for o in game.alive_players():
            if o['hp'] < o['max_hp']:
                net += 1.0 if o['uid'] == me['uid'] else -enmity(game, me, o)
        return 4.0 + net if net >= 1.0 else -1.0
    if k == 'market':
        return 3.0
    if k in ('pilfer', 'disarm'):
        if tp is None or e < 0.3:
            return -1.0
        if a.get('target_zone') == 'equip':
            ev = _equip_value(a.get('target_equip_id'))
            if ev < 2.0:
                return -1.0
            return 3.5 + ev * 0.6 + e
        if not tp['hand']:
            return -1.0
        return 4.0 + 2 * e + (0.5 if k == 'pilfer' else 0)
    if k == 'heist':
        return 3.5 + e - cost_pen if tp is not None and e >= 0.3 else -1.0
    if k == 'duel':
        if tp is None or e < 0.5 or (hp <= 1 and bangs < 3):
            return -1.0
        if bangs >= 2 or (bangs >= 1 and len(tp['hand']) <= 1) or not tp['hand']:
            return 3.0 + 2 * e + min(bangs, 3) * 0.8
        return -1.0
    if k in ('barrage', 'raid', 'brawl'):
        net = 0.0
        for o in others:
            eo = enmity(game, me, o)
            net += (1.0 if eo >= 0.3 else 0) - (1.5 if eo <= -0.5 else 0) - (0.3 if o['hp'] == 1 and eo < 0 else 0)
        if k == 'brawl':
            net -= 0.5
        return 3.0 + net - cost_pen if net >= 1.0 else -1.0
    if k == 'jail':
        if tp is None or e < 0.5:
            return -1.0
        return 5.0 + 2 * e
    if k == 'keg':
        return 1.0 if hp >= 5 else -1.0
    if cd.subtype == 'weapon':
        cur = game._find_weapon(me)
        newv, curv = _weapon_value(cid, bangs), _weapon_value(cur, bangs)
        return 6.0 + (newv - curv) if newv > curv + 0.1 else -1.0
    if k == 'cover':
        return 7.0
    if k in ('mustang', 'cellar'):
        return 6.0
    if k in ('scope', 'bipod'):
        return 5.0
    if cd.color == 'green':
        return 4.0
    return -1.0


def _choose_play(game, me: dict, acts: list[Act]) -> Act:
    bangs = _n(me, 'bang')
    rng = game.attack_range(me['uid'])
    bang_targets = [o for o in game.alive_players() if o['uid'] != me['uid']
                    and game.distance(me['uid'], o['uid']) <= rng and enmity(game, me, o) >= 0.25]
    ctx = {'bangs': bangs, 'bang_targets': bang_targets}
    best, best_s = None, 0.0
    for a in acts:
        try:
            s = _score_play(game, me, a, ctx)
        except Exception:
            s = -1.0
        if s > best_s + 1e-9:
            best, best_s = a, s
    if best is not None:
        return best
    return next((a for a in acts if a.get('action') == 'end_play'), acts[0])


# ───────────────────────── 其他等待類型 ─────────────────────────
def _first(acts: list[Act], name: str) -> Optional[Act]:
    return next((a for a in acts if a.get('action') == name), None)


def _pick_dodge(acts: list[Act]) -> Optional[Act]:
    best, best_p = None, 99
    for a in acts:
        if a.get('action') == 'dodge':
            k = _key(a.get('card_id'))
            pr = 0 if k == 'sidestep' else 1 if k == 'dodge' else 3
        elif a.get('action') == 'use_green' and _key(a.get('card_id')) == 'iron_plate':
            pr = 2
        else:
            continue
        if pr < best_p:
            best, best_p = a, pr
    return best


def _judge_good(kind: str, cid: int) -> bool:
    if kind in ('jail', 'cover'):
        return is_heart(cid)
    if kind == 'keg':
        return not is_keg_boom(cid)
    return True


def _decide(game, uid: int, acts: list[Act]) -> Act:
    me = game._player(uid)
    pend = game.pending or {}
    kind = pend.get('kind')
    observe(game)

    if kind == 'choose_char':
        return max(acts, key=lambda a: CHARS_BY_KEY[a['char']].hp)
    if kind == 'play':
        return _choose_play(game, me, acts)
    if pend.get('uid') != uid:
        return acts[0]

    if kind == 'respond_dodge':
        need = int(pend.get('dodges_left', 1) or 1)
        n_d = sum(1 for a in acts if a.get('action') == 'dodge' or
                  (a.get('action') == 'use_green' and _key(a.get('card_id')) == 'iron_plate'))
        if n_d >= need:
            d = _pick_dodge(acts)
            if d:
                return d
        return _first(acts, 'take_hit') or acts[0]
    if kind in ('respond_raid', 'respond_duel'):
        return _first(acts, 'discard_bang') or _first(acts, 'take_hit') or acts[0]
    if kind == 'dying':
        w = _first(acts, 'whiskey')
        if w:
            return w
        c = next((a for a in acts if a.get('action') == 'use_green' and _key(a.get('card_id')) == 'canteen'), None)
        return c or _first(acts, 'give_up') or acts[0]
    if kind == 'daisy_counter':
        src = game._player(pend['source']) if pend.get('source') is not None else None
        c = _first(acts, 'counter')
        if c and src is not None and enmity(game, me, src) >= 0.2:
            return c
        return _first(acts, 'pass') or acts[0]
    if kind == 'discard':
        d = [a for a in acts if a.get('action') == 'discard']
        if d:
            return min(d, key=lambda a: card_value(game, me, a['card_id']))
    if kind == 'market_pick':
        d = [a for a in acts if a.get('action') == 'pick']
        if d:
            return max(d, key=lambda a: card_value(game, me, a['card_id']))
    if kind == 'brawl_pick':
        eqs = [a for a in acts if a.get('target_zone') == 'equip']
        hand = next((a for a in acts if a.get('target_zone') == 'hand'), None)
        if eqs:
            best = max(eqs, key=lambda a: _equip_value(a['target_equip_id']))
            if _equip_value(best['target_equip_id']) >= 3.0 or hand is None:
                return best
        return hand or acts[0]
    if kind == 'mira_scry':
        def sc(a):
            return sum((1.0 if i == 0 else 0.6) * (card_value(game, me, c) - 4.5)
                       for i, c in enumerate(a.get('top', [])))
        return max(acts, key=sc)
    if kind == 'joe_choice':
        return _first(acts, 'draw_normal') or acts[0]
    if kind == 'joe_pick':
        d = [a for a in acts if a.get('action') == 'joe_pick']
        if d:
            return max(d, key=lambda a: card_value(game, me, a['keep_id']))
    if kind == 'owen_give':
        d = [a for a in acts if a.get('action') == 'owen_give']
        if d:
            en = {a['target']: enmity(game, me, game._player(a['target'])) for a in d}
            friend = min(en, key=lambda u: en[u])
            mine = [a for a in d if a['target'] == friend]
            if en[friend] <= -0.6:
                return max(mine, key=lambda a: card_value(game, me, a['card_id']))
            return min(mine, key=lambda a: card_value(game, me, a['card_id']))
    if kind == 'judge_reroll':
        if _judge_good(pend['judge_kind'], pend['card_id']):
            return _first(acts, 'keep') or acts[0]
        return _first(acts, 'reroll') or acts[0]
    if kind == 'judge_horseshoe':
        return _first(acts, 'use_horseshoe') or acts[0]
    if kind == 'horseshoe_pick':
        d = [a for a in acts if a.get('action') == 'pick']
        if d:
            good = [a for a in d if _judge_good(pend['judge_kind'], a['card_id'])]
            return (good or d)[0]
    return next((a for a in acts if a.get('action') != 'use_green'), acts[0])


def choose_action(game, uid: int, acts: list[Act]) -> Act:
    """回傳 acts 裡的一個動作；任何例外都退回安全預設（acts 為空才會 raise）。"""
    if not acts:
        raise ValueError('no legal actions')
    try:
        a = _decide(game, uid, acts)
        if a in acts:
            return a
    except Exception:
        pass
    for name in ('end_play', 'take_hit', 'pass', 'keep', 'skip', 'give_up'):
        a = next((x for x in acts if x.get('action') == name), None)
        if a is not None:
            return a
    return random.choice(acts)
