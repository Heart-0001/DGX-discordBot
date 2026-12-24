"""桌遊房間裡有人關掉 Activity 怎麼辦：cogs/boards.py 和 cogs/frontier.py 共用。

每幾秒點一次名(看誰的 WebSocket 還在)，不靠斷線通知，所以斷線重連、重開 bot 都是同一套：
  大廳、結算：離開的人移出房間；真人走光就把房間收掉。
  牌局中：座位不能少，先由電腦代打，本人回來就還給他。真人走光先暫停，過 CLOSE_AFTER 秒還沒人回來才收掉。
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Optional

log = logging.getLogger(__name__)

GONE_AFTER = 60       # 秒：連線斷掉多久算離開(手機切到別的 App、網路不穩，會自己連回來)
QUIT_AFTER = 20       # 秒：自己關掉 Activity 的(重新整理頁面也算關掉，幾秒就會回來)
CLOSE_AFTER = 600     # 秒：牌局中真人走光，留多久等人回來
RESUME_MIN = 20       # 秒：暫停後繼續，輪到的人至少有這麼多時間
SWEEP = 5             # 秒：多久點一次名


class Presence:
    """房間是 dict，要有 gid、host、members、game、deadline。這裡用的 seen / gone / paused 只放記憶體，不存檔。"""

    bot: Any
    rooms: dict[Any, dict[str, Any]]

    # ── 子類別實作 ──
    def _cid(self, key) -> int:
        raise NotImplementedError

    def _playing(self, room: Optional[dict]) -> bool:
        raise NotImplementedError

    def _say(self, room: dict, name: str, back: bool):
        """告訴牌桌上的人：誰離開了、誰回來了。"""
        raise NotImplementedError

    def _arm(self, key):
        """照 room['deadline'] 倒數；沒有就停掉。"""
        raise NotImplementedError

    def _kick_bots(self, key):
        raise NotImplementedError

    def _drop_room(self, key):
        """收掉房間：停掉倒數和電腦、存檔。"""
        raise NotImplementedError

    def _save(self):
        raise NotImplementedError

    async def _push(self, key, also: Optional[set[int]] = None):
        raise NotImplementedError

    # ── 點名 ──
    async def _roll_calls(self):
        while True:
            await asyncio.sleep(SWEEP)
            for key in list(self.rooms):
                try:
                    await self._roll_call(key)
                except Exception as e:
                    log.exception(f'🎲 {key} 點名失敗: {e!r}')

    def _note_quit(self, cid: int, uid: int):
        """自己關掉 Activity：不用等滿 GONE_AFTER。"""
        for key, room in self.rooms.items():
            if self._cid(key) == cid and any(m['uid'] == uid for m in room['members']):
                room.setdefault('seen', {})[uid] = time.time() - GONE_AFTER + QUIT_AFTER

    async def _roll_call(self, key, caller: Optional[int] = None):
        """caller = 正在操作的人，一定在場。"""
        room, act = self.rooms.get(key), self.bot.get_cog('ActLiveCog')
        if not room or not act:
            return
        now, here = time.time(), act.users_in(self._cid(key)) | {caller}
        names = {m['uid']: m['name'] for m in room['members'] if not m.get('bot')}
        seen = room.setdefault('seen', {})
        for u in names:
            seen[u] = now if u in here else seen.get(u, now)
        gone, was = {u for u in names if now - seen[u] >= GONE_AFTER}, room.get('gone') or set()
        room['gone'] = gone
        if not self._playing(room):
            if gone:
                self._leave_room(key, gone)
                await self._push(key, set(names))
            return
        changed = gone != was
        for u in gone ^ was:
            if u in was:
                room.get('away', {}).pop(u, None)
            self._say(room, names[u], back=u in was)
        if changed:
            self._pass_host(room)
        if room.get('paused'):
            if here & set(names):
                room.update(paused=False, deadline=now + max(RESUME_MIN, room['game'].pending.get('timeout_sec', 0)))
                changed = True
            elif now - max(seen[u] for u in names) >= CLOSE_AFTER:
                log.info(f'🎲 {key} 真人都離開了，收掉房間')
                self._drop_room(key)
                await self._push(key, set(names))
                return
        elif len(gone) == len(names):
            room.update(paused=True, deadline=None)
            changed = True
        if changed:
            self._arm(key)
            self._save()
            await self._push(key)
            self._kick_bots(key)

    async def _welcome(self, key, uid: int):
        """有人操作：他剛回來(或牌局停在等人)就馬上點名，不用等下一輪。"""
        room = self.rooms.get(key)
        if room and (room.get('paused') or uid in (room.get('gone') or ())) and any(m['uid'] == uid for m in room['members']):
            await self._roll_call(key, uid)

    def _leave_room(self, key, uids: set[int]):
        """移出房間(不能在牌局中用)。"""
        room = self.rooms[key]
        room['members'] = [m for m in room['members'] if m['uid'] not in uids]
        for u in uids:
            room.get('seen', {}).pop(u, None)
            room['gone'] = (room.get('gone') or set()) - {u}
            room.get('away', {}).pop(u, None)
        if all(m.get('bot') for m in room['members']):
            self._drop_room(key)
            return
        self._pass_host(room)
        self._save()

    @staticmethod
    def _pass_host(room: dict):
        """房主走了就換下一個還在的人。"""
        real = [m['uid'] for m in room['members'] if not m.get('bot')]
        stay = [u for u in real if u not in (room.get('gone') or ())] or ([] if room['host'] in real else real)
        if stay and room['host'] not in stay:
            room['host'] = stay[0]

    @staticmethod
    def _deserted(room: dict) -> bool:
        """牌局停著，玩的人都走了。"""
        return bool(room.get('paused')) and all(m.get('bot') or m['uid'] in (room.get('gone') or ()) for m in room['members'])

    # ── 權限 ──
    def _in_voice(self, gid: int, cid: int, uid: Optional[int]) -> bool:
        guild = self.bot.get_guild(gid) if gid else None
        member = guild.get_member(uid) if guild and uid else None
        ch = getattr(getattr(member, 'voice', None), 'channel', None)
        return ch is not None and ch.id == cid

    def _may_disband(self, key, uid: Optional[int]) -> bool:
        """房主可以解散；房主不在語音裡，換房內其他人；玩的人都走了，頻道裡誰都可以。"""
        room = self.rooms.get(key)
        if not room or uid is None:
            return False
        if any(m['uid'] == uid for m in room['members']):
            return room['host'] == uid or not self._in_voice(room['gid'], self._cid(key), room['host'])
        return self._deserted(room) and self._in_voice(room['gid'], self._cid(key), uid)
