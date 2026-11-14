"""擁有者進語音：bot 不在語音 → 進來放 uwu；bot 在同頻道閒著 → 直接放 uwu。"""
import unittest
from unittest.mock import AsyncMock, MagicMock

from tests.test_repeat import make_cog, make_song, make_vc  # 共用 discord stub
from cogs.music import UWU_PLAYLIST


def setup_case(*, playing=False, paused=False, owner=True, in_voice=True):
    cog = make_cog()
    cog._manual_discard = set()
    cog._auto_uwu_busy = set()
    cog.bot.is_owner = AsyncMock(return_value=owner)
    cog.fetch_info = AsyncMock(return_value=[make_song(f'S{i}') for i in range(5)])
    cog._ensure_stream_url = AsyncMock()
    cog._start_song = MagicMock()
    room = MagicMock()
    room.send = AsyncMock()   # 不該被呼叫
    vc = make_vc(playing=playing, paused=paused)
    vc.channel = room
    room.connect = AsyncMock(return_value=vc)
    guild = MagicMock(id=1, afk_channel=None)
    guild.name = 'G'
    guild.voice_client = vc if in_voice else None
    member = MagicMock(bot=False, guild=guild)
    before = MagicMock(channel=None)
    after = MagicMock(channel=room)
    return cog, vc, member, before, after


class TestAutoUwu(unittest.IsolatedAsyncioTestCase):
    async def test_owner_joins_idle_bot_plays_uwu(self):
        cog, vc, member, before, after = setup_case()
        await cog.on_voice_state_update(member, before, after)
        cog.fetch_info.assert_awaited_once_with(UWU_PLAYLIST)
        cog._start_song.assert_called_once()
        after.channel.connect.assert_not_awaited()
        self.assertEqual(len(cog.get_state(1).queue), 4)
        after.channel.send.assert_not_called()
        self.assertEqual(cog._auto_uwu_busy, set())

    async def test_bot_not_in_voice_joins_and_plays(self):
        cog, vc, member, before, after = setup_case(in_voice=False)
        cog._manual_discard = {1}
        await cog.on_voice_state_update(member, before, after)
        after.channel.connect.assert_awaited_once()
        cog._start_song.assert_called_once()
        self.assertIs(cog._start_song.call_args.args[1], vc)
        self.assertEqual(cog._manual_discard, set())

    async def test_not_owner(self):
        for in_voice in (True, False):
            cog, vc, member, before, after = setup_case(owner=False, in_voice=in_voice)
            await cog.on_voice_state_update(member, before, after)
            cog.fetch_info.assert_not_awaited()
            after.channel.connect.assert_not_awaited()

    async def test_already_playing_or_paused(self):
        for kw in ({'playing': True}, {'paused': True}):
            cog, vc, member, before, after = setup_case(**kw)
            await cog.on_voice_state_update(member, before, after)
            cog.fetch_info.assert_not_awaited()

    async def test_bot_busy_in_other_channel(self):
        cog, vc, member, before, after = setup_case()
        after.channel = MagicMock()
        after.channel.connect = AsyncMock()
        await cog.on_voice_state_update(member, before, after)
        cog.fetch_info.assert_not_awaited()
        after.channel.connect.assert_not_awaited()

    async def test_afk_channel_ignored(self):
        cog, vc, member, before, after = setup_case(in_voice=False)
        member.guild.afk_channel = after.channel
        await cog.on_voice_state_update(member, before, after)
        cog.fetch_info.assert_not_awaited()

    async def test_mute_toggle_is_not_join(self):
        cog, vc, member, before, after = setup_case()
        before.channel = after.channel
        await cog.on_voice_state_update(member, before, after)
        cog.fetch_info.assert_not_awaited()

    async def test_someone_started_music_while_fetching(self):
        cog, vc, member, before, after = setup_case()

        async def fetch(_):
            vc.is_playing.return_value = True
            return [make_song('A'), make_song('B')]
        cog.fetch_info = AsyncMock(side_effect=fetch)
        await cog.on_voice_state_update(member, before, after)
        cog._start_song.assert_not_called()
        self.assertEqual(cog.get_state(1).queue, [])

    async def test_fetch_error_does_not_join(self):
        cog, vc, member, before, after = setup_case(in_voice=False)
        cog.fetch_info = AsyncMock(side_effect=Exception('boom'))
        await cog.on_voice_state_update(member, before, after)
        cog._start_song.assert_not_called()
        after.channel.connect.assert_not_awaited()
        self.assertEqual(cog._auto_uwu_busy, set())


if __name__ == '__main__':
    unittest.main()
