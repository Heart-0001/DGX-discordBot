"""Tests for MusicCog 給 Activity 點歌用的方法(queue_view / web_control / web_enqueue)：權限、移除比對、加入 vs 插入。"""
import asyncio
import os
import sys
import types
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import discord

from cogs.act_live import ActLiveCog
from cogs.music import MusicCog, UWU_PLAYLIST
from tests.test_repeat import run_cmd


CH = {n: types.SimpleNamespace(id=i, name=n) for i, n in enumerate(('vc1', 'vc2'), 1)}


def song(n: int) -> dict:
    return {'title': f'S{n}', 'webpage_url': f'https://www.youtube.com/watch?v=000000000{n:02d}', 'duration': 100 + n,
            'url': 'http://cdn.test/a.opus', 'uploader': '', 'thumbnail': ''}


def setup_cog(playing=True, paused=False, bot_channel='vc1'):
    bot = MagicMock()
    with patch('cogs.music.YTMusic'):
        cog = MusicCog(bot)
    guild = MagicMock()
    guild.id = 1
    vc = MagicMock()
    vc.is_playing.return_value = playing and not paused
    vc.is_paused.return_value = paused
    vc.source = MagicMock(spec=discord.PCMVolumeTransformer)
    vc.channel = CH.get(bot_channel)
    vc.is_connected.return_value = bool(bot_channel)
    vc.move_to = AsyncMock()
    vc.disconnect = AsyncMock()
    guild.voice_client = vc if bot_channel else None
    bot.get_guild.return_value = guild
    return cog, guild, vc


def member(channel='vc1', name='Amy', uid=100):
    m = MagicMock()
    m.id = uid
    m.display_name = name
    if channel is None:
        m.voice = None
    elif isinstance(channel, str):
        m.voice = MagicMock(channel=CH[channel])
    else:
        m.voice = MagicMock(channel=channel)
    return m


def make_interaction(guild, m=None):
    inter = MagicMock()
    inter.guild = guild
    inter.guild_id = guild.id
    inter.user = m or member()
    inter.response.send_message = AsyncMock()
    inter.response.defer = AsyncMock()
    inter.followup.send = AsyncMock()
    return inter


class TestPermission(unittest.TestCase):
    def test_not_in_voice(self):
        cog, guild, _ = setup_cog()
        with self.assertRaisesRegex(ValueError, '語音頻道'):
            cog.web_control(guild, member(channel=None), 'skip')

    def test_other_channel(self):
        cog, guild, vc = setup_cog()
        with self.assertRaisesRegex(ValueError, 'bot 所在'):
            cog.web_control(guild, member(channel='vc2'), 'skip')
        vc.stop.assert_not_called()


class TestControl(unittest.TestCase):
    def test_pause_resume_skip(self):
        cog, guild, vc = setup_cog()
        self.assertIn('暫停', cog.web_control(guild, member(), 'pause'))
        vc.pause.assert_called_once()
        cog.web_control(guild, member(), 'skip')
        vc.stop.assert_called_once()
        self.assertTrue(cog.get_state(1).repeat_skip)
        with self.assertRaises(ValueError):
            cog.web_control(guild, member(), 'resume')          # 沒暫停

    def test_remove_checks_url(self):
        cog, guild, _ = setup_cog()
        st = cog.get_state(1)
        st.queue = [song(1), song(2), song(3)]
        with self.assertRaisesRegex(ValueError, '佇列已經變了'):
            cog.web_control(guild, member(), 'remove', index=1, url=song(3)['webpage_url'])
        self.assertEqual(len(st.queue), 3)
        cog.web_control(guild, member(), 'remove', index=1, url=song(2)['webpage_url'])
        self.assertEqual([s['title'] for s in st.queue], ['S1', 'S3'])
        with self.assertRaises(ValueError):
            cog.web_control(guild, member(), 'remove', index=5)

    def test_volume(self):
        cog, guild, vc = setup_cog()
        self.assertIn('30%', cog.web_control(guild, member(), 'volume', level=30))
        self.assertEqual(cog.get_state(1).volume, 0.3)
        self.assertEqual(vc.source.volume, 0.3)                    # 正在播的立刻生效
        self.assertEqual(cog.queue_view(1)['volume'], 30)
        for bad in (None, -1, 101):
            with self.assertRaises(ValueError):
                cog.web_control(guild, member(), 'volume', level=bad)

    def test_unknown_action(self):
        cog, guild, _ = setup_cog()
        with self.assertRaises(ValueError):
            cog.web_control(guild, member(), 'nuke')


