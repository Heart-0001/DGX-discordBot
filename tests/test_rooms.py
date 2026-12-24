"""同一款遊戲同時好幾桌(games/rooms.py)：桌遊和荒野槍聲都跑一遍。"""
from __future__ import annotations

import asyncio
import json

import pytest

from cogs import boards, frontier
from tests.test_frontier_cog import CID, GID, FakeAct, FakeBot, FakeWS

A, B, C, D, OUT = 5001001, 5001002, 5001003, 5001004, 5001999


class Hall:
    def __init__(self, kind):
        self.kind, self.act = kind, FakeAct()
        self.bot = FakeBot(self.act)
        self.make()
        for u in (A, B, C, D):
            self.bot.guild.voice_map[u] = CID
        self.act.online[CID] = {A, B, C, D}

    def make(self):
        self.cog = (frontier.FrontierCog if self.kind == 'frontier' else boards.BoardsCog)(self.bot)

    async def op(self, uid, op, **kw):
        ws = FakeWS()
        await self.cog.op(ws, GID, CID, {'id': uid, 'name': f'U{uid % 1000}'}, {'id': 1, 'op': op, 'game': self.kind, **kw})
        return ws.sent[-1]

    async def ok(self, uid, op, **kw):
        r = await self.op(uid, op, **kw)
        assert r['ok'], r
        return r['data']

    def got(self):
        out = {}
        for _, u, m in self.act.pushed:
            out.setdefault(u, []).append(m['data'])
        self.act.pushed.clear()
        return out


@pytest.fixture(params=['chess', 'frontier'])
def hall(request, tmp_path, monkeypatch):
    for mod in (boards, frontier):
        monkeypatch.setattr(mod, 'DATA_FILE', str(tmp_path / f'{mod.__name__}.json'))
        monkeypatch.setattr(mod, 'STATS_FILE', str(tmp_path / f'{mod.__name__}s.json'))
    monkeypatch.setattr(boards, 'SPEED', 0)
    monkeypatch.setattr(frontier, 'BOT_DELAY', 30)
    return Hall(request.param)


async def start(hall, *uids):
    """uids[0] 開一桌，其他人加入，補電腦，開打。回傳桌號。"""
    no = (await hall.ok(uids[0], 'new'))['room']
    for u in uids[1:]:
        await hall.ok(u, 'join', room=no)
    for _ in range((2 if hall.kind == 'chess' else 4) - len(uids)):
        await hall.ok(uids[0], 'add_bot', room=no)
    assert (await hall.ok(uids[0], 'start', room=no))['status'] == 'playing'
    return no


async def stop(hall):
    await hall.cog.cog_unload()
    await asyncio.sleep(0)


def test_everyone_can_open_a_table(hall):
    async def go():
        a = await hall.ok(A, 'new')
        b = await hall.ok(B, 'new')
        assert (a['room'], b['room']) == (1, 2) and a['is_host'] and b['is_host'] and b['my_room'] == 2
        assert [(r['no'], r['host'], r['n'], r['status']) for r in b['rooms']] == [(1, 'U1', 1, 'lobby'), (2, 'U2', 1, 'lobby')]
        got = hall.got()
        assert got[C][-1]['room'] == 0 and len(got[C][-1]['rooms']) == 2 and got[C][-1]['status'] == 'none'     # 沒坐的人看到兩桌
        assert got[A][-1]['room'] == 1 and len(got[A][-1]['rooms']) == 2                                        # 坐著的人收到自己那桌，列表也是新的
        c = await hall.ok(C, 'join', room=2)
        assert c['room'] == 2 and [m['name'] for m in c['members']] == ['U2', 'U3']
        assert (await hall.ok(C, 'state', room='auto'))['room'] == 2 and (await hall.ok(D, 'state', room='auto'))['room'] == 0
        assert (await hall.ok(C, 'state', room=1))['joined'] is False and (await hall.ok(C, 'state', room=0))['my_room'] == 2
    asyncio.run(go())


