"""教練怎麼講話。馬哥：愛開直播的馬，嘴很賤、反應很大，可是每一句批評後面都有原因(原因在 games/coach.py 算)。

角色和台詞都是原創的，不要放真人的名字、口頭禪、照片或聲音。
同一步棋每次講的都一樣(用棋譜當亂數種子)，重畫、換人看都不會變。
"""
from __future__ import annotations

import random
from typing import Any, Optional

GRADES = {
    'brilliant': ('!!', '神之一手'), 'great': ('!', '關鍵好棋'), 'best': ('★', '最佳'), 'excellent': ('✓', '很好'), 'good': ('✓', '還可以'),
    'book': ('📖', '開局譜'), 'forced': ('→', '只有這步'), 'inaccuracy': ('?!', '不夠準'), 'mistake': ('?', '失誤'), 'miss': ('✕', '錯過'), 'blunder': ('??', '大漏著'),
}
MOOD = {'brilliant': 'wow', 'great': 'happy', 'best': 'happy', 'excellent': 'calm', 'good': 'calm', 'book': 'calm', 'forced': 'calm',
        'inaccuracy': 'think', 'mistake': 'palm', 'miss': 'palm', 'blunder': 'shock'}

MINE = {
    'brilliant': ['等一下，等一下！你把子送出去，然後這是對的？！', '聊天室給我刷起來！這步我要剪成精華！', '你什麼時候變這麼強的？這是棄子，而且是真的！'],
    'great': ['就是這步！其他走法全都不行。', '漂亮，整盤就看這一下，你看到了。', '我剛剛還在擔心你不會走，結果你走了。'],
    'best': ['引擎點頭，我也點頭。', '對，就是這個。', '沒話講，這就是最好的一步。', '乾淨俐落。', '可以，這步我給過。'],
    'excellent': ['很好，繼續。', '這步很穩。', '跟最好的差一點點而已。', '不錯不錯，有在想。'],
    'good': ['可以，不是最好的，但是不會出事。', '還行，活著。', '過關。'],
    'book': ['有背書喔。', '照譜走，很好。', '前人都幫你想好了，走就對了。'],
    'forced': ['你也只有這步能走。', '沒得選，下一步。'],
    'inaccuracy': ['嗯……也不是不行，就是有點浪費。', '這步怪怪的。', '我眉毛動了一下。'],
    'mistake': ['唉唷，這步不對。', '不是，你先等等。', '我麥克風差點掉下去。', '你剛剛是不是走太快了？'],
    'miss': ['啊！就在眼前！你沒看到！', '對手把禮物放門口，你從旁邊走過去了。', '錯過了錯過了錯過了！'],
    'blunder': ['停！手先離開滑鼠！', '不——！你在幹嘛！', '這不叫棄子，這叫捐款。', '我要先關直播冷靜一下。', '剛剛那步是你走的還是貓走的？'],
}
THEIRS = {
    'brilliant': ['糟糕，對手這步是神來一筆。', '可惡，這步連我都想鼓掌。'],
    'great': ['對手找到唯一的好棋了。', '這步他走得很準，小心。'],
    'best': ['對手這步很對。', '他走了最好的一步。', '對手沒在開玩笑。'],
    'excellent': ['對手走得不差。', '他這步很穩。'],
    'good': ['對手走了一步普通的。', '他這步還可以。'],
    'book': ['他也照譜走。', '對手也有讀書。'],
    'forced': ['他沒得選。', '對手只有這步能走。'],
    'inaccuracy': ['他這步有點軟。', '對手開始飄了。'],
    'mistake': ['他走錯了！', '機會來了，對手這步有問題。'],
    'miss': ['他沒看到！你逃過一劫。', '呼，他錯過了。'],
    'blunder': ['他送了！他送了！', '對手這步是大漏著，冷靜，慢慢看。', '禮物到貨，記得簽收。'],
}
# 對手走錯時只說往哪裡找，不直接說答案
CHANCE = {
    'mate': '你有將死的路線，把每個將軍都看一遍。', 'win': '有子可以吃，看看他哪個子沒人顧。', 'fork': '找一步可以同時打到兩個子的。', 'save': '先把你被盯上的子顧好，就佔到便宜了。',
    'threat': '找一步能逼他的棋。', 'pin': '看看能不能把他的子釘住。', 'check': '先從將軍的走法看起。', 'promo': '你的兵可以升變。', 'retake': '先把子吃回來。',
}


def _fill(text: str, a: str, b: str) -> str:
    return text.replace('{A}', a).replace('{B}', b)


def score(cp: int) -> str:
    return f'{cp / 100:+.1f}'.replace('-', '−')


def _cut(say: str) -> str:
    return f'「{say}」'