class TestEnqueue(unittest.TestCase):
    def run_(self, coro):
        return asyncio.run(coro)

    def test_append_playlist_and_insert_next(self):
        cog, guild, _ = setup_cog()
        st = cog.get_state(1)
        st.queue = [song(1)]
        cog.fetch_info = AsyncMock(return_value=[song(2), song(3)])
        self.run_(cog.web_enqueue(guild, member(name='Bob'), 'list', next_=False))
        self.assertEqual([s['title'] for s in st.queue], ['S1', 'S2', 'S3'])
        self.assertEqual(st.queue[1]['requested_by'], 'Bob')
        cog.fetch_info = AsyncMock(return_value=[song(4), song(5)])
        self.run_(cog.web_enqueue(guild, member(), 'x', next_=True))     # 插入只取第一首
        self.assertEqual([s['title'] for s in st.queue], ['S4', 'S1', 'S2', 'S3'])

    def test_idle_starts_playing(self):
        cog, guild, vc = setup_cog(playing=False)
        cog.fetch_info = AsyncMock(return_value=[song(1), song(2)])
        cog._start_song = MagicMock()
        text = self.run_(cog.web_enqueue(guild, member(), 'x', next_=False))
        self.assertIn('正在播放', text)
        cog._start_song.assert_called_once()
        self.assertEqual([s['title'] for s in cog.get_state(1).queue], ['S2'])

    def test_empty_query_and_not_found(self):
        cog, guild, _ = setup_cog()
        with self.assertRaisesRegex(ValueError, '輸入'):
            self.run_(cog.web_enqueue(guild, member(), '  ', next_=False))
        cog.fetch_info = AsyncMock(return_value=[])
        with self.assertRaisesRegex(ValueError, '找不到'):
            self.run_(cog.web_enqueue(guild, member(), 'zzz', next_=False))


class TestQueueView(unittest.TestCase):
    def test_view(self):
        cog, _, _ = setup_cog(paused=True)
        st = cog.get_state(1)
        st.current = song(0)
        st.queue = [song(i) for i in range(1, 61)]
        v = cog.queue_view(1)
        self.assertEqual(v['current']['title'], 'S0')
        self.assertEqual((len(v['queue']), v['total']), (50, 60))
        self.assertTrue(v['paused'])
        self.assertFalse(v['autoplay_on'])
        st.autoplay = True
        st.autoplay_prefetch = song(99)
        v2 = cog.queue_view(1)
        self.assertTrue(v2['autoplay_on'])
        self.assertEqual(v2['autoplay']['title'], 'S99')
        empty = cog.queue_view(999)
        self.assertIsNone(empty['current'])
        self.assertIsNone(empty['autoplay'])
        self.assertFalse(empty['autoplay_on'])


class TestNewControls(unittest.IsolatedAsyncioTestCase):
    async def test_stop_and_no_auto_resume(self):
        cog, guild, vc = setup_cog()
        st = cog.get_state(1)
        st.current = song(1)
        st.queue = [song(2), song(3)]
        st.autoplay = True
        st.autoplay_prefetch = song(4)
        old_token = st.stop_token

        text = cog.web_control(guild, member(), 'stop')
        self.assertIn('停止', text)
        self.assertEqual(st.queue, [])
        self.assertIsNone(st.current)
        self.assertIsNone(st.autoplay_prefetch)
        self.assertEqual(st.stop_token, old_token + 1)
        self.assertTrue(st.auto_uwu_hold)
        vc.stop.assert_called_once()

        # stop 之後：進行中的 _play_next 醒來不能再起播
        st2 = cog.get_state(1)
        st2.current = song(10)
        st2.queue = [song(11)]
        st2.repeat = 'one'
        vc_idle = MagicMock()
        vc_idle.is_connected.return_value = True
        vc_idle.is_playing.return_value = False
        vc_idle.is_paused.return_value = False

        async def stop_mid_fetch(s):
            cog.web_control(guild, member(), 'stop')
            s['url'] = 'http://cdn.test/new.opus'

        with patch.object(cog, '_ensure_stream_url', side_effect=stop_mid_fetch), \
             patch.object(cog, '_start_song') as start:
            await cog._play_next(1, vc_idle)
        start.assert_not_called()

        # stop 之後：watchdog 的自動 uwu 不會自己接歌
        vc_idle.guild = guild
        vc_idle.channel = types.SimpleNamespace(id=1, name='vc1', voice_states={111: object(), 999: object()})
        cog.bot.user = MagicMock(id=999)
        cog.bot.voice_clients = [vc_idle]
        cog.bot.is_owner = AsyncMock(side_effect=lambda u: u.id == 111)
        cog._kick_auto_uwu = AsyncMock()
        idle = {}
        for _ in range(5):
            await cog._auto_uwu_tick(idle)
        await asyncio.sleep(0)
        cog._kick_auto_uwu.assert_not_awaited()

    async def test_autoplay_toggle_and_prefetch(self):
        cog, guild, _ = setup_cog()
        st = cog.get_state(1)
        st.current = song(1)
        with patch.object(cog, '_prefetch_autoplay', new=AsyncMock()) as pref:
            t1 = cog.web_control(guild, member(), 'autoplay')
            await asyncio.sleep(0)
        self.assertTrue(st.autoplay)
        self.assertIn('開啟', t1)
        self.assertTrue(cog.queue_view(1)['autoplay_on'])
        pref.assert_awaited_once_with(1)

        with patch.object(cog, '_prefetch_autoplay', new=AsyncMock()) as pref2:
            t2 = cog.web_control(guild, member(), 'autoplay')
            await asyncio.sleep(0)
        self.assertFalse(st.autoplay)
        self.assertIn('關閉', t2)
        self.assertFalse(cog.queue_view(1)['autoplay_on'])
        pref2.assert_not_awaited()

    async def test_repeat_cycle_and_idle(self):
        cog, guild, _ = setup_cog()
        for expected in ('one', 'all', 'off'):
            cog.web_control(guild, member(), 'repeat')
            self.assertEqual(cog.get_state(1).repeat, expected)

        cog_idle, guild_idle, _ = setup_cog(playing=False)
        with self.assertRaisesRegex(ValueError, '沒有在播放'):
            cog_idle.web_control(guild_idle, member(), 'repeat')


