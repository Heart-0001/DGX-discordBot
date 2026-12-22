"""「暮影王庭」：隱藏陣營 + 組隊任務的嘴砲遊戲(5–10 人)。規則文字見 activity/src/board_rules.js。"""
from __future__ import annotations

from itertools import combinations
from typing import Any

from games.board_base import BoardError, BoardGame

T_REVEAL, T_PROPOSE, T_VOTE, T_QUEST, T_MIRROR, T_ASSASSIN = 60, 240, 90, 60, 90, 240

TEAM_SIZES = {5: [2, 3, 2, 3, 3], 6: [2, 3, 4, 3, 4], 7: [2, 3, 3, 4, 4],
              8: [3, 4, 4, 5, 5], 9: [3, 4, 4, 5, 5], 10: [3, 4, 4, 5, 5]}
N_EVIL = {5: 2, 6: 2, 7: 3, 8: 3, 9: 3, 10: 4}

# key: (名稱, 邪惡?, emoji, 說明)
ROLES: dict[str, tuple[str, bool, str, str]] = {
    'seer': ('先知', False, '🔮', '你知道誰是暗影陣營（暗主除外）。別太明顯，最後被刺客猜中就輸了。'),
    'oathkeeper': ('守誓者', False, '🛡️', '你看得到先知，但如果有魅影，你分不出哪個才是真的。'),
    'knight': ('晨曦騎士', False, '⚔️', '你沒有特殊情報，靠投票和討論找出內鬼。'),
    'assassin': ('刺客', True, '🗡️', '晨曦完成 3 次任務後，你可以猜誰是先知，猜中就逆轉獲勝。'),
    'phantom': ('魅影', True, '🎭', '守誓者會把你當成先知候選人，好好演。'),
    'overlord': ('暗主', True, '👑', '先知看不到你。'),
    'lonewolf': ('孤狼', True, '🐺', '你跟其他暗影互相不認識，但先知看得到你。'),
    'minion': ('爪牙', True, '🦇', '你認得其他暗影同伴（孤狼除外）。'),
}