def test_one_seat_per_person(hall):
    async def go():
        await hall.ok(A, 'new')
        await hall.ok(B, 'new')
        await hall.ok(C, 'join', room=1)
        r = await hall.ok(A, 'join', room=2)                                  # 換桌：舊的那桌交給還在的人
        assert r['room'] == r['my_room'] == 2 and [(x['no'], x['host'], x['names']) for x in r['rooms']] == [(1, 'U3', ['U3']), (2, 'U2', ['U2', 'U1'])]
        r = await hall.ok(C, 'new')                                           # 自己一個人又開新的：舊的收掉
        assert [x['no'] for x in r['rooms']] == [2, 3] and r['room'] == 3
        assert not (await hall.op(D, 'join', room=1))['ok']                   # 已經散掉的桌
        assert (await hall.ok(D, 'new'))['room'] == 1
    asyncio.run(go())


def test_two_games_at_once(hall):
    async def go():
        one = await start(hall, A, B)
        two = await start(hall, C)
        k1, k2 = ((hall.kind, CID, n) for n in (one, two))
        g1, g2 = hall.cog.rooms[k1]['game'], hall.cog.rooms[k2]['game']
        assert g1 is not g2 and {k1, k2} <= set(hall.cog._timers)
        for op in ('new', 'join'):
            assert '還在打' in (await hall.op(A, op, room=two))['error']       # 打完才能換桌
        hall.got()
        await hall.cog._push(k1)
        got = hall.got()
        assert set(got) == {A, B} and all(v['room'] == one for vs in got.values() for v in vs)       # 別桌的人不會收到
        await hall.ok(D, 'watch', room=two)
        hall.got()
        await hall.cog._push(k2)
        got = hall.got()
        assert set(got) == {C, D} and got[D][0]['game'] and not got[D][0]['joined']
        assert not (await hall.op(D, 'act', room=two, seq=g2.step_seq, action={}))['ok']            # 觀戰的不能動
        assert not (await hall.op(D, 'disband', room=two))['ok']
        await hall.ok(C, 'disband', room=two)
        got = hall.got()
        assert got[D][-1]['room'] == 0 and [x['no'] for x in got[D][-1]['rooms']] == [one]           # 看的那桌散了：回列表
        assert k1 in hall.cog.rooms and k2 not in hall.cog._timers and got[A][-1]['room'] == one
        seq = g1.step_seq
        hall.cog.rooms[k1]['deadline'] = 1
        hall.cog._arm(k1)
        await asyncio.sleep(0.15)                                             # 倒數各算各的
        assert g1.step_seq != seq or g1.phase == 'gameover'
        await stop(hall)
    asyncio.run(go())


def test_watching_moves_with_you(hall):
    async def go():
        one, two = await start(hall, A), await start(hall, B)
        await hall.ok(C, 'watch', room=one)
        assert (await hall.ok(A, 'state', room=one))['watchers'] == ['U3']
        hall.got()
        await hall.ok(C, 'watch', room=two)
        got = hall.got()
        assert got[A][-1]['watchers'] == [] and got[B][-1]['watchers'] == ['U3']
        await hall.ok(C, 'watch', room=0)
        assert hall.got()[B][-1]['watchers'] == [] and not any(C in seen for seen in hall.cog.watch.values())
        await stop(hall)
    asyncio.run(go())


def test_leaving_goes_back_to_the_list(hall):
    async def go():
        await hall.ok(A, 'new')
        await hall.ok(B, 'join', room=1)
        r = await hall.ok(A, 'leave', room=1)
        assert (r['room'], r['my_room'], r['status']) == (0, 0, 'none') and r['rooms'][0]['host'] == 'U2'
        r = await hall.ok(B, 'leave', room=1)
        assert r['rooms'] == [] and not hall.cog.rooms and hall.got()[C][-1]['rooms'] == []
    asyncio.run(go())


def test_strangers_see_nothing(hall):
    async def go():
        await hall.ok(A, 'new')
        hall.act.online[CID].add(OUT)
        for room in (0, 1, 'auto', None):
            assert not (await hall.op(OUT, 'state', room=room))['ok']
        for op in ('new', 'join', 'leave'):
            assert not (await hall.op(OUT, op, room=1))['ok']
        if hall.kind != 'frontier':
            assert hall.kind not in (await hall.ok(OUT, 'hub'))['rooms']
        await hall.ok(B, 'new')
        assert OUT not in hall.got()
    asyncio.run(go())


def test_old_page_without_table_numbers(hall):
    """重啟時大家手上還是舊畫面：不帶桌號，跟以前一樣用。"""
    async def go():
        op = 'create' if hall.kind == 'frontier' else 'join'
        assert (await hall.ok(A, op))['room'] == 1
        assert (await hall.ok(B, 'join'))['room'] == 1 and (await hall.ok(C, 'state'))['room'] == 1
        assert len(hall.cog.rooms) == 1
        await hall.ok(B, 'leave')
        assert [m['name'] for m in hall.cog.rooms[(hall.kind, CID, 1)]['members']] == ['U1']
    asyncio.run(go())