class TestWebAction(unittest.IsolatedAsyncioTestCase):
    async def test_uwu_joins_when_disconnected_and_sets_requested_by(self):
        cog, guild, vc = setup_cog(playing=False, bot_channel=None)
        vc.channel = CH['vc1']
        ch = types.SimpleNamespace(id=1, name='vc1', connect=AsyncMock(return_value=vc))
        cog.fetch_info = AsyncMock(return_value=[song(1), song(2), song(3)])
        cog._start_song = MagicMock()

        text = await cog.web_action(guild, member(channel=ch, name='Bob'), 'uwu')
        cog.fetch_info.assert_awaited_once_with(UWU_PLAYLIST)
        ch.connect.assert_awaited_once()
        cog._start_song.assert_called_once()
        started = cog._start_song.call_args[0][3]
        self.assertEqual(started['requested_by'], 'Bob')
        self.assertEqual(len(cog.get_state(1).queue), 2)
        self.assertTrue(all(s['requested_by'] == 'Bob' for s in cog.get_state(1).queue))
        self.assertIn('隨機播放', text)

    async def test_uwu_appends_when_playing(self):
        cog, guild, _ = setup_cog(playing=True)
        st = cog.get_state(1)
        st.queue = [song(0)]
        cog.fetch_info = AsyncMock(return_value=[song(1), song(2)])

        text = await cog.web_action(guild, member(name='Cara'), 'uwu')
        self.assertEqual(len(st.queue), 3)
        self.assertEqual(st.queue[0]['title'], 'S0')
        self.assertTrue(all(s['requested_by'] == 'Cara' for s in st.queue[1:]))
        self.assertIn('2 首', text)

    async def test_skipautoplay(self):
        cog, guild, _ = setup_cog()
        st = cog.get_state(1)
        with self.assertRaisesRegex(ValueError, '關閉'):
            await cog.web_action(guild, member(), 'skipautoplay')

        st.autoplay = True
        with self.assertRaisesRegex(ValueError, '沒有在播放'):
            await cog.web_action(guild, member(), 'skipautoplay')

        st.current = song(1)
        st.autoplay_prefetch = song(2)
        new_song = song(3)
        with patch.object(cog, '_prefetch_autoplay', new=AsyncMock(return_value=new_song)) as pref:
            text = await cog.web_action(guild, member(), 'skipautoplay')
        self.assertIn('S3', text)
        self.assertIn('s2', st.history_titles)
        pref.assert_awaited_once_with(1, exclude_titles={'s2'})

        with patch.object(cog, '_prefetch_autoplay', new=AsyncMock(return_value=None)):
            with self.assertRaisesRegex(ValueError, '找不到新的推薦'):
                await cog.web_action(guild, member(), 'skipautoplay')

    async def test_come_from_other_channel_and_disconnected(self):
        cog, guild, vc = setup_cog(bot_channel='vc1')
        cog._manual_discard.add(1)
        text = await cog.web_action(guild, member(channel='vc2'), 'come')
        vc.move_to.assert_awaited_once_with(CH['vc2'])
        self.assertEqual(cog.get_state(1).voice_channel_id, CH['vc2'].id)
        self.assertNotIn(1, cog._manual_discard)
        self.assertIn('vc2', text)

        # 已在同頻道 → 丟 ValueError
        with self.assertRaisesRegex(ValueError, '已經在'):
            await cog.web_action(guild, member(channel='vc1'), 'come')

        # 未連線 → 連進呼叫者的頻道
        cog2, guild2, _ = setup_cog(playing=False, bot_channel=None)
        ch = types.SimpleNamespace(id=9, name='vc9', connect=AsyncMock())
        cog2._manual_discard.add(1)
        await cog2.web_action(guild2, member(channel=ch), 'come')
        ch.connect.assert_awaited_once()
        self.assertEqual(cog2.get_state(1).voice_channel_id, 9)
        self.assertNotIn(1, cog2._manual_discard)

    async def test_disconnect_and_already_disconnected(self):
        cog, guild, vc = setup_cog()
        st = cog.get_state(1)
        st.current = song(1)
        st.queue = [song(2)]
        st.autoplay_prefetch = song(3)
        st.want_voice = True
        st.voice_channel_id = 1
        st.history = ['u1']
        st.history_titles = {'s1'}

        text = await cog.web_action(guild, member(), 'disconnect')
        self.assertIn('離開', text)
        self.assertEqual(st.queue, [])
        self.assertIsNone(st.current)
        self.assertIsNone(st.autoplay_prefetch)
        self.assertFalse(st.want_voice)
        self.assertIsNone(st.voice_channel_id)
        self.assertIn(1, cog._manual_discard)
        self.assertEqual(st.history, [])
        self.assertEqual(st.history_titles, set())
        vc.stop.assert_called_once()
        vc.disconnect.assert_awaited_once()

        # 未連線狀態 → 丟 ValueError
        cog2, guild2, _ = setup_cog(playing=False, bot_channel=None)
        with self.assertRaisesRegex(ValueError, '不在語音頻道'):
            await cog2.web_action(guild2, member(), 'disconnect')

    async def test_permissions_blocked(self):
        cog, guild, vc = setup_cog(bot_channel='vc1')
        for act in ('stop', 'autoplay', 'repeat'):
            with self.assertRaisesRegex(ValueError, '語音頻道'):
                cog.web_control(guild, member(channel=None), act)
            with self.assertRaisesRegex(ValueError, 'bot 所在'):
                cog.web_control(guild, member(channel='vc2'), act)
        for act in ('uwu', 'skipautoplay', 'disconnect'):
            with self.assertRaisesRegex(ValueError, '語音頻道'):
                await cog.web_action(guild, member(channel=None), act)
            with self.assertRaisesRegex(ValueError, 'bot 所在'):
                await cog.web_action(guild, member(channel='vc2'), act)
        with self.assertRaisesRegex(ValueError, '語音頻道'):
            await cog.web_action(guild, member(channel=None), 'come')
        vc.stop.assert_not_called()
        vc.disconnect.assert_not_awaited()

    async def test_unknown_async_action(self):
        cog, guild, _ = setup_cog()
        with self.assertRaises(ValueError):
            await cog.web_action(guild, member(), 'boom')


