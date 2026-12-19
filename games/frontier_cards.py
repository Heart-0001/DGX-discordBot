"""「荒野槍聲」固定牌庫（80 張）與原創角色表（16 名）。

所有名稱、卡面文字與角色能力皆為原創，不含任何市售桌遊名稱。
角色能力以資料 + 掛勾（hooks）定義，方便引擎查表與後續擴充。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

SUITS = ('♠', '♥', '♦', '♣')
RANKS = ('2', '3', '4', '5', '6', '7', '8', '9', '10', 'J', 'Q', 'K', 'A')
SPADE_EXPLODE_RANKS = frozenset({'2', '3', '4', '5', '6', '7', '8', '9'})

# 人數 → (警長, 副警長, 歹徒, 叛徒)（8 人局僅在邊城擴充開啟時可用）
ROLE_COUNTS: dict[int, tuple[int, int, int, int]] = {
    4: (1, 0, 2, 1),
    5: (1, 1, 2, 1),
    6: (1, 1, 3, 1),
    7: (1, 2, 3, 1),
    8: (1, 2, 3, 2),
}

# 3 人局（邊城擴充）：無警長、全公開，親手殺死指定目標即獲勝
THREE_PLAYER_ROLES: tuple[str, ...] = ('deputy', 'outlaw', 'renegade')
THREE_PLAYER_TARGETS: dict[str, str] = {
    'deputy': 'renegade',
    'outlaw': 'deputy',
    'renegade': 'outlaw',
}

ROLE_NAMES: dict[str, str] = {
    'sheriff': '警長',
    'deputy': '副警長',
    'outlaw': '歹徒',
    'renegade': '叛徒',
}

ROLE_EMOJI: dict[str, str] = {
    'sheriff': '⭐',
    'deputy': '🛡️',
    'outlaw': '💀',
    'renegade': '🎭',
}

ROLE_DESC: dict[str, str] = {
    'sheriff': '消滅所有歹徒與叛徒',
    'deputy': '協助警長消滅所有歹徒與叛徒',
    'outlaw': '消滅警長',
    'renegade': '成為場上最後一名存活者（與警長單挑並擊敗警長）',
}


@dataclass(frozen=True)
class CardDef:
    id: int
    key: str
    name: str
    color: str                # 'brown' | 'blue' | 'green'
    subtype: str              # 'instant' | 'weapon' | 'equip' | 'delay' | 'green'
    suit: str                 # '♠' | '♥' | '♦' | '♣'
    rank: str                 # '2'..'10' | 'J' | 'Q' | 'K' | 'A'
    range: Optional[int]
    emoji: str
    desc: str
    cost_discard: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            'id': self.id,
            'key': self.key,
            'name': self.name,
            'color': self.color,
            'subtype': self.subtype,
            'suit': self.suit,
            'rank': self.rank,
            'range': self.range,
            'emoji': self.emoji,
            'desc': self.desc,
            'cost_discard': self.cost_discard,
        }


@dataclass(frozen=True)
class EventDef:
    key: str
    name: str
    emoji: str
    desc: str
    hooks: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            'key': self.key,
            'name': self.name,
            'emoji': self.emoji,
            'desc': self.desc,
            'hooks': dict(self.hooks),
        }


@dataclass(frozen=True)
class CharacterDef:
    key: str
    title: str
    name: str
    hp: int
    emoji: str
    desc: str
    hooks: dict[str, Any] = field(default_factory=dict)

    @property
    def full_name(self) -> str:
        return f'{self.title} {self.name}'

    def to_dict(self) -> dict[str, Any]:
        return {
            'key': self.key,
            'title': self.title,
            'name': self.name,
            'full_name': self.full_name,
            'hp': self.hp,
            'emoji': self.emoji,
            'desc': self.desc,
            'hooks': dict(self.hooks),
        }


# 牌種中介資料：(key, 中文名, color, subtype, range, emoji, 簡述)
_CARD_META: dict[str, tuple[str, str, str, Optional[int], str, str]] = {
    'bang': ('開火', 'brown', 'instant', None, '🔫', '射程內一名玩家需出「閃身」或掩體判定，否則扣 1 血。每回合限 1 張。'),
    'dodge': ('閃身', 'brown', 'instant', None, '💨', '被「開火」或「掃射」時打出，抵銷該次攻擊。'),
    'whiskey': ('威士忌', 'brown', 'instant', None, '🥃', '回復 1 血（可在自己回合或瀕死時出；剩 2 人時無效）。'),
    'campfire': ('營火', 'brown', 'instant', None, '🔥', '所有存活玩家各回復 1 血。'),
    'stagecoach': ('銀行馬車', 'brown', 'instant', None, '🐎', '抽 3 張牌。'),
    'mailbag': ('郵包', 'brown', 'instant', None, '📨', '抽 2 張牌。'),
    'market': ('市集', 'brown', 'instant', None, '🏪', '翻出與活人數相同的牌，從你開始順時針每人挑 1 張。'),
    'pilfer': ('順手牽羊', 'brown', 'instant', None, '🦊', '對距離 ≤ 1 的玩家，拿走 1 張隨機手牌或指定場上裝備。'),
    'disarm': ('繳械', 'brown', 'instant', None, '🧲', '對任一玩家，棄掉 1 張隨機手牌或指定場上裝備。'),
    'barrage': ('掃射', 'brown', 'instant', None, '💥', '其他所有玩家各吃一發（可用閃身／掩體擋），不佔開火額度。'),
    'raid': ('馬賊突襲', 'brown', 'instant', None, '🐎', '其他所有玩家必須棄 1 張「開火」，否則扣 1 血。'),
    'duel': ('對決', 'brown', 'instant', None, '⚔️', '指定任一玩家，對方先棄「開火」，輪流棄牌；棄不出來者扣 1 血。'),
    'cover': ('掩體', 'blue', 'equip', None, '🪵', '被開火／掃射時可判定：紅心等同閃身，失敗仍可出閃身。'),
    'scope': ('望遠鏡', 'blue', 'equip', None, '🔭', '你看別人的距離 -1（最低 1）。'),
    'mustang': ('快馬', 'blue', 'equip', None, '🐴', '別人看你的距離 +1。'),
    'jail': ('牢房', 'blue', 'delay', None, '⛓️', '放在任一非警長玩家面前；判定非紅心則跳過該回合。'),
    'keg': ('火藥桶', 'blue', 'delay', None, '💣', '回合判定黑桃 2–9 爆炸扣 3 血；否則傳給左手邊下一位活人。'),
    'repeater': ('連發短槍', 'blue', 'weapon', 1, '🔥', '武器（射程 1）：每回合「開火」不限張數。'),
    'revolver': ('左輪', 'blue', 'weapon', 2, '🔫', '武器（射程 2）。'),
    'shotgun': ('獵槍', 'blue', 'weapon', 3, '🎯', '武器（射程 3）。'),
    'carbine': ('卡賓槍', 'blue', 'weapon', 4, '📏', '武器（射程 4）。'),
    'rifle': ('長管步槍', 'blue', 'weapon', 5, '🦅', '武器（射程 5）。'),
    # 邊城擴充：棕色牌
    'punch': ('拳擊', 'brown', 'instant', None, '👊', '對距離 1 的一名玩家出擊（同開火），不佔開火額度。'),
    'sidestep': ('側翻', 'brown', 'instant', None, '🤸', '等同閃身，而且打出後抽 1 張牌。'),
    'snipe': ('遠距狙擊', 'brown', 'instant', None, '🔭', '💰 棄 1 張手牌：對任意距離一名玩家開火，不佔額度。'),
    'moonshine': ('烈酒', 'brown', 'instant', None, '🍶', '💰 棄 1 張手牌：回 2 血（限自己回合；剩 2 人無效）。'),
    'heist': ('突擊搶劫', 'brown', 'instant', None, '🧤', '💰 棄 1 張手牌：無視距離，隨機拿任一玩家 1 張手牌。'),
    'brawl': ('大亂鬥', 'brown', 'instant', None, '💢', '💰 棄 1 張手牌：其他人各棄 1 張（由你指定手牌或某件裝備）。'),
    # 邊城擴充：綠色延遲裝備牌
    'spare_mag': ('備用彈匣', 'green', 'green', None, '🧰', '下回合起可棄掉：本回合開火額度 +1（限出牌階段）。'),
    'boot_knife': ('綁腿匕首', 'green', 'green', None, '🗡️', '下回合起可棄掉：對距離 1 的玩家開火，不佔額度。'),
    'iron_plate': ('舊鐵板', 'green', 'green', None, '🛡️', '下回合起可棄掉：被開火／掃射時等同閃身。'),
    'canteen': ('水壺', 'green', 'green', None, '🫗', '下回合起可隨時棄掉：回 1 血（含瀕死；剩 2 人無效）。'),
    'pigeon': ('信鴿', 'green', 'green', None, '🕊️', '下回合起可棄掉：抽 2 張牌（限出牌階段）。'),
    'horseshoe': ('幸運馬蹄鐵', 'green', 'green', None, '🧲', '下回合起可棄掉：判定時改翻 2 張，選 1 張當結果。'),
    'lasso': ('套索', 'green', 'green', None, '🪢', '下回合起可棄掉：無視距離拿走任一玩家 1 件藍／綠裝備。'),
    'smoke_bomb': ('煙霧彈', 'green', 'green', None, '💨', '下回合起可隨時棄掉：至你下回合開始前別人看你距離 +2。'),
    # 邊城擴充：新藍色裝備牌
    'cellar': ('地窖', 'blue', 'equip', None, '🚪', '別人看你的距離 +1（可與快馬疊加）。'),
    'bipod': ('狙擊架', 'blue', 'equip', None, '📐', '你看別人的距離 -1（可與望遠鏡疊加）。'),
}

_CARD_COST: dict[str, int] = {
    'snipe': 1,
    'moonshine': 1,
    'heist': 1,
    'brawl': 1,
}

# 80 張牌固定表：(key, suit, rank)
# 花色統計：♠ 20（其中 2–9 恰好 8 張：2,3,4,5,6,7,8,9 各 1 張）、♥ 20（25%）、♦ 20、♣ 20。
# 每種牌的花色數量差距均 ≤ 1。
_RAW_DECK: tuple[tuple[str, str, str], ...] = (
    # 開火 × 25（7♠, 6♥, 6♦, 6♣）
    ('bang', '♠', '2'), ('bang', '♠', '3'), ('bang', '♠', '4'), ('bang', '♠', '5'),
    ('bang', '♠', '10'), ('bang', '♠', 'J'), ('bang', '♠', 'A'),
    ('bang', '♥', '2'), ('bang', '♥', '5'), ('bang', '♥', '8'),
    ('bang', '♥', '10'), ('bang', '♥', 'Q'), ('bang', '♥', 'A'),
    ('bang', '♦', '2'), ('bang', '♦', '4'), ('bang', '♦', '6'),
    ('bang', '♦', '9'), ('bang', '♦', 'J'), ('bang', '♦', 'K'),
    ('bang', '♣', '2'), ('bang', '♣', '4'), ('bang', '♣', '6'),
    ('bang', '♣', '8'), ('bang', '♣', '10'), ('bang', '♣', 'Q'),
    # 閃身 × 12（3♠, 3♥, 3♦, 3♣）
    ('dodge', '♠', '6'), ('dodge', '♠', 'Q'), ('dodge', '♠', 'K'),
    ('dodge', '♥', '3'), ('dodge', '♥', '7'), ('dodge', '♥', 'J'),
    ('dodge', '♦', '3'), ('dodge', '♦', '7'), ('dodge', '♦', 'Q'),
    ('dodge', '♣', '3'), ('dodge', '♣', '7'), ('dodge', '♣', 'K'),
    # 威士忌 × 6（1♠, 2♥, 2♦, 1♣）
    ('whiskey', '♠', '10'),
    ('whiskey', '♥', '4'), ('whiskey', '♥', '9'),
    ('whiskey', '♦', '5'), ('whiskey', '♦', '10'),
    ('whiskey', '♣', '5'),
    # 營火 × 1（1♥）
    ('campfire', '♥', '6'),
    # 銀行馬車 × 1（1♦）
    ('stagecoach', '♦', 'A'),
    # 郵包 × 2（1♥, 1♣）
    ('mailbag', '♥', 'K'), ('mailbag', '♣', '9'),
    # 市集 × 2（1♠, 1♣）
    ('market', '♠', 'J'), ('market', '♣', 'J'),
    # 順手牽羊 × 4（1♠, 1♥, 1♦, 1♣）
    ('pilfer', '♠', '7'), ('pilfer', '♥', 'J'), ('pilfer', '♦', '8'), ('pilfer', '♣', 'A'),
    # 繳械 × 4（1♠, 1♥, 1♦, 1♣）
    ('disarm', '♠', '8'), ('disarm', '♥', 'Q'), ('disarm', '♦', 'Q'), ('disarm', '♣', '10'),
    # 掃射 × 1（1♦）
    ('barrage', '♦', '10'),
    # 馬賊突襲 × 2（1♥, 1♦）
    ('raid', '♥', '10'), ('raid', '♦', 'K'),
    # 對決 × 3（1♠, 1♦, 1♣）
    ('duel', '♠', 'Q'), ('duel', '♦', 'A'), ('duel', '♣', 'J'),
    # 掩體 × 2（1♠, 1♥）
    ('cover', '♠', 'K'), ('cover', '♥', 'A'),
    # 望遠鏡 × 1（1♠）
    ('scope', '♠', 'A'),
    # 快馬 × 2（1♦, 1♣）
    ('mustang', '♦', '8'), ('mustang', '♣', '9'),
    # 牢房 × 3（1♠, 1♥, 1♣）
    ('jail', '♠', '10'), ('jail', '♥', '4'), ('jail', '♣', '4'),
    # 火藥桶 × 1（1♠）
    ('keg', '♠', '9'),
    # 武器：連發短槍 × 2（1♦, 1♣）、左輪 × 3（1♥, 1♦, 1♣）、獵槍 × 1（1♣）、卡賓槍 × 1（1♥）、長管步槍 × 1（1♠）
    ('repeater', '♦', 'J'), ('repeater', '♣', 'Q'),
    ('revolver', '♥', '8'), ('revolver', '♦', '2'), ('revolver', '♣', 'K'),
    ('shotgun', '♣', 'A'),
    ('carbine', '♥', 'K'),
    ('rifle', '♠', 'J'),
)

DECK_CARDS: tuple[CardDef, ...] = tuple(
    CardDef(
        id=i + 1,
        key=key,
        name=_CARD_META[key][0],
        color=_CARD_META[key][1],
        subtype=_CARD_META[key][2],
        suit=suit,
        rank=rank,
        range=_CARD_META[key][3],
        emoji=_CARD_META[key][4],
        desc=_CARD_META[key][5],
        cost_discard=_CARD_COST.get(key, 0),
    )
    for i, (key, suit, rank) in enumerate(_RAW_DECK)
)

# 邊城擴充固定新牌（共 25 張：新棕 11 + 綠 12 + 新藍 2；花色 7♠ 6♥ 6♦ 6♣，紅心 24%）
_RAW_EXP_DECK: tuple[tuple[str, str, str], ...] = (
    # 新棕色牌 × 11
    ('punch', '♠', '8'), ('punch', '♥', '3'), ('punch', '♦', '5'),
    ('sidestep', '♠', 'Q'), ('sidestep', '♣', '7'),
    ('snipe', '♦', 'A'), ('snipe', '♣', 'K'),
    ('moonshine', '♥', 'Q'), ('moonshine', '♦', '9'),
    ('heist', '♠', 'J'),
    ('brawl', '♣', '10'),
    # 綠色延遲裝備牌 × 12
    ('spare_mag', '♠', '9'), ('spare_mag', '♦', '4'),
    ('boot_knife', '♦', '7'), ('boot_knife', '♣', '6'),
    ('iron_plate', '♠', '10'), ('iron_plate', '♥', '8'),
    ('canteen', '♥', '4'), ('canteen', '♣', '5'),
    ('pigeon', '♥', 'J'),
    ('horseshoe', '♦', 'Q'),
    ('lasso', '♠', 'K'),
    ('smoke_bomb', '♣', '8'),
    # 新藍色裝備牌 × 2
    ('cellar', '♠', 'A'),
    ('bipod', '♥', 'K'),
)

EXP_CARDS: tuple[CardDef, ...] = tuple(
    CardDef(
        id=len(DECK_CARDS) + i + 1,
        key=key,
        name=_CARD_META[key][0],
        color=_CARD_META[key][1],
        subtype=_CARD_META[key][2],
        suit=suit,
        rank=rank,
        range=_CARD_META[key][3],
        emoji=_CARD_META[key][4],
        desc=_CARD_META[key][5],
        cost_discard=_CARD_COST.get(key, 0),
    )
    for i, (key, suit, rank) in enumerate(_RAW_EXP_DECK)
)

ALL_CARDS: tuple[CardDef, ...] = DECK_CARDS + EXP_CARDS
CARDS_BY_ID: dict[int, CardDef] = {c.id: c for c in ALL_CARDS}

assert len(DECK_CARDS) == 80, f'基本牌庫必須剛好 80 張，目前 {len(DECK_CARDS)}'
assert len(EXP_CARDS) == 25, f'擴充新牌目前 {len(EXP_CARDS)} 張'


def card_to_dict(card_id: int) -> dict[str, Any]:
    return CARDS_BY_ID[card_id].to_dict()


def card_label(card_id: int) -> str:
    c = CARDS_BY_ID[card_id]
    return f'{c.name}({c.suit}{c.rank})'


def is_heart(card_id: int) -> bool:
    return CARDS_BY_ID[card_id].suit == '♥'


def is_spade(card_id: int) -> bool:
    return CARDS_BY_ID[card_id].suit == '♠'


def is_keg_boom(card_id: int) -> bool:
    c = CARDS_BY_ID[card_id]
    return c.suit == '♠' and c.rank in SPADE_EXPLODE_RANKS


# 16 名原創角色（hooks 為純資料，引擎不直接判斷角色名）
CHARACTERS: tuple[CharacterDef, ...] = (
    CharacterDef(
        key='grant', title='鐵匠', name='葛蘭特', hp=4, emoji='⚒️',
        desc='裝備任何武器時，射程額外 +1（預設射程不受影響）。',
        hooks={'weapon_range_bonus': 1},
    ),
    CharacterDef(
        key='lena', title='賭徒', name='莉娜', hp=4, emoji='🎲',
        desc='出牌階段限一次：棄 1 張手牌，抽 1 張。',
        hooks={'active_ability': 'cycle_one'},
    ),
    CharacterDef(
        key='duke', title='獵犬', name='杜克', hp=4, emoji='🐕',
        desc='你的開火被閃身或掩體擋下時，你抽 1 張。',
        hooks={'on_bang_dodged': 'draw_1'},
    ),
    CharacterDef(
        key='martha', title='修女', name='瑪莎', hp=4, emoji='✝️',
        desc='你打出威士忌時，可改為讓任一活人回 1 血（不看距離）。',
        hooks={'whiskey_can_target_any': True},
    ),
    CharacterDef(
        key='joe', title='鐵路工', name='喬', hp=4, emoji='🛠️',
        desc='抽牌階段可改成：看牌堆頂 3 張，拿 1 張，其餘 2 張依你選的順序放回牌堆頂。',
        hooks={'draw_phase': 'peek3_keep1_order2'},
    ),
    CharacterDef(
        key='daisy', title='牧場女', name='黛西', hp=4, emoji='🤠',
        desc='在別人的回合被某人造成傷害後（沒死的話），可立即對傷害來源打出 1 張開火，無視距離、不佔額度。每個別人回合限一次。',
        hooks={'on_damaged_offturn': 'counter_bang'},
    ),
    CharacterDef(
        key='bruno', title='礦工', name='布魯諾', hp=4, emoji='⛏️',
        desc='棄牌階段手牌上限 = 目前血量 + 2。',
        hooks={'hand_limit_bonus': 2},
    ),
    CharacterDef(
        key='ann', title='郵差', name='小安', hp=3, emoji='📬',
        desc='你的回合開始時（判定之後、抽牌之前），若手牌少於 2 張，補到 2 張。',
        hooks={'on_turn_before_draw': 'refill_to_2'},
    ),
    CharacterDef(
        key='vera', title='神槍手', name='薇拉', hp=3, emoji='🎯',
        desc='每回合你的第一張開火，目標不能用掩體判定。',
        hooks={'first_bang_ignores_cover': True},
    ),
    CharacterDef(
        key='howard', title='醫生', name='霍華', hp=4, emoji='🩺',
        desc='回合結束時，若本回合你沒有打出任何開火，回 1 血。',
        hooks={'on_turn_end': 'heal_if_no_bang'},
    ),
    CharacterDef(
        key='monte', title='走私客', name='蒙特', hp=4, emoji='🧥',
        desc='可以把手牌中的任一張藍色牌當作閃身打出。',
        hooks={'blue_as_dodge': True},
    ),
    CharacterDef(
        key='elise', title='說書人', name='伊莉絲', hp=4, emoji='📖',
        desc='你的判定若翻出黑桃，可以重判一次（每次判定限一次）。',
        hooks={'on_judge_spade': 'reroll_once'},
    ),
    CharacterDef(
        key='taka', title='嚮導', name='塔卡', hp=4, emoji='🪶',
        desc='不受馬賊突襲影響；別人打出馬賊突襲時你抽 1 張。',
        hooks={'immune_to_raid_draw': True},
    ),
    CharacterDef(
        key='lulu', title='酒保', name='露露', hp=4, emoji='🍾',
        desc='任何人打出威士忌或營火時，你抽 1 張（營火只抽 1 張）。',
        hooks={'on_any_drink': 'draw_1'},
    ),
    CharacterDef(
        key='rex', title='逃犯', name='雷克斯', hp=3, emoji='🗝️',
        desc='不能被放牢房；你場上的裝備被別人拿走或棄掉時，你抽 1 張。',
        hooks={'immune_to_jail': True, 'on_equip_lost': 'draw_1'},
    ),
    CharacterDef(
        key='owen', title='驛站長', name='歐文', hp=4, emoji='📯',
        desc='抽牌階段抽 3 張，然後必須把其中 1 張面朝下交給另一名活人。',
        hooks={'draw_phase': 'draw3_give1'},
    ),
)

# 邊城擴充：8 名新角色
EXP_CHARACTERS: tuple[CharacterDef, ...] = (
    CharacterDef(
        key='carlos', title='馴馬師', name='卡洛斯', hp=4, emoji='🐎',
        desc='裝備快馬或地窖時，你抽 1 張。',
        hooks={'on_equip_keys_draw': ['mustang', 'cellar']},
    ),
    CharacterDef(
        key='grace', title='寡婦', name='葛蕾絲', hp=4, emoji='🥀',
        desc='每當有其他玩家死亡，你回 1 血。',
        hooks={'on_other_death': 'heal_1'},
    ),
    CharacterDef(
        key='oba', title='拳擊手', name='歐巴', hp=4, emoji='🥊',
        desc='你的拳擊可打距離 2 以內；目標需要 2 張閃身才擋得下。',
        hooks={'punch_range': 2, 'punch_dodges': 2},
    ),
    CharacterDef(
        key='nora', title='偵探', name='諾拉', hp=3, emoji='🕵️',
        desc='出牌階段限一次：偷看一名玩家的身分（僅你看得到；警長不需看）。',
        hooks={'active_ability': 'peek_role'},
    ),
    CharacterDef(
        key='fitz', title='商人', name='費茲', hp=4, emoji='💼',
        desc='打出 💰 成本牌時不用付棄牌成本。',
        hooks={'free_cost': True},
    ),
    CharacterDef(
        key='hank', title='老兵', name='漢克', hp=4, emoji='🎖️',
        desc='綠色延遲裝備牌放下的那一回合就能直接發動。',
        hooks={'green_ready_immediately': True},
    ),
    CharacterDef(
        key='mira', title='吉普賽人', name='米拉', hp=3, emoji='🔮',
        desc='回合開始抽牌前，可看牌堆頂 2 張並任意排在牌堆頂或牌堆底。',
        hooks={'on_turn_before_draw_scry': 2},
    ),
    CharacterDef(
        key='todd', title='囚犯', name='塔德', hp=4, emoji='⛓️',
        desc='被牢房判定失敗時，仍可抽 1 張牌（其餘回合跳過）。',
        hooks={'jail_fail_draw': 1},
    ),
)

ALL_CHARACTERS: tuple[CharacterDef, ...] = CHARACTERS + EXP_CHARACTERS
CHARS_BY_KEY: dict[str, CharacterDef] = {c.key: c for c in ALL_CHARACTERS}

# 事件牌堆：16 張一般事件 + 固定放最後的「最後的黃昏」
EVENTS: tuple[EventDef, ...] = (
    EventDef('sandstorm', '沙塵暴', '🌪️', '這一輪所有距離 +1。', {'distance_mod': 1}),
    EventDef('gold_rush', '淘金熱', '✨', '這一輪抽牌階段多抽 1 張。', {'draw_bonus': 1}),
    EventDef('drought', '乾旱', '🏜️', '這一輪威士忌、烈酒、水壺皆無效。', {'disable_drinks': True}),
    EventDef('curfew', '宵禁', '🏮', '這一輪每人每回合最多打出 3 張牌。', {'max_plays_turn': 3}),
    EventDef('fiesta', '慶典', '🎉', '這一輪開火不限張數。', {'bang_unlimited': True}),
    EventDef('truce', '停火協議', '🕊️', '這一輪不能打出對決、馬賊突襲、大亂鬥。', {'banned_cards': ['duel', 'raid', 'brawl']}),
    EventDef('railroad', '鐵路通車', '🚂', '這一輪所有距離 -1（最少 1）。', {'distance_mod': -1}),
    EventDef('carnival', '狂歡夜', '🎆', '這一輪每人回合開始時回 1 血。', {'turn_start_hp': 1}),
    EventDef('bounty', '懸賞告示', '📜', '這一輪擊殺任何人，擊殺者額外抽 2 張。', {'kill_draw_bonus': 2}),
    EventDef('night_raid', '夜襲', '🌑', '這一輪所有藍色裝備失效（武器射程除外）。', {'disable_blue_non_weapon': True}),
    EventDef('supply_wagon', '補給車', '🛞', '翻開時所有活人各抽 1 張。', {'on_flip_all_draw': 1}),
    EventDef('fog', '大霧', '🌫️', '這一輪不能指定距離大於 1 的目標（含無視距離的牌與修女瑪莎給遠處玩家的威士忌）。', {'max_target_dist': 1}),
    EventDef('headwind', '逆風', '💨', '這一輪改為逆時針輪流行動，群體效果的結算順序也反過來。', {'turn_direction': -1}),
    EventDef('ammo_shortage', '彈藥短缺', '⚠️', '這一輪所有攻擊需 2 張閃身（掩體成功算 1 張）。', {'dodges_needed': 2}),
    EventDef('heatwave', '熱浪', '🔥', '這一輪棄牌階段手牌上限 -1（最少 0）。', {'hand_limit_mod': -1}),
    EventDef('calm_day', '平靜的一天', '☀️', '沒有特殊效果。', {}),
)

LAST_DUSK = EventDef(
    'last_dusk', '最後的黃昏', '🌅',
    '直到遊戲結束：每人回合開始時扣 1 血（不算任何人造成的）。',
    {'turn_start_hp': -1},
)

EVENTS_BY_KEY: dict[str, EventDef] = {e.key: e for e in (*EVENTS, LAST_DUSK)}
