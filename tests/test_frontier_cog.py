"""「荒野槍聲」Cog（cogs/frontier.py）測試。"""
from __future__ import annotations

import asyncio
import sys
import types

import pytest


def _import_with_real_discord():
    """避免 test_act_music / test_repeat 塞入的假 discord 影響載入。"""
    keys = [k for k in sys.modules if k == 'discord' or k.startswith('discord.')]
    fake = {k: sys.modules[k] for k in keys} if keys and not getattr(sys.modules['discord'], '__file__', None) else {}
    for k in fake:
        del sys.modules[k]
    try:
        import cogs.frontier  # noqa: F401
    finally:
        if fake:
            for k in [k for k in sys.modules if k == 'discord' or k.startswith('discord.')]:
                del sys.modules[k]
            sys.modules.update(fake)
    return cogs.frontier


frontier_mod = _import_with_real_discord()
FrontierCog = frontier_mod.FrontierCog

GID = 9001
CID = 5001
OTHER_CID = 5002


class FakeWS:
    closed = False

    def __init__(self):
        self.sent = []

    async def send_json(self, m):
        self.sent.append(m)


class FakeAct:
    def __init__(self):
        self.pushed: list[tuple[int, int, dict]] = []
        self.online: dict[int, set[int]] = {}

    def users_in(self, cid: int) -> set[int]:
        return set(self.online.get(cid, ()))

    async def send_channel_user(self, cid: int, uid: int, msg: dict):
        self.pushed.append((cid, uid, msg))


class FakeGuild:
    def __init__(self):
        # uid → cid（模擬語音頻道成員快取）
        self.voice_map: dict[int, int] = {}

    def get_member(self, uid: int):
        cid = self.voice_map.get(uid)
        if cid is None:
            return None
        return types.SimpleNamespace(id=uid, voice=types.SimpleNamespace(channel=types.SimpleNamespace(id=cid)))


class FakeBot:
    def __init__(self, act: FakeAct):
        self.act = act
        self.guild = FakeGuild()

    def get_cog(self, name: str):
        return self.act if name == 'ActLiveCog' else None

    def get_guild(self, gid: int):
        return self.guild if gid == GID else None


def _sess(uid: int, name: str) -> dict:
    return {'id': uid, 'name': name}


def _put_in_voice(bot: FakeBot, uid: int, cid: int = CID):
    bot.guild.voice_map[uid] = cid


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(frontier_mod, 'DATA_FILE', str(tmp_path / 'frontier.json'))
    monkeypatch.setattr(frontier_mod, 'STATS_FILE', str(tmp_path / 'frontier_stats.json'))
    act = FakeAct()
    bot = FakeBot(act)
    cog = FrontierCog(bot)
    return bot, act, cog


def _call(cog: FrontierCog, sess, op: str, *, gid: int = GID, cid: int = CID, **kw):
    ws = FakeWS()
    asyncio.run(cog.op(ws, gid, cid, sess, {'type': 'frontier', 'id': 1, 'op': op, **kw}))
    (msg,) = ws.sent
    assert msg['type'] == 'frontier' and msg['id'] == 1
    return msg


def test_lobby_create_join_leave_and_host_transfer(env):
    bot, act, cog = env
    for u in (1, 2, 3):
        _put_in_voice(bot, u)

    r = _call(cog, _sess(1, '阿一'), 'create')
    assert r['ok'] and r['data']['status'] == 'lobby' and r['data']['host'] == '1'

    _call(cog, _sess(2, '阿二'), 'join')
    _call(cog, _sess(3, '阿三'), 'join')
    assert len(cog.rooms[CID]['members']) == 3

    # 3 人不能開局
    bad = _call(cog, _sess(1, '阿一'), 'start')
    assert not bad['ok'] and '4–7' in bad['error']

    # 房主離開 → 移交給阿二
    _call(cog, _sess(1, '阿一'), 'leave')
    assert cog.rooms[CID]['host'] == 2

    # 全員離開 → 解散
    _call(cog, _sess(2, '阿二'), 'leave')
    _call(cog, _sess(3, '阿三'), 'leave')
    assert CID not in cog.rooms