class TestSlashParity(unittest.IsolatedAsyncioTestCase):
    """確認 slash 指令與 Activity 按鈕走共用邏輯，狀態變化完全一致。"""

    async def test_stop_parity(self):
        results = []
        for mode in ('slash', 'web'):
            cog, guild, vc = setup_cog()
            st = cog.get_state(1)
            st.current = song(1)
            st.queue = [song(2)]
            st.autoplay_prefetch = song(3)
            if mode == 'slash':
                await run_cmd(cog, 'stop', make_interaction(guild))
            else:
                cog.web_control(guild, member(), 'stop')
            results.append((st.queue, st.current, st.autoplay_prefetch, st.stop_token, st.auto_uwu_hold, vc.stop.call_count))
        self.assertEqual(results[0], results[1])

    async def test_autoplay_parity(self):
        results = []
        for mode in ('slash', 'web'):
            cog, guild, _ = setup_cog()
            st = cog.get_state(1)
            st.current = song(1)
            with patch.object(cog, '_prefetch_autoplay', new=AsyncMock()) as pref:
                if mode == 'slash':
                    await run_cmd(cog, 'autoplay', make_interaction(guild))
                else:
                    cog.web_control(guild, member(), 'autoplay')
                await asyncio.sleep(0)
            results.append((st.autoplay, pref.await_count))
        self.assertEqual(results[0], results[1])

    async def test_repeat_parity(self):
        cog_s, guild_s, _ = setup_cog()
        cog_w, guild_w, _ = setup_cog()
        for _ in range(4):
            await run_cmd(cog_s, 'repeat', make_interaction(guild_s))
            cog_w.web_control(guild_w, member(), 'repeat')
            self.assertEqual(cog_s.get_state(1).repeat, cog_w.get_state(1).repeat)

    async def test_skipautoplay_parity(self):
        results = []
        for mode in ('slash', 'web'):
            cog, guild, _ = setup_cog()
            st = cog.get_state(1)
            st.autoplay = True
            st.current = song(1)
            st.autoplay_prefetch = song(2)
            with patch.object(cog, '_prefetch_autoplay', new=AsyncMock(return_value=song(3))) as pref:
                if mode == 'slash':
                    await run_cmd(cog, 'skipautoplay', make_interaction(guild))
                else:
                    await cog.web_action(guild, member(), 'skipautoplay')
            results.append((st.history, st.history_titles, pref.await_args.kwargs))
        self.assertEqual(results[0], results[1])

    async def test_come_parity(self):
        results = []
        for mode in ('slash', 'web'):
            cog, guild, vc = setup_cog(bot_channel='vc1')
            cog._manual_discard.add(1)
            m = member(channel='vc2')
            if mode == 'slash':
                await run_cmd(cog, 'come', make_interaction(guild, m))
            else:
                await cog.web_action(guild, m, 'come')
            results.append((cog.get_state(1).voice_channel_id, set(cog._manual_discard), vc.move_to.await_args.args))
        self.assertEqual(results[0], results[1])

    async def test_disconnect_parity(self):
        results = []
        for mode in ('slash', 'web'):
            cog, guild, vc = setup_cog()
            st = cog.get_state(1)
            st.current = song(1)
            st.queue = [song(2)]
            st.autoplay_prefetch = song(3)
            st.want_voice = True
            st.voice_channel_id = 1
            st.history = ['u']
            st.history_titles = {'t'}
            if mode == 'slash':
                await run_cmd(cog, 'disconnect', make_interaction(guild))
            else:
                await cog.web_action(guild, member(), 'disconnect')
            results.append((st.queue, st.current, st.autoplay_prefetch, st.want_voice, st.voice_channel_id,
                            set(cog._manual_discard), st.history, st.history_titles, vc.stop.call_count, vc.disconnect.await_count))
        self.assertEqual(results[0], results[1])

    async def test_uwu_parity(self):
        results = []
        for mode in ('slash', 'web'):
            cog, guild, vc = setup_cog(playing=False)
            cog.fetch_info = AsyncMock(return_value=[song(1), song(2), song(3)])
            cog._start_song = MagicMock()
            with patch('cogs.music.random.shuffle'):
                if mode == 'slash':
                    await run_cmd(cog, 'uwu', make_interaction(guild))
                else:
                    await cog.web_action(guild, member(name='Amy'), 'uwu')
            started_title = cog._start_song.call_args[0][3]['title']
            q_titles = [s['title'] for s in cog.get_state(1).queue]
            results.append((started_title, q_titles))
        self.assertEqual(results[0], results[1])


