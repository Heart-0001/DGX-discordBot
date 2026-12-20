"""「荒野槍聲」純邏輯狀態機引擎（支援基本版 + 邊城擴充 + 事件牌堆）。

不 import discord / aiohttp，可注入 random.Random(seed) 達成完全可重現。
所有決策點都是 self.pending，透過單一入口 act(uid, action) 與 timeout() 推進；
所有延續狀態都放在純 dict 的 _stack，支援無損 to_dict() / from_dict()。
"""
from __future__ import annotations

import copy
import random
from typing import Any, Optional

from games.frontier_cards import (
    ALL_CARDS,
    ALL_CHARACTERS,
    CARDS_BY_ID,
    CHARS_BY_KEY,
    CHARACTERS,
    DECK_CARDS,
    EVENTS,
    EVENTS_BY_KEY,
    LAST_DUSK,
    ROLE_COUNTS,
    ROLE_DESC,
    ROLE_EMOJI,
    ROLE_NAMES,
    THREE_PLAYER_ROLES,
    THREE_PLAYER_TARGETS,
    card_label,
    card_to_dict,
    is_heart,
    is_keg_boom,
    is_spade,
)

# 逾時秒數（規則第 8 節 + 第 2 節選角）
TIMEOUT_CHAR = 30
TIMEOUT_PLAY = 90
TIMEOUT_RESPOND = 20
LOG_MAX = 40
PLAY_ACTIONS = frozenset({'play_card', 'dodge', 'discard_bang', 'whiskey', 'counter', 'use_green'})

# 非武器裝備（不可同名重複；含擴充綠色牌與新藍色牌）
UNIQUE_EQUIPS = frozenset({
    'cover', 'scope', 'mustang', 'jail', 'keg',
    'cellar', 'bipod',
    'spare_mag', 'boot_knife', 'iron_plate', 'canteen',
    'pigeon', 'horseshoe', 'lasso', 'smoke_bomb',
})

DRINK_KEYS = frozenset({'whiskey', 'moonshine', 'canteen'})
DODGE_BROWN_KEYS = frozenset({'dodge', 'sidestep'})
EVENT_DRAW_COUNT = 12


class FrontierError(Exception):
    """不合法的玩家操作或狀態錯誤。"""


def _state_to_json(state: Any) -> Any:
    if isinstance(state, tuple):
        return [_state_to_json(x) for x in state]
    return state


def _json_to_rng_state(raw: list[Any]) -> tuple[int, tuple[int, ...], Optional[float]]:
    return (int(raw[0]), tuple(int(x) for x in raw[1]), raw[2])


def _to_int(val: Any) -> Optional[int]:
    if val is None:
        return None
    if isinstance(val, bool):
        raise FrontierError('無效的數字格式')
    if isinstance(val, int):
        if 0 <= val < 10**20:
            return val
        raise FrontierError('無效的數字格式')
    if isinstance(val, str):
        s = val.strip()
        if 0 < len(s) < 20 and s.isascii() and s.isdigit():
            try:
                return int(s)
            except ValueError:
                pass
        raise FrontierError('無效的數字格式')
    raise FrontierError('無效的數字格式')


def _pending_timeout(kind: str) -> int:
    if kind == 'choose_char':
        return TIMEOUT_CHAR
    if kind == 'play':
        return TIMEOUT_PLAY
    return TIMEOUT_RESPOND