def test_voice_permission_and_outsider_restrictions(env):
    bot, act, cog = env
    # 不在語音頻道的人不能建房
    assert not _call(cog, _sess(1, '外人'), 'create')['ok']
    # 人在別的語音頻道的人也不能建房
    _put_in_voice(bot, 2, OTHER_CID)
    assert not _call(cog, _sess(2, '別頻'), 'create')['ok']

    # 房主在正確頻道建房
    _put_in_voice(bot, 1, CID)
    assert _call(cog, _sess(1, '房主'), 'create')['ok']

    # 外人不能加入、不能看房間狀態、也收不到推送
    act.online[CID] = {1, 2, 99}
    assert not _call(cog, _sess(2, '別頻'), 'join')['ok']
    assert not _call(cog, _sess(99, '無語音'), 'state')['ok']
    unauth = _call(cog, None, 'state')
    assert unauth['ok'] and unauth['data']['exists'] is False and unauth['data']['logged_in'] is False

    act.pushed.clear()
    asyncio.run(cog._push_room(CID))
    assert {u for _, u, _ in act.pushed} == {1}

    # 已入座玩家暫離語音仍可操作 / 重連，不被踢掉
    bot.guild.voice_map.pop(1, None)
    assert _call(cog, _sess(1, '房主'), 'state')['ok']
    assert _call(cog, _sess(1, '房主改名'), 'join')['data']['joined'] is True


def test_start_push_isolation_and_reconnect(env):
    bot, act, cog = env
    players = [(10 + i, f'玩家{i}') for i in range(4)]
    for uid, name in players:
        _put_in_voice(bot, uid)
        _call(cog, _sess(uid, name), 'join')
        act.online.setdefault(CID, set()).add(uid)

    # 非房主不能開始
    assert not _call(cog, _sess(11, '玩家1'), 'start')['ok']

    act.pushed.clear()
    res = _call(cog, _sess(10, '玩家0'), 'start')
    assert res['ok'] and res['data']['status'] == 'playing'

    # 確認推送給 4 個人，每人只看到自己的選角清單
    pushed_uids = {uid for cid, uid, msg in act.pushed if cid == CID and msg['type'] == 'frontier-push'}
    assert pushed_uids == {10, 11, 12, 13}
    for uid, _ in players:
        last = [msg['data'] for cid, u, msg in act.pushed if u == uid][-1]
        assert last['my_uid'] == str(uid)
        assert len(last['game']['pending']['choices']) == 2

    # 選角有人先選好 → 不應重設其他人的 deadline
    dl_before = cog.rooms[CID]['deadline']
    view0 = _call(cog, _sess(10, '玩家0'), 'state')['data']
    ch0 = view0['game']['pending']['choices'][0]['key']
    assert _call(cog, _sess(10, '玩家0'), 'act', action={'action': 'choose_char', 'char': ch0})['ok']
    assert cog.rooms[CID]['deadline'] == dl_before

    # 其餘玩家選角進入牌局
    for uid, name in players[1:]:
        view = _call(cog, _sess(uid, name), 'state')['data']
        ch = view['game']['pending']['choices'][0]['key']
        assert _call(cog, _sess(uid, name), 'act', action={'action': 'choose_char', 'char': ch})['ok']

    st = _call(cog, _sess(10, '玩家0'), 'state')['data']
    assert st['game']['phase'] == 'playing' and len(st['game']['my_hand']) >= 3
    for pv in st['game']['players']:
        assert 'hand' not in pv

    # auto_dodge 只接受真正的布林值
    assert not _call(cog, _sess(10, '玩家0'), 'auto_dodge', enabled='false')['ok']
    assert not _call(cog, _sess(10, '玩家0'), 'auto_dodge', enabled=1)['ok']
    ad = _call(cog, _sess(10, '玩家0'), 'auto_dodge', enabled=True)['data']
    assert ad['game']['auto_dodge'] is True

    # 模擬 bot 重啟：從 frontier.json 讀回，玩家斷線重連可接回原位
    bot2 = FakeBot(FakeAct())
    cog2 = FrontierCog(bot2)
    reconn = _call(cog2, _sess(10, '玩家0改名'), 'join')['data']
    assert reconn['joined'] and reconn['game']['auto_dodge'] is True
    assert reconn['game']['my_hand'] == st['game']['my_hand']
    assert any(m['name'] == '玩家0改名' for m in reconn['members'])


