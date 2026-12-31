"""同一款遊戲可以同時開好幾桌：cogs/boards.py 和 cogs/frontier.py 共用。

房間的 key 是 (遊戲, 語音頻道, 第幾桌)。第 0 桌不存在，代表「還沒選，看房間列表」。
每個人在同一款遊戲只坐一桌：坐下新的就離開舊的；舊的正在打就不能換。
"""
from __future__ import annotations

from itertools import count
import time
from typing import Any, Optional
import weakref

from games.presence import Presence

Key = tuple[str, int, int]

EMOJIS = ('⏰', '🐢', '🍅', '💩', '🐔', '💣', '👏', '😂')
EMOTE_WINDOW = 1.0          # 秒：丟表情的滑動視窗
EMOTE_LIMIT = 2             # 每人在視窗內最多丟幾次
_EMOTE_MAX_USERS = 256      # 超過就順手清掉過期紀錄，避免記憶體無限長大
_emote_times: dict[int, list[float]] = {}

AUTO_UIDS = {469711308330237955}   # heart0001：測試用代打開關
AUTO_ON: set[int] = set()          # 開著代打的人（只放記憶體，兩個 Cog 共用）
_COGS: weakref.WeakSet['Rooms'] = weakref.WeakSet()


class Rooms(Presence):
    """子類別另外要有 rooms、watch、_lists 三個 dict。"""

    ERROR: type[Exception]
    rooms: dict[Key, dict[str, Any]]
    watch: dict[Key, dict[int, str]]            # 正開著這一桌畫面的人：uid → 名字
    _lists: dict[tuple[str, int], Any]          # 上次推出去的房間列表

    # ── 子類別實作 ──
    def _max(self, key: Key) -> int:
        raise NotImplementedError

    def _enter(self, key: Key, gid: int, uid: int, uname: str):
        """坐進這一桌；桌子不存在就開一桌。不行就丟 ERROR。"""
        raise NotImplementedError

    def _message(self, key: Key, uid: int) -> dict[str, Any]:
        """推給這個人的 WebSocket 訊息：這一桌(或房間列表)的畫面。"""
        raise NotImplementedError

    async def _send(self, cid: int, uid: int, msg: dict[str, Any]):
        await self.bot.get_cog('ActLiveCog').send_channel_user(cid, uid, msg)

    def _reg_cog(self):
        _COGS.add(self)

    def _unreg_cog(self):
        _COGS.discard(self)

    @staticmethod
    def _auto_uids() -> set[int]:
        return AUTO_ON & AUTO_UIDS

    @staticmethod
    def _auto_fields(uid: Optional[int]) -> dict[str, Any]:
        if uid is not None and uid in AUTO_UIDS:
            return {'can_auto': True, 'auto': uid in AUTO_ON}
        return {}

    def _toggle_auto(self, uid: int, m: dict[str, Any]):
        """heart0001 專用的代打開關：只放記憶體，開著時接手所有已入座的牌局。"""
        if uid not in AUTO_UIDS:
            raise self.ERROR('你不能使用這個功能')
        on = m.get('on')
        if not isinstance(on, bool):
            raise self.ERROR('on 必須是布林值')
        if on:
            AUTO_ON.add(uid)
            for cog in {self, *(c for c in list(_COGS) if c.bot is self.bot)}:
                for k, room in list(cog.rooms.items()):
                    if any(mem['uid'] == uid for mem in room['members']):
                        cog._kick_bots(k)
        else:
            AUTO_ON.discard(uid)

    async def _op_emote(self, game: str, cid: int, uid: int, uname: str, m: dict[str, Any]):
        """丟表情給同一桌的成員；純特效，不影響牌局狀態。"""
        raw_room = m.get('room')
        if isinstance(raw_room, bool) or not isinstance(raw_room, int) or raw_room <= 0:
            raise self.ERROR('請指定正確的桌號')
        key: Key = (game, cid, raw_room)
        room = self.rooms.get(key)
        if room is None:
            raise self.ERROR('找不到這一桌')
        seated = any(mem['uid'] == uid for mem in room['members'])
        watching = uid in self.watch.get(key, ())
        if not seated and not watching:
            raise self.ERROR('要坐在這桌或正在看這桌才能丟表情')
        emoji = m.get('emoji')
        if not isinstance(emoji, str) or emoji not in EMOJIS:
            raise self.ERROR('不支援這個表情')
        raw_to = m.get('to')
        if not isinstance(raw_to, str) or not (raw_to.isascii() and raw_to.isdigit()):
            raise self.ERROR('請指定正確的對象')
        to_uid = int(raw_to)
        if to_uid == uid:
            raise self.ERROR('不能對自己丟表情')
        if not any(mem['uid'] == to_uid for mem in room['members']):
            raise self.ERROR('這個人不在這桌')
        now = time.monotonic()
        cutoff = now - EMOTE_WINDOW
        ts = [t for t in _emote_times.get(uid, ()) if t > cutoff]
        if len(ts) >= EMOTE_LIMIT:
            _emote_times[uid] = ts
            raise self.ERROR('太快了，一秒最多丟兩個')
        ts.append(now)
        _emote_times[uid] = ts
        if len(_emote_times) > _EMOTE_MAX_USERS:
            for u in [u for u, v in _emote_times.items() if not v or v[-1] <= cutoff]:
                _emote_times.pop(u, None)
        act = self.bot.get_cog('ActLiveCog')
        if not act:
            return
        msg = {'type': 'emote', 'game': game, 'room': raw_room, 'from': str(uid), 'from_name': uname, 'to': str(to_uid), 'emoji': emoji}
        targets = {mem['uid'] for mem in room['members'] if not mem.get('bot')} | set(self.watch.get(key, ()))
        for u in targets:
            try:
                await self._send(cid, u, msg)
            except Exception as e:
                self.log.warning(f'🎲 丟表情推送給 {u} 失敗: {e!r}')

    # ── 找房間 ──
    def _cid(self, key: Key) -> int:
        return key[1]

    def _tables(self, game: str, cid: int) -> list[Key]:
        return sorted(k for k in self.rooms if k[:2] == (game, cid))

    def _seat(self, game: str, cid: int, uid: Optional[int]) -> Optional[Key]:
        """這個人坐在哪一桌。"""
        return next((k for k in self._tables(game, cid) if any(m['uid'] == uid for m in self.rooms[k]['members'])), None)

    def _pick(self, game: str, cid: int, uid: Optional[int], want: Any) -> Key:
        """前端要看哪一桌：數字 = 那一桌、0 = 房間列表、'auto' = 自己坐的那桌(沒坐就看列表)。沒帶 = 還沒更新的舊畫面，給他一桌。"""
        if isinstance(want, int) and not isinstance(want, bool):
            return game, cid, max(0, want)
        mine = self._seat(game, cid, uid)
        return mine or (next(iter(self._tables(game, cid)), None) if want is None else None) or (game, cid, 0)

    def _may_look(self, key: Key, uid: Optional[int]) -> bool:
        """在語音頻道裡、或有位子的人才看得到。"""
        rooms = [self.rooms[key]] if key in self.rooms else [self.rooms[k] for k in self._tables(*key[:2])]
        return not rooms or self._seat(*key[:2], uid) is not None or self._in_voice(rooms[0]['gid'], key[1], uid)

    # ── 房間列表 ──
    def _list(self, game: str, cid: int) -> list[dict[str, Any]]:
        out = []
        for key in self._tables(game, cid):
            room = self.rooms[key]
            real = [m['name'] for m in room['members'] if not m.get('bot')]
            out.append({'no': key[2], 'host': next((m['name'] for m in room['members'] if m['uid'] == room['host']), ''), 'names': real,
                        'bots': len(room['members']) - len(real), 'n': len(room['members']), 'max': self._max(key),
                        'status': 'playing' if self._playing(room) else 'lobby'})
        return out

    def _where(self, key: Key, uid: Optional[int]) -> dict[str, Any]:
        """每份畫面都帶的：這是第幾桌、有哪些桌、自己坐哪桌。"""
        mine = self._seat(*key[:2], uid) if uid is not None else None
        return {'room': key[2] if key in self.rooms else 0, 'my_room': mine[2] if mine else 0,
                'rooms': self._list(*key[:2]) if uid is not None and self._may_look((*key[:2], 0), uid) else [],
                **self._auto_fields(uid)}

    def _brief(self, game: str, cid: int) -> dict[str, Any]:
        """遊戲選單上的一行字。"""
        rows = self._list(game, cid)
        return {'status': 'none' if not rows else 'playing' if all(r['status'] == 'playing' for r in rows) else 'lobby',
                'n': sum(r['n'] for r in rows), 'rooms': len(rows)}

    # ── 坐下、看哪一桌 ──
    def _sit(self, key: Key, gid: int, uid: int, uname: str, new: bool = False) -> tuple[Key, Optional[Key]]:
        """加入 key，new = 另外開一桌。回傳 (坐到哪桌, 剛離開的那桌)。"""
        game, cid, no = key
        if new or not no:
            key = (game, cid, next(i for i in count(1) if (game, cid, i) not in self.rooms))
        elif key not in self.rooms:
            raise self.ERROR('這一桌已經散了，選別桌或自己開一桌')
        old = self._seat(game, cid, uid)
        if old == key:
            old = None
        if old and self._playing(self.rooms[old]):
            raise self.ERROR('你那一桌還在打，打完才能換桌')
        self._enter(key, gid, uid, uname)
        if old:
            self._leave_room(old, {uid})
        return key, old

    def _look(self, key: Key, uid: int, uname: Optional[str]) -> list[Key]:
        """現在在看這一桌(uname=None：關掉畫面了)。回傳觀戰名單有變、要重推的桌子。"""
        was = next((k for k, seen in self.watch.items() if k[:2] == key[:2] and uid in seen), None)
        now = key if uname is not None and key in self.rooms else None
        if was:
            del self.watch[was][uid]
            if not self.watch[was]:
                del self.watch[was]
        if now:
            self.watch.setdefault(now, {})[uid] = uname
        return [k for k in (was, now) if was != now and k in self.rooms and all(m['uid'] != uid for m in self.rooms[k]['members'])]

    def _watchers(self, key: Key, viewer: Optional[int] = None) -> list[str]:
        """正在看、沒下場的人；給某個人看的名單不列他自己。"""
        act = self.bot.get_cog('ActLiveCog')
        here = act.users_in(key[1]) if act else set()
        seated = {m['uid'] for m in self.rooms[key]['members']}
        return [n for u, n in self.watch.get(key, {}).items() if u in here and u not in seated and u != viewer]

    async def left(self, cid: int, uid: int, quit_: bool = False):
        """有人斷線(cogs/act_live.py 通知)：從觀戰名單拿掉；下場的人由點名處理。同一個人還開著別的視窗就不動。"""
        act = self.bot.get_cog('ActLiveCog')
        if act and uid in act.users_in(cid):
            return
        if quit_:
            self._note_quit(cid, uid)
        for game in {k[0] for k in self.watch if k[1] == cid}:
            for key in self._look((game, cid, 0), uid, None):
                await self._push(key)

    # ── 推送 ──
    async def _push(self, key: Key, also: Optional[set[int]] = None):
        """這一桌有變：推給坐著的、正在看的。房間列表也變了的話，頻道裡其他開著 Activity 的人各推一份他自己那桌(或列表)。"""
        act = self.bot.get_cog('ActLiveCog')
        if not act:
            return
        game, cid, _ = key
        room, here, rows = self.rooms.get(key), act.users_in(cid), self._list(game, cid)
        near = {m['uid'] for m in room['members'] if not m.get('bot')} | (set(self.watch.get(key, ())) & here) if room else set()
        to = {uid: key for uid in near}
        if rows != self._lists.get((game, cid), []) or not room:
            self._lists[(game, cid)] = rows
            if not rows:
                del self._lists[(game, cid)]
            looking = {u: k for k in self._tables(game, cid) for u in self.watch.get(k, ())}
            for uid in (here | set(also or ())) - near:
                to[uid] = looking.get(uid) or self._seat(game, cid, uid) or (game, cid, 0)
        for uid, where in to.items():
            if not self._may_look(where, uid):
                continue
            try:
                await self._send(cid, uid, self._message(where, uid))
            except Exception as e:
                self.log.warning(f'🎲 推送給 {uid} 失敗: {e!r}')