class Game:
    def __init__(
        self,
        players: list[tuple[int, str]],
        seed: Optional[int] = None,
        *,
        exp_frontier: bool = False,
        exp_events: bool = False,
        _blank: bool = False,
    ):
        if _blank:
            return
        self.exp_frontier = bool(exp_frontier)
        self.exp_events = bool(exp_events)
        n = len(players)
        if self.exp_frontier:
            if n not in (3, 4, 5, 6, 7, 8):
                raise FrontierError(f'邊城擴充人數必須是 3–8 人（目前 {n} 人）')
        elif n not in (4, 5, 6, 7):
            raise FrontierError(f'人數必須是 4–7 人（目前 {n} 人）')

        uids = [int(u) for u, _ in players]
        if len(set(uids)) != len(uids):
            raise FrontierError('玩家 ID 重複')

        self.seed = seed
        self.rng = random.Random(seed)
        self.phase: str = 'choose_char'      # choose_char | playing | gameover
        self.step_seq: int = 1
        self.round_no: int = 1
        self.winner: Optional[str] = None    # 'law' | 'outlaw' | 'renegade' | 'solo' | None
        self.winner_uids: list[int] = []
        self.logs: list[str] = []
        self.last_play: Optional[dict[str, Any]] = None
        self.last_judge: Optional[dict[str, Any]] = None

        self.is_three_player = self.exp_frontier and n == 3

        # 洗座位與身分
        order = [(int(u), str(n_)) for u, n_ in players]
        self.rng.shuffle(order)

        if self.is_three_player:
            roles = list(THREE_PLAYER_ROLES)
        else:
            s_n, d_n, o_n, r_n = ROLE_COUNTS[n]
            roles = ['sheriff'] * s_n + ['deputy'] * d_n + ['outlaw'] * o_n + ['renegade'] * r_n
        self.rng.shuffle(roles)

        # 角色池
        char_src = ALL_CHARACTERS if self.exp_frontier else CHARACTERS
        char_pool = [c.key for c in char_src]
        self.rng.shuffle(char_pool)

        self.players: list[dict[str, Any]] = []
        self.char_choices: dict[str, list[str]] = {}
        starter_idx = 0
        for i, ((uid, name), role) in enumerate(zip(order, roles)):
            if (self.is_three_player and role == 'deputy') or (not self.is_three_player and role == 'sheriff'):
                starter_idx = i
            self.players.append({
                'uid': uid,
                'name': name,
                'seat': i,
                'role': role,
                'role_revealed': self.is_three_player or (role == 'sheriff'),
                'char': None,
                'hp': 0,
                'max_hp': 0,
                'alive': True,
                'hand': [],
                'equips': [],           # list[int] (card_id): 藍/綠裝備與延遲牌
                'new_greens': [],       # list[int]：本回合剛放下的綠牌（下回合起可用）
                'smoke_active': False,  # 煙霧彈：至自己下回合開始前，別人看自己 +2
                'peeked_roles': [],     # list[int]：偵探諾拉已偷看身分的玩家 uid
                'auto_dodge': False,
            })
            self.char_choices[str(uid)] = [char_pool[i * 2], char_pool[i * 2 + 1]]

        # 洗牌堆
        card_src = ALL_CARDS if self.exp_frontier else DECK_CARDS
        self.deck: list[int] = [c.id for c in card_src]
        self.rng.shuffle(self.deck)
        self.discard: list[int] = []

        # 事件牌堆
        self.event_deck: list[str] = []
        self.active_event: Optional[str] = None
        self.event_flip_seq: int = 0
        self.last_event_round: int = 1
        if self.exp_events:
            ev_keys = [e.key for e in EVENTS]
            picked = self.rng.sample(ev_keys, min(EVENT_DRAW_COUNT, len(ev_keys)))
            # pop() 從尾端取 → LAST_DUSK 固定放在 index 0（最底）
            self.event_deck = [LAST_DUSK.key] + picked

        # 回合狀態
        self.turn_idx: int = starter_idx
        self.event_anchor_uid: int = self.players[starter_idx]['uid']
        self.bang_used_turn: int = 0
        self.extra_bang_quota: int = 0
        self.cards_played_turn: int = 0
        self.lena_used_turn: bool = False       # 向後相容（代表本回合主動角色能力已用）
        self.daisy_used_turn: list[int] = []
        self.turn_skipped: bool = False
        self._stack: list[dict[str, Any]] = []
        self.pending: Optional[dict[str, Any]] = {
            'kind': 'choose_char',
            'uids': [p['uid'] for p in self.players],
            'timeout_sec': TIMEOUT_CHAR,
        }

        starter = self.players[starter_idx]
        if self.is_three_player:
            self._log(f'牌局開始（3 人邊城混戰），身分全部公開，由副警長 {starter["name"]} 先手！請選擇角色。')
        else:
            tags = []
            if self.exp_frontier:
                tags.append('邊城擴充')
            if self.exp_events:
                tags.append('事件牌堆')
            tag_str = f'｜{"、".join(tags)}' if tags else ''
            self._log(f'牌局開始（{n} 人{tag_str}），{starter["name"]} 是警長，請各位選擇角色。')

    # ── 序列化 ──
    def to_dict(self) -> dict[str, Any]:
        return {
            'seed': self.seed,
            'rng_state': _state_to_json(self.rng.getstate()),
            'exp_frontier': self.exp_frontier,
            'exp_events': self.exp_events,
            'is_three_player': self.is_three_player,
            'phase': self.phase,
            'step_seq': self.step_seq,
            'round_no': self.round_no,
            'winner': self.winner,
            'winner_uids': list(self.winner_uids),
            'logs': list(self.logs),
            'last_play': copy.deepcopy(self.last_play),
            'last_judge': copy.deepcopy(self.last_judge),
            'players': copy.deepcopy(self.players),
            'char_choices': copy.deepcopy(self.char_choices),
            'deck': list(self.deck),
            'discard': list(self.discard),
            'event_deck': list(self.event_deck),
            'active_event': self.active_event,
            'event_flip_seq': self.event_flip_seq,
            'last_event_round': self.last_event_round,
            'event_anchor_uid': self.event_anchor_uid,
            'turn_idx': self.turn_idx,
            'bang_used_turn': self.bang_used_turn,
            'extra_bang_quota': self.extra_bang_quota,
            'cards_played_turn': self.cards_played_turn,
            'lena_used_turn': self.lena_used_turn,
            'daisy_used_turn': list(self.daisy_used_turn),
            'turn_skipped': self.turn_skipped,
            'stack': copy.deepcopy(self._stack),
            'pending': copy.deepcopy(self.pending),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'Game':
        g = cls([], _blank=True)
        g.seed = data.get('seed')
        g.rng = random.Random()
        g.rng.setstate(_json_to_rng_state(data['rng_state']))
        g.exp_frontier = bool(data.get('exp_frontier', False))
        g.exp_events = bool(data.get('exp_events', False))
        g.is_three_player = bool(data.get('is_three_player', False))
        g.phase = data['phase']
        g.step_seq = int(data['step_seq'])
        g.round_no = int(data.get('round_no', 1))
        g.winner = data.get('winner')
        g.winner_uids = [int(x) for x in data.get('winner_uids', [])]
        g.logs = list(data.get('logs', []))
        g.last_play = data.get('last_play') if isinstance(data.get('last_play'), dict) else None
        g.last_judge = data.get('last_judge') if isinstance(data.get('last_judge'), dict) else None
        g.players = copy.deepcopy(data['players'])
        for p in g.players:
            p.setdefault('new_greens', [])
            p.setdefault('smoke_active', False)
            p.setdefault('peeked_roles', [])
        g.char_choices = copy.deepcopy(data.get('char_choices', {}))
        g.deck = [int(x) for x in data['deck']]
        g.discard = [int(x) for x in data['discard']]
        g.event_deck = list(data.get('event_deck', []))
        g.active_event = data.get('active_event')
        g.event_flip_seq = int(data.get('event_flip_seq', 0))
        g.last_event_round = int(data.get('last_event_round', 1))
        g.turn_idx = int(data['turn_idx'])
        g.event_anchor_uid = int(data.get('event_anchor_uid', g.players[g.turn_idx]['uid']))
        g.bang_used_turn = int(data.get('bang_used_turn', 0))
        g.extra_bang_quota = int(data.get('extra_bang_quota', 0))
        g.cards_played_turn = int(data.get('cards_played_turn', 0))
        g.lena_used_turn = bool(data.get('lena_used_turn', False))
        g.daisy_used_turn = [int(x) for x in data.get('daisy_used_turn', [])]
        g.turn_skipped = bool(data.get('turn_skipped', False))
        g._stack = copy.deepcopy(data.get('stack', []))
        g.pending = copy.deepcopy(data.get('pending'))
        return g

    # ── 事件與角色掛勾查詢 ──
    def _event_hook(self, key: str, default: Any = None) -> Any:
        if not self.active_event:
            return default
        ev = EVENTS_BY_KEY.get(self.active_event)
        if not ev:
            return default
        return ev.hooks.get(key, default)

    def _turn_dir(self) -> int:
        return int(self._event_hook('turn_direction', 1) or 1)

    def _player(self, uid: int) -> dict[str, Any]:
        for p in self.players:
            if p['uid'] == uid:
                return p
        raise FrontierError('找不到這名玩家')

    def _has_player(self, uid: int) -> bool:
        return any(p['uid'] == uid for p in self.players)

    @property
    def current_player(self) -> dict[str, Any]:
        return self.players[self.turn_idx]

    @property
    def current_uid(self) -> int:
        return self.players[self.turn_idx]['uid']

    def alive_players(self) -> list[dict[str, Any]]:
        return [p for p in self.players if p['alive']]

    def alive_count(self) -> int:
        return sum(1 for p in self.players if p['alive'])

    def _get_hook(self, p: dict[str, Any], hook: str, default: Any = None) -> Any:
        key = p.get('char')
        if not key:
            return default
        ch = CHARS_BY_KEY.get(key)
        if not ch:
            return default
        return ch.hooks.get(hook, default)

    def _has_hook(self, p: dict[str, Any], hook: str) -> bool:
        return self._get_hook(p, hook, None) is not None

    def _equip_active(self, p: dict[str, Any], cid: int) -> bool:
        cd = CARDS_BY_ID[cid]
        if cd.color == 'blue' and cd.subtype != 'weapon' and self._event_hook('disable_blue_non_weapon'):
            return False
        return True

    def _find_equip(self, p: dict[str, Any], key: str, *, active_only: bool = False) -> Optional[int]:
        for cid in p['equips']:
            if CARDS_BY_ID[cid].key == key:
                if active_only and not self._equip_active(p, cid):
                    continue
                return cid
        return None

    def _find_weapon(self, p: dict[str, Any]) -> Optional[int]:
        for cid in p['equips']:
            if CARDS_BY_ID[cid].subtype == 'weapon':
                return cid
        return None

    def _has_equip(self, p: dict[str, Any], key: str, *, active_only: bool = False) -> bool:
        return self._find_equip(p, key, active_only=active_only) is not None

    def _is_green_ready(self, p: dict[str, Any], cid: int) -> bool:
        if cid not in p['equips'] or CARDS_BY_ID[cid].color != 'green':
            return False
        if bool(self._get_hook(p, 'green_ready_immediately', False)):
            return True
        return cid not in p.get('new_greens', [])

    def _ready_greens(self, p: dict[str, Any], keys: Optional[set[str]] = None) -> list[int]:
        instant_ready = bool(self._get_hook(p, 'green_ready_immediately', False))
        new_g = p.get('new_greens', [])
        out = []
        for cid in p['equips']:
            cd = CARDS_BY_ID[cid]
            if cd.color == 'green' and (instant_ready or cid not in new_g):
                if keys is None or cd.key in keys:
                    out.append(cid)
        return out

    def _remove_equip(self, p: dict[str, Any], cid: int):
        if cid in p['equips']:
            p['equips'].remove(cid)
        if cid in p.get('new_greens', []):
            p['new_greens'].remove(cid)

    def _hand_limit(self, p: dict[str, Any]) -> int:
        bonus = int(self._get_hook(p, 'hand_limit_bonus', 0) or 0)
        ev_mod = int(self._event_hook('hand_limit_mod', 0) or 0)
        return max(0, p['hp'] + bonus + ev_mod)

    def _bang_unlimited(self, p: dict[str, Any]) -> bool:
        return self._has_equip(p, 'repeater') or bool(self._event_hook('bang_unlimited', False))

    def _bang_quota(self, p: dict[str, Any]) -> int:
        return 1 + self.extra_bang_quota

    def _max_plays_turn(self) -> Optional[int]:
        val = self._event_hook('max_plays_turn')
        return int(val) if val is not None else None

    def _drinks_disabled(self) -> bool:
        return bool(self._event_hook('disable_drinks', False))

    def _free_cost(self, p: dict[str, Any]) -> bool:
        return bool(self._get_hook(p, 'free_cost', False))

    def _dodge_brown_ids(self, p: dict[str, Any]) -> list[int]:
        allow_blue = bool(self._get_hook(p, 'blue_as_dodge', False))
        out = []
        for cid in p['hand']:
            cd = CARDS_BY_ID[cid]
            if cd.key in DODGE_BROWN_KEYS or (allow_blue and cd.color == 'blue'):
                out.append(cid)
        return out

    def _dodge_card_ids(self, p: dict[str, Any]) -> list[int]:
        # 回傳所有可用來閃身的牌（手牌 + 已就緒的舊鐵板）
        return self._dodge_brown_ids(p) + self._ready_greens(p, {'iron_plate'})

    def _bang_card_ids(self, p: dict[str, Any]) -> list[int]:
        return [cid for cid in p['hand'] if CARDS_BY_ID[cid].key == 'bang']

    def _whiskey_card_ids(self, p: dict[str, Any]) -> list[int]:
        if self._drinks_disabled():
            return []
        return [cid for cid in p['hand'] if CARDS_BY_ID[cid].key == 'whiskey']

    def _alive_from(self, start_uid: int, *, include_start: bool = False, direction: Optional[int] = None) -> list[dict[str, Any]]:
        n = len(self.players)
        step = direction if direction is not None else 1
        start_idx = self._player(start_uid)['seat']
        res = []
        for offset in range(0 if include_start else 1, n):
            p = self.players[(start_idx + offset * step) % n]
            if p['alive']:
                res.append(p)
        return res

    def _clockwise_alive_from(self, start_uid: int, *, include_start: bool = False) -> list[dict[str, Any]]:
        return self._alive_from(start_uid, include_start=include_start, direction=1)

    def _next_alive_idx(self, idx: int) -> int:
        n = len(self.players)
        step = self._turn_dir()
        for offset in range(1, n + 1):
            j = (idx + offset * step) % n
            if self.players[j]['alive']:
                return j
        return idx

    # ── 距離與射程 ──
    def distance(self, from_uid: int, to_uid: int) -> int:
        if from_uid == to_uid:
            return 0
        fp = self._player(from_uid)
        tp = self._player(to_uid)
        alive = self.alive_players()
        if not fp['alive'] or not tp['alive'] or len(alive) <= 1:
            return 99
        fi = next(i for i, p in enumerate(alive) if p['uid'] == from_uid)
        ti = next(i for i, p in enumerate(alive) if p['uid'] == to_uid)
        raw = min((ti - fi) % len(alive), (fi - ti) % len(alive))
        if self._has_equip(tp, 'mustang', active_only=True):
            raw += 1
        if self._has_equip(tp, 'cellar', active_only=True):
            raw += 1
        if tp.get('smoke_active'):
            raw += 2
        if self._has_equip(fp, 'scope', active_only=True):
            raw -= 1
        if self._has_equip(fp, 'bipod', active_only=True):
            raw -= 1
        raw += int(self._event_hook('distance_mod', 0) or 0)
        return max(1, raw)

    def attack_range(self, uid: int) -> int:
        p = self._player(uid)
        wid = self._find_weapon(p)
        if wid is None:
            return 1
        base = CARDS_BY_ID[wid].range or 1
        bonus = int(self._get_hook(p, 'weapon_range_bonus', 0) or 0)
        return base + bonus

    def _max_target_dist(self) -> Optional[int]:
        val = self._event_hook('max_target_dist')
        return int(val) if val is not None else None

    def _check_fog_dist(self, actor_uid: int, target_uid: int):
        limit = self._max_target_dist()
        if limit is not None:
            dist = self.distance(actor_uid, target_uid)
            if dist > limit:
                raise FrontierError(f'大霧籠罩，不能指定距離大於 {limit} 的目標（目前距離 {dist}）')

    # ── 日誌、抽牌與棄牌堆 ──
    def _log(self, msg: str):
        self.logs.append(msg)
        if len(self.logs) > LOG_MAX:
            self.logs = self.logs[-LOG_MAX:]

    def _set_pending(self, pend: Optional[dict[str, Any]]):
        if pend is not None and 'timeout_sec' not in pend:
            pend['timeout_sec'] = _pending_timeout(pend['kind'])
        self.pending = pend
        self.step_seq += 1

    def _reshuffle_discard(self):
        if not self.discard:
            return
        self.deck.extend(self.discard)
        self.discard.clear()
        self.rng.shuffle(self.deck)
        self._log('牌堆抽完，將棄牌堆重新洗成新牌堆。')

    def _pop_deck(self) -> Optional[int]:
        if not self.deck:
            self._reshuffle_discard()
        if not self.deck:
            return None
        return self.deck.pop()

    def _draw(self, p: dict[str, Any], n: int) -> list[int]:
        got = []
        for _ in range(n):
            cid = self._pop_deck()
            if cid is None:
                break
            p['hand'].append(cid)
            got.append(cid)
        return got

    def _discard_card(self, cid: int):
        self.discard.append(cid)

    def _remove_hand(self, p: dict[str, Any], cid: int) -> int:
        if cid not in p['hand']:
            raise FrontierError('你的手牌裡沒有這張牌')
        p['hand'].remove(cid)
        return cid

    def _heal(self, p: dict[str, Any], amount: int = 1) -> int:
        if not p['alive'] or amount <= 0:
            return 0
        before = p['hp']
        p['hp'] = min(p['max_hp'], p['hp'] + amount)
        return p['hp'] - before

    def _trigger_any_drink(self, drinker: dict[str, Any], card_name: str):
        for p in self.alive_players():
            if self._get_hook(p, 'on_any_drink') == 'draw_1':
                drawn = self._draw(p, 1)
                if drawn:
                    self._log(f'{p["name"]}（{CHARS_BY_KEY[p["char"]].name}）因 {drinker["name"]} 打出「{card_name}」抽 1 張。')

    def _trigger_equip_lost(self, owner: dict[str, Any]):
        if owner['alive'] and self._get_hook(owner, 'on_equip_lost') == 'draw_1':
            drawn = self._draw(owner, 1)
            if drawn:
                self._log(f'{owner["name"]}（{CHARS_BY_KEY[owner["char"]].name}）裝備被移除，抽 1 張。')

    def set_auto_dodge(self, uid: int, enabled: bool) -> bool:
        p = self._player(uid)
        p['auto_dodge'] = bool(enabled)
        return p['auto_dodge']

    # ── 勝負與死亡 ──
    def _three_player_target_of(self, p: dict[str, Any]) -> Optional[dict[str, Any]]:
        if not self.is_three_player:
            return None
        target_role = THREE_PLAYER_TARGETS.get(p['role'])
        return next((o for o in self.players if o['role'] == target_role), None)

    def _check_win(self, *, victim: Optional[dict[str, Any]] = None, source_uid: Optional[int] = None) -> bool:
        if self.winner:
            return True
        alive = self.alive_players()

        if self.is_three_player:
            # 3 人局：親手殺死自己的指定目標立刻獲勝；否則目標已死後成為最後存活者獲勝
            if victim is not None and source_uid is not None and source_uid != victim['uid']:
                killer = self._player(source_uid)
                if killer['alive'] and THREE_PLAYER_TARGETS.get(killer['role']) == victim['role']:
                    self.winner = killer['role']
                    self.winner_uids = [killer['uid']]
                    self._log(f'🏆 {killer["name"]}（{ROLE_NAMES[killer["role"]]}）親手擊殺目標 {victim["name"]}，獲得勝利！')
            if not self.winner and len(alive) == 1:
                champ = alive[0]
                self.winner = champ['role']
                self.winner_uids = [champ['uid']]
                self._log(f'🏆 {champ["name"]}（{ROLE_NAMES[champ["role"]]}）成為最後存活者，獲得勝利！')
            if not self.winner and len(alive) == 0:
                self.winner = 'draw'
                self.winner_uids = []
                self._log('🏆 三人同時陣亡，本局平手！')
        else:
            sheriff_alive = any(p['role'] == 'sheriff' for p in alive)
            if not sheriff_alive:
                alive_renegades = [p for p in alive if p['role'] == 'renegade']
                if len(alive) == 1 and len(alive_renegades) == 1:
                    self.winner = 'renegade'
                    # 8 人局兩名叛徒彼此敵對，只有唯一存活的那位叛徒算贏
                    self.winner_uids = [alive_renegades[0]['uid']]
                    self._log(f'🏆 警長陣亡，場上只剩叛徒 {alive_renegades[0]["name"]} 存活——叛徒獲勝！')
                else:
                    self.winner = 'outlaw'
                    self.winner_uids = [p['uid'] for p in self.players if p['role'] == 'outlaw']
                    self._log('🏆 警長陣亡——歹徒陣營獲勝！')
            elif not any(p['role'] in ('outlaw', 'renegade') for p in alive):
                self.winner = 'law'
                self.winner_uids = [p['uid'] for p in self.players if p['role'] in ('sheriff', 'deputy')]
                self._log('🏆 所有歹徒與叛徒都已出局——警長與副警長獲勝！')

        if self.winner:
            for p in self.players:
                p['role_revealed'] = True
            self.phase = 'gameover'
            self._stack.clear()
            self._set_pending(None)
            return True
        return False

    def _kill_player(self, victim: dict[str, Any], source_uid: Optional[int]):
        if not victim['alive']:
            return
        victim['alive'] = False
        victim['hp'] = 0
        victim['role_revealed'] = True
        role_name = ROLE_NAMES[victim['role']]
        for cid in list(victim['hand']):
            self._discard_card(cid)
        victim['hand'].clear()
        for cid in list(victim['equips']):
            self._discard_card(cid)
        victim['equips'].clear()
        victim['new_greens'].clear()
        victim['smoke_active'] = False
        self._log(f'☠️ {victim["name"]} 陣亡了！身分是【{role_name}】。')

        if self._check_win(victim=victim, source_uid=source_uid):
            return

        # 寡婦葛蕾絲：每當有其他玩家死亡，回 1 血
        for pl in self.alive_players():
            if pl['uid'] != victim['uid'] and self._get_hook(pl, 'on_other_death') == 'heal_1':
                healed = self._heal(pl, 1)
                if healed:
                    self._log(f'🥀 {pl["name"]}（{CHARS_BY_KEY[pl["char"]].name}）因 {victim["name"]} 陣亡回復 1 血。')

        # 擊殺獎懲（火藥桶 / 最後的黃昏 source_uid=None 不算任何人）
        if source_uid is not None and source_uid != victim['uid']:
            killer = self._player(source_uid)
            if killer['alive']:
                if not self.is_three_player and victim['role'] == 'outlaw':
                    drawn = self._draw(killer, 3)
                    if drawn:
                        self._log(f'🎁 {killer["name"]} 擊殺歹徒，獎勵抽 {len(drawn)} 張。')
                    else:
                        self._log(f'🎁 {killer["name"]} 擊殺歹徒，但牌堆已空，沒有牌可抽。')
                elif not self.is_three_player and killer['role'] == 'sheriff' and victim['role'] == 'deputy':
                    dropped = len(killer['hand']) + len(killer['equips'])
                    for cid in list(killer['hand']):
                        self._discard_card(cid)
                    killer['hand'].clear()
                    for cid in list(killer['equips']):
                        self._discard_card(cid)
                    killer['equips'].clear()
                    killer['new_greens'].clear()
                    self._log(f'⚠️ 警長 {killer["name"]} 誤殺副警長，棄掉所有手牌與裝備（共 {dropped} 張）！')
                bounty = int(self._event_hook('kill_draw_bonus', 0) or 0)
                if bounty > 0 and killer['alive']:
                    got = self._draw(killer, bounty)
                    if got:
                        self._log(f'📜 懸賞告示：{killer["name"]} 擊殺再抽 {len(got)} 張。')

        # 若事件錨點死亡，移交給下一位活人，確保後續輪次仍可翻事件
        if self.exp_events and victim['uid'] == self.event_anchor_uid:
            nxt = self._next_alive_idx(victim['seat'])
            self.event_anchor_uid = self.players[nxt]['uid']

        # 自己回合中死亡 → 回合立即結束
        if victim['uid'] == self.current_uid:
            self._stack.clear()
            self._begin_next_turn()

    # ── 單一入口：act / timeout ──
    def act(self, uid: int, action: dict[str, Any]) -> None:
        cid = None
        before = None
        p = None
        if isinstance(action, dict) and action.get('action') in PLAY_ACTIONS:
            cid = _to_int(action.get('card_id'))
            uv = _to_int(uid)
            if cid in CARDS_BY_ID and uv is not None and self._has_player(uv):
                p = self._player(uv)
                zone = p['equips'] if action.get('action') == 'use_green' else p['hand']
                before = cid in zone
        self._act_inner(uid, action)
        if p is not None and before:
            zone = p['equips'] if action.get('action') == 'use_green' else p['hand']
            if cid not in zone:
                tuid = _to_int(action.get('target'))
                tp = self._player(tuid) if tuid is not None and self._has_player(tuid) else None
                seq = (self.last_play or {}).get('seq', 0) + 1
                self.last_play = {
                    'card_id': cid, 'by_uid': p['uid'], 'by_name': p['name'],
                    'target_uid': tp['uid'] if tp and tp['uid'] != p['uid'] else None,
                    'target_name': tp['name'] if tp and tp['uid'] != p['uid'] else None,
                    'seq': seq,
                }

    def _act_inner(self, uid: int, action: dict[str, Any]) -> None:
        if not isinstance(action, dict):
            raise FrontierError('動作格式錯誤')
        if self.phase == 'gameover' or self.pending is None:
            raise FrontierError('牌局已經結束')
        uid_val = _to_int(uid)
        if uid_val is None:
            raise FrontierError('無效的玩家 ID')
        uid = uid_val
        if not self._has_player(uid):
            raise FrontierError('你不在這局遊戲裡')

        pend = self.pending
        kind = pend['kind']
        act_name = action.get('action')

        if kind == 'choose_char':
            if uid not in pend['uids']:
                raise FrontierError('你已經選好角色了')
            if act_name != 'choose_char':
                raise FrontierError('現在請先選擇角色')
            key = action.get('char')
            if key not in self.char_choices.get(str(uid), []):
                raise FrontierError('不在你的可選角色裡')
            self._apply_choose_char(uid, key)
            return

        # 隨時可用的綠色牌：水壺 / 煙霧彈（遊戲進行中、活著、已就緒時任何人隨時都能用）
        if act_name == 'use_green':
            cid = _to_int(action.get('card_id'))
            if cid is not None and cid in CARDS_BY_ID and CARDS_BY_ID[cid].key in ('canteen', 'smoke_bomb'):
                p = self._player(uid)
                if not p['alive']:
                    raise FrontierError('你已經陣亡，無法使用裝備')
                cd = CARDS_BY_ID[cid]
                if pend.get('uid') == uid:
                    if kind == 'play':
                        pass  # 交由下面 _act_play 處理（維持出牌階段計時重設）
                    elif kind == 'dying':
                        if cd.key == 'canteen':
                            self._use_green_canteen(p, cid, in_dying=True)
                            self._advance()
                            return
                        raise FrontierError('瀕死時請先自救，無法使用煙霧彈')
                    else:
                        if cd.key == 'canteen':
                            self._use_green_canteen(p, cid, in_dying=False)
                            if kind == 'discard':
                                left = len(p['hand']) - self._hand_limit(p)
                                if left <= 0:
                                    self._set_pending(None)
                                    self._advance()
                                else:
                                    pend['need'] = left
                        else:
                            self._use_green_smoke(p, cid)
                        return
                else:
                    # 非自己操作的時機：不改變 pending、不打斷別人的連鎖、不重設 step_seq
                    if cd.key == 'canteen':
                        self._use_green_canteen(p, cid, in_dying=False)
                    else:
                        self._use_green_smoke(p, cid)
                    return

        if pend.get('uid') != uid:
            raise FrontierError('現在不是你操作的時機')

        if kind == 'judge_reroll':
            self._act_judge_reroll(uid, action)
        elif kind == 'judge_horseshoe':
            self._act_judge_horseshoe(uid, action)
        elif kind == 'horseshoe_pick':
            self._act_horseshoe_pick(uid, action)
        elif kind == 'mira_scry':
            self._act_mira_scry(uid, action)
        elif kind == 'joe_choice':
            self._act_joe_choice(uid, action)
        elif kind == 'joe_pick':
            self._act_joe_pick(uid, action)
        elif kind == 'owen_give':
            self._act_owen_give(uid, action)
        elif kind == 'play':
            self._act_play(uid, action)
        elif kind == 'respond_dodge':
            self._act_respond_dodge(uid, action)
        elif kind == 'respond_raid':
            self._act_respond_raid(uid, action)
        elif kind == 'respond_duel':
            self._act_respond_duel(uid, action)
        elif kind == 'dying':
            self._act_dying(uid, action)
        elif kind == 'daisy_counter':
            self._act_daisy_counter(uid, action)
        elif kind == 'market_pick':
            self._act_market_pick(uid, action)
        elif kind == 'brawl_pick':
            self._act_brawl_pick(uid, action)
        elif kind == 'discard':
            self._act_discard(uid, action)
        else:
            raise FrontierError(f'未知的等待狀態：{kind}')

        self._advance()
        # 出牌階段每個成功動作都重設 90 秒閒置倒數（即使 pending 仍停在 play）
        if kind == 'play' and self.phase == 'playing' and self.pending is not None and self.pending.get('kind') == 'play' and self.pending.get('uid') == uid:
            self.step_seq += 1

    def timeout(self) -> None:
        if self.phase == 'gameover' or self.pending is None:
            return
        pend = self.pending
        kind = pend['kind']

        if kind == 'choose_char':
            uids = list(pend['uids'])
            if not uids:
                self._set_pending(None)
                self._advance()
                return
            for uid in uids:
                first_char = self.char_choices[str(uid)][0]
                self._apply_choose_char(uid, first_char, timed_out=True)
            return

        uid = pend['uid']
        p = self._player(uid)

        if kind == 'judge_reroll':
            self._log(f'⏱️ {p["name"]} 逾時，保留判定結果。')
            self._set_pending(None)
            self._finish_judge(pend['judge_kind'], uid, pend['card_id'], pend['extra'])
        elif kind == 'judge_horseshoe':
            self._log(f'⏱️ {p["name"]} 逾時，不使用幸運馬蹄鐵。')
            self._set_pending(None)
            self._flip_judge_card(pend['judge_kind'], uid, pend['extra'])
        elif kind == 'horseshoe_pick':
            cid = pend['cards'][0]
            self._log(f'⏱️ {p["name"]} 逾時，自動選用 {card_label(cid)}。')
            self._set_pending(None)
            self._after_judge_flipped(pend['judge_kind'], uid, cid, pend['extra'])
        elif kind == 'mira_scry':
            cards = list(pend['cards'])
            for cid in reversed(cards):
                self.deck.append(cid)
            self._log(f'⏱️ {p["name"]} 逾時，原序放回牌堆頂。')
            self._set_pending(None)
        elif kind == 'joe_choice':
            draw_n = 2 + int(self._event_hook('draw_bonus', 0) or 0)
            drawn = self._draw(p, draw_n)
            if drawn:
                self._log(f'⏱️ {p["name"]} 逾時，改為一般抽 {len(drawn)} 張。')
            else:
                self._log(f'⏱️ {p["name"]} 逾時改為一般抽牌，但牌堆已空，沒有牌可抽。')
            self._set_pending(None)
        elif kind == 'joe_pick':
            cards = list(pend['cards'])
            keep_id = cards[0]
            rest = cards[1:]
            p['hand'].append(keep_id)
            for cid in reversed(rest):
                self.deck.append(cid)
            self._log(f'⏱️ {p["name"]} 逾時，拿走 1 張並將其餘放回牌堆頂。')
            self._set_pending(None)
        elif kind == 'owen_give':
            cards = list(pend['cards'])
            give_id = cards[0]
            others = self._clockwise_alive_from(uid)
            if others:
                target = others[0]
                target['hand'].append(give_id)
                for cid in cards[1:]:
                    p['hand'].append(cid)
                self._log(f'⏱️ {p["name"]} 逾時，將 1 張牌交給 {target["name"]}。')
            else:
                p['hand'].extend(cards)
            self._set_pending(None)
        elif kind == 'play':
            self._log(f'⏱️ {p["name"]} 出牌逾時，自動結束出牌階段。')
            self._set_pending(None)
            self._stack.append({'op': 'turn_discard'})
        elif kind == 'respond_dodge':
            self._log(f'⏱️ {p["name"]} 逾時，沒有閃身。')
            self._set_pending(None)
            self._stack.append({'op': 'deal_damage', 'source': pend['source'], 'target': uid,
                                'amount': 1, 'reason': pend['label']})
        elif kind == 'respond_raid':
            self._log(f'⏱️ {p["name"]} 逾時，未能棄掉「開火」。')
            self._set_pending(None)
            self._stack.append({'op': 'deal_damage', 'source': pend['source'], 'target': uid,
                                'amount': 1, 'reason': '馬賊突襲'})
        elif kind == 'respond_duel':
            self._log(f'⏱️ {p["name"]} 逾時，對決敗北。')
            self._set_pending(None)
            self._stack.append({'op': 'deal_damage', 'source': pend['other'], 'target': uid,
                                'amount': 1, 'reason': '對決'})
        elif kind == 'dying':
            self._log(f'⏱️ {p["name"]} 逾時，未能自救。')
            self._set_pending(None)
            self._kill_player(p, pend['source'])
        elif kind == 'daisy_counter':
            self._log(f'⏱️ {p["name"]} 逾時，放棄反擊。')
            self._set_pending(None)
        elif kind == 'market_pick':
            pool = list(pend['pool'])
            if pool:
                pick_id = pool.pop(0)
                p['hand'].append(pick_id)
                self._log(f'⏱️ {p["name"]} 逾時，市集自動拿走 {card_label(pick_id)}。')
            self._set_pending(None)
            if pool and pend['rest']:
                self._stack.append({'op': 'market_next', 'uids': pend['rest'], 'pool': pool})
            elif pool:
                for cid in pool:
                    self._discard_card(cid)
        elif kind == 'brawl_pick':
            target = self._player(pend['target'])
            self._set_pending(None)
            if target['alive']:
                if target['hand']:
                    taken = self.rng.choice(target['hand'])
                    target['hand'].remove(taken)
                    self._discard_card(taken)
                    self._log(f'⏱️ {p["name"]} 逾時，大亂鬥棄掉 {target["name"]} 的 {card_label(taken)}。')
                elif target['equips']:
                    eq_id = target['equips'][0]
                    self._remove_equip(target, eq_id)
                    self._discard_card(eq_id)
                    self._log(f'⏱️ {p["name"]} 逾時，大亂鬥棄掉 {target["name"]} 的 {card_label(eq_id)}。')
                    self._trigger_equip_lost(target)
        elif kind == 'discard':
            need = len(p['hand']) - self._hand_limit(p)
            if need > 0:
                dropped = p['hand'][-need:]
                del p['hand'][-need:]
                for cid in dropped:
                    self._discard_card(cid)
                self._log(f'⏱️ {p["name"]} 棄牌逾時，自動棄掉最後抽到的 {len(dropped)} 張牌。')
            self._set_pending(None)
        else:
            self._set_pending(None)

        self._advance()

    # ── 選角 ──
    def _apply_choose_char(self, uid: int, char_key: str, *, timed_out: bool = False):
        p = self._player(uid)
        p['char'] = char_key
        ch = CHARS_BY_KEY[char_key]
        base_hp = ch.hp + (1 if (not self.is_three_player and p['role'] == 'sheriff') else 0)
        p['hp'] = base_hp
        p['max_hp'] = base_hp
        prefix = '⏱️ ' if timed_out else ''
        self._log(f'{prefix}{p["name"]} 選擇了【{ch.full_name}】（{base_hp} 血）。')

        remaining = [u for u in self.pending['uids'] if u != uid]
        if remaining:
            # 選角階段共用同一個截止時間，不因其他玩家先選好而重設 step_seq / deadline
            self.pending = {'kind': 'choose_char', 'uids': remaining, 'timeout_sec': TIMEOUT_CHAR}
            return

        # 全員選角完成 → 發起始手牌，開始先手回合
        for pl in self.players:
            self._draw(pl, pl['hp'])
        self.phase = 'playing'
        first_role = '副警長' if self.is_three_player else '警長'
        self._log(f'全員發牌完成，由{first_role} {self.current_player["name"]} 開始第 1 回合！')
        self._set_pending(None)
        self._stack.append({'op': 'start_turn'})
        self._advance()

    # ── 主狀態機推進迴圈 ──
    def _advance(self):
        guard = 0
        while self.pending is None and self.phase == 'playing' and self._stack:
            guard += 1
            if guard > 500:
                raise RuntimeError('荒野槍聲狀態機迴圈次數異常')
            frame = self._stack.pop()
            op = frame['op']
            if op == 'start_turn':
                self._op_start_turn()
            elif op == 'turn_after_event':
                self._op_turn_after_event()
            elif op == 'turn_after_keg':
                self._op_turn_after_keg()
            elif op == 'turn_after_jail':
                self._op_turn_after_jail()
            elif op == 'turn_before_draw':
                self._op_turn_before_draw()
            elif op == 'turn_draw':
                self._op_turn_draw()
            elif op == 'turn_play':
                self._op_turn_play()
            elif op == 'turn_discard':
                self._op_turn_discard()
            elif op == 'turn_end':
                self._op_turn_end()
            elif op == 'resolve_attack':
                self._op_resolve_attack(frame)
            elif op == 'after_cover':
                self._op_after_cover(frame)
            elif op == 'deal_damage':
                self._op_deal_damage(frame)
            elif op == 'after_damage':
                self._op_after_damage(frame)
            elif op == 'barrage_next':
                self._op_barrage_next(frame)
            elif op == 'raid_next':
                self._op_raid_next(frame)
            elif op == 'brawl_next':
                self._op_brawl_next(frame)
            elif op == 'duel_step':
                self._op_duel_step(frame)
            elif op == 'market_next':
                self._op_market_next(frame)
            else:
                raise RuntimeError(f'未知的堆疊操作：{op}')

    def _begin_next_turn(self):
        if self.winner:
            return
        prev_idx = self.turn_idx
        nxt_idx = self._next_alive_idx(prev_idx)
        direction = self._turn_dir()
        if (direction >= 0 and nxt_idx <= prev_idx) or (direction < 0 and nxt_idx >= prev_idx):
            self.round_no += 1
        self.turn_idx = nxt_idx
        self._stack.append({'op': 'start_turn'})

    def _flip_next_event(self):
        if not self.exp_events or self.active_event == LAST_DUSK.key:
            return
        if not self.event_deck:
            return
        ev_key = self.event_deck.pop()
        self.active_event = ev_key
        self.event_flip_seq += 1
        ev = EVENTS_BY_KEY[ev_key]
        self._log(f'📣 事件翻開：{ev.emoji}【{ev.name}】——{ev.desc}')
        draw_n = int(ev.hooks.get('on_flip_all_draw', 0) or 0)
        if draw_n > 0:
            total_drawn = 0
            for pl in self._clockwise_alive_from(self.current_uid, include_start=True):
                total_drawn += len(self._draw(pl, draw_n))
            if total_drawn > 0:
                self._log(f'🛞 補給車：所有存活玩家各抽 {draw_n} 張！')
            else:
                self._log('🛞 補給車：牌堆已空，沒有牌可抽。')

    def _op_start_turn(self):
        p = self.current_player
        if not p['alive']:
            self._begin_next_turn()
            return
        self.bang_used_turn = 0
        self.extra_bang_quota = 0
        self.cards_played_turn = 0
        self.lena_used_turn = False
        self.daisy_used_turn = []
        self.turn_skipped = False
        # 進入自己新回合：原本場上的綠牌解鎖可用，煙霧彈效果結束
        p['new_greens'] = []
        p['smoke_active'] = False

        # 第 2 輪起，輪到錨點玩家（警長／3人局副警長）回合開始時翻一張事件
        if self.exp_events and self.round_no >= 2 and p['uid'] == self.event_anchor_uid and self.round_no > self.last_event_round:
            self.last_event_round = self.round_no
            self._flip_next_event()

        self._log(f'── 輪到 {p["name"]} 的回合（第 {self.round_no} 輪）──')

        self._stack.append({'op': 'turn_after_event'})
        ev_hp = int(self._event_hook('turn_start_hp', 0) or 0)
        if ev_hp > 0:
            healed = self._heal(p, ev_hp)
            if healed:
                self._log(f'🎆 狂歡夜：{p["name"]} 回合開始回復 {healed} 血。')
        elif ev_hp < 0:
            ev = EVENTS_BY_KEY[self.active_event]
            self._stack.append({'op': 'deal_damage', 'source': None, 'target': p['uid'],
                                'amount': abs(ev_hp), 'reason': ev.name})

    def _op_turn_after_event(self):
        p = self.current_player
        if not p['alive']:
            return
        # 先火藥桶，再牢房（夜襲期間藍色裝備失效）
        self._stack.append({'op': 'turn_after_keg'})
        if self._has_equip(p, 'keg', active_only=True):
            self._start_judge('keg', p['uid'], {})

    def _op_turn_after_keg(self):
        p = self.current_player
        if not p['alive']:
            return
        self._stack.append({'op': 'turn_after_jail'})
        if self._has_equip(p, 'jail', active_only=True):
            self._start_judge('jail', p['uid'], {})

    def _op_turn_after_jail(self):
        p = self.current_player
        if not p['alive']:
            return
        if self.turn_skipped:
            self._begin_next_turn()
            return
        self._stack.append({'op': 'turn_before_draw'})
        scry_n = int(self._get_hook(p, 'on_turn_before_draw_scry', 0) or 0)
        if scry_n > 0:
            cards = []
            for _ in range(scry_n):
                cid = self._pop_deck()
                if cid is not None:
                    cards.append(cid)
            if cards:
                self._log(f'🔮 {p["name"]}（{CHARS_BY_KEY[p["char"]].name}）查看牌堆頂 {len(cards)} 張。')
                self._set_pending({'kind': 'mira_scry', 'uid': p['uid'], 'cards': cards})

    def _op_turn_before_draw(self):
        p = self.current_player
        if not p['alive']:
            return
        # 小安：判定後、抽牌前若手牌 < 2 補到 2
        if self._get_hook(p, 'on_turn_before_draw') == 'refill_to_2' and len(p['hand']) < 2:
            need = 2 - len(p['hand'])
            got = self._draw(p, need)
            if got:
                self._log(f'{p["name"]}（{CHARS_BY_KEY[p["char"]].name}）手牌不足 2 張，補抽 {len(got)} 張。')
        self._stack.append({'op': 'turn_draw'})

    def _op_turn_draw(self):
        p = self.current_player
        if not p['alive']:
            return
        self._stack.append({'op': 'turn_play'})
        bonus = int(self._event_hook('draw_bonus', 0) or 0)
        mode = self._get_hook(p, 'draw_phase')
        if mode == 'peek3_keep1_order2':
            self._set_pending({'kind': 'joe_choice', 'uid': p['uid']})
        elif mode == 'draw3_give1':
            total = 3 + bonus
            cards = []
            for _ in range(total):
                cid = self._pop_deck()
                if cid is not None:
                    cards.append(cid)
            others = self._clockwise_alive_from(p['uid'])
            if len(cards) <= 1 or not others:
                p['hand'].extend(cards)
                if cards:
                    self._log(f'{p["name"]} 抽了 {len(cards)} 張牌。')
                else:
                    self._log(f'{p["name"]}：牌堆已空，沒有牌可抽。')
            else:
                self._log(f'{p["name"]}（{CHARS_BY_KEY[p["char"]].name}）抽 {len(cards)} 張，請選擇 1 張面朝下交給其他玩家。')
                self._set_pending({'kind': 'owen_give', 'uid': p['uid'], 'cards': cards})
        else:
            drawn = self._draw(p, 2 + bonus)
            if drawn:
                self._log(f'{p["name"]} 抽了 {len(drawn)} 張牌。')
            else:
                self._log(f'{p["name"]}：牌堆已空，沒有牌可抽。')

    def _op_turn_play(self):
        p = self.current_player
        if not p['alive']:
            return
        self._set_pending({'kind': 'play', 'uid': p['uid']})

    def _op_turn_discard(self):
        p = self.current_player
        if not p['alive']:
            return
        self._stack.append({'op': 'turn_end'})
        excess = len(p['hand']) - self._hand_limit(p)
        if excess > 0:
            self._set_pending({'kind': 'discard', 'uid': p['uid'], 'need': excess})

    def _op_turn_end(self):
        p = self.current_player
        if not p['alive']:
            return
        if self._get_hook(p, 'on_turn_end') == 'heal_if_no_bang' and self.bang_used_turn == 0:
            healed = self._heal(p, 1)
            if healed:
                self._log(f'🩺 {p["name"]}（{CHARS_BY_KEY[p["char"]].name}）本回合未開火，回復 1 血。')
        self._begin_next_turn()

    # ── 判定系統（支援幸運馬蹄鐵 2 選 1 + 伊莉絲黑桃重判一次） ──
    def _start_judge(self, judge_kind: str, uid: int, extra: dict[str, Any]):
        p = self._player(uid)
        horseshoes = self._ready_greens(p, {'horseshoe'})
        if horseshoes:
            self._set_pending({
                'kind': 'judge_horseshoe',
                'uid': uid,
                'judge_kind': judge_kind,
                'card_id': horseshoes[0],
                'extra': extra,
            })
            return
        self._flip_judge_card(judge_kind, uid, extra)

    def _act_judge_horseshoe(self, uid: int, action: dict[str, Any]):
        pend = self.pending
        act_name = action.get('action')
        p = self._player(uid)
        if act_name == 'skip':
            self._set_pending(None)
            self._flip_judge_card(pend['judge_kind'], uid, pend['extra'])
            return
        if act_name == 'use_horseshoe':
            hs_id = pend['card_id']
            if not self._is_green_ready(p, hs_id):
                raise FrontierError('幸運馬蹄鐵目前不能使用')
            self._remove_equip(p, hs_id)
            self._discard_card(hs_id)
            cards = []
            for _ in range(2):
                c = self._pop_deck()
                if c is not None:
                    self._discard_card(c)
                    cards.append(c)
            if not cards:
                self._set_pending(None)
                return
            if len(cards) == 1:
                self._log(f'🧲 {p["name"]} 啟用幸運馬蹄鐵，翻出 {card_label(cards[0])}。')
                self._set_pending(None)
                self._after_judge_flipped(pend['judge_kind'], uid, cards[0], pend['extra'])
                return
            self._log(f'🧲 {p["name"]} 啟用幸運馬蹄鐵，翻出 2 張判定牌請擇一！')
            self._set_pending({
                'kind': 'horseshoe_pick',
                'uid': uid,
                'judge_kind': pend['judge_kind'],
                'cards': cards,
                'extra': pend['extra'],
            })
            return
        raise FrontierError('請選擇是否使用幸運馬蹄鐵')

    def _act_horseshoe_pick(self, uid: int, action: dict[str, Any]):
        if action.get('action') != 'pick':
            raise FrontierError('請從 2 張判定牌中選 1 張')
        pend = self.pending
        cid = _to_int(action.get('card_id'))
        if cid not in pend['cards']:
            raise FrontierError('選擇的判定牌不在候選裡')
        p = self._player(uid)
        self._log(f'🧲 {p["name"]} 選擇了 {card_label(cid)} 作為判定結果。')
        self._set_pending(None)
        self._after_judge_flipped(pend['judge_kind'], uid, cid, pend['extra'])

    def _flip_judge_card(self, judge_kind: str, uid: int, extra: dict[str, Any]):
        p = self._player(uid)
        cid = self._pop_deck()
        if cid is None:
            return
        self._discard_card(cid)
        label_map = {'keg': '火藥桶', 'jail': '牢房', 'cover': '掩體'}
        self._log(f'🎲 {p["name"]} 進行{label_map.get(judge_kind, "")}判定：翻出 {card_label(cid)}。')
        self._after_judge_flipped(judge_kind, uid, cid, extra)

    def _after_judge_flipped(self, judge_kind: str, uid: int, cid: int, extra: dict[str, Any]):
        p = self._player(uid)
        if is_spade(cid) and self._get_hook(p, 'on_judge_spade') == 'reroll_once':
            self._set_pending({
                'kind': 'judge_reroll',
                'uid': uid,
                'judge_kind': judge_kind,
                'card_id': cid,
                'extra': extra,
            })
            return
        self._finish_judge(judge_kind, uid, cid, extra)

    def _record_judge(self, judge_kind: str, p: dict[str, Any], cid: int, ok: bool, text: str):
        self.last_judge = {
            'seq': (self.last_judge or {}).get('seq', 0) + 1,
            'uid': p['uid'], 'name': p['name'], 'kind': judge_kind,
            'card_id': cid, 'ok': ok, 'text': text,
        }

    def _finish_judge(self, judge_kind: str, uid: int, cid: int, extra: dict[str, Any]):
        p = self._player(uid)
        if judge_kind == 'keg':
            if self._find_equip(p, 'keg') is not None:
                if is_keg_boom(cid):
                    self._record_judge('keg', p, cid, False, '火藥桶爆炸！扣 3 血')
                else:
                    self._record_judge('keg', p, cid, True, '火藥桶沒爆，傳給下一位')
        elif judge_kind == 'jail':
            if is_heart(cid):
                self._record_judge('jail', p, cid, True, '牢房判定成功，照常行動')
            else:
                self._record_judge('jail', p, cid, False, '牢房判定失敗，跳過回合')
        elif judge_kind == 'cover':
            if is_heart(cid):
                self._record_judge('cover', p, cid, True, '掩體判定成功，擋下攻擊')
            else:
                self._record_judge('cover', p, cid, False, '掩體判定失敗，要自己閃')
        if judge_kind == 'keg':
            keg_id = self._find_equip(p, 'keg')
            if keg_id is None:
                return
            if is_keg_boom(cid):
                self._remove_equip(p, keg_id)
                self._discard_card(keg_id)
                self._log(f'💥 火藥桶在 {p["name"]} 面前爆炸！受到 3 點傷害！')
                self._stack.append({'op': 'deal_damage', 'source': None, 'target': uid,
                                    'amount': 3, 'reason': '火藥桶爆炸'})
            else:
                others = self._clockwise_alive_from(uid)
                dest = next((o for o in others if not self._has_equip(o, 'keg')), None)
                if dest is not None:
                    self._remove_equip(p, keg_id)
                    dest['equips'].append(keg_id)
                    self._log(f'💣 火藥桶沒爆，傳給了 {dest["name"]}。')
                else:
                    self._log(f'💣 火藥桶沒爆，留在 {p["name"]} 面前。')
        elif judge_kind == 'jail':
            jail_id = self._find_equip(p, 'jail')
            if jail_id is not None:
                self._remove_equip(p, jail_id)
                self._discard_card(jail_id)
            if is_heart(cid):
                self._log(f'⛓️ {p["name"]} 牢房判定成功（紅心），照常行動！')
            else:
                self.turn_skipped = True
                draw_n = int(self._get_hook(p, 'jail_fail_draw', 0) or 0)
                if draw_n > 0:
                    got = self._draw(p, draw_n)
                    if got:
                        self._log(f'⛓️ {p["name"]}（{CHARS_BY_KEY[p["char"]].name}）牢房判定失敗，仍抽了 {len(got)} 張牌後跳過回合。')
                    else:
                        self._log(f'⛓️ {p["name"]}（{CHARS_BY_KEY[p["char"]].name}）牢房判定失敗，牌堆已空，沒有牌可抽，跳過回合。')
                else:
                    self._log(f'⛓️ {p["name"]} 牢房判定失敗，跳過本回合！')
        elif judge_kind == 'cover':
            self._stack.append({
                'op': 'after_cover',
                'source': extra['source'],
                'target': uid,
                'is_bang': extra['is_bang'],
                'label': extra['label'],
                'dodges_left': int(extra.get('dodges_left', 1)),
                'card_id': cid,
            })

    def _act_judge_reroll(self, uid: int, action: dict[str, Any]):
        pend = self.pending
        act_name = action.get('action')
        if act_name == 'keep':
            self._set_pending(None)
            self._finish_judge(pend['judge_kind'], uid, pend['card_id'], pend['extra'])
        elif act_name == 'reroll':
            p = self._player(uid)
            new_cid = self._pop_deck()
            if new_cid is None:
                new_cid = pend['card_id']
            else:
                self._discard_card(new_cid)
            self._log(f'📖 {p["name"]}（{CHARS_BY_KEY[p["char"]].name}）發動重判：改翻 {card_label(new_cid)}。')
            self._set_pending(None)
            self._finish_judge(pend['judge_kind'], uid, new_cid, pend['extra'])
        else:
            raise FrontierError('請選擇保留判定或重判')

    # ── 米拉 / 喬 / 歐文抽牌階段動作 ──
    def _act_mira_scry(self, uid: int, action: dict[str, Any]):
        if action.get('action') != 'mira_scry':
            raise FrontierError('請安排這些牌放回牌堆頂或牌堆底')
        pend = self.pending
        cards = list(pend['cards'])
        raw_top = action.get('top', [])
        raw_bottom = action.get('bottom', [])
        if not isinstance(raw_top, list) or not isinstance(raw_bottom, list):
            raise FrontierError('放回順序格式錯誤')
        top = [_to_int(x) for x in raw_top]
        bottom = [_to_int(x) for x in raw_bottom]
        if any(x is None for x in top + bottom) or sorted(top + bottom) != sorted(cards):
            raise FrontierError('必須完整安排所有查看的牌')
        # top[0] 為最頂端（最後 append），bottom[0] 為最底端（最後 insert(0)）
        for cid in reversed(top):
            self.deck.append(cid)
        for cid in reversed(bottom):
            self.deck.insert(0, cid)
        p = self._player(uid)
        self._log(f'🔮 {p["name"]} 安排了牌堆順序（頂 {len(top)} 張／底 {len(bottom)} 張）。')
        self._set_pending(None)

    def _act_joe_choice(self, uid: int, action: dict[str, Any]):
        p = self._player(uid)
        act_name = action.get('action')
        if act_name == 'draw_normal':
            draw_n = 2 + int(self._event_hook('draw_bonus', 0) or 0)
            drawn = self._draw(p, draw_n)
            if drawn:
                self._log(f'{p["name"]} 選擇一般抽 {len(drawn)} 張牌。')
            else:
                self._log(f'{p["name"]} 選擇一般抽牌，但牌堆已空，沒有牌可抽。')
            self._set_pending(None)
        elif act_name == 'peek3':
            cards = []
            for _ in range(3):
                cid = self._pop_deck()
                if cid is not None:
                    cards.append(cid)
            if len(cards) <= 1:
                p['hand'].extend(cards)
                if cards:
                    self._log(f'{p["name"]} 查看牌堆頂並拿走 {len(cards)} 張。')
                else:
                    self._log(f'{p["name"]} 想查看牌堆頂，但牌堆已空，沒有牌可抽。')
                self._set_pending(None)
            else:
                self._log(f'{p["name"]}（{CHARS_BY_KEY[p["char"]].name}）查看牌堆頂 {len(cards)} 張。')
                self._set_pending({'kind': 'joe_pick', 'uid': uid, 'cards': cards})
        else:
            raise FrontierError('請選擇一般抽牌或查看頂 3 張')

    def _act_joe_pick(self, uid: int, action: dict[str, Any]):
        if action.get('action') != 'joe_pick':
            raise FrontierError('請從查看的牌中挑 1 張拿取')
        pend = self.pending
        cards = list(pend['cards'])
        keep_id = _to_int(action.get('keep_id'))
        if keep_id not in cards:
            raise FrontierError('選擇拿取的牌不在候選裡')
        rest_expected = [c for c in cards if c != keep_id]
        raw_order = action.get('top_order')
        if raw_order is None:
            top_order = rest_expected
        else:
            if not isinstance(raw_order, list):
                raise FrontierError('放回牌堆頂的順序不合法')
            top_order = [_to_int(x) for x in raw_order]
            if any(x is None for x in top_order) or sorted(top_order) != sorted(rest_expected):
                raise FrontierError('放回牌堆頂的順序不合法')
        p = self._player(uid)
        p['hand'].append(keep_id)
        for cid in reversed(top_order):
            self.deck.append(cid)
        self._log(f'{p["name"]} 拿走 1 張牌，其餘 {len(top_order)} 張放回牌堆頂。')
        self._set_pending(None)

    def _act_owen_give(self, uid: int, action: dict[str, Any]):
        if action.get('action') != 'owen_give':
            raise FrontierError('請選擇 1 張牌交給其他玩家')
        pend = self.pending
        cards = list(pend['cards'])
        give_id = _to_int(action.get('card_id'))
        target_uid = _to_int(action.get('target'))
        if give_id not in cards:
            raise FrontierError('這張牌不在剛抽到的牌裡')
        if target_uid is None or target_uid == uid or not self._has_player(target_uid):
            raise FrontierError('請選擇另一名存活的玩家')
        target = self._player(target_uid)
        if not target['alive']:
            raise FrontierError('目標已經陣亡')
        p = self._player(uid)
        target['hand'].append(give_id)
        for cid in cards:
            if cid != give_id:
                p['hand'].append(cid)
        self._log(f'📯 {p["name"]} 把 1 張牌面朝下交給了 {target["name"]}。')
        self._set_pending(None)

    # ── 綠色牌使用 ──
    def _use_green_canteen(self, p: dict[str, Any], cid: int, *, in_dying: bool):
        if not self._is_green_ready(p, cid):
            raise FrontierError('這張「水壺」目前還不能發動')
        if self._drinks_disabled():
            raise FrontierError('乾旱期間「水壺」無效')
        if self.alive_count() <= 2:
            raise FrontierError('場上只剩 2 人時「水壺」無效')
        self._remove_equip(p, cid)
        self._discard_card(cid)
        if in_dying:
            p['hp'] += 1
            self._log(f'🫗 {p["name"]} 瀕死飲用「水壺」，血量回到 {max(0, p["hp"])}/{p["max_hp"]}。')
            if p['hp'] >= 1:
                self._log(f'✨ {p["name"]} 挺過鬼門關！')
                self._set_pending(None)
            else:
                needed = 1 - p['hp']
                saves = self._whiskey_card_ids(p) + self._ready_greens(p, {'canteen'})
                if len(saves) < needed:
                    src = self.pending['source']
                    self._set_pending(None)
                    self._kill_player(p, src)
                else:
                    self._set_pending({'kind': 'dying', 'uid': p['uid'], 'source': self.pending['source'], 'needed': needed})
        else:
            healed = self._heal(p, 1)
            self._log(f'🫗 {p["name"]} 使用「水壺」' + (f'，回復 {healed} 血。' if healed else '（已滿血）。'))

    def _use_green_smoke(self, p: dict[str, Any], cid: int):
        if not self._is_green_ready(p, cid):
            raise FrontierError('這張「煙霧彈」目前還不能發動')
        self._remove_equip(p, cid)
        self._discard_card(cid)
        p['smoke_active'] = True
        self._log(f'💨 {p["name"]} 丟出「煙霧彈」，直到下回合開始前別人看你距離 +2！')

    def _act_use_green_play(self, p: dict[str, Any], action: dict[str, Any]):
        uid = p['uid']
        cid = _to_int(action.get('card_id'))
        if cid is None or not self._is_green_ready(p, cid):
            raise FrontierError('這張綠色裝備目前還不能發動')
        cd = CARDS_BY_ID[cid]
        key = cd.key
        target_uid = _to_int(action.get('target'))

        if key == 'spare_mag':
            self._remove_equip(p, cid)
            self._discard_card(cid)
            self.extra_bang_quota += 1
            self._log(f'🧰 {p["name"]} 啟用「備用彈匣」，本回合開火額度 +1！')
            return
        if key == 'pigeon':
            self._remove_equip(p, cid)
            self._discard_card(cid)
            drawn = self._draw(p, 2)
            if drawn:
                self._log(f'🕊️ {p["name"]} 放出「信鴿」，抽 {len(drawn)} 張牌。')
            else:
                self._log(f'🕊️ {p["name"]} 放出「信鴿」，但牌堆已空，沒有牌可抽。')
            return
        if key == 'boot_knife':
            target = self._require_alive_target(uid, target_uid)
            dist = self.distance(uid, target['uid'])
            if dist > 1:
                raise FrontierError(f'「綁腿匕首」只能打距離 1 的目標（目前距離 {dist}）')
            self._remove_equip(p, cid)
            self._discard_card(cid)
            self._log(f'🗡️ {p["name"]} 亮出「綁腿匕首」，突襲 {target["name"]}！')
            self._set_pending(None)
            self._stack.append({'op': 'turn_play'})
            self._stack.append({
                'op': 'resolve_attack',
                'source': uid,
                'target': target['uid'],
                'is_bang': False,
                'allow_cover': True,
                'dodges_needed': self._event_dodges_needed(),
                'label': '綁腿匕首',
            })
            return
        if key == 'lasso':
            target = self._require_alive_target(uid, target_uid)
            self._check_fog_dist(uid, target['uid'])
            stealable = [eq for eq in target['equips'] if CARDS_BY_ID[eq].color in ('blue', 'green')]
            if not stealable:
                raise FrontierError('對方沒有可拿走的藍色或綠色裝備')
            eq_id = _to_int(action.get('target_equip_id'))
            if eq_id is None and len(stealable) == 1:
                eq_id = stealable[0]
            if eq_id not in stealable:
                raise FrontierError('對方沒有這件可拿走的裝備')
            self._remove_equip(target, eq_id)
            self._remove_equip(p, cid)
            self._discard_card(cid)
            p['hand'].append(eq_id)
            self._log(f'🪢 {p["name"]} 用「套索」拿走了 {target["name"]} 的 {card_label(eq_id)}！')
            self._trigger_equip_lost(target)
            return
        if key == 'canteen':
            self._use_green_canteen(p, cid, in_dying=False)
            return
        if key == 'smoke_bomb':
            self._use_green_smoke(p, cid)
            return
        raise FrontierError(f'「{cd.name}」無法在此時主動發動')

    # ── 出牌階段 ──
    def _consume_cost(self, p: dict[str, Any], main_cid: int, cd: Any, action: dict[str, Any]):
        if cd.cost_discard <= 0 or self._free_cost(p):
            return
        cost_id = _to_int(action.get('cost_card_id'))
        if cost_id is None or cost_id == main_cid or cost_id not in p['hand']:
            raise FrontierError(f'打出「{cd.name}」需要另外棄 1 張手牌當成本')
        p['hand'].remove(cost_id)
        self._discard_card(cost_id)
        self._log(f'💰 {p["name"]} 棄掉 {card_label(cost_id)} 作為「{cd.name}」的成本。')

    def _event_dodges_needed(self) -> int:
        return max(1, int(self._event_hook('dodges_needed', 1) or 1))

    def _act_play(self, uid: int, action: dict[str, Any]):
        p = self._player(uid)
        act_name = action.get('action')

        if act_name == 'end_play':
            self._set_pending(None)
            self._stack.append({'op': 'turn_discard'})
            return

        if act_name == 'use_green':
            self._act_use_green_play(p, action)
            return

        if act_name == 'ability':
            ab = self._get_hook(p, 'active_ability')
            if self.lena_used_turn:
                raise FrontierError('這個能力每回合限用一次')
            if ab == 'cycle_one':
                cid = _to_int(action.get('card_id'))
                if cid is None or cid not in p['hand']:
                    raise FrontierError('請選擇要棄掉的手牌')
                self._remove_hand(p, cid)
                self._discard_card(cid)
                self.lena_used_turn = True
                self._draw(p, 1)
                self._log(f'🎲 {p["name"]}（{CHARS_BY_KEY[p["char"]].name}）棄掉 {card_label(cid)}，抽 1 張。')
                return
            if ab == 'peek_role':
                target = self._require_alive_target(uid, action.get('target'))
                if target['role_revealed']:
                    raise FrontierError('對方身分已經公開，不用偷看')
                if target['uid'] in p.get('peeked_roles', []):
                    raise FrontierError('你已經查明過這名玩家的身分了')
                p.setdefault('peeked_roles', []).append(target['uid'])
                self.lena_used_turn = True
                self._log(f'🕵️ {p["name"]}（{CHARS_BY_KEY[p["char"]].name}）暗中調查了 {target["name"]} 的身分。')
                return
            raise FrontierError('你的角色沒有這個主動能力')

        if act_name != 'play_card':
            raise FrontierError('無效的出牌動作')

        max_plays = self._max_plays_turn()
        if max_plays is not None and self.cards_played_turn >= max_plays:
            raise FrontierError(f'宵禁期間每回合最多打出 {max_plays} 張牌')

        cid = _to_int(action.get('card_id'))
        if cid is None or cid not in p['hand']:
            raise FrontierError('你的手牌裡沒有這張牌')
        cd = CARDS_BY_ID[cid]
        target_uid = _to_int(action.get('target'))

        banned = self._event_hook('banned_cards', []) or []
        if cd.key in banned:
            ev = EVENTS_BY_KEY[self.active_event]
            raise FrontierError(f'「{ev.name}」期間不能打出「{cd.name}」')

        # 藍色 / 綠色裝備與延遲牌
        if cd.color == 'blue':
            self._play_blue(p, cid, cd, target_uid)
            self.cards_played_turn += 1
            return
        if cd.color == 'green':
            if cd.key in UNIQUE_EQUIPS and self._has_equip(p, cd.key):
                raise FrontierError(f'你面前已經有「{cd.name}」，同名綠色牌不能重複')
            self._remove_hand(p, cid)
            p['equips'].append(cid)
            if not self._get_hook(p, 'green_ready_immediately', False):
                p.setdefault('new_greens', []).append(cid)
            self.cards_played_turn += 1
            self._log(f'{cd.emoji} {p["name"]} 放置了綠色裝備「{cd.name}」。')
            return

        # 棕色牌
        key = cd.key
        if key in DODGE_BROWN_KEYS:
            raise FrontierError(f'「{cd.name}」只能在被攻擊時打出')

        if key == 'bang':
            if self.bang_used_turn >= self._bang_quota(p) and not self._bang_unlimited(p):
                raise FrontierError('本回合「開火」額度已用完')
            target = self._require_alive_target(uid, target_uid)
            dist = self.distance(uid, target['uid'])
            rng = self.attack_range(uid)
            if dist > rng:
                raise FrontierError(f'距離太遠（距離 {dist}，你的射程 {rng}）')
            self._check_fog_dist(uid, target['uid'])
            is_first = self.bang_used_turn == 0
            allow_cover = not (is_first and bool(self._get_hook(p, 'first_bang_ignores_cover', False)))
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.bang_used_turn += 1
            self.cards_played_turn += 1
            if not allow_cover:
                self._log(f'🎯 {p["name"]} 對 {target["name"]} 打出「開火」（{card_label(cid)}，無視掩體）！')
            else:
                self._log(f'🔫 {p["name"]} 對 {target["name"]} 打出「開火」（{card_label(cid)}）！')
            self._set_pending(None)
            self._stack.append({'op': 'turn_play'})
            self._stack.append({
                'op': 'resolve_attack',
                'source': uid,
                'target': target['uid'],
                'is_bang': True,
                'allow_cover': allow_cover,
                'dodges_needed': self._event_dodges_needed(),
                'label': '開火',
            })
            return

        if key == 'punch':
            target = self._require_alive_target(uid, target_uid)
            punch_rng = int(self._get_hook(p, 'punch_range', 1) or 1)
            dist = self.distance(uid, target['uid'])
            if dist > punch_rng:
                raise FrontierError(f'「拳擊」距離太遠（距離 {dist}，射程 {punch_rng}）')
            self._check_fog_dist(uid, target['uid'])
            dodges_need = max(self._event_dodges_needed(), int(self._get_hook(p, 'punch_dodges', 1) or 1))
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.cards_played_turn += 1
            self._log(f'👊 {p["name"]} 對 {target["name"]} 揮出「拳擊」' + (f'（需 {dodges_need} 張閃身）！' if dodges_need > 1 else '！'))
            self._set_pending(None)
            self._stack.append({'op': 'turn_play'})
            self._stack.append({
                'op': 'resolve_attack',
                'source': uid,
                'target': target['uid'],
                'is_bang': False,
                'allow_cover': True,
                'dodges_needed': dodges_need,
                'label': '拳擊',
            })
            return

        if key == 'snipe':
            target = self._require_alive_target(uid, target_uid)
            self._check_fog_dist(uid, target['uid'])
            self._consume_cost(p, cid, cd, action)
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.cards_played_turn += 1
            self._log(f'🔭 {p["name"]} 對 {target["name"]} 使出「遠距狙擊」！')
            self._set_pending(None)
            self._stack.append({'op': 'turn_play'})
            self._stack.append({
                'op': 'resolve_attack',
                'source': uid,
                'target': target['uid'],
                'is_bang': False,
                'allow_cover': True,
                'dodges_needed': self._event_dodges_needed(),
                'label': '遠距狙擊',
            })
            return

        if key == 'whiskey':
            if self._drinks_disabled():
                raise FrontierError('乾旱期間「威士忌」無效')
            if self.alive_count() <= 2:
                raise FrontierError('場上只剩 2 人時「威士忌」無效')
            can_any = bool(self._get_hook(p, 'whiskey_can_target_any', False))
            if target_uid is None:
                target = p
            else:
                if not self._has_player(target_uid):
                    raise FrontierError('目標無效')
                target = self._player(target_uid)
                if not target['alive']:
                    raise FrontierError('目標已經陣亡')
                if not can_any and target['uid'] != uid:
                    raise FrontierError('「威士忌」只能對自己使用')
                if target['uid'] != uid:
                    self._check_fog_dist(uid, target['uid'])
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.cards_played_turn += 1
            healed = self._heal(target, 1)
            if target['uid'] == uid:
                self._log(f'🥃 {p["name"]} 喝了「威士忌」' + (f'，回復 {healed} 血。' if healed else '（已滿血）。'))
            else:
                self._log(f'🥃 {p["name"]} 對 {target["name"]} 使用「威士忌」' + (f'，回復 {healed} 血。' if healed else '（已滿血）。'))
            self._trigger_any_drink(p, '威士忌')
            return

        if key == 'moonshine':
            if self._drinks_disabled():
                raise FrontierError('乾旱期間「烈酒」無效')
            if self.alive_count() <= 2:
                raise FrontierError('場上只剩 2 人時「烈酒」無效')
            self._consume_cost(p, cid, cd, action)
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.cards_played_turn += 1
            healed = self._heal(p, 2)
            self._log(f'🍶 {p["name"]} 喝了「烈酒」' + (f'，回復 {healed} 血。' if healed else '（已滿血）。'))
            self._trigger_any_drink(p, '烈酒')
            return

        if key == 'campfire':
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.cards_played_turn += 1
            healed_names = []
            for pl in self._alive_from(uid, include_start=True, direction=self._turn_dir()):
                if self._heal(pl, 1):
                    healed_names.append(pl['name'])
            if healed_names:
                self._log(f'🔥 {p["name"]} 點燃「營火」，{"、".join(healed_names)} 各回復 1 血。')
            else:
                self._log(f'🔥 {p["name"]} 點燃「營火」，大家都已滿血。')
            self._trigger_any_drink(p, '營火')
            return

        if key == 'stagecoach':
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.cards_played_turn += 1
            drawn = self._draw(p, 3)
            if drawn:
                self._log(f'🐎 {p["name"]} 打出「銀行馬車」，抽 {len(drawn)} 張。')
            else:
                self._log(f'🐎 {p["name"]} 打出「銀行馬車」，但牌堆已空，沒有牌可抽。')
            return

        if key == 'mailbag':
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.cards_played_turn += 1
            drawn = self._draw(p, 2)
            if drawn:
                self._log(f'📨 {p["name"]} 打出「郵包」，抽 {len(drawn)} 張。')
            else:
                self._log(f'📨 {p["name"]} 打出「郵包」，但牌堆已空，沒有牌可抽。')
            return

        if key == 'market':
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.cards_played_turn += 1
            alive_order = [pl['uid'] for pl in self._alive_from(uid, include_start=True, direction=self._turn_dir())]
            pool = []
            for _ in range(len(alive_order)):
                card_id = self._pop_deck()
                if card_id is not None:
                    pool.append(card_id)
            self._log(f'🏪 {p["name"]} 打出「市集」，翻出 {len(pool)} 張牌輪流挑選。')
            if pool:
                self._set_pending(None)
                self._stack.append({'op': 'turn_play'})
                self._stack.append({'op': 'market_next', 'uids': alive_order, 'pool': pool})
            return

        if key == 'heist':
            target = self._require_alive_target(uid, target_uid)
            self._check_fog_dist(uid, target['uid'])
            if not target['hand']:
                raise FrontierError('對方沒有手牌')
            self._consume_cost(p, cid, cd, action)
            taken = self.rng.choice(target['hand'])
            target['hand'].remove(taken)
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.cards_played_turn += 1
            p['hand'].append(taken)
            self._log(f'🧤 {p["name"]} 對 {target["name"]} 發動「突擊搶劫」，拿走 1 張手牌。')
            return

        if key in ('pilfer', 'disarm'):
            target = self._require_alive_target(uid, target_uid)
            if key == 'pilfer' and self.distance(uid, target['uid']) > 1:
                raise FrontierError(f'「順手牽羊」只能對距離 ≤ 1 的玩家使用（目前距離 {self.distance(uid, target["uid"])}）')
            self._check_fog_dist(uid, target['uid'])
            if not target['hand'] and not target['equips']:
                raise FrontierError('對方沒有任何手牌或裝備')
            zone = action.get('target_zone')
            if zone is None:
                zone = 'hand' if target['hand'] else 'equip'
            if zone == 'hand':
                if not target['hand']:
                    raise FrontierError('對方沒有手牌')
                taken = self.rng.choice(target['hand'])
                target['hand'].remove(taken)
                self._remove_hand(p, cid)
                self._discard_card(cid)
                self.cards_played_turn += 1
                if key == 'pilfer':
                    p['hand'].append(taken)
                    self._log(f'🦊 {p["name"]} 對 {target["name"]} 使出「順手牽羊」，拿走 1 張手牌。')
                else:
                    self._discard_card(taken)
                    self._log(f'🧲 {p["name"]} 對 {target["name"]} 使出「繳械」，棄掉對方的 {card_label(taken)}。')
                return
            if zone == 'equip':
                if not target['equips']:
                    raise FrontierError('對方沒有裝備')
                eq_id = _to_int(action.get('target_equip_id'))
                if eq_id is None and len(target['equips']) == 1:
                    eq_id = target['equips'][0]
                if eq_id not in target['equips']:
                    raise FrontierError('對方沒有這張裝備')
                self._remove_equip(target, eq_id)
                self._remove_hand(p, cid)
                self._discard_card(cid)
                self.cards_played_turn += 1
                if key == 'pilfer':
                    p['hand'].append(eq_id)
                    self._log(f'🦊 {p["name"]} 順手牽羊拿走 {target["name"]} 的 {card_label(eq_id)}。')
                else:
                    self._discard_card(eq_id)
                    self._log(f'🧲 {p["name"]} 繳械棄掉 {target["name"]} 的 {card_label(eq_id)}。')
                self._trigger_equip_lost(target)
                return
            raise FrontierError('請選擇手牌或場上裝備')

        if key == 'brawl':
            self._consume_cost(p, cid, cd, action)
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.cards_played_turn += 1
            targets = [pl['uid'] for pl in self._alive_from(uid, direction=self._turn_dir())]
            self._log(f'💢 {p["name"]} 發動「大亂鬥」！其他所有人各棄 1 張牌！')
            if targets:
                self._set_pending(None)
                self._stack.append({'op': 'turn_play'})
                self._stack.append({'op': 'brawl_next', 'source': uid, 'targets': targets})
            return

        if key == 'barrage':
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.cards_played_turn += 1
            targets = [pl['uid'] for pl in self._alive_from(uid, direction=self._turn_dir())]
            self._log(f'💥 {p["name"]} 打出「掃射」！其他所有人各吃一發。')
            if targets:
                self._set_pending(None)
                self._stack.append({'op': 'turn_play'})
                self._stack.append({'op': 'barrage_next', 'source': uid, 'targets': targets})
            return

        if key == 'raid':
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.cards_played_turn += 1
            targets = [pl['uid'] for pl in self._alive_from(uid, direction=self._turn_dir())]
            self._log(f'🐎 {p["name"]} 打出「馬賊突襲」！其他所有人需棄 1 張開火。')
            if targets:
                self._set_pending(None)
                self._stack.append({'op': 'turn_play'})
                self._stack.append({'op': 'raid_next', 'source': uid, 'targets': targets})
            return

        if key == 'duel':
            target = self._require_alive_target(uid, target_uid)
            self._check_fog_dist(uid, target['uid'])
            self._remove_hand(p, cid)
            self._discard_card(cid)
            self.cards_played_turn += 1
            self._log(f'⚔️ {p["name"]} 向 {target["name"]} 發起「對決」！由 {target["name"]} 先棄開火。')
            self._set_pending(None)
            self._stack.append({'op': 'turn_play'})
            self._stack.append({'op': 'duel_step', 'responder': target['uid'], 'other': uid})
            return

        raise FrontierError(f'無法打出這張牌：{cd.name}')

    def _play_blue(self, p: dict[str, Any], cid: int, cd: Any, target_uid: Any):
        uid = p['uid']
        if cd.key == 'jail':
            target = self._require_alive_target(uid, target_uid)
            self._check_fog_dist(uid, target['uid'])
            if not self.is_three_player and target['role'] == 'sheriff':
                raise FrontierError('「牢房」不能放在警長面前')
            if self._get_hook(target, 'immune_to_jail'):
                raise FrontierError(f'{target["name"]}（{CHARS_BY_KEY[target["char"]].name}）不能被放牢房')
            if self._has_equip(target, 'jail'):
                raise FrontierError('對方已經在牢房裡了')
            self._remove_hand(p, cid)
            target['equips'].append(cid)
            self._log(f'⛓️ {p["name"]} 把「牢房」放到 {target["name"]} 面前。')
            return

        if cd.key == 'keg':
            if self._has_equip(p, 'keg'):
                raise FrontierError('你面前已經有「火藥桶」了')
            self._remove_hand(p, cid)
            p['equips'].append(cid)
            self._log(f'💣 {p["name"]} 在自己面前放了「火藥桶」。')
            return

        if cd.subtype == 'weapon':
            old = self._find_weapon(p)
            self._remove_hand(p, cid)
            if old is not None:
                self._remove_equip(p, old)
                self._discard_card(old)
                self._log(f'🔧 {p["name"]} 換裝武器「{cd.name}」（舊的 {card_label(old)} 進棄牌堆）。')
            else:
                self._log(f'🔧 {p["name"]} 裝備了武器「{cd.name}」（射程 {self._weapon_desc_range(p, cd)}）。')
            p['equips'].append(cid)
            return

        if cd.key in UNIQUE_EQUIPS and self._has_equip(p, cd.key):
            raise FrontierError(f'你已經裝備了「{cd.name}」，同名裝備不能重複')
        self._remove_hand(p, cid)
        p['equips'].append(cid)
        self._log(f'{cd.emoji} {p["name"]} 裝備了「{cd.name}」。')

        # 馴馬師卡洛斯：裝備快馬或地窖時抽 1 張
        draw_keys = self._get_hook(p, 'on_equip_keys_draw', []) or []
        if cd.key in draw_keys:
            got = self._draw(p, 1)
            if got:
                self._log(f'🐎 {p["name"]}（{CHARS_BY_KEY[p["char"]].name}）裝備「{cd.name}」，抽 1 張。')

    def _weapon_desc_range(self, p: dict[str, Any], cd: Any) -> int:
        return (cd.range or 1) + int(self._get_hook(p, 'weapon_range_bonus', 0) or 0)

    def _require_alive_target(self, actor_uid: int, target_uid: Any) -> dict[str, Any]:
        target_uid = _to_int(target_uid)
        if target_uid is None or not self._has_player(target_uid):
            raise FrontierError('請選擇目標玩家')
        if target_uid == actor_uid:
            raise FrontierError('不能指定自己')
        target = self._player(target_uid)
        if not target['alive']:
            raise FrontierError('目標已經陣亡')
        return target

    # ── 攻擊 / 掩體 / 多重閃身 / 傷害 / 瀕死 / 黛西 ──
    def _op_resolve_attack(self, frame: dict[str, Any]):
        source_uid = frame['source']
        target_uid = frame['target']
        target = self._player(target_uid)
        if not target['alive']:
            return
        dodges_needed = int(frame.get('dodges_needed', 1))
        if frame['allow_cover'] and self._has_equip(target, 'cover', active_only=True):
            self._start_judge('cover', target_uid, {
                'source': source_uid,
                'is_bang': frame['is_bang'],
                'label': frame['label'],
                'dodges_left': dodges_needed,
            })
            return
        self._prompt_or_hit(source_uid, target_uid, frame['is_bang'], frame['label'], dodges_needed)

    def _op_after_cover(self, frame: dict[str, Any]):
        target = self._player(frame['target'])
        if not target['alive']:
            return
        left = int(frame.get('dodges_left', 1))
        if is_heart(frame['card_id']):
            left -= 1
            if left <= 0:
                self._log(f'🪵 {target["name"]} 掩體判定成功（紅心），擋下「{frame["label"]}」！')
                if frame['is_bang']:
                    self._trigger_bang_dodged(frame['source'])
                return
            self._log(f'🪵 {target["name"]} 掩體判定成功（抵銷 1 次），還需打出 {left} 張閃身！')
        else:
            self._log(f'🪵 {target["name"]} 掩體判定失敗，仍可打出「閃身」。')
        self._prompt_or_hit(frame['source'], frame['target'], frame['is_bang'], frame['label'], left)

    def _trigger_bang_dodged(self, source_uid: int):
        if source_uid is None:
            return
        src = self._player(source_uid)
        if src['alive'] and self._get_hook(src, 'on_bang_dodged') == 'draw_1':
            drawn = self._draw(src, 1)
            if drawn:
                self._log(f'🐕 {src["name"]}（{CHARS_BY_KEY[src["char"]].name}）開火被擋下，抽 1 張。')

    def _true_dodge_count(self, p: dict[str, Any]) -> int:
        # 真閃身總數：手牌中的閃身／側翻 + 已就緒的舊鐵板（不含蒙特當閃身用的藍牌）
        hand_dodges = sum(1 for cid in p['hand'] if CARDS_BY_ID[cid].key in DODGE_BROWN_KEYS)
        iron_plates = len(self._ready_greens(p, {'iron_plate'}))
        return hand_dodges + iron_plates

    def _prompt_or_hit(self, source_uid: int, target_uid: int, is_bang: bool, label: str, dodges_left: int = 1):
        target = self._player(target_uid)
        # 自動閃身：只有手上真閃身（含側翻／可用舊鐵板）總數 >= 還需要的張數才自動出，
        # 且仍只自動打出真正的「閃身」牌（不自動棄蒙特藍牌、側翻或舊鐵板）。
        if target.get('auto_dodge') and dodges_left > 0 and self._true_dodge_count(target) >= dodges_left:
            while dodges_left > 0:
                real_dodge = next((cid for cid in target['hand'] if CARDS_BY_ID[cid].key == 'dodge'), None)
                if real_dodge is None:
                    break
                target['hand'].remove(real_dodge)
                self._discard_card(real_dodge)
                dodges_left -= 1
                self._log(f'💨 {target["name"]} 自動打出「閃身」（{card_label(real_dodge)}），剩餘需閃 {dodges_left} 張。' if dodges_left > 0
                          else f'💨 {target["name"]} 自動打出「閃身」（{card_label(real_dodge)}），擋下「{label}」。')
        if dodges_left <= 0:
            if is_bang:
                self._trigger_bang_dodged(source_uid)
            return

        dodge_ids = self._dodge_card_ids(target)
        if not dodge_ids:
            self._stack.append({'op': 'deal_damage', 'source': source_uid, 'target': target_uid,
                                'amount': 1, 'reason': label})
            return
        self._set_pending({
            'kind': 'respond_dodge',
            'uid': target_uid,
            'source': source_uid,
            'is_bang': is_bang,
            'label': label,
            'dodges_left': dodges_left,
            'card_ids': dodge_ids,
        })

    def _act_respond_dodge(self, uid: int, action: dict[str, Any]):
        pend = self.pending
        p = self._player(uid)
        act_name = action.get('action')
        if act_name == 'take_hit':
            self._set_pending(None)
            self._stack.append({'op': 'deal_damage', 'source': pend['source'], 'target': uid,
                                'amount': 1, 'reason': pend['label']})
            return
        if act_name == 'dodge':
            cid = _to_int(action.get('card_id'))
            if cid is None and pend['card_ids']:
                cid = pend['card_ids'][0]
            if cid not in pend['card_ids']:
                raise FrontierError('這張牌不能當作「閃身」打出')
            cd = CARDS_BY_ID[cid]
            if cd.color == 'green':
                if not self._is_green_ready(p, cid):
                    raise FrontierError('這張「舊鐵板」目前還不能發動')
                self._remove_equip(p, cid)
                self._discard_card(cid)
                self._log(f'🛡️ {p["name"]} 棄掉綠色裝備「舊鐵板」，抵銷 1 次「{pend["label"]}」。')
            else:
                if cid not in p['hand']:
                    raise FrontierError('手牌裡沒有這張牌')
                p['hand'].remove(cid)
                self._discard_card(cid)
                if cd.key == 'sidestep':
                    drawn = self._draw(p, 1)
                    if drawn:
                        self._log(f'🤸 {p["name"]} 打出「側翻」（{card_label(cid)}）擋下 1 次並抽 {len(drawn)} 張。')
                    else:
                        self._log(f'🤸 {p["name"]} 打出「側翻」（{card_label(cid)}）擋下 1 次，但牌堆已空，沒有牌可抽。')
                elif cd.key == 'dodge':
                    self._log(f'💨 {p["name"]} 打出「閃身」（{card_label(cid)}），抵銷 1 次「{pend["label"]}」。')
                else:
                    self._log(f'🧥 {p["name"]}（{CHARS_BY_KEY[p["char"]].name}）把 {card_label(cid)} 當作「閃身」，抵銷 1 次「{pend["label"]}」。')

            left = int(pend.get('dodges_left', 1)) - 1
            source_uid = pend['source']
            is_bang = pend['is_bang']
            label = pend['label']
            self._set_pending(None)
            if left <= 0:
                if is_bang:
                    self._trigger_bang_dodged(source_uid)
                return
            rem_dodges = self._dodge_card_ids(p)
            if not rem_dodges:
                self._stack.append({'op': 'deal_damage', 'source': source_uid, 'target': uid,
                                    'amount': 1, 'reason': label})
                return
            self._set_pending({
                'kind': 'respond_dodge',
                'uid': uid,
                'source': source_uid,
                'is_bang': is_bang,
                'label': label,
                'dodges_left': left,
                'card_ids': rem_dodges,
            })
            return
        raise FrontierError('請選擇打出閃身或承受傷害')

    def _op_deal_damage(self, frame: dict[str, Any]):
        source_uid = frame['source']
        target_uid = frame['target']
        amount = int(frame['amount'])
        p = self._player(target_uid)
        if not p['alive'] or amount <= 0:
            return
        p['hp'] -= amount
        self._log(f'❤️‍🩹 {p["name"]} 受到 {amount} 點傷害（{frame["reason"]}），目前血量 {max(0, p["hp"])}/{p["max_hp"]}。')

        self._stack.append({'op': 'after_damage', 'source': source_uid, 'target': target_uid})

        if p['hp'] <= 0:
            needed = 1 - p['hp']
            saves = self._whiskey_card_ids(p) + ([] if self._drinks_disabled() else self._ready_greens(p, {'canteen'}))
            if self.alive_count() > 2 and len(saves) >= needed:
                self._log(f'🆘 {p["name"]} 瀕死！需打出 {needed} 張「威士忌／水壺」自救。')
                self._set_pending({
                    'kind': 'dying',
                    'uid': target_uid,
                    'source': source_uid,
                    'needed': needed,
                })
            else:
                self._kill_player(p, source_uid)

    def _act_dying(self, uid: int, action: dict[str, Any]):
        pend = self.pending
        p = self._player(uid)
        act_name = action.get('action')
        if act_name == 'give_up':
            self._set_pending(None)
            self._kill_player(p, pend['source'])
            return
        if act_name == 'whiskey':
            if self._drinks_disabled():
                raise FrontierError('乾旱期間「威士忌」無效')
            if self.alive_count() <= 2:
                raise FrontierError('場上只剩 2 人時「威士忌」無效')
            cid = _to_int(action.get('card_id'))
            whiskeys = self._whiskey_card_ids(p)
            if cid is None and whiskeys:
                cid = whiskeys[0]
            if cid not in whiskeys:
                raise FrontierError('你沒有「威士忌」')
            p['hand'].remove(cid)
            self._discard_card(cid)
            p['hp'] += 1
            self._log(f'🥃 {p["name"]} 瀕死打出「威士忌」，血量回到 {max(0, p["hp"])}/{p["max_hp"]}。')
            self._trigger_any_drink(p, '威士忌')
            if p['hp'] >= 1:
                self._log(f'✨ {p["name"]} 挺過鬼門關！')
                self._set_pending(None)
            else:
                needed = 1 - p['hp']
                saves = self._whiskey_card_ids(p) + self._ready_greens(p, {'canteen'})
                if len(saves) < needed:
                    self._set_pending(None)
                    self._kill_player(p, pend['source'])
                else:
                    self._set_pending({'kind': 'dying', 'uid': uid, 'source': pend['source'], 'needed': needed})
            return
        raise FrontierError('請選擇打出威士忌、使用水壺或放棄自救')

    def _op_after_damage(self, frame: dict[str, Any]):
        source_uid = frame['source']
        target_uid = frame['target']
        if self.winner or source_uid is None or source_uid == target_uid:
            return
        victim = self._player(target_uid)
        source = self._player(source_uid)
        if not victim['alive'] or not source['alive']:
            return
        if target_uid == self.current_uid:
            return
        if self._get_hook(victim, 'on_damaged_offturn') != 'counter_bang':
            return
        if target_uid in self.daisy_used_turn:
            return
        bangs = self._bang_card_ids(victim)
        if not bangs:
            return
        self._set_pending({
            'kind': 'daisy_counter',
            'uid': target_uid,
            'source': source_uid,
            'card_ids': bangs,
        })

    def _act_daisy_counter(self, uid: int, action: dict[str, Any]):
        pend = self.pending
        p = self._player(uid)
        act_name = action.get('action')
        if act_name == 'pass':
            self._set_pending(None)
            return
        if act_name == 'counter':
            cid = _to_int(action.get('card_id'))
            if cid is None and pend['card_ids']:
                cid = pend['card_ids'][0]
            if cid not in pend['card_ids'] or cid not in p['hand']:
                raise FrontierError('請選擇手牌中的「開火」')
            p['hand'].remove(cid)
            self._discard_card(cid)
            self.daisy_used_turn.append(uid)
            src = self._player(pend['source'])
            self._log(f'🤠 {p["name"]}（{CHARS_BY_KEY[p["char"]].name}）反擊！對 {src["name"]} 打出「開火」（{card_label(cid)}）！')
            self._set_pending(None)
            self._stack.append({
                'op': 'resolve_attack',
                'source': uid,
                'target': pend['source'],
                'is_bang': True,
                'allow_cover': True,
                'dodges_needed': self._event_dodges_needed(),
                'label': '開火反擊',
            })
            return
        raise FrontierError('請選擇開火反擊或跳過')

    # ── 掃射 / 突襲 / 大亂鬥 / 對決 / 市集 ──
    def _op_barrage_next(self, frame: dict[str, Any]):
        targets = list(frame['targets'])
        if not targets:
            return
        tid = targets.pop(0)
        if targets:
            self._stack.append({'op': 'barrage_next', 'source': frame['source'], 'targets': targets})
        if self._player(tid)['alive']:
            self._stack.append({
                'op': 'resolve_attack',
                'source': frame['source'],
                'target': tid,
                'is_bang': False,
                'allow_cover': True,
                'dodges_needed': self._event_dodges_needed(),
                'label': '掃射',
            })

    def _op_raid_next(self, frame: dict[str, Any]):
        targets = list(frame['targets'])
        if not targets:
            return
        tid = targets.pop(0)
        if targets:
            self._stack.append({'op': 'raid_next', 'source': frame['source'], 'targets': targets})
        t = self._player(tid)
        if not t['alive']:
            return
        if self._get_hook(t, 'immune_to_raid_draw'):
            drawn = self._draw(t, 1)
            if drawn:
                self._log(f'🪶 {t["name"]}（{CHARS_BY_KEY[t["char"]].name}）不受馬賊突襲影響，抽 {len(drawn)} 張。')
            else:
                self._log(f'🪶 {t["name"]}（{CHARS_BY_KEY[t["char"]].name}）不受馬賊突襲影響，但牌堆已空，沒有牌可抽。')
            return
        bangs = self._bang_card_ids(t)
        if not bangs:
            self._stack.append({'op': 'deal_damage', 'source': frame['source'], 'target': tid,
                                'amount': 1, 'reason': '馬賊突襲'})
            return
        self._set_pending({'kind': 'respond_raid', 'uid': tid, 'source': frame['source'], 'card_ids': bangs})

    def _act_respond_raid(self, uid: int, action: dict[str, Any]):
        pend = self.pending
        p = self._player(uid)
        act_name = action.get('action')
        if act_name == 'take_hit':
            self._set_pending(None)
            self._stack.append({'op': 'deal_damage', 'source': pend['source'], 'target': uid,
                                'amount': 1, 'reason': '馬賊突襲'})
            return
        if act_name == 'discard_bang':
            cid = _to_int(action.get('card_id'))
            if cid is None and pend['card_ids']:
                cid = pend['card_ids'][0]
            if cid not in pend['card_ids'] or cid not in p['hand']:
                raise FrontierError('請選擇手牌中的「開火」')
            p['hand'].remove(cid)
            self._discard_card(cid)
            self._log(f'{p["name"]} 棄掉 {card_label(cid)} 擋下「馬賊突襲」。')
            self._set_pending(None)
            return
        raise FrontierError('請選擇棄開火或承受傷害')

    def _op_brawl_next(self, frame: dict[str, Any]):
        targets = list(frame['targets'])
        if not targets:
            return
        tid = targets.pop(0)
        if targets:
            self._stack.append({'op': 'brawl_next', 'source': frame['source'], 'targets': targets})
        t = self._player(tid)
        if not t['alive'] or (not t['hand'] and not t['equips']):
            return
        # 只有手牌或只有單一裝備 → 自動處理，不用多點一次
        if t['hand'] and not t['equips']:
            taken = self.rng.choice(t['hand'])
            t['hand'].remove(taken)
            self._discard_card(taken)
            self._log(f'💢 大亂鬥：棄掉 {t["name"]} 的 {card_label(taken)}。')
            return
        if not t['hand'] and len(t['equips']) == 1:
            eq_id = t['equips'][0]
            self._remove_equip(t, eq_id)
            self._discard_card(eq_id)
            self._log(f'💢 大亂鬥：棄掉 {t["name"]} 的 {card_label(eq_id)}。')
            self._trigger_equip_lost(t)
            return
        self._set_pending({
            'kind': 'brawl_pick',
            'uid': frame['source'],
            'target': tid,
        })

    def _act_brawl_pick(self, uid: int, action: dict[str, Any]):
        if action.get('action') != 'brawl_pick':
            raise FrontierError('請選擇要棄掉對方的手牌或裝備')
        pend = self.pending
        target = self._player(pend['target'])
        if not target['alive']:
            self._set_pending(None)
            return
        zone = action.get('target_zone')
        if zone == 'hand':
            if not target['hand']:
                raise FrontierError('對方沒有手牌')
            taken = self.rng.choice(target['hand'])
            target['hand'].remove(taken)
            self._discard_card(taken)
            self._log(f'💢 大亂鬥：棄掉 {target["name"]} 的 {card_label(taken)}。')
            self._set_pending(None)
            return
        if zone == 'equip':
            if not target['equips']:
                raise FrontierError('對方沒有裝備')
            eq_id = _to_int(action.get('target_equip_id'))
            if eq_id is None and len(target['equips']) == 1:
                eq_id = target['equips'][0]
            if eq_id not in target['equips']:
                raise FrontierError('對方沒有這件裝備')
            self._remove_equip(target, eq_id)
            self._discard_card(eq_id)
            self._log(f'💢 大亂鬥：棄掉 {target["name"]} 的 {card_label(eq_id)}。')
            self._set_pending(None)
            self._trigger_equip_lost(target)
            return
        raise FrontierError('請選擇手牌或裝備')

    def _op_duel_step(self, frame: dict[str, Any]):
        resp_uid = frame['responder']
        other_uid = frame['other']
        resp = self._player(resp_uid)
        if not resp['alive']:
            return
        bangs = self._bang_card_ids(resp)
        if not bangs:
            self._log(f'⚔️ {resp["name"]} 沒有「開火」，對決敗北！')
            self._stack.append({'op': 'deal_damage', 'source': other_uid, 'target': resp_uid,
                                'amount': 1, 'reason': '對決'})
            return
        self._set_pending({'kind': 'respond_duel', 'uid': resp_uid, 'other': other_uid, 'card_ids': bangs})

    def _act_respond_duel(self, uid: int, action: dict[str, Any]):
        pend = self.pending
        p = self._player(uid)
        act_name = action.get('action')
        if act_name == 'take_hit':
            self._log(f'⚔️ {p["name"]} 放棄出牌，對決敗北！')
            self._set_pending(None)
            self._stack.append({'op': 'deal_damage', 'source': pend['other'], 'target': uid,
                                'amount': 1, 'reason': '對決'})
            return
        if act_name == 'discard_bang':
            cid = _to_int(action.get('card_id'))
            if cid is None and pend['card_ids']:
                cid = pend['card_ids'][0]
            if cid not in pend['card_ids'] or cid not in p['hand']:
                raise FrontierError('請選擇手牌中的「開火」')
            p['hand'].remove(cid)
            self._discard_card(cid)
            self._log(f'⚔️ {p["name"]} 在對決中棄掉 {card_label(cid)}！')
            self._set_pending(None)
            self._stack.append({'op': 'duel_step', 'responder': pend['other'], 'other': uid})
            return
        raise FrontierError('請選擇棄開火或承受傷害')

    def _op_market_next(self, frame: dict[str, Any]):
        uids = list(frame['uids'])
        pool = list(frame['pool'])
        while uids and not self._player(uids[0])['alive']:
            uids.pop(0)
        if not uids or not pool:
            for cid in pool:
                self._discard_card(cid)
            return
        uid = uids.pop(0)
        self._set_pending({'kind': 'market_pick', 'uid': uid, 'pool': pool, 'rest': uids})

    def _act_market_pick(self, uid: int, action: dict[str, Any]):
        if action.get('action') != 'pick':
            raise FrontierError('請從市集挑 1 張牌')
        pend = self.pending
        pool = list(pend['pool'])
        cid = _to_int(action.get('card_id'))
        if cid not in pool:
            raise FrontierError('這張牌不在市集裡')
        pool.remove(cid)
        p = self._player(uid)
        p['hand'].append(cid)
        self._log(f'🏪 {p["name"]} 從市集挑走了 {card_label(cid)}。')
        self._set_pending(None)
        if pool and pend['rest']:
            self._stack.append({'op': 'market_next', 'uids': pend['rest'], 'pool': pool})
        elif pool:
            for rem in pool:
                self._discard_card(rem)

    # ── 棄牌階段 ──
    def _act_discard(self, uid: int, action: dict[str, Any]):
        if action.get('action') != 'discard':
            raise FrontierError('請選擇要棄掉的手牌')
        p = self._player(uid)
        limit = self._hand_limit(p)
        need = len(p['hand']) - limit
        if need <= 0:
            self._set_pending(None)
            return

        if 'card_ids' in action and isinstance(action['card_ids'], list):
            cids = [_to_int(x) for x in action['card_ids']]
            if any(x is None for x in cids) or len(cids) != need or len(set(cids)) != need:
                raise FrontierError(f'需要棄掉剛好 {need} 張手牌')
            for cid in cids:
                if cid not in p['hand']:
                    raise FrontierError('手牌裡沒有這張牌')
            for cid in cids:
                p['hand'].remove(cid)
                self._discard_card(cid)
            self._log(f'{p["name"]} 棄掉了 {len(cids)} 張手牌。')
            self._set_pending(None)
            return

        cid = _to_int(action.get('card_id'))
        if cid not in p['hand']:
            raise FrontierError('手牌裡沒有這張牌')
        p['hand'].remove(cid)
        self._discard_card(cid)
        self._log(f'{p["name"]} 棄掉 {card_label(cid)}。')
        left = len(p['hand']) - limit
        if left <= 0:
            self._set_pending(None)
        else:
            self._set_pending({'kind': 'discard', 'uid': uid, 'need': left})

    # ── 可出牌、綠牌與合法動作查詢 ──
    def _playable_card_info(self, p: dict[str, Any], cid: int) -> dict[str, Any]:
        uid = p['uid']
        cd = CARDS_BY_ID[cid]
        others = [o for o in self.alive_players() if o['uid'] != uid]
        rng = self.attack_range(uid)
        fog_lim = self._max_target_dist()
        max_plays = self._max_plays_turn()
        need_cost = cd.cost_discard if not self._free_cost(p) else 0
        banned = self._event_hook('banned_cards', []) or []

        def _fog_ok(target_uid: int) -> bool:
            return fog_lim is None or self.distance(uid, target_uid) <= fog_lim

        def _ret(playable: bool, target_mode: str, targets: list[int], reason: str = '') -> dict[str, Any]:
            if playable and max_plays is not None and self.cards_played_turn >= max_plays:
                return {'card_id': cid, 'playable': False, 'target_mode': target_mode,
                        'targets': [], 'cost_discard': need_cost, 'reason': f'宵禁上限 {max_plays} 張'}
            if playable and need_cost > 0 and len(p['hand']) - 1 < need_cost:
                return {'card_id': cid, 'playable': False, 'target_mode': target_mode,
                        'targets': [], 'cost_discard': need_cost, 'reason': '手牌不足以支付棄牌成本'}
            if playable and cd.key in banned:
                return {'card_id': cid, 'playable': False, 'target_mode': target_mode,
                        'targets': [], 'cost_discard': need_cost, 'reason': f'停火協議禁止打出'}
            return {'card_id': cid, 'playable': playable, 'target_mode': target_mode,
                    'targets': targets, 'cost_discard': need_cost, 'reason': reason}

        if cd.color == 'green':
            ok = not (cd.key in UNIQUE_EQUIPS and self._has_equip(p, cd.key))
            return _ret(ok, 'self', [], '' if ok else '同名綠色牌不能重複')

        if cd.color == 'blue':
            if cd.key == 'jail':
                targets = [o['uid'] for o in others
                           if (self.is_three_player or o['role'] != 'sheriff')
                           and not self._get_hook(o, 'immune_to_jail')
                           and not self._has_equip(o, 'jail')
                           and _fog_ok(o['uid'])]
                return _ret(bool(targets), 'player', targets, '' if targets else '沒有可關進牢房的目標')
            if cd.key == 'keg':
                ok = not self._has_equip(p, 'keg')
                return _ret(ok, 'self', [], '' if ok else '已有火藥桶')
            if cd.subtype == 'weapon':
                return _ret(True, 'self', [])
            ok = not (cd.key in UNIQUE_EQUIPS and self._has_equip(p, cd.key))
            return _ret(ok, 'self', [], '' if ok else '同名裝備不能重複')

        key = cd.key
        if key in DODGE_BROWN_KEYS:
            return {'card_id': cid, 'playable': False, 'target_mode': 'none', 'targets': [],
                    'cost_discard': 0, 'reason': '只能用來回應攻擊'}
        if key == 'bang':
            if self.bang_used_turn >= self._bang_quota(p) and not self._bang_unlimited(p):
                return _ret(False, 'player', [], '本回合開火額度已用完')
            targets = [o['uid'] for o in others if self.distance(uid, o['uid']) <= rng and _fog_ok(o['uid'])]
            return _ret(bool(targets), 'player', targets, '' if targets else '射程內沒有目標')
        if key == 'punch':
            punch_rng = int(self._get_hook(p, 'punch_range', 1) or 1)
            targets = [o['uid'] for o in others if self.distance(uid, o['uid']) <= punch_rng and _fog_ok(o['uid'])]
            return _ret(bool(targets), 'player', targets, '' if targets else '拳擊範圍內沒有目標')
        if key == 'snipe':
            targets = [o['uid'] for o in others if _fog_ok(o['uid'])]
            return _ret(bool(targets), 'player', targets, '' if targets else '沒有有效目標')
        if key == 'whiskey':
            if self._drinks_disabled():
                return _ret(False, 'self', [], '乾旱期間無效')
            if self.alive_count() <= 2:
                return _ret(False, 'self', [], '剩 2 人時無效')
            if self._get_hook(p, 'whiskey_can_target_any'):
                targets = [o['uid'] for o in self.alive_players() if o['uid'] == uid or _fog_ok(o['uid'])]
                return _ret(True, 'any_alive', targets)
            return _ret(True, 'self', [])
        if key == 'moonshine':
            if self._drinks_disabled():
                return _ret(False, 'self', [], '乾旱期間無效')
            if self.alive_count() <= 2:
                return _ret(False, 'self', [], '剩 2 人時無效')
            return _ret(True, 'self', [])
        if key in ('campfire', 'stagecoach', 'mailbag', 'market', 'barrage', 'raid', 'brawl'):
            return _ret(True, 'none', [])
        if key == 'duel':
            targets = [o['uid'] for o in others if _fog_ok(o['uid'])]
            return _ret(bool(targets), 'player', targets, '' if targets else '沒有可對決的目標')
        if key == 'heist':
            targets = [o['uid'] for o in others if o['hand'] and _fog_ok(o['uid'])]
            return _ret(bool(targets), 'player', targets, '' if targets else '沒有可搶劫手牌的目標')
        if key in ('pilfer', 'disarm'):
            targets = []
            for o in others:
                if key == 'pilfer' and self.distance(uid, o['uid']) > 1:
                    continue
                if not _fog_ok(o['uid']):
                    continue
                if o['hand'] or o['equips']:
                    targets.append(o['uid'])
            return _ret(bool(targets), 'player_zone', targets,
                        '' if targets else ('距離 1 內沒有可拿牌的目標' if key == 'pilfer' else '沒有可繳械的目標'))
        return _ret(False, 'none', [])

    def _usable_green_info(self, p: dict[str, Any], cid: int, *, in_play: bool, in_dying: bool = False) -> dict[str, Any]:
        uid = p['uid']
        cd = CARDS_BY_ID[cid]
        ready = self._is_green_ready(p, cid)
        if not ready:
            return {'card_id': cid, 'usable': False, 'target_mode': 'none', 'targets': [], 'reason': '下回合起才能使用'}
        others = [o for o in self.alive_players() if o['uid'] != uid]
        fog_lim = self._max_target_dist()
        fog_ok = lambda t: fog_lim is None or self.distance(uid, t) <= fog_lim

        if cd.key == 'canteen':
            if self._drinks_disabled():
                return {'card_id': cid, 'usable': False, 'target_mode': 'self', 'targets': [], 'reason': '乾旱期間無效'}
            if self.alive_count() <= 2:
                return {'card_id': cid, 'usable': False, 'target_mode': 'self', 'targets': [], 'reason': '剩 2 人時無效'}
            return {'card_id': cid, 'usable': True, 'target_mode': 'self', 'targets': [], 'reason': ''}
        if cd.key == 'smoke_bomb':
            return {'card_id': cid, 'usable': not in_dying, 'target_mode': 'self', 'targets': [], 'reason': ''}
        if not in_play:
            return {'card_id': cid, 'usable': False, 'target_mode': 'none', 'targets': [], 'reason': '限自己出牌階段'}
        if cd.key in ('spare_mag', 'pigeon'):
            return {'card_id': cid, 'usable': True, 'target_mode': 'self', 'targets': [], 'reason': ''}
        if cd.key == 'boot_knife':
            targets = [o['uid'] for o in others if self.distance(uid, o['uid']) <= 1 and fog_ok(o['uid'])]
            return {'card_id': cid, 'usable': bool(targets), 'target_mode': 'player', 'targets': targets,
                    'reason': '' if targets else '距離 1 內沒有目標'}
        if cd.key == 'lasso':
            targets = [o['uid'] for o in others
                       if fog_ok(o['uid']) and any(CARDS_BY_ID[eq].color in ('blue', 'green') for eq in o['equips'])]
            return {'card_id': cid, 'usable': bool(targets), 'target_mode': 'player_equip', 'targets': targets,
                    'reason': '' if targets else '沒有可套取的藍／綠裝備'}
        return {'card_id': cid, 'usable': False, 'target_mode': 'none', 'targets': [], 'reason': '需於對應時機觸發'}

    def _instant_green_actions(self, p: dict[str, Any], *, in_dying: bool = False) -> list[dict[str, Any]]:
        out = []
        for cid in self._ready_greens(p, {'canteen', 'smoke_bomb'}):
            info = self._usable_green_info(p, cid, in_play=False, in_dying=in_dying)
            if info['usable']:
                out.append({'action': 'use_green', 'card_id': cid})
        return out

    def legal_actions(self, uid: int) -> list[dict[str, Any]]:
        """回傳該玩家目前所有合法動作清單（供模擬器 / 電腦玩家 / 測試使用）。"""
        if self.phase == 'gameover' or self.pending is None:
            return []
        pend = self.pending
        kind = pend['kind']
        if kind == 'choose_char':
            if uid not in pend['uids']:
                return []
            return [{'action': 'choose_char', 'char': k} for k in self.char_choices.get(str(uid), [])]
        if pend.get('uid') != uid:
            if self.phase == 'playing':
                p = self._player(uid)
                if p['alive']:
                    return self._instant_green_actions(p)
            return []
        p = self._player(uid)
        if kind == 'judge_reroll':
            return [{'action': 'keep'}, {'action': 'reroll'}] + self._instant_green_actions(p)
        if kind == 'judge_horseshoe':
            return [{'action': 'skip'}, {'action': 'use_horseshoe'}] + self._instant_green_actions(p)
        if kind == 'horseshoe_pick':
            return [{'action': 'pick', 'card_id': c} for c in pend['cards']] + self._instant_green_actions(p)
        if kind == 'mira_scry':
            cards = list(pend['cards'])
            if len(cards) == 1:
                c = cards[0]
                return [
                    {'action': 'mira_scry', 'top': [c], 'bottom': []},
                    {'action': 'mira_scry', 'top': [], 'bottom': [c]},
                ]
            a, b = cards[0], cards[1]
            return [
                {'action': 'mira_scry', 'top': [a, b], 'bottom': []},
                {'action': 'mira_scry', 'top': [b, a], 'bottom': []},
                {'action': 'mira_scry', 'top': [a], 'bottom': [b]},
                {'action': 'mira_scry', 'top': [b], 'bottom': [a]},
                {'action': 'mira_scry', 'top': [], 'bottom': [a, b]},
                {'action': 'mira_scry', 'top': [], 'bottom': [b, a]},
            ]
        if kind == 'joe_choice':
            return [{'action': 'draw_normal'}, {'action': 'peek3'}] + self._instant_green_actions(p)
        if kind == 'joe_pick':
            cards = list(pend['cards'])
            out = []
            for k in cards:
                rest = [c for c in cards if c != k]
                out.append({'action': 'joe_pick', 'keep_id': k, 'top_order': rest})
                if len(rest) == 2:
                    out.append({'action': 'joe_pick', 'keep_id': k, 'top_order': [rest[1], rest[0]]})
            return out + self._instant_green_actions(p)
        if kind == 'owen_give':
            others = [o['uid'] for o in self.alive_players() if o['uid'] != uid]
            return [{'action': 'owen_give', 'card_id': c, 'target': t} for c in pend['cards'] for t in others] + self._instant_green_actions(p)
        if kind == 'play':
            out: list[dict[str, Any]] = [{'action': 'end_play'}]
            if not self.lena_used_turn:
                ab = self._get_hook(p, 'active_ability')
                if ab == 'cycle_one':
                    for c in p['hand']:
                        out.append({'action': 'ability', 'card_id': c})
                elif ab == 'peek_role':
                    for o in self.alive_players():
                        if o['uid'] != uid and not o['role_revealed'] and o['uid'] not in p.get('peeked_roles', []):
                            out.append({'action': 'ability', 'target': o['uid']})
            # 可主動發動的綠牌
            for eq in list(p['equips']):
                if CARDS_BY_ID[eq].color != 'green':
                    continue
                ginfo = self._usable_green_info(p, eq, in_play=True)
                if not ginfo['usable']:
                    continue
                mode = ginfo['target_mode']
                if mode == 'self':
                    out.append({'action': 'use_green', 'card_id': eq})
                elif mode == 'player':
                    for t in ginfo['targets']:
                        out.append({'action': 'use_green', 'card_id': eq, 'target': t})
                elif mode == 'player_equip':
                    for t in ginfo['targets']:
                        tp = self._player(t)
                        for teq in tp['equips']:
                            if CARDS_BY_ID[teq].color in ('blue', 'green'):
                                out.append({'action': 'use_green', 'card_id': eq, 'target': t, 'target_equip_id': teq})
            # 可打出的手牌
            for c in p['hand']:
                info = self._playable_card_info(p, c)
                if not info['playable']:
                    continue
                mode = info['target_mode']
                cost_n = int(info.get('cost_discard', 0))
                cost_opts = [None] if cost_n == 0 else [x for x in p['hand'] if x != c]
                for cost_id in cost_opts:
                    base = {'action': 'play_card', 'card_id': c}
                    if cost_id is not None:
                        base['cost_card_id'] = cost_id
                    if mode in ('none', 'self'):
                        out.append(base)
                    elif mode in ('player', 'any_alive'):
                        for t in info['targets']:
                            out.append({**base, 'target': t})
                    elif mode == 'player_zone':
                        for t in info['targets']:
                            tp = self._player(t)
                            if tp['hand']:
                                out.append({**base, 'target': t, 'target_zone': 'hand'})
                            for eq in tp['equips']:
                                out.append({**base, 'target': t, 'target_zone': 'equip', 'target_equip_id': eq})
            return out
        if kind == 'respond_dodge':
            return [{'action': 'take_hit'}] + [{'action': 'dodge', 'card_id': c} for c in pend['card_ids']] + self._instant_green_actions(p)
        if kind == 'respond_raid':
            return [{'action': 'take_hit'}] + [{'action': 'discard_bang', 'card_id': c} for c in pend['card_ids']] + self._instant_green_actions(p)
        if kind == 'respond_duel':
            return [{'action': 'take_hit'}] + [{'action': 'discard_bang', 'card_id': c} for c in pend['card_ids']] + self._instant_green_actions(p)
        if kind == 'dying':
            return [{'action': 'give_up'}] + [{'action': 'whiskey', 'card_id': c} for c in self._whiskey_card_ids(p)] + self._instant_green_actions(p, in_dying=True)
        if kind == 'daisy_counter':
            return [{'action': 'pass'}] + [{'action': 'counter', 'card_id': c} for c in pend['card_ids']] + self._instant_green_actions(p)
        if kind == 'market_pick':
            return [{'action': 'pick', 'card_id': c} for c in pend['pool']] + self._instant_green_actions(p)
        if kind == 'brawl_pick':
            tp = self._player(pend['target'])
            out = []
            if tp['hand']:
                out.append({'action': 'brawl_pick', 'target_zone': 'hand'})
            for eq in tp['equips']:
                out.append({'action': 'brawl_pick', 'target_zone': 'equip', 'target_equip_id': eq})
            return out + self._instant_green_actions(p)
        if kind == 'discard':
            return [{'action': 'discard', 'card_id': c} for c in p['hand']] + self._instant_green_actions(p)
        return []

    # ── 玩家視角（嚴格不洩漏別人手牌與隱藏身分） ──
    def view(self, viewer_uid: int) -> dict[str, Any]:
        viewer = next((p for p in self.players if p['uid'] == viewer_uid), None)
        viewer_in_game = viewer is not None
        peeked_set = set(viewer.get('peeked_roles', [])) if viewer_in_game else set()

        players_out = []
        for p in self.players:
            is_me = p['uid'] == viewer_uid
            peeked = (not p['role_revealed']) and (not is_me) and (p['uid'] in peeked_set)
            show_role = p['role_revealed'] or is_me or peeked or self.phase == 'gameover'
            ch = CHARS_BY_KEY[p['char']] if p.get('char') else None
            dist = (self.distance(viewer_uid, p['uid'])
                    if viewer_in_game and viewer['alive'] and p['alive'] and not is_me else None)
            eq_list = []
            new_g = set(p.get('new_greens', []))
            for cid in p['equips']:
                d = card_to_dict(cid)
                if d['color'] == 'green':
                    d['ready'] = cid not in new_g
                else:
                    d['ready'] = self._equip_active(p, cid)
                eq_list.append(d)
            players_out.append({
                'uid': str(p['uid']),
                'name': p['name'],
                'seat': p['seat'],
                'alive': p['alive'],
                'hp': p['hp'],
                'max_hp': p['max_hp'],
                'role': p['role'] if show_role else None,
                'role_name': ROLE_NAMES[p['role']] if show_role else None,
                'role_emoji': ROLE_EMOJI[p['role']] if show_role else None,
                'role_revealed': p['role_revealed'],
                'peeked': peeked,
                'smoke_active': bool(p.get('smoke_active', False)),
                'char': ch.to_dict() if ch else None,
                'hand_count': len(p['hand']),
                'equips': eq_list,
                'distance': dist,
                'range': self.attack_range(p['uid']) if p['alive'] else 0,
                'is_turn': self.phase == 'playing' and p['uid'] == self.current_uid,
                'is_me': is_me,
            })

        pending_out: Optional[dict[str, Any]] = None
        if self.pending is not None:
            pend = self.pending
            kind = pend['kind']
            if kind == 'choose_char':
                my_waiting = viewer_uid in pend['uids']
                pending_out = {
                    'kind': 'choose_char',
                    'for_me': my_waiting,
                    'waiting_uids': [str(u) for u in pend['uids']],
                    'timeout_sec': pend['timeout_sec'],
                }
                if my_waiting:
                    pending_out['choices'] = [
                        CHARS_BY_KEY[k].to_dict() for k in self.char_choices.get(str(viewer_uid), [])
                    ]
            else:
                target_uid = pend['uid']
                for_me = viewer_uid == target_uid
                target_name = self._player(target_uid)['name']
                pending_out = {
                    'kind': kind,
                    'for_me': for_me,
                    'uid': str(target_uid),
                    'name': target_name,
                    'timeout_sec': pend['timeout_sec'],
                }
                if kind == 'market_pick':
                    pending_out['pool'] = [card_to_dict(c) for c in pend['pool']]
                if for_me:
                    p = self._player(viewer_uid)
                    # 隨時可用綠牌（水壺／煙霧彈）提示
                    if kind != 'play':
                        ig = []
                        for cid in self._ready_greens(p, {'canteen', 'smoke_bomb'}):
                            gi = self._usable_green_info(p, cid, in_play=False, in_dying=(kind == 'dying'))
                            if gi['usable']:
                                ig.append(card_to_dict(cid))
                        if ig:
                            pending_out['instant_greens'] = ig

                    if kind == 'judge_reroll':
                        pending_out['judge_kind'] = pend['judge_kind']
                        pending_out['card'] = card_to_dict(pend['card_id'])
                    elif kind == 'judge_horseshoe':
                        pending_out['judge_kind'] = pend['judge_kind']
                        pending_out['card'] = card_to_dict(pend['card_id'])
                    elif kind == 'horseshoe_pick':
                        pending_out['judge_kind'] = pend['judge_kind']
                        pending_out['cards'] = [card_to_dict(c) for c in pend['cards']]
                    elif kind == 'mira_scry':
                        pending_out['cards'] = [card_to_dict(c) for c in pend['cards']]
                    elif kind == 'joe_pick':
                        pending_out['cards'] = [card_to_dict(c) for c in pend['cards']]
                    elif kind == 'owen_give':
                        pending_out['cards'] = [card_to_dict(c) for c in pend['cards']]
                        pending_out['targets'] = [
                            {'uid': str(o['uid']), 'name': o['name']}
                            for o in self.alive_players() if o['uid'] != viewer_uid
                        ]
                    elif kind == 'brawl_pick':
                        tp = self._player(pend['target'])
                        pending_out['target'] = str(tp['uid'])
                        pending_out['target_name'] = tp['name']
                        pending_out['target_hand_count'] = len(tp['hand'])
                        pending_out['target_equips'] = [card_to_dict(eq) for eq in tp['equips']]
                    elif kind == 'play':
                        playable = {}
                        for c in p['hand']:
                            info = self._playable_card_info(p, c)
                            info['targets'] = [str(t) for t in info.get('targets', [])]
                            playable[str(c)] = info
                        ready_greens = {}
                        for eq in p['equips']:
                            if CARDS_BY_ID[eq].color == 'green':
                                gi = self._usable_green_info(p, eq, in_play=True)
                                gi['targets'] = [str(t) for t in gi.get('targets', [])]
                                ready_greens[str(eq)] = gi
                        pending_out['playable'] = playable
                        pending_out['ready_greens'] = ready_greens
                        ab = self._get_hook(p, 'active_ability')
                        if ab == 'cycle_one':
                            pending_out['can_ability'] = (not self.lena_used_turn and len(p['hand']) > 0)
                            pending_out['ability_kind'] = 'cycle_one'
                        elif ab == 'peek_role':
                            pts = [str(o['uid']) for o in self.alive_players()
                                   if o['uid'] != viewer_uid and not o['role_revealed'] and o['uid'] not in p.get('peeked_roles', [])]
                            pending_out['can_ability'] = (not self.lena_used_turn and bool(pts))
                            pending_out['ability_kind'] = 'peek_role'
                            pending_out['ability_targets'] = pts
                        else:
                            pending_out['can_ability'] = False
                            pending_out['ability_kind'] = None
                        pending_out['bang_used'] = self.bang_used_turn
                        pending_out['bang_quota'] = self._bang_quota(p)
                        pending_out['bang_unlimited'] = self._bang_unlimited(p)
                        pending_out['cards_played_turn'] = self.cards_played_turn
                        pending_out['max_plays_turn'] = self._max_plays_turn()
                        pending_out['hand_limit'] = self._hand_limit(p)
                    elif kind == 'respond_dodge':
                        pending_out['card_ids'] = list(pend['card_ids'])
                        pending_out['dodges_left'] = int(pend.get('dodges_left', 1))
                        pending_out['source_name'] = self._player(pend['source'])['name']
                        pending_out['label'] = pend['label']
                    elif kind in ('respond_raid', 'respond_duel', 'daisy_counter'):
                        pending_out['card_ids'] = list(pend['card_ids'])
                        if 'source' in pend and pend['source'] is not None:
                            pending_out['source_name'] = self._player(pend['source'])['name']
                        if 'other' in pend:
                            pending_out['source_name'] = self._player(pend['other'])['name']
                    elif kind == 'dying':
                        pending_out['needed'] = pend['needed']
                        pending_out['card_ids'] = self._whiskey_card_ids(p)
                    elif kind == 'discard':
                        pending_out['need'] = pend['need']

        my_hand = [card_to_dict(c) for c in viewer['hand']] if viewer_in_game else []
        my_role = viewer['role'] if viewer_in_game else None
        my_target = self._three_player_target_of(viewer) if (viewer_in_game and self.is_three_player) else None
        winner_name = {
            'law': '警長與副警長',
            'outlaw': '歹徒陣營',
            'renegade': '叛徒',
            'deputy': '副警長',
            'draw': '平手',
        }.get(self.winner)
        active_ev = EVENTS_BY_KEY[self.active_event].to_dict() if self.active_event else None

        my_instant_greens: list[int] = []
        if self.phase == 'playing' and viewer_in_game and viewer['alive']:
            in_my_dying = (
                self.pending is not None
                and self.pending.get('kind') == 'dying'
                and self.pending.get('uid') == viewer_uid
            )
            for cid in self._ready_greens(viewer, {'canteen', 'smoke_bomb'}):
                gi = self._usable_green_info(viewer, cid, in_play=False, in_dying=in_my_dying)
                if gi['usable']:
                    my_instant_greens.append(cid)

        return {
            'options': {'exp_frontier': self.exp_frontier, 'exp_events': self.exp_events},
            'is_three_player': self.is_three_player,
            'my_target_uid': str(my_target['uid']) if my_target else None,
            'my_target_name': my_target['name'] if my_target else None,
            'active_event': active_ev,
            'event_deck_count': len(self.event_deck),
            'event_flip_seq': self.event_flip_seq,
            'phase': self.phase,
            'step_seq': self.step_seq,
            'round': self.round_no,
            'turn_uid': str(self.current_uid) if self.phase == 'playing' else None,
            'deck_count': len(self.deck),
            'discard_count': len(self.discard),
            'discard_top': card_to_dict(self.discard[-1]) if self.discard else None,
            'last_play': ({
                'card': card_to_dict(self.last_play['card_id']),
                'by_uid': str(self.last_play['by_uid']), 'by_name': self.last_play['by_name'],
                'target_uid': str(self.last_play['target_uid']) if self.last_play.get('target_uid') is not None else None,
                'target_name': self.last_play.get('target_name'),
                'seq': self.last_play['seq'],
            } if self.last_play and self.last_play.get('card_id') in CARDS_BY_ID else None),
            'last_judge': ({
                'seq': self.last_judge['seq'], 'uid': str(self.last_judge['uid']), 'name': self.last_judge['name'],
                'kind': self.last_judge['kind'], 'card': card_to_dict(self.last_judge['card_id']),
                'ok': bool(self.last_judge['ok']), 'text': self.last_judge['text'],
            } if self.last_judge and self.last_judge.get('card_id') in CARDS_BY_ID else None),
            'players': players_out,
            'my_hand': my_hand,
            'my_instant_greens': my_instant_greens,
            'my_role': my_role,
            'my_role_name': ROLE_NAMES[my_role] if my_role else None,
            'my_role_desc': (f'目標：親手擊殺 {my_target["name"]}（若目標被別人殺死則改為最後存活）'
                             if my_target else (ROLE_DESC[my_role] if my_role else None)),
            'auto_dodge': bool(viewer['auto_dodge']) if viewer_in_game else False,
            'alive_count': self.alive_count(),
            'pending': pending_out,
            'logs': list(self.logs[-LOG_MAX:]),
            'winner': self.winner,
            'winner_name': winner_name,
            'winner_uids': [str(u) for u in self.winner_uids],
        }
