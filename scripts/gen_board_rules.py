#!/usr/bin/env python3
"""從遊戲程式產生規則頁用的牌表：activity/src/board_rules_data.js。改了牌 / 角色就重跑一次(tests/test_boards.py 會檢查有沒有過期)。"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, 'activity', 'src', 'board_rules_data.js')


def build() -> str:
    from games import castle, duel, dusk, frontier_cards as fc, harbor, island
    seen, cards = set(), []
    for deck, exp in ((fc.DECK_CARDS, False), (fc.EXP_CARDS, True)):
        base = {c.key for c in fc.DECK_CARDS}
        for c in deck:
            if c.key not in seen and not (exp and c.key in base):
                seen.add(c.key)
                cards.append({'emoji': c.emoji, 'name': c.name, 'desc': c.desc, 'exp': exp})
    data = {
        'castle_tiles': {t: {'n': n, 'e': e, 'f': f} for t, (n, e, f) in castle.TILES.items()}, 'island_geo': island.GEO,
        'harbor_roles': [{'rank': r, 'name': v[0], 'emoji': v[1], 'desc': v[2]} for r, v in harbor.ROLES.items()],
        'districts': [{'name': d[0], 'color': d[1], 'color_name': harbor.COLORS[d[1]], 'cost': d[2], 'n': d[3],
                       'emoji': d[4], 'desc': d[5]} for d in harbor.DISTRICTS.values()],
        'dusk_roles': [{'name': v[0], 'evil': v[1], 'emoji': v[2], 'desc': v[3]} for v in dusk.ROLES.values()],
        'dusk_sizes': dusk.TEAM_SIZES, 'dusk_evil': dusk.N_EVIL,
        'duel_clocks': duel.CLOCKS, 'duel_move': duel.T_MOVE,
        'frontier_cards': cards,
        'frontier_chars': [{'emoji': c.emoji, 'name': f'{c.title} {c.name}', 'hp': c.hp, 'desc': c.desc} for c in fc.ALL_CHARACTERS],
        'frontier_events': [{'emoji': e.emoji, 'name': e.name, 'desc': e.desc} for e in (*fc.EVENTS, fc.LAST_DUSK)],
    }
    return '// 自動產生：python scripts/gen_board_rules.py\nexport const RULES_DATA = ' + re.sub(r'\[[\s\d,]*\]', lambda m: re.sub(r'\s+', '', m[0]), json.dumps(data, ensure_ascii=False, indent=1)) + ';\n'


if __name__ == '__main__':
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write(build())
    print(OUT)