class TestActLiveAsyncGuard(unittest.IsolatedAsyncioTestCase):
    async def test_single_inflight_per_member_and_broadcast(self):
        live = ActLiveCog(MagicMock())
        ws = MagicMock(closed=False)
        ws.send_json = AsyncMock()
        live._socks[10] = {ws}
        m = member(uid=42, name='Amy')
        gate = asyncio.Event()

        async def slow_action(guild, mem, action):
            await gate.wait()
            return '🚚 已移到 vc1'

        music = MagicMock()
        music.web_action = AsyncMock(side_effect=slow_action)
        t1 = asyncio.ensure_future(live._music_async(ws, 10, MagicMock(), m, music, {'action': 'come'}))
        await asyncio.sleep(0)
        # 同一個人同時送第二次 → 被擋，不呼叫第二次 web_action
        await live._music_async(ws, 10, MagicMock(), m, music, {'action': 'come'})
        self.assertEqual(music.web_action.await_count, 1)
        self.assertIn('處理中', ws.send_json.await_args.args[0]['text'])

        gate.set()
        await t1
        self.assertNotIn(42, live._acting)
        self.assertEqual(ws.send_json.await_args.args[0], {'type': 'toast', 'text': 'Amy　🚚 已移到 vc1', 'ok': True})


if __name__ == '__main__':
    unittest.main()
