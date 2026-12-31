"""桌遊丟表情與 heart0001 代打開關測試（桌遊 + 荒野槍聲）。"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time

import pytest

from cogs import boards, frontier
from games import rooms
from tests.test_frontier_cog import CID, GID, FakeAct, FakeBot, FakeWS
from tests.test_rooms import A, B, C, D, OUT, Hall, start, stop

HEART = 469711308330237955


@pytest.fixture(autouse=True)
def clean_shared_state():
    """每個測試前後清掉共用的速率表與代打開關，互不干擾。"""
    rooms._emote_times.clear()
    rooms.AUTO_ON.clear()
    yield
    rooms._emote_times.clear()
    rooms.AUTO_ON.clear()


@pytest.fixture(params=['bigtwo', 'frontier'])
def hall(request, tmp_path, monkeypatch):
    for mod in (boards, frontier):
        monkeypatch.setattr(mod, 'DATA_FILE', str(tmp_path / f'{mod.__name__}.json'))
        monkeypatch.setattr(mod, 'STATS_FILE', str(tmp_path / f'{mod.__name__}s.json'))
    monkeypatch.setattr(boards, 'SPEED', 0)
    monkeypatch.setattr(frontier, 'BOT_DELAY', 0)
    monkeypatch.setattr(frontier, 'PLAY_PAUSE_TARGET', 0)
    monkeypatch.setattr(frontier, 'PLAY_PAUSE_PLAIN', 0)
    monkeypatch.setattr(frontier, 'JUDGE_PAUSE', 0)
    h = Hall(request.param)
    h.bot.guild.voice_map[HEART] = CID
    h.act.online[CID].add(HEART)
    return h


async def start_table(hall: Hall, *uids: int) -> int:
    """uids[0] 開一桌，其他人加入並補電腦開局，回傳桌號。"""
    no = (await hall.ok(uids[0], 'new'))['room']
    for u in uids[1:]:
        await hall.ok(u, 'join', room=no)
    need = 2 if hall.kind == 'chess' else (3 if hall.kind == 'bigtwo' else 4)
    for _ in range(max(0, need - len(uids))):
        await hall.ok(uids[0], 'add_bot', room=no)
    assert (await hall.ok(uids[0], 'start', room=no))['status'] == 'playing'
    return no


def pop_emotes(hall: Hall) -> list[tuple[int, dict]]:
    out = [(u, m) for _, u, m in hall.act.pushed if m.get('type') == 'emote']
    hall.act.pushed[:] = [x for x in hall.act.pushed if x[2].get('type') != 'emote']
    return out


# ── 白名單前後端一致 ──
def test_emoji_whitelist_matches_frontend():
    assert rooms.EMOJIS == ('⏰', '🐢', '🍅', '💩', '🐔', '💣', '👏', '😂')
    js_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'activity', 'src', 'emote.js')
    src = open(js_path, encoding='utf-8').read()
    m = re.search(r'export const EMOTE_LIST\s*=\s*(\[[^\]]+\])', src)
    assert m, '找不到 activity/src/emote.js 的 EMOTE_LIST'
    js_list = tuple(json.loads(m.group(1).replace("'", '"')))
    assert js_list == rooms.EMOJIS


# ── 丟表情：權限、階段、廣播、型別安全 ──
def test_emote_permissions_phases_and_broadcast(hall, monkeypatch):
    t = [100.0]
    monkeypatch.setattr(time, 'monotonic', lambda: t[0])

    async def go():
        # 沒登入被拒
        ws = FakeWS()
        await hall.cog.op(ws, GID, CID, None, {'id': 1, 'op': 'emote', 'game': hall.kind, 'room': 1, 'to': str(B), 'emoji': '⏰'})
        assert ws.sent[-1]['ok'] is False

        # 大廳：A、B 入座，補電腦，C 觀戰，D 不看
        no = (await hall.ok(A, 'new'))['room']
        await hall.ok(B, 'join', room=no)
        await hall.ok(A, 'add_bot', room=no)
        await hall.ok(C, 'watch', room=no)
        hall.act.pushed.clear()

        # 大廳：A 丟給 B（成功，回 data: None，A/B/C 收到，電腦與 D 不收）
        r = await hall.op(A, 'emote', room=no, to=str(B), emoji='⏰')
        assert r['ok'] is True and r['data'] is None
        ems = pop_emotes(hall)
        assert {u for u, _ in ems} == {A, B, C}
        msg = ems[0][1]
        assert msg == {'type': 'emote', 'game': hall.kind, 'room': no, 'from': str(A), 'from_name': 'U1', 'to': str(B), 'emoji': '⏰'}
        assert not hall.act.pushed  # 不推 RoomView

        # 觀戰的 C 可以丟給電腦（uid=1）
        t[0] += 2.0
        bot_uid = next(m['uid'] for m in hall.cog.rooms[(hall.kind, CID, no)]['members'] if m.get('bot'))
        r = await hall.op(C, 'emote', room=no, to=str(bot_uid), emoji='🐔')
        assert r['ok'] is True and r['data'] is None
        assert {u for u, _ in pop_emotes(hall)} == {A, B, C}

        # D 沒坐也沒看 → 拒絕
        assert (await hall.op(D, 'emote', room=no, to=str(A), emoji='🍅'))['ok'] is False
        # 不能丟自己
        assert (await hall.op(A, 'emote', room=no, to=str(A), emoji='🍅'))['ok'] is False
        # 不能丟給不在這桌的觀戰者或外人
        assert (await hall.op(A, 'emote', room=no, to=str(C), emoji='🍅'))['ok'] is False
        assert (await hall.op(A, 'emote', room=no, to=str(D), emoji='🍅'))['ok'] is False
        # 非白名單表情
        assert (await hall.op(A, 'emote', room=no, to=str(B), emoji='😀'))['ok'] is False

        # 開局後也能丟（牌局中）
        if hall.kind == 'frontier':
            await hall.ok(A, 'add_bot', room=no)
        assert (await hall.ok(A, 'start', room=no))['status'] == 'playing'
        hall.act.pushed.clear()
        t[0] += 2.0
        assert (await hall.op(A, 'emote', room=no, to=str(B), emoji='💣'))['ok'] is True
        assert {u for u, _ in pop_emotes(hall)} == {A, B, C}

        # 結算畫面也能丟
        room = hall.cog.rooms[(hall.kind, CID, no)]
        if hall.kind == 'frontier':
            room['game'].phase = 'gameover'
        else:
            room['game'].s['phase'] = 'gameover'
        hall.act.pushed.clear()
        t[0] += 2.0
        assert (await hall.op(B, 'emote', room=no, to=str(A), emoji='👏'))['ok'] is True
        assert {u for u, _ in pop_emotes(hall)} == {A, B, C}

        await stop(hall)

    asyncio.run(go())


def test_emote_malformed_inputs_never_raise(hall):
    async def go():
        no = (await hall.ok(A, 'new'))['room']
        await hall.ok(B, 'join', room=no)
        bad_cases = [
            {'room': 'auto', 'to': str(B), 'emoji': '⏰'},
            {'room': 0, 'to': str(B), 'emoji': '⏰'},
            {'room': -1, 'to': str(B), 'emoji': '⏰'},
            {'room': 99, 'to': str(B), 'emoji': '⏰'},
            {'room': True, 'to': str(B), 'emoji': '⏰'},
            {'room': [1], 'to': str(B), 'emoji': '⏰'},
            {'room': no, 'to': B, 'emoji': '⏰'},          # 數字
            {'room': no, 'to': True, 'emoji': '⏰'},       # bool
            {'room': no, 'to': [str(B)], 'emoji': '⏰'},   # list
            {'room': no, 'to': {'id': B}, 'emoji': '⏰'},  # dict
            {'room': no, 'to': f' {B} ', 'emoji': '⏰'},
            {'room': no, 'to': '-5', 'emoji': '⏰'},
            {'room': no, 'to': str(B), 'emoji': {'e': '⏰'}},
            {'room': no, 'to': str(B), 'emoji': ['⏰']},
            {'room': no, 'to': str(B), 'emoji': 123},
            {'room': no, 'to': str(B), 'emoji': None},
        ]
        for kw in bad_cases:
            r = await hall.op(A, 'emote', **kw)
            assert r['ok'] is False and r['error'], kw
        await stop(hall)

    asyncio.run(go())


def test_emote_does_not_affect_game_state(hall, monkeypatch):
    """丟表情不能改 step_seq / deadline / away / logs / 存檔 / 推 RoomView / 踢醒電腦。"""
    t = [100.0]
    monkeypatch.setattr(time, 'monotonic', lambda: t[0])

    async def go():
        no = await start_table(hall, A, B)
        key = (hall.kind, CID, no)
        room = hall.cog.rooms[key]
        g = room['game']
        room['paused'] = True  # 故意暫停，確認丟表情不會走 _welcome 把房間喚醒
        if hall.kind != 'frontier':
            room['away'][A] = boards.AWAY_AFTER
        seq0 = g.step_seq
        dl0 = room['deadline']
        logs0 = list(g.logs if hall.kind == 'frontier' else g.s['logs'])
        saved = []
        kicked = []
        monkeypatch.setattr(hall.cog, '_save', lambda: saved.append(1))
        monkeypatch.setattr(hall.cog, '_kick_bots', lambda k: kicked.append(k))
        hall.act.pushed.clear()

        r = await hall.op(A, 'emote', room=no, to=str(B), emoji='💩')
        assert r['ok'] is True and r['data'] is None
        assert g.step_seq == seq0
        assert room['deadline'] == dl0
        assert room['paused'] is True
        if hall.kind != 'frontier':
            assert room['away'][A] == boards.AWAY_AFTER
        assert (g.logs if hall.kind == 'frontier' else g.s['logs']) == logs0
        assert not saved
        assert not kicked
        assert all(m.get('type') == 'emote' for _, _, m in hall.act.pushed)
        await stop(hall)

    asyncio.run(go())


def test_emote_rate_limit_shared_and_bounded(tmp_path, monkeypatch):
    """1 秒滑動視窗最多 2 次，跨遊戲、跨桌、跨 Cog 共用，且紀錄不會無限長大。"""
    for mod in (boards, frontier):
        monkeypatch.setattr(mod, 'DATA_FILE', str(tmp_path / f'{mod.__name__}.json'))
        monkeypatch.setattr(mod, 'STATS_FILE', str(tmp_path / f'{mod.__name__}s.json'))
    t = [1000.0]
    monkeypatch.setattr(time, 'monotonic', lambda: t[0])

    async def go():
        act = FakeAct()
        bot = FakeBot(act)
        for u in (A, B, C):
            bot.guild.voice_map[u] = CID
        act.online[CID] = {A, B, C}
        bd = boards.BoardsCog(bot)
        fr = frontier.FrontierCog(bot)

        async def call(cog, game, uid, op, **kw):
            ws = FakeWS()
            await cog.op(ws, GID, CID, {'id': uid, 'name': f'U{uid % 1000}'}, {'id': 1, 'op': op, 'game': game, **kw})
            return ws.sent[-1]

        r1 = (await call(bd, 'bigtwo', A, 'new'))['data']['room']
        await call(bd, 'bigtwo', B, 'join', room=r1)
        r2 = (await call(fr, 'frontier', A, 'new'))['data']['room']
        await call(fr, 'frontier', B, 'join', room=r2)

        # 第 1 次在桌遊，第 2 次在荒野槍聲（相隔 0.4s），第 3 次（0.8s）要被擋
        assert (await call(bd, 'bigtwo', A, 'emote', room=r1, to=str(B), emoji='⏰'))['ok'] is True
        t[0] += 0.4
        assert (await call(fr, 'frontier', A, 'emote', room=r2, to=str(B), emoji='🐢'))['ok'] is True
        t[0] += 0.4
        blocked = await call(bd, 'bigtwo', A, 'emote', room=r1, to=str(B), emoji='🍅')
        assert blocked['ok'] is False and '太快了' in blocked['error']

        # 過了第 1 次的 1 秒（1000.0 -> 1001.05）→ 第 1 次滑出視窗，可以再丟 1 次，但緊接著第 2 次不行
        t[0] = 1001.05
        assert (await call(fr, 'frontier', A, 'emote', room=r2, to=str(B), emoji='😂'))['ok'] is True
        assert (await call(bd, 'bigtwo', A, 'emote', room=r1, to=str(B), emoji='💣'))['ok'] is False

        # 大量不同使用者跨時間丟表情：過期紀錄要被清掉，不能無限長大
        for i in range(400):
            uid = 9000000 + i
            bot.guild.voice_map[uid] = CID
            act.online[CID].add(uid)
            bd.watch.setdefault(('bigtwo', CID, r1), {})[uid] = f'G{i}'
            t[0] += 0.05
            assert (await call(bd, 'bigtwo', uid, 'emote', room=r1, to=str(B), emoji='👏'))['ok'] is True
        assert len(rooms._emote_times) <= rooms._EMOTE_MAX_USERS + 50

        await bd.cog_unload()
        await fr.cog_unload()

    asyncio.run(go())


# ── heart0001 專用的代打開關 ──
def test_auto_whitelist_and_privacy(hall):
    async def go():
        assert HEART in rooms.AUTO_UIDS
        no = (await hall.ok(HEART, 'new'))['room']
        v_b = await hall.ok(B, 'join', room=no)
        # 非白名單看不到 can_auto / auto，也沒有「誰在代打」
        assert 'can_auto' not in v_b and 'auto' not in v_b
        assert (await hall.op(B, 'auto', room=no, on=True))['ok'] is False

        # 白名單看得到 can_auto / auto，型別錯會被拒
        v_h = await hall.ok(HEART, 'state', room=no)
        assert v_h['can_auto'] is True and v_h['auto'] is False
        assert (await hall.op(HEART, 'auto', room=no, on='yes'))['ok'] is False
        assert (await hall.op(HEART, 'auto', room=no, on=1))['ok'] is False

        # 打開後回 RoomView（auto=True），其他人的 RoomView 完全不受影響
        hall.act.pushed.clear()
        v_on = await hall.ok(HEART, 'auto', room=no, on=True)
        assert v_on['can_auto'] is True and v_on['auto'] is True
        assert not hall.act.pushed
        v_b2 = await hall.ok(B, 'state', room=no)
        assert 'can_auto' not in v_b2 and 'auto' not in v_b2
        assert not any(m.get('auto') for m in v_b2['members'])

        await stop(hall)

    asyncio.run(go())


def test_auto_plays_full_game_and_persists_next_round(hall, monkeypatch):
    """大廳先開代打 → 自己打完一整局 → 下一局代打還在。"""
    async def go():
        no = (await hall.ok(HEART, 'new'))['room']
        v_on = await hall.ok(HEART, 'auto', room=no, on=True)
        assert v_on['auto'] is True
        need = 3 if hall.kind == 'bigtwo' else 4
        for _ in range(need - 1):
            await hall.ok(HEART, 'add_bot', room=no)
        await hall.ok(HEART, 'start', room=no)

        key = (hall.kind, CID, no)
        room = hall.cog.rooms[key]
        if hall.kind == 'frontier':
            # 測試裡跳過 5 秒判定停頓，避免拖慢 pytest
            orig_sleep = asyncio.sleep
            monkeypatch.setattr(frontier.asyncio, 'sleep', lambda s: orig_sleep(0))
        for _ in range(10):
            if room['game'].phase == 'gameover':
                break
            hall.cog._kick_bots(key)
            task = (hall.cog._bot_tasks if hall.kind == 'frontier' else hall.cog._bots).get(key)
            if task and not task.done():
                await asyncio.wait_for(task, 20)
            else:
                await asyncio.sleep(0)
        assert room['game'].phase == 'gameover'

        # 下一局代打依然開著
        op = 'rematch' if hall.kind == 'frontier' else 'start'
        v_next = await hall.ok(HEART, op, room=no)
        assert v_next['status'] == 'playing' and v_next['auto'] is True
        await stop(hall)

    asyncio.run(go())


def test_auto_turn_on_mid_turn_and_turn_off_stops(hall):
    """正好輪到他時開代打會馬上接手；關掉就停。"""
    async def go():
        no = await start_table(hall, HEART)
        key = (hall.kind, CID, no)
        room = hall.cog.rooms[key]
        g = room['game']

        # 先讓電腦走完不是 HEART 的回合，停在輪到 HEART
        for _ in range(80):
            task = (hall.cog._bot_tasks if hall.kind == 'frontier' else hall.cog._bots).get(key)
            if task and not task.done():
                await asyncio.wait_for(task, 10)
            if g.phase == 'gameover':
                break
            pend = [g.pending['uid']] if hall.kind == 'frontier' and g.pending.get('uid') is not None else (
                list(g.pending.get('uids') or []) if hall.kind == 'frontier' else g.pending_uids()
            )
            if HEART in pend:
                break
            await asyncio.sleep(0.01)

        assert g.phase != 'gameover'
        seq_before = g.step_seq
        # 打開代打：馬上踢醒電腦接手這一步
        await hall.ok(HEART, 'auto', room=no, on=True)
        for _ in range(100):
            if g.step_seq != seq_before or g.phase == 'gameover':
                break
            await asyncio.sleep(0.01)
        assert g.step_seq != seq_before or g.phase == 'gameover'

        # 關掉代打：不會再幫 HEART 動
        v_off = await hall.ok(HEART, 'auto', room=no, on=False)
        assert v_off['auto'] is False
        # 若剛好輪到別人，讓其他電腦跑完停在輪到 HEART
        if g.phase != 'gameover':
            task = (hall.cog._bot_tasks if hall.kind == 'frontier' else hall.cog._bots).get(key)
            if task and not task.done():
                await asyncio.wait_for(task, 10)
        if g.phase != 'gameover':
            # _next_bot / _pending_bot 不應再選到 HEART
            nxt = hall.cog._pending_bot(room) if hall.kind == 'frontier' else hall.cog._next_bot(room)
            assert nxt is None
        await stop(hall)

    asyncio.run(go())


def test_auto_turn_off_cancels_inflight_think(tmp_path, monkeypatch):
    """關掉代打時，電腦想到一半的那一步不能再送出去。"""
    monkeypatch.setattr(boards, 'DATA_FILE', str(tmp_path / 'b.json'))
    monkeypatch.setattr(boards, 'STATS_FILE', str(tmp_path / 's.json'))
    monkeypatch.setattr(boards, 'SPEED', 0)

    from games import duel_ai
    gate = asyncio.Event()

    async def slow_ask(game, moves, level):
        await gate.wait()
        p = duel_ai.RULES[game]()
        for x in moves:
            p.play(p.parse(*x))
        return p.out(p.legal()[0])

    monkeypatch.setattr(duel_ai, 'ask', slow_ask)

    async def go():
        act = FakeAct()
        bot = FakeBot(act)
        bot.guild.voice_map[HEART] = CID
        bot.guild.voice_map[B] = CID
        act.online[CID] = {HEART, B}
        cog = boards.BoardsCog(bot)

        async def call(uid, op, **kw):
            ws = FakeWS()
            await cog.op(ws, GID, CID, {'id': uid, 'name': f'U{uid % 1000}'}, {'id': 1, 'op': op, 'game': 'chess', **kw})
            return ws.sent[-1]

        no = (await call(HEART, 'new'))['data']['room']
        await call(B, 'join', room=no)
        await call(HEART, 'options', room=no, options={'first': 'host'})
        await call(HEART, 'start', room=no)
        key = ('chess', CID, no)
        g = cog.rooms[key]['game']
        assert g.pending_uids() == [HEART]

        # 開代打 → 電腦開始想（卡在 gate）
        await call(HEART, 'auto', room=no, on=True)
        await asyncio.sleep(0.05)
        assert key in cog._bots and not cog._bots[key].done()

        # 關代打 → 放行 gate，想完的那一步必須被丟掉
        await call(HEART, 'auto', room=no, on=False)
        gate.set()
        await asyncio.wait_for(cog._bots[key], 5)
        assert len(g.s['moves']) == 0 and g.pending_uids() == [HEART]
        await cog.cog_unload()

    asyncio.run(go())


def test_auto_in_game_a_takes_over_game_b_across_cogs(tmp_path, monkeypatch):
    """在 A 遊戲開代打，同時在 B 遊戲（含另一個 Cog）坐著且輪到他的牌局也要馬上接手。"""
    for mod in (boards, frontier):
        monkeypatch.setattr(mod, 'DATA_FILE', str(tmp_path / f'{mod.__name__}.json'))
        monkeypatch.setattr(mod, 'STATS_FILE', str(tmp_path / f'{mod.__name__}s.json'))
    monkeypatch.setattr(boards, 'SPEED', 0)
    monkeypatch.setattr(frontier, 'BOT_DELAY', 0)
    monkeypatch.setattr(frontier, 'PLAY_PAUSE_TARGET', 0)
    monkeypatch.setattr(frontier, 'PLAY_PAUSE_PLAIN', 0)
    monkeypatch.setattr(frontier, 'JUDGE_PAUSE', 0)

    async def go():
        act = FakeAct()
        bot = FakeBot(act)
        bot.guild.voice_map[HEART] = CID
        bot.guild.voice_map[B] = CID
        act.online[CID] = {HEART, B}
        bd = boards.BoardsCog(bot)
        fr = frontier.FrontierCog(bot)

        async def call(cog, game, uid, op, **kw):
            ws = FakeWS()
            await cog.op(ws, GID, CID, {'id': uid, 'name': f'U{uid % 1000}'}, {'id': 1, 'op': op, 'game': game, **kw})
            return ws.sent[-1]

        # 在荒野槍聲開局並停在選角（輪到 HEART）
        fr_no = (await call(fr, 'frontier', HEART, 'new'))['data']['room']
        for _ in range(3):
            await call(fr, 'frontier', HEART, 'add_bot', room=fr_no)
        await call(fr, 'frontier', HEART, 'start', room=fr_no)
        fr_room = fr.rooms[('frontier', CID, fr_no)]
        fr_seq = fr_room['game'].step_seq

        # 在桌遊 bigtwo 開局
        bd_no = (await call(bd, 'bigtwo', HEART, 'new'))['data']['room']
        await call(bd, 'bigtwo', B, 'join', room=bd_no)
        await call(bd, 'bigtwo', HEART, 'start', room=bd_no)

        # 在 harbor（大廳/列表）打開代打 → 荒野槍聲那桌也要馬上接手
        r = await call(bd, 'harbor', HEART, 'auto', on=True)
        assert r['ok'] and r['data']['auto'] is True

        for _ in range(100):
            if fr_room['game'].step_seq != fr_seq or fr_room['game'].phase == 'gameover':
                break
            await asyncio.sleep(0.02)
        assert fr_room['game'].step_seq != fr_seq or fr_room['game'].phase == 'gameover'

        await bd.cog_unload()
        await fr.cog_unload()

    asyncio.run(go())


def test_auto_still_pauses_when_all_humans_leave(hall):
    """開著代打時，所有真人都離開 Activity 照樣暫停（不影響點名規則）。"""
    async def go():
        no = await start_table(hall, HEART)
        await hall.ok(HEART, 'auto', room=no, on=True)
        key = (hall.kind, CID, no)
        room = hall.cog.rooms[key]
        hall.act.online[CID].discard(HEART)
        room.setdefault('seen', {})[HEART] = 0
        await hall.cog._roll_call(key)
        assert room['paused'] is True
        nxt = hall.cog._pending_bot(room) if hall.kind == 'frontier' else hall.cog._next_bot(room)
        assert nxt is None
        await stop(hall)

    asyncio.run(go())
