"""桌遊共用底層(除了荒野槍聲，每一款都繼承這個)：純狀態機，不碰 Discord。

狀態全部放在 self.s(可直接 json.dump)；玩家一律用座位號(0..n-1)互指，避免 uid 當 dict key 被 JSON 轉成字串。
pending = {'kind', 'seats': [還沒動作的座位], 'timeout_sec', ...}；step_seq 改變 = 進到下一步(重設倒數)。
"""
from __future__ import annotations

import random
from typing import Any, Iterable, Optional

MAX_LOGS = 80
BOT_UID_MAX = 1000        # 電腦玩家 uid 用 1..999


class BoardError(Exception):
    """玩家看得到的錯誤(非法操作)。"""


def keep_seats(cls, players, options, prev, rng):
    """seating 用：同一群人再來一局就坐原位，有人進出才重新抽座位。"""
    if prev and {p['uid'] for p in prev.players} == {u for u, _ in players}:
        return sorted(players, key=lambda p: prev.seat_of(p[0]))
    return rng.sample(players, len(players))


class BoardGame:
    KEY = ''
    MIN = 2
    MAX = 8
    OPTIONS: dict[str, Any] = {}               # bool = 開關；tuple = 幾選一(第一個是預設)
    ANYTIME: frozenset[str] = frozenset()      # 還沒輪到也能做的動作(action['action'])，實作在 any_<名稱>
    RACE: frozenset[str] = frozenset()         # 其中比誰手快的：畫面慢一步也照收，來不來得及由遊戲判斷
    COUNT_BOTS = True                          # 有電腦在場的局算不算戰績
    remaining: Optional[float] = None          # 房間在每次動作前填：這一步還剩幾秒

    def __init__(self, players: list[tuple[int, str]], options: Optional[dict] = None, rng: Optional[random.Random] = None):
        self.rng = rng or random.Random()
        problem = self.check(len(players), self.norm_options(options))
        if problem:
            raise BoardError(problem)
        self.s: dict[str, Any] = {
            'options': self.norm_options(options),
            'players': [{'uid': int(u), 'name': str(n)} for u, n in players],
            'phase': 'playing', 'step_seq': 0, 'pending': None,
            'logs': [], 'event': None, 'winners': [], 'win_text': '',
        }
        self.setup()

    # ── 子類別實作 ──
    def setup(self):
        raise NotImplementedError

    def view(self, uid: int) -> dict[str, Any]:
        raise NotImplementedError

    def bot_action(self, seat: int) -> dict[str, Any]:
        raise NotImplementedError

    def default_action(self, seat: int) -> dict[str, Any]:
        """逾時的預設動作。"""
        raise NotImplementedError

    async def think(self, seat: int) -> dict[str, Any]:
        """電腦玩家的動作；要算很久的遊戲覆寫成開另一個行程。"""
        return self.bot_action(seat)

    def bot_wait(self) -> Optional[float]:
        """電腦動作前停幾秒；None = 用房間的預設。"""
        return None

    def bot_extra(self) -> Optional[tuple[int, dict[str, Any]]]:
        """沒輪到、但電腦想做的事(搶出、抓人)：(座位, 動作)。同一步裡要每次都回傳一樣的。"""
        return None

    def rehearse(self, seat: int, action: dict[str, Any], private: bool = False) -> Iterable[float]:
        """電腦決定好動作後，要一步一步擺給人看的遊戲用：每改一次畫面就 yield 要停幾秒，走完才真的動作。
        private = 只給座位本人看，別人看到的跟真人自己出一樣。"""
        return ()

    def unrehearse(self):
        """擺到一半不擺了(本人接手、解散)：畫面恢復原狀。"""

    def points(self) -> dict[int, int]:
        """這一局每個人的得分(uid → 分)，房間會一局一局加起來；不計分的遊戲不用管。"""
        return {}

    @classmethod
    def seating(cls, players: list[tuple[int, str]], options: dict, prev: Optional['BoardGame'], rng: random.Random) -> list[tuple[int, str]]:
        """開局排座位：players[0] 是房主，prev 是同一房的上一局。要隨機的遊戲在 setup 自己洗。"""
        return players

    # ── 設定 ──
    @classmethod
    def norm_options(cls, raw: Any) -> dict[str, Any]:
        raw = raw if isinstance(raw, dict) else {}
        return {k: (raw.get(k) if raw.get(k) in d else d[0]) if isinstance(d, tuple) else bool(raw.get(k, d))
                for k, d in cls.OPTIONS.items()}

    @classmethod
    def check(cls, n: int, options: dict[str, Any]) -> str:
        """不能開局的原因；空字串 = 可以。"""
        if not cls.MIN <= n <= cls.MAX:
            return f'需要 {cls.MIN if cls.MIN == cls.MAX else f"{cls.MIN}–{cls.MAX}"} 人才能開始（目前 {n} 人）'
        return ''

    # ── 存讀檔 ──
    def to_dict(self) -> dict[str, Any]:
        return self.s

    @classmethod
    def from_dict(cls, d: dict[str, Any]):
        g = cls.__new__(cls)
        g.rng = random.Random()
        g.s = d
        _ = (g.phase, g.step_seq, g.pending, g.players)   # 缺欄位就在載入時丟例外
        return g

    # ── 共用存取 ──
    @property
    def phase(self) -> str:
        return self.s['phase']

    @property
    def step_seq(self) -> int:
        return self.s['step_seq']

    @property
    def pending(self) -> Optional[dict[str, Any]]:
        return self.s['pending']

    @property
    def players(self) -> list[dict[str, Any]]:
        return self.s['players']

    @property
    def winner_uids(self) -> list[int]:
        return [self.players[i]['uid'] for i in self.s['winners']]

    def seat_of(self, uid: Any) -> Optional[int]:
        return next((i for i, p in enumerate(self.players) if p['uid'] == uid), None)

    def name(self, seat: int) -> str:
        return self.players[seat]['name']

    def is_bot(self, seat: int) -> bool:
        return self.players[seat]['uid'] < BOT_UID_MAX

    def pending_uids(self) -> list[int]:
        if self.phase == 'gameover' or not self.pending:
            return []
        return [self.players[i]['uid'] for i in self.pending['seats']]

    def log(self, text: str):
        self.s['logs'].append(text)
        del self.s['logs'][:-MAX_LOGS]

    def announce(self, icon: str, title: str, text: str = '', tone: str = ''):
        """畫面中央的大字提示(所有人看得到，不能放祕密)。"""
        seq = (self.s['event'] or {}).get('seq', 0) + 1
        self.s['event'] = {'seq': seq, 'icon': icon, 'title': title, 'text': text, 'tone': tone}

    def set_pending(self, kind: str, seats: list[int], timeout: int, **extra):
        self.s['pending'] = {'kind': kind, 'seats': list(seats), 'timeout_sec': timeout, **extra}
        self.s['step_seq'] += 1

    def finish(self, winners: list[int], text: str):
        self.s['winners'] = winners
        self.s['win_text'] = text
        self.s['phase'] = 'gameover'
        self.s['pending'] = None
        self.s['step_seq'] += 1
        self.log(f'🏆 {text}')

    # ── 動作入口 ──
    def act(self, uid: int, action: Any):
        if self.phase == 'gameover' or not self.pending:
            raise BoardError('這一局已經結束了')
        seat = self.seat_of(uid)
        if seat is None:
            raise BoardError('你不在這一局裡')
        if not isinstance(action, dict):
            raise BoardError('動作格式錯誤')
        kind = action.get('action')
        if isinstance(kind, str) and kind in self.ANYTIME:
            getattr(self, f'any_{kind}')(seat, action)
            return
        if seat not in self.pending['seats']:
            raise BoardError('還沒輪到你')
        fn = getattr(self, f'do_{self.pending["kind"]}')
        fn(seat, action)

    def timeout(self):
        """時間到：替還沒動作的人做預設動作，直到離開目前這一步。"""
        if self.phase == 'gameover' or not self.pending:
            return
        seq = self.step_seq
        for seat in list(self.pending['seats']):
            if self.step_seq != seq or self.phase == 'gameover':
                return
            self.log(f'⏰ {self.name(seat)} 時間到，自動處理')
            self.act(self.players[seat]['uid'], self.default_action(seat))

    # ── 參數檢查 ──
    def seat_arg(self, v: Any) -> int:
        """前端用座位號指定玩家。"""
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v < len(self.players):
            raise BoardError('請選擇玩家')
        return v