def compose(x: dict, me: Optional[int], sig: str = '', threat: Optional[dict] = None, idea: Optional[dict] = None) -> dict[str, Any]:
    """judge() 的結果 → 前端要顯示的。me = 看的人坐哪一邊(None = 觀戰)。threat = 對手接著想做的事；idea = 輪到的人最好的一步(hint)。"""
    grade, side = x['grade'], x['side']
    a, b = ('白方', '黑方') if side == 0 else ('黑方', '白方')
    if me is not None:
        a, b = ('你', '對手') if side == me else ('對手', '你')
    rng = random.Random(f'{sig}|{grade}')
    pool = [] if me is None else (MINE if side == me else THEIRS)[grade]
    bits = [rng.choice(pool)] if pool else []
    bad = grade in ('inaccuracy', 'mistake', 'miss', 'blunder')
    if bad:
        facts = [t for _, t in x['bad']][:2]
        if x['habit']:
            facts.append(x['habit'])
        if not facts:
            view = 1 if side == 0 else -1                               # 分數一律用白方的角度，跟旁邊的數字一樣
            facts.append(f'{"" if x["drop"] else "沒有馬上掉子，但"}局面從 {score(x["was"] * view)} 變成 {score(x["now"] * view)}' if x['to'] < 95 and max(abs(x['was']), abs(x['now'])) < 9000 else '有更直接的走法')
        bits += [_fill(t, a, b) + '。' for t in facts]
    elif x['good'] and (grade not in ('book', 'forced') or x['good'][0][0] in ('mate', 'win')):
        bits.append(_fill(x['good'][0][1], a, b) + ('' if x['good'][0][1].endswith('！') else '。'))
    better = ''
    if x['best'] and grade not in ('best', 'great', 'brilliant', 'forced', 'book') and (bad or x['loss'] > 2):
        why = [_fill(t, a, b) for _, t in x['best']['why']][:1]
        better = f'比較好的是{_cut(x["best"]["say"])}' + (f'：{why[0]}' if why else '') + ('' if why and why[0].endswith('！') else '。')
    icon, label = GRADES[grade]
    mood = MOOD[grade]
    if me is not None and side != me:
        mood = {'brilliant': 'shock', 'great': 'think', 'mistake': 'happy', 'blunder': 'wow', 'miss': 'happy'}.get(grade, 'calm')
    out = {'ply': x['ply'], 'side': side, 'grade': grade, 'icon': icon, 'label': label, 'say': x['say'], 'text': ''.join(bits), 'better': better, 'mood': mood,
           'cp': x['cp'], 'mate': x['mate'], 'win': x['win'], 'opening': x['opening'],
           'best': {k: x['best'][k] for k in ('f', 't', 'say')} if x['best'] and better else None, 'reply': x['reply'] if bad else None, 'warn': '', 'threat': None}
    if me is not None and side != me:
        if threat:
            what = f'{threat["mate"]} 步之內把你將死' if threat['mate'] and threat['mate'] > 1 else '直接把你將死' if threat['mate'] else ''
            why = what or next((_fill(t, '對手', '你') for _, t in threat['why']), '') or '賺你的子'
            out['warn'] = f'小心，他下一步想走{_cut(threat["say"])}，{why}。'
            out['threat'] = {'f': threat['f'], 't': threat['t']}
            if mood == 'calm':
                out['mood'] = 'think'
        elif bad and grade != 'inaccuracy' and idea:
            out['warn'] = CHANCE.get(idea['kind'], '慢慢看，這裡有便宜可以佔。')
    return out


def hint_text(h: dict, me: int = 0) -> dict[str, Any]:
    why = [_fill(t, '你', '對手') for _, t in h['why']][:1]
    return {'f': h['f'], 't': h['t'], 'first': (f'{h["idea"]}。' if h['idea'] else '') + f'看看你的{h["piece"]}。',
            'full': f'走{_cut(h["say"])}' + (f'：{why[0]}' if why else '，引擎最喜歡這步') + ('' if why and why[0].endswith('！') else '。')}


def summary(mine: dict, result: Optional[int], me: Optional[int], sig: str = '') -> str:
    """復盤最上面那段總結。mine = report() 裡自己那一份。"""
    c, acc = mine['count'], mine['acc']
    if acc is None:
        return '還沒走就結束了，這我怎麼講評？'
    oops, big = c.get('blunder', 0), c.get('mistake', 0) + c.get('miss', 0)
    star = c.get('brilliant', 0) + c.get('great', 0)
    rng = random.Random(f'{sig}|sum')
    if result is None:
        head = rng.choice(['平手，不痛不癢。', '和局，大家握手。'])
    elif result == me:
        head = rng.choice(['贏了！先截圖。', '拿下！我就說你可以。'])
    else:
        head = rng.choice(['輸了沒關係，輸的那盤才有東西學。', '好，這盤我們當學費。'])
    if oops:
        tail = f'大漏著 {oops} 次，' + ('先改掉這個，你會直接變強一級。' if oops > 1 else '就那一下，點下面的「下一個重點」去看。')
    elif big:
        tail = f'沒有大漏著，很好；失誤和錯過的機會加起來 {big} 次，一個一個看。'
    else:
        tail = '從頭到尾沒有大失誤，這盤很乾淨！'
    return head + tail + (f'還有 {star} 步我想剪成精華。' if star else '')