class DuskGame(BoardGame):
    KEY = 'dusk'
    MIN, MAX = 5, 10
    OPTIONS = {'phantom': True, 'overlord': False, 'lonewolf': False, 'mirror': False}

    @classmethod
    def check(cls, n: int, options: dict[str, bool]) -> str:
        why = super().check(n, options)
        if why:
            return why
        extra = sum(options[k] for k in ('phantom', 'overlord', 'lonewolf'))
        if 1 + extra > N_EVIL[n]:
            return f'{n} 人局只有 {N_EVIL[n]} 個暗影（刺客必有），特殊暗影角色最多選 {N_EVIL[n] - 1} 個'
        if options['mirror'] and n < 7:
            return '真言鏡要 7 人以上才能用'
        return ''

    def setup(self):
        s, n, o = self.s, len(self.players), self.s['options']
        self.rng.shuffle(self.players)
        evil = ['assassin'] + [k for k in ('phantom', 'overlord', 'lonewolf') if o[k]]
        evil += ['minion'] * (N_EVIL[n] - len(evil))
        good = ['seer'] + (['oathkeeper'] if o['phantom'] else [])
        good += ['knight'] * (n - N_EVIL[n] - len(good))
        deal = evil + good
        self.rng.shuffle(deal)
        for p, r in zip(self.players, deal):
            p['role'] = r
        leader = self.rng.randrange(n)
        s.update(leader=leader, quest=0, results=[], rejects=0, team=[], votes={}, cards={}, history=[],
                 mirror=(leader - 1) % n if o['mirror'] else None, mirror_used=[], mirror_log=[], shot=None,
                 evil_open=False)
        if o['mirror']:
            s['mirror_used'] = [s['mirror']]
        self.log(f'🌆 暮影王庭開始！{n} 人之中有 {N_EVIL[n]} 個暗影')
        self.set_pending('reveal', list(range(n)), T_REVEAL)

    # ── 小工具 ──
    def evil(self, seat: int) -> bool:
        return ROLES[self.players[seat]['role']][1]

    def size(self) -> int:
        return TEAM_SIZES[len(self.players)][self.s['quest']]

    def fails_needed(self, quest: int) -> int:
        return 2 if quest == 3 and len(self.players) >= 7 else 1

    def _drop(self, seat: int) -> bool:
        """這個人動作完了；回傳是否全部到齊。step_seq 不變，倒數不重設。"""
        self.pending['seats'].remove(seat)
        return not self.pending['seats']

    # ── 流程 ──
    def do_reveal(self, seat: int, a: dict):
        if self._drop(seat):
            self._propose()

    def _propose(self):
        s = self.s
        s.update(team=[], votes={}, cards={})
        self.set_pending('propose', [s['leader']], T_PROPOSE)

    def do_propose(self, seat: int, a: dict):
        team = a.get('team')
        if not isinstance(team, list) or len(team) != self.size():
            raise BoardError(f'要選 {self.size()} 個人')
        team = sorted({self.seat_arg(x) for x in team})
        if len(team) != self.size():
            raise BoardError('不能重複選同一個人')
        self.s['team'] = team
        self.log(f'📜 {self.name(seat)} 提名：{"、".join(self.name(i) for i in team)}')
        self.set_pending('vote', list(range(len(self.players))), T_VOTE)

    def do_vote(self, seat: int, a: dict):
        s, n = self.s, len(self.players)
        if not isinstance(a.get('approve'), bool):
            raise BoardError('請選贊成或反對')
        s['votes'][str(seat)] = a['approve']
        if not self._drop(seat):
            return
        votes = [s['votes'][str(i)] for i in range(n)]
        yes = sum(votes)
        ok = yes * 2 > n
        s['history'].append({'quest': s['quest'], 'leader': s['leader'], 'team': s['team'], 'votes': votes, 'ok': ok})
        self.log(f'🗳️ {yes} 贊成 / {n - yes} 反對，隊伍{"出發" if ok else "被否決"}')
        s['leader'] = (s['leader'] + 1) % n
        if ok:
            s['rejects'] = 0
            self.announce('🐎', '隊伍出發！', f'{yes} 贊成 / {n - yes} 反對', 'gold')
            self.set_pending('quest', list(s['team']), T_QUEST)
            return
        s['rejects'] += 1
        self.announce('✋', '提名被否決', f'{yes} 贊成 / {n - yes} 反對，連續否決 {s["rejects"]}/5', 'bad')
        if s['rejects'] >= 5:
            self._win(True, '連續 5 次否決，王庭陷入混亂，暗影陣營獲勝！')
        else:
            self._propose()

    def do_quest(self, seat: int, a: dict):
        s = self.s
        if not isinstance(a.get('success'), bool):
            raise BoardError('請選成功或失敗')
        if not a['success'] and not self.evil(seat):
            raise BoardError('晨曦陣營只能出「成功」')
        s['cards'][str(seat)] = a['success']
        if not self._drop(seat):
            return
        fails = sum(1 for v in s['cards'].values() if not v)
        ok = fails < self.fails_needed(s['quest'])
        q = s['quest']
        s['cards'] = {}
        s['results'].append({'ok': ok, 'fails': fails, 'team': s['team']})
        s['quest'] += 1
        self.log(f'{"☀️" if ok else "🌑"} 第 {q + 1} 次任務{"成功" if ok else "失敗"}（{fails} 張失敗）')
        self.announce('☀️' if ok else '🌑', f'第 {q + 1} 次任務{"成功" if ok else "失敗"}', f'{fails} 張失敗', 'gold' if ok else 'bad')
        wins = sum(1 for r in s['results'] if r['ok'])
        if len(s['results']) - wins >= 3:
            self._win(True, '3 次任務失敗，暗影陣營獲勝！')
        elif wins >= 3:
            s['evil_open'] = True
            killer = next(i for i, p in enumerate(self.players) if p['role'] == 'assassin')
            self.log('🗡️ 晨曦完成 3 次任務，刺客要找出先知')
            self.set_pending('assassin', [killer], T_ASSASSIN)
        elif s['mirror'] is not None and q in (1, 2, 3):
            self.set_pending('mirror', [s['mirror']], T_MIRROR)
        else:
            self._propose()

    def mirror_targets(self) -> list[int]:
        return [i for i in range(len(self.players)) if i not in self.s['mirror_used']]

    def do_mirror(self, seat: int, a: dict):
        s, o = self.s, self.seat_arg(a.get('target'))
        if o not in self.mirror_targets():
            raise BoardError('這個人不能照')
        s['mirror_log'].append({'by': seat, 'target': o, 'evil': self.evil(o)})
        s['mirror_used'].append(o)
        s['mirror'] = o
        self.log(f'🪞 {self.name(seat)} 用真言鏡看了 {self.name(o)} 的陣營，鏡子交給 {self.name(o)}')
        self.announce('🪞', f'{self.name(seat)} 看了 {self.name(o)}', '結果只有他知道，要不要說實話隨他')
        self._propose()

    def do_assassin(self, seat: int, a: dict):
        o = self.seat_arg(a.get('target'))
        if self.evil(o):
            raise BoardError('他是自己人')
        self.s['shot'] = o
        hit = self.players[o]['role'] == 'seer'
        self.log(f'🗡️ 刺客指認 {self.name(o)}…{"正是先知！" if hit else "不是先知"}')
        self._win(hit, f'刺客找到先知 {self.name(o)}，暗影陣營逆轉獲勝！' if hit else '刺客猜錯了，晨曦陣營獲勝！')

    def _win(self, evil: bool, text: str):
        self.s['evil_won'] = evil
        self.finish([i for i in range(len(self.players)) if self.evil(i) == evil], text)

    # ── 情報 ──
    def known(self, me: int) -> dict[int, str]:
        """這個座位開場就知道的事：座位 → 'evil' | 'seer?'。"""
        r = self.players[me]['role']
        roles = [p['role'] for p in self.players]
        if r == 'seer':
            return {i: 'evil' for i, x in enumerate(roles) if ROLES[x][1] and x != 'overlord'}
        if r == 'oathkeeper':
            return {i: 'seer?' for i, x in enumerate(roles) if x in ('seer', 'phantom')}
        if ROLES[r][1] and r != 'lonewolf':
            return {i: 'evil' for i, x in enumerate(roles) if ROLES[x][1] and x != 'lonewolf' and i != me}
        return {}

    def view(self, uid: int) -> dict[str, Any]:
        s, me, n = self.s, self.seat_of(uid), len(self.players)
        over, pend = self.phase == 'gameover', self.pending
        known = self.known(me) if me is not None else {}
        mirrored = {x['target']: x['evil'] for x in s['mirror_log'] if x['by'] == me}
        players = []
        for i, p in enumerate(self.players):
            r = p['role'] if over or i == me or (s['evil_open'] and self.evil(i)) else None
            players.append({
                'uid': str(p['uid']), 'name': p['name'], 'seat': i,
                'role': r, 'role_name': ROLES[r][0] if r else None, 'emoji': ROLES[r][2] if r else None,
                'evil': ROLES[r][1] if r else None,
                'tag': known.get(i) or (('evil' if mirrored[i] else 'good') if i in mirrored else None),
                'leader': i == s['leader'], 'on_team': i in s['team'], 'mirror': i == s['mirror'],
                'waiting': bool(pend and i in pend['seats']),
            })
        out = {
            'key': self.KEY, 'phase': self.phase, 'step_seq': self.step_seq, 'players': players, 'me': me,
            'options': s['options'], 'quest': s['quest'], 'rejects': s['rejects'], 'team': s['team'],
            'quests': [{'size': z, 'need': self.fails_needed(i), **(s['results'][i] if i < len(s['results']) else {'ok': None})}
                       for i, z in enumerate(TEAM_SIZES[n])],
            'n_evil': N_EVIL[n], 'history': s['history'], 'my_role': None, 'pending': None,
            'deck_roles': [{'key': k, 'name': v[0], 'emoji': v[2], 'evil': v[1], 'desc': v[3],
                            'n': sum(1 for p in self.players if p['role'] == k)}
                           for k, v in ROLES.items() if any(p['role'] == k for p in self.players)],
            'logs': s['logs'][-40:], 'event': s['event'], 'winners': s['winners'], 'win_text': s['win_text'],
            'evil_won': s.get('evil_won'), 'shot': s['shot'],
        }
        if me is not None:
            r = self.players[me]['role']
            out['my_role'] = {'key': r, 'name': ROLES[r][0], 'evil': ROLES[r][1], 'emoji': ROLES[r][2], 'desc': ROLES[r][3]}
        if pend:
            pv: dict[str, Any] = {'kind': pend['kind'], 'seats': pend['seats'], 'mine': me in pend['seats']}
            if pend['kind'] == 'propose':
                pv['size'] = self.size()
            elif pend['kind'] == 'vote' and me is not None:
                pv['my_vote'] = s['votes'].get(str(me))
            elif pend['kind'] == 'quest' and pv['mine']:
                pv['can_fail'] = self.evil(me)
            elif pend['kind'] == 'mirror' and pv['mine']:
                pv['targets'] = self.mirror_targets()
            elif pend['kind'] == 'assassin' and pv['mine']:
                pv['targets'] = [i for i in range(n) if not self.evil(i)]
            out['pending'] = pv
        return out

    # ── 逾時 / 電腦(只用自己座位看得到的情報) ──
    def default_action(self, seat: int) -> dict[str, Any]:
        k, n = self.pending['kind'], len(self.players)
        if k == 'propose':
            others = [i for i in range(n) if i != seat]
            return {'team': [seat] + self.rng.sample(others, self.size() - 1)}
        if k == 'vote':
            return {'approve': True}
        if k == 'quest':
            return {'success': True}
        if k == 'mirror':
            return {'target': self.rng.choice(self.mirror_targets())}
        if k == 'assassin':
            return {'target': self.rng.choice([i for i in range(n) if not self.evil(i)])}
        return {}

    def _suspicion(self, seat: int) -> list[float]:
        """每個人是暗影的機率：列舉所有可能的暗影組合，用任務結果和投票紀錄加權(只用自己看得到的情報)。"""
        s, n, bad = self.s, len(self.players), self.evil(seat)
        known = self.known(seat)
        sure = {i for i, t in known.items() if t == 'evil'}
        clear = set() if bad else {seat}
        for x in s['mirror_log']:
            if x['by'] == seat:
                (sure if x['evil'] else clear).add(x['target'])
        pair = [i for i, t in known.items() if t == 'seer?']        # 守誓者：兩個候選人剛好一個是暗影
        total, prob = 0.0, [0.0] * n
        for combo in combinations(range(n), N_EVIL[n]):
            c = set(combo)
            if not sure <= c or c & clear or (len(pair) == 2 and len(c & set(pair)) != 1):
                continue
            w = 1.0
            for r in s['results']:
                k = len(c & set(r['team']))
                if r['fails'] > k:
                    w = 0.0
                    break
                w *= 0.7 ** r['fails'] * 0.35 ** (k - r['fails'])
            if not w:
                continue
            for h in s['history']:
                dirty = bool(c & set(h['team']))
                for i in c:
                    w *= 0.62 if h['votes'][i] == dirty else 0.38
            total += w
            for i in c:
                prob[i] += w
        return [x / total for x in prob] if total else [N_EVIL[n] / n] * n

    def bot_action(self, seat: int) -> dict[str, Any]:
        s, k, rng, n = self.s, self.pending['kind'], self.rng, len(self.players)
        bad = self.evil(seat)
        if k == 'propose':
            sus = self._suspicion(seat)
            order = sorted((i for i in range(n) if i != seat), key=lambda i: sus[i] + rng.random() * 0.08)
            return {'team': [seat] + order[:self.size() - 1]}
        if k == 'vote':
            if s['rejects'] == 4:
                return {'approve': True}
            sus, team = self._suspicion(seat), s['team']
            if bad:
                has = any(self.known(seat).get(i) == 'evil' or i == seat for i in team)
                return {'approve': rng.random() < (0.85 if has else 0.35)}
            clean = 1.0
            for i in team:
                clean *= 1 - (0 if i == seat else sus[i])
            # 跟「自己來選」能選到的最乾淨隊伍比，差不多就贊成；否決越多次越寬鬆
            best = 1.0
            for x in sorted(sus[i] for i in range(n) if i != seat)[:len(team) - 1]:
                best *= 1 - x
            p = 0.9 if clean >= best * (0.75 - 0.12 * s['rejects']) else 0.12
            return {'approve': rng.random() < p}
        if k == 'quest':
            if not bad:
                return {'success': True}
            mates = sum(1 for i in s['team'] if self.known(seat).get(i) == 'evil')
            if self.fails_needed(s['quest']) == 2 and not mates:
                return {'success': True}
            fails = sum(1 for r in s['results'] if not r['ok'])
            wins = len(s['results']) - fails
            p = 1.0 if wins == 2 or fails == 2 else 0.45 if s['quest'] == 0 else 0.8
            return {'success': rng.random() >= p}
        if k == 'mirror':
            sus = self._suspicion(seat)
            return {'target': max(self.mirror_targets(), key=lambda i: (sus[i] if sus[i] < 0.99 else -1) + rng.random() * 0.1)}
        if k == 'assassin':
            goods = [i for i in range(n) if not self.evil(i)]

            def seerish(i):      # 一直反對有暗影的隊伍 = 像先知
                v = 0.0
                for h in s['history']:
                    dirty = any(self.evil(x) for x in h['team'])
                    v += 1 if h['votes'][i] != dirty else -1
                return v + rng.random() * 1.5
            return {'target': max(goods, key=seerish)}
        return {}