def test_play_action_resets_deadline(env):
    bot, act, cog = env
    players = [(30 + i, f'P{i}') for i in range(4)]
    for uid, name in players:
        _put_in_voice(bot, uid)
        _call(cog, _sess(uid, name), 'join')
    _call(cog, _sess(30, 'P0'), 'start')
    for uid, name in players:
        ch = _call(cog, _sess(uid, name), 'state')['data']['game']['pending']['choices'][0]['key']
        _call(cog, _sess(uid, name), 'act', action={'action': 'choose_char', 'char': ch})

    room = cog.rooms[CID]
    game = room['game']
    cur_uid = game.current_uid
    cur_name = next(n for u, n in players if u == cur_uid)
    cur_p = next(p for p in game.players if p['uid'] == cur_uid)
    # 塞一張郵包（打出後仍停在 play 階段）
    from games.frontier_cards import DECK_CARDS
    mb = next(c.id for c in DECK_CARDS if c.key == 'mailbag')
    cur_p['hand'].append(mb)
    room['deadline'] = 100.0
    assert _call(cog, _sess(cur_uid, cur_name), 'act', action={'action': 'play_card', 'card_id': mb})['ok']
    assert room['deadline'] > 1000.0


def test_gameover_rematch_and_lobby_membership_check(env):
    bot, act, cog = env
    players = [(20 + i, f'P{i}') for i in range(4)]
    for uid, name in players:
        _put_in_voice(bot, uid)
        _call(cog, _sess(uid, name), 'join')
    _call(cog, _sess(20, 'P0'), 'start')
    for uid, name in players:
        ch = _call(cog, _sess(uid, name), 'state')['data']['game']['pending']['choices'][0]['key']
        _call(cog, _sess(uid, name), 'act', action={'action': 'choose_char', 'char': ch})

    game = cog.rooms[CID]['game']
    for p in game.players:
        if p['role'] != 'sheriff':
            p['alive'] = False
    game._check_win()
    cog._save()

    st = _call(cog, _sess(20, 'P0'), 'state')['data']
    assert st['status'] == 'gameover' and st['game']['winner'] == 'law'

    # 非房內成員不能把房間退回大廳
    _put_in_voice(bot, 999)
    bad = _call(cog, _sess(999, '路人'), 'lobby')
    assert not bad['ok'] and '不在' in bad['error']

    # 再來一局
    rm = _call(cog, _sess(21, 'P1'), 'rematch')['data']
    assert rm['status'] == 'playing' and rm['game']['phase'] == 'choose_char'

    # 進行中不能退回大廳
    assert not _call(cog, _sess(20, 'P0'), 'lobby')['ok']


def test_timeout_worker_recovers_on_exception(env, monkeypatch):
    bot, act, cog = env
    players = [(40 + i, f'P{i}') for i in range(4)]
    for uid, name in players:
        _put_in_voice(bot, uid)
        _call(cog, _sess(uid, name), 'join')
    _call(cog, _sess(40, 'P0'), 'start')
    room = cog.rooms[CID]
    game = room['game']
    seq = game.step_seq

    def boom():
        raise RuntimeError('模擬 timeout 崩潰')

    def broken_advance():
        raise RuntimeError('模擬強制推進失敗')

    monkeypatch.setattr(game, 'timeout', boom)
    monkeypatch.setattr(game, '_advance', broken_advance)

    act.pushed.clear()
    asyncio.run(cog._timeout_worker(CID, seq, 0.01))
    assert room['game'] is None and room['deadline'] is None
    assert any(msg.get('type') == 'toast' and not msg.get('ok') for _, _, msg in act.pushed)
    assert any(msg.get('type') == 'frontier-push' and msg['data']['status'] == 'lobby' for _, _, msg in act.pushed)