def test_save_keeps_every_table(hall):
    async def go():
        await start(hall, A)
        await start(hall, B)
        await stop(hall)
        keys = set(hall.cog.rooms)
        hall.make()
        assert set(hall.cog.rooms) == keys and len(keys) == 2 and all(r['game'] for r in hall.cog.rooms.values())
        path = frontier.DATA_FILE if hall.kind == 'frontier' else boards.DATA_FILE
        d = json.load(open(path, encoding='utf-8'))
        json.dump({k.rsplit(':', 1)[0]: v for k, v in d.items()}, open(path, 'w', encoding='utf-8'))        # 以前的存檔沒有桌號
        hall.make()
        assert set(hall.cog.rooms) == {(hall.kind, CID, 1)}
    asyncio.run(go())


def test_someone_closing_the_app_only_hits_their_table(hall):
    async def go():
        await hall.ok(A, 'new')
        await hall.ok(B, 'new')
        await hall.ok(C, 'join', room=2)
        for u in (A, B):
            hall.act.online[CID].discard(u)
        for key in list(hall.cog.rooms):
            hall.cog.rooms[key].setdefault('seen', {}).update({A: 0, B: 0})
            await hall.cog._roll_call(key)
        assert set(hall.cog.rooms) == {(hall.kind, CID, 2)} and hall.cog.rooms[(hall.kind, CID, 2)]['host'] == C
        assert [x['names'] for x in hall.got()[D][-1]['rooms']] == [['U3']]
    asyncio.run(go())


def test_timeout_reaches_every_screen(hall):
    """倒數到了：換下一步，坐著的和觀戰的都要收到新畫面。"""
    async def go():
        no = await start(hall, A, B)
        key = (hall.kind, CID, no)
        room = hall.cog.rooms[key]
        await hall.ok(C, 'watch', room=no)
        hall.got()
        room['deadline'] = 1
        hall.cog._arm(key)
        await asyncio.sleep(0.2)
        got = hall.got()
        assert {A, B, C} <= set(got) and all(got[u][-1]['deadline'] != 1 for u in (A, B, C))
        await stop(hall)
    asyncio.run(go())


def test_closing_after_leaving_voice(hall):
    async def go():
        no = (await hall.ok(A, 'new'))['room']
        await hall.ok(B, 'watch', room=no)
        del hall.bot.guild.voice_map[B]
        r = await hall.ok(B, 'watch', room=no, on=False)          # 退出語音才關畫面：名單要清掉，也不能順便看到房間
        assert B not in hall.cog.watch.get((hall.kind, CID, no), {}) and r['rooms'] == [] and r['members'] == []
        await hall.ok(A, 'disband', room=no)
        assert not hall.cog.watch and not hall.cog._lists
    asyncio.run(go())


def test_old_absence_is_forgotten(hall):
    """打到一半離開過的人，打完換桌之後，原本那間的點名和房主不能壞掉。"""
    async def go():
        no = await start(hall, A, B)
        room = hall.cog.rooms[(hall.kind, CID, no)]
        room['gone'] = {A}
        g = room['game']
        if hall.kind == 'chess':
            g.s['phase'] = 'gameover'
        else:
            g.phase = 'gameover'
        await hall.ok(C, 'new')
        hall.cog._leave_room((hall.kind, CID, no), {A})
        assert room['gone'] == set() and room['host'] == B
        await hall.cog._roll_call((hall.kind, CID, no))
        await stop(hall)
    asyncio.run(go())


def test_menu_counts_tables(hall):
    async def go():
        if hall.kind == 'frontier':
            return
        await hall.ok(A, 'new')
        await hall.ok(B, 'new')
        await hall.ok(C, 'join', room=2)
        assert (await hall.ok(D, 'hub'))['rooms']['chess'] == {'status': 'lobby', 'n': 3, 'rooms': 2}
    asyncio.run(go())