def test_corrupt_save_file_is_renamed_and_cog_loads(tmp_path, monkeypatch):
    bad_file = tmp_path / 'frontier.json'
    bad_file.write_text('{broken json!!!', encoding='utf-8')
    monkeypatch.setattr(frontier_mod, 'DATA_FILE', str(bad_file))
    monkeypatch.setattr(frontier_mod, 'STATS_FILE', str(tmp_path / 'frontier_stats.json'))

    cog = FrontierCog(FakeBot(FakeAct()))
    assert cog.rooms == {}
    assert not bad_file.exists()
    renamed = list(tmp_path.glob('frontier.json.bad-*'))
    assert len(renamed) == 1


def test_set_options_three_and_eight_player_and_rematch_keeps_options(env):
    bot, act, cog = env
    for u in range(1, 9):
        _put_in_voice(bot, u)
    _call(cog, _sess(1, 'H'), 'create')
    _call(cog, _sess(2, 'P2'), 'join')
    _call(cog, _sess(3, 'P3'), 'join')

    # 非房主不能切模組
    assert not _call(cog, _sess(2, 'P2'), 'set_options', exp_frontier=True)['ok']
    # 非布林回錯
    assert not _call(cog, _sess(1, 'H'), 'set_options', exp_frontier='yes')['ok']
    # 房主開啟兩模組 → 3 人即可開局
    opt_res = _call(cog, _sess(1, 'H'), 'set_options', exp_frontier=True, exp_events=True)
    assert opt_res['ok'] and opt_res['data']['min_players'] == 3 and opt_res['data']['max_players'] == 8
    assert opt_res['data']['can_start'] is True

    st = _call(cog, _sess(1, 'H'), 'start')['data']
    assert st['status'] == 'playing' and st['game']['is_three_player'] is True
    assert st['game']['options'] == {'exp_frontier': True, 'exp_events': True}

    # 結算後再來一局沿用模組設定
    game = cog.rooms[CID]['game']
    game._kill_player(game.players[1], game.players[0]['uid'])
    game._kill_player(game.players[2], game.players[0]['uid'])
    cog._save()
    rm = _call(cog, _sess(1, 'H'), 'rematch')['data']
    assert rm['game']['options'] == {'exp_frontier': True, 'exp_events': True}


def test_stats_recorded_once_per_game(env):
    bot, act, cog = env
    from games.frontier_logic import Game
    players = [(1001, 'A'), (1002, 'B'), (1003, 'C'), (5, '🤖電腦5')]
    game = Game(players)
    keys = list(frontier_mod.CHARS_BY_KEY)
    for p in game.players:
        p['char'] = {1001: keys[0], 1002: keys[1]}.get(p['uid'])
    game.phase = 'gameover'
    game.winner_uids = [1001]
    cog.rooms[CID] = {'cid': CID, 'gid': GID, 'host': 1001,
                      'members': [{'uid': u, 'name': n, **({'bot': True} if u < 1000 else {})} for u, n in players],
                      'options': {'exp_frontier': False, 'exp_events': False}, 'game': game, 'deadline': None}
    cog._save()
    cog._save()
    assert cog.stats['1001']['games'] == 1 and cog.stats['1001']['wins'] == 1
    assert cog.stats['1002']['games'] == 1 and cog.stats['1002']['wins'] == 0
    assert '5' not in cog.stats
    v = cog._room_view(CID, 1001)
    a = next(m for m in v['members'] if m['uid'] == '1001')
    assert a['stats']['rate'] == 100
    assert a['stats']['top_char']['name'] == frontier_mod.CHARS_BY_KEY[keys[0]].full_name
    assert next(m for m in v['members'] if m['uid'] == '5')['stats'] is None
    # 重新讀檔不會重算
    cog2 = FrontierCog(bot)
    cog2._save()
    assert cog2.stats['1001']['games'] == 1