class Screen:
    """一個人的畫面：照 activity/src/rooms.js 的 take() 合併收到的東西。"""

    def __init__(self):
        self.at, self.view, self.seat = 'auto', None, None

    def take(self, v, mine=False):
        if v['room'] and v['room'] == v['my_room']:
            self.seat = v
        elif self.seat and self.seat['room'] != v['my_room']:
            self.seat = None
        gone = self.at != 'auto' and self.at > 0 and all(r['no'] != self.at for r in v['rooms'])
        if mine or not self.view or self.at in ('auto', v['room']) or gone:
            self.at, self.view = v['room'], v
        else:
            self.view = {**self.view, 'rooms': v['rooms'], 'my_room': v['my_room']}


@pytest.mark.parametrize('seed', range(6))
def test_screens_never_fall_behind(hall, seed):
    """六個人亂按，每一步之後每個人的畫面都要跟伺服器現在的狀態一樣。"""
    import random
    rng, cog, act = random.Random(seed), hall.cog, hall.act
    people = [5001001 + i for i in range(6)]
    size = 2 if hall.kind == 'chess' else 4
    live = ('members', 'status', 'watchers', 'rooms', 'my_room', 'room', 'host', 'joined', 'is_host', 'can_disband', 'options', 'paused')

    def view(uid, no):
        return cog._message((hall.kind, CID, no), uid)['data']

    async def go():
        for u in people:
            hall.bot.guild.voice_map[u] = CID
        act.online[CID] = set(people)
        cog._kick_bots = lambda key: None                # 電腦自己動的部分在別的測試
        scr = {u: Screen() for u in people}
        done = 0
        for _ in range(500):
            u = rng.choice(people)
            s, on = scr[u], act.online[CID]
            if u not in on:                              # 連回來：抓自己那桌(或列表)
                on.add(u)
                scr[u] = s = Screen()
            op = rng.choice(['new', 'join', 'join', 'watch', 'watch', 'list', 'leave', 'add_bot', 'start', 'start', 'lobby', 'disband', 'end', 'drop', 'close'])
            if s.view is None:
                op = 'watch'
            rows = [r['no'] for r in s.view['rooms']] if s.view else []
            if op == 'drop':                             # 斷線夠久，被點名點到
                on.discard(u)
                await cog.left(CID, u, True)
                for room in cog.rooms.values():
                    room.setdefault('seen', {})[u] = 0
                for key in list(cog.rooms):
                    await cog._roll_call(key)
            elif op == 'end':
                key = (hall.kind, CID, s.at)
                if key in cog.rooms and cog._playing(cog.rooms[key]):
                    g = cog.rooms[key]['game']
                    if hall.kind == 'chess':
                        g.s['phase'] = 'gameover'
                    else:
                        g.phase = 'gameover'
                    cog.rooms[key]['deadline'] = None
                    cog._save()
                    await cog._push(key)
            elif op == 'close':
                await hall.op(u, 'watch', on=False)
                scr[u] = Screen()                        # 畫面關掉了，再打開會重抓
            else:
                if op == 'watch':
                    s.at = rng.choice([*rows, 'auto'])
                elif op == 'list':
                    s.at, op = 0, 'watch'
                r = await hall.op(u, op, room=rng.choice(rows) if op == 'join' and rows else s.at)
                if r['ok']:
                    done += op != 'watch'
                    s.take(r['data'], op in ('new', 'join', 'leave', 'disband'))
            for _, who, m in act.pushed:
                if who in on:
                    scr[who].take(m['data'])
            act.pushed.clear()

            seats = [m['uid'] for r in cog.rooms.values() for m in r['members'] if not m.get('bot')]
            assert len(seats) == len(set(seats))
            for key, room in cog.rooms.items():
                assert len(room['members']) <= cog._max(key) and any(m['uid'] == room['host'] and not m.get('bot') for m in room['members'])
            assert set(cog.watch) <= set(cog.rooms) and {k for k, t in cog._timers.items() if not t.done()} <= set(cog.rooms)
            for who in on:
                x = scr[who]
                if x.view is None:
                    continue
                for v, skip in ((x.view, ()), (x.seat, ('rooms',))):
                    if not v:
                        continue
                    now = view(who, v['room'])
                    v, now = ({**d, 'watchers': sorted(d.get('watchers') or [])} for d in (v, now))
                    diff = {k: (v.get(k), now.get(k)) for k in live if k in now and k not in skip and v.get(k) != now.get(k)}
                    assert not diff, (op, who, diff)
                assert not x.seat or x.seat['room'] == x.view['my_room']
        assert done > 40
        await stop(hall)
    asyncio.run(go())
