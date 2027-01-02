"""西洋棋常見開局(教練模式用)：走到這些局面就算「開局譜」，名字用最後一個對到的。

LINES 是 (走法, 中文名, 英文名)。照局面比對，所以走的順序不同、但到了同一個局面也認得。
"""
from __future__ import annotations

from typing import Optional

from games.chess_rules import CHARS, SQ, Chess

LINES = [
    ('e4', '王前兵開局', "King's Pawn"),
    ('e4 e5', '開放性開局', 'Open Game'),
    ('e4 e5 Nf3 Nc6', '王翼騎士開局', "King's Knight"),
    ('e4 e5 Nf3 Nc6 Bc4', '義大利開局', 'Italian Game'),
    ('e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 d6 O-O', '義大利開局：慢速變化', 'Giuoco Pianissimo'),
    ('e4 e5 Nf3 Nc6 Bc4 Bc5', '義大利開局：經典變化', 'Giuoco Piano'),
    ('e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d4 exd4 cxd4 Bb4+', '義大利開局：經典變化', 'Giuoco Piano'),
    ('e4 e5 Nf3 Nc6 Bc4 Bc5 b4', '伊凡斯棄兵', 'Evans Gambit'),
    ('e4 e5 Nf3 Nc6 Bc4 Nf6', '雙騎士防禦', 'Two Knights Defense'),
    ('e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Na5 Bb5+ c6', '雙騎士防禦：騎士攻擊', 'Two Knights, Knight Attack'),
    ('e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Nxd5 Nxf7', '炸肝攻擊', 'Fried Liver Attack'),
    ('e4 e5 Nf3 Nc6 Bc4 Nf6 d3 Bc5 O-O', '義大利開局：慢速變化', 'Giuoco Pianissimo'),
    ('e4 e5 Nf3 Nc6 Bb5', '西班牙開局', 'Ruy Lopez'),
    ('e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6 c3 O-O', '西班牙開局：封閉變化', 'Ruy Lopez, Closed'),
    ('e4 e5 Nf3 Nc6 Bb5 a6 Bxc6 dxc6', '西班牙開局：交換變化', 'Ruy Lopez, Exchange'),
    ('e4 e5 Nf3 Nc6 Bb5 Nf6 O-O Nxe4 d4 Nd6', '西班牙開局：柏林防禦', 'Ruy Lopez, Berlin'),
    ('e4 e5 Nf3 Nc6 d4', '蘇格蘭開局', 'Scotch Game'),
    ('e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Nf6 Nxc6 bxc6 e5', '蘇格蘭開局：米塞斯變化', 'Scotch, Mieses'),
    ('e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Bc5 Be3 Qf6', '蘇格蘭開局：經典變化', 'Scotch, Classical'),
    ('e4 e5 Nf3 Nc6 d4 exd4 Bc4', '蘇格蘭棄兵', 'Scotch Gambit'),
    ('e4 e5 Nf3 Nc6 Nc3 Nf6', '四騎士開局', 'Four Knights'),
    ('e4 e5 Nf3 Nc6 c3', '龐齊亞尼開局', 'Ponziani'),
    ('e4 e5 Nf3 Nf6 Nxe5 d6 Nf3 Nxe4 d4 d5', '俄羅斯防禦', 'Petrov Defense'),
    ('e4 e5 Nf3 d6 d4', '菲利多防禦', 'Philidor Defense'),
    ('e4 e5 f4', '王翼棄兵', "King's Gambit"),
    ('e4 e5 f4 exf4 Nf3 g5', '王翼棄兵：接受', "King's Gambit Accepted"),
    ('e4 e5 f4 d5 exd5', '王翼棄兵：法克比爾反棄兵', 'Falkbeer Countergambit'),
    ('e4 e5 Nc3', '維也納開局', 'Vienna Game'),
    ('e4 e5 Nc3 Nf6 f4 d5', '維也納棄兵', 'Vienna Gambit'),
    ('e4 e5 Bc4 Nf6', '主教開局', "Bishop's Opening"),
    ('e4 e5 d4 exd4 Qxd4 Nc6', '中心開局', 'Center Game'),
    ('e4 e5 d4 exd4 c3', '丹麥棄兵', 'Danish Gambit'),
    ('e4 c5', '西西里防禦', 'Sicilian Defense'),
    ('e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6', '西西里防禦：納道爾夫變化', 'Sicilian Najdorf'),
    ('e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 g6 Be3 Bg7', '西西里防禦：龍式變化', 'Sicilian Dragon'),
    ('e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 Nc6', '西西里防禦：經典變化', 'Sicilian Classical'),
    ('e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 Nf6 Nc3 e5 Ndb5 d6', '西西里防禦：斯維什尼科夫變化', 'Sicilian Sveshnikov'),
    ('e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 g6', '西西里防禦：加速龍式', 'Accelerated Dragon'),
    ('e4 c5 Nf3 e6 d4 cxd4 Nxd4 Nc6', '西西里防禦：泰曼諾夫變化', 'Sicilian Taimanov'),
    ('e4 c5 Nf3 e6 d4 cxd4 Nxd4 a6', '西西里防禦：卡恩變化', 'Sicilian Kan'),
    ('e4 c5 Nf3 Nc6 Bb5', '西西里防禦：羅索里莫攻擊', 'Rossolimo Attack'),
    ('e4 c5 Nc3 Nc6', '西西里防禦：封閉變化', 'Closed Sicilian'),
    ('e4 c5 c3 d5 exd5 Qxd5 d4', '西西里防禦：阿拉平變化', 'Alapin Sicilian'),
    ('e4 c5 d4 cxd4 c3', '史密斯－莫拉棄兵', 'Smith-Morra Gambit'),
    ('e4 e6', '法蘭西防禦', 'French Defense'),
    ('e4 e6 d4 d5 e5 c5 c3 Nc6 Nf3', '法蘭西防禦：推進變化', 'French, Advance'),
    ('e4 e6 d4 d5 exd5 exd5', '法蘭西防禦：交換變化', 'French, Exchange'),
    ('e4 e6 d4 d5 Nc3 Bb4', '法蘭西防禦：維納韋爾變化', 'French, Winawer'),
    ('e4 e6 d4 d5 Nc3 Nf6 Bg5 Be7', '法蘭西防禦：經典變化', 'French, Classical'),
    ('e4 e6 d4 d5 Nd2', '法蘭西防禦：塔拉什變化', 'French, Tarrasch'),
    ('e4 c6', '卡羅－卡恩防禦', 'Caro-Kann'),
    ('e4 c6 d4 d5 e5 Bf5', '卡羅－卡恩防禦：推進變化', 'Caro-Kann, Advance'),
    ('e4 c6 d4 d5 exd5 cxd5', '卡羅－卡恩防禦：交換變化', 'Caro-Kann, Exchange'),
    ('e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5', '卡羅－卡恩防禦：經典變化', 'Caro-Kann, Classical'),
    ('e4 d5', '斯堪地那維亞防禦', 'Scandinavian Defense'),
    ('e4 d5 exd5 Qxd5 Nc3 Qa5', '斯堪地那維亞防禦：主變化', 'Scandinavian, Main Line'),
    ('e4 d5 exd5 Nf6', '斯堪地那維亞防禦：現代變化', 'Scandinavian, Modern'),
    ('e4 Nf6 e5 Nd5 d4 d6', '阿廖欣防禦', "Alekhine's Defense"),
    ('e4 d6 d4 Nf6 Nc3 g6', '皮爾茨防禦', 'Pirc Defense'),
    ('e4 g6 d4 Bg7', '現代防禦', 'Modern Defense'),
    ('e4 Nc6', '尼姆佐維奇防禦', 'Nimzowitsch Defense'),
    ('e4 b6', '歐文防禦', "Owen's Defense"),
    ('d4', '后前兵開局', "Queen's Pawn"),
    ('d4 d5', '后前兵開局', "Queen's Pawn"),
    ('d4 d5 c4', '后翼棄兵', "Queen's Gambit"),
    ('d4 d5 c4 dxc4 Nf3 Nf6 e3 e6', '后翼棄兵：接受', "Queen's Gambit Accepted"),
    ('d4 d5 c4 e6', '后翼棄兵：拒絕', "Queen's Gambit Declined"),
    ('d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7 e3 O-O Nf3', '后翼棄兵：拒絕', "Queen's Gambit Declined"),
    ('d4 d5 c4 e6 Nc3 Nf6 cxd5 exd5', '后翼棄兵：交換變化', 'QGD, Exchange'),
    ('d4 d5 c4 c6', '斯拉夫防禦', 'Slav Defense'),
    ('d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4 a4 Bf5', '斯拉夫防禦：主變化', 'Slav, Main Line'),
    ('d4 d5 c4 c6 Nf3 Nf6 Nc3 e6', '半斯拉夫防禦', 'Semi-Slav Defense'),
    ('d4 d5 Bf4 Nf6 e3', '倫敦系統', 'London System'),
    ('d4 d5 Nf3 Nf6 Bf4 e6 e3', '倫敦系統', 'London System'),
    ('d4 Nf6 Bf4', '倫敦系統', 'London System'),
    ('d4 Nf6 Nf3 e6 Bf4', '倫敦系統', 'London System'),
    ('d4 Nf6 Nf3 g6 Bf4', '倫敦系統', 'London System'),
    ('d4 d5 Nf3 Nf6 e3 e6 Bd3 c5 c3', '科勒系統', 'Colle System'),
    ('d4 Nf6 Bg5', '特龍波夫斯基攻擊', 'Trompowsky Attack'),
    ('d4 Nf6 c4 e6 Nc3 Bb4', '尼姆佐－印度防禦', 'Nimzo-Indian Defense'),
    ('d4 Nf6 c4 e6 Nf3 b6', '后翼印度防禦', "Queen's Indian Defense"),
    ('d4 Nf6 c4 e6 g3 d5 Bg2', '加泰隆尼亞開局', 'Catalan Opening'),
    ('d4 Nf6 c4 g6 Nc3 Bg7 e4 d6', '王翼印度防禦', "King's Indian Defense"),
    ('d4 Nf6 c4 g6 Nc3 Bg7 e4 d6 Nf3 O-O Be2 e5', '王翼印度防禦：經典變化', "King's Indian, Classical"),
    ('d4 Nf6 c4 g6 Nc3 d5', '格林菲爾德防禦', 'Grünfeld Defense'),
    ('d4 Nf6 c4 c5 d5 e6', '別諾尼防禦', 'Benoni Defense'),
    ('d4 Nf6 c4 c5 d5 b5', '班科棄兵', 'Benko Gambit'),
    ('d4 Nf6 c4 e5 dxe5 Ng4', '布達佩斯棄兵', 'Budapest Gambit'),
    ('d4 f5', '荷蘭防禦', 'Dutch Defense'),
    ('d4 e5 dxe5', '英格倫棄兵', 'Englund Gambit'),
    ('c4', '英國式開局', 'English Opening'),
    ('c4 e5 Nc3 Nf6', '英國式開局：反西西里', 'English, Reversed Sicilian'),
    ('c4 c5', '英國式開局：對稱變化', 'English, Symmetrical'),
    ('Nf3', '列蒂開局', 'Réti Opening'),
    ('Nf3 d5 c4', '列蒂開局', 'Réti Opening'),
    ('Nf3 d5 g3 Nf6 Bg2', '王翼印度攻擊', "King's Indian Attack"),
    ('f4', '伯德開局', "Bird's Opening"),
    ('b3', '拉森開局', 'Larsen Opening'),
    ('b4', '波蘭開局', 'Polish Opening'),
    ('g3', '王翼側翼開局', "King's Fianchetto"),
    ('Nc3', '鄧斯特開局', 'Dunst Opening'),
]


def find(pos: Chess, san: str) -> tuple:
    """代數記譜 → 走法(只給上面的 LINES 用，寫錯會丟例外)。"""
    san = san.rstrip('+#')
    if san in ('O-O', 'O-O-O'):
        k, d = pos.king[pos.turn], 2 if san == 'O-O' else -2
        return next(m for m in pos.legal() if m[0] == k and m[1] == k + d)
    kind = san[0] if san[0] in 'KQRBN' else 'P'
    rest = (san[1:] if kind != 'P' else san).replace('x', '')
    to, hint = SQ[(8 - int(rest[-1])) * 8 + 'abcdefgh'.index(rest[-2])], rest[:-2]
    got = [m for m in pos.legal() if m[1] == to and CHARS[pos.b[m[0]]].upper() == kind
           and (not hint or hint in 'abcdefgh'[m[0] % 10 - 1] + str(10 - m[0] // 10))]
    if len(got) != 1:
        raise ValueError(f'開局走法看不懂：{san}')
    return got[0]


_book: dict[str, Optional[tuple[str, str]]] = {}


def _key(pos: Chess) -> str:
    return pos.cells() + str(pos.turn)


def book() -> dict[str, Optional[tuple[str, str]]]:
    """局面 → (中文名, 英文名)；路過但沒有自己名字的局面是 None。"""
    if not _book:
        out: dict[str, Optional[tuple[str, str]]] = {}
        for text, zh, en in LINES:
            pos = Chess()
            for san in text.split():
                pos.push(find(pos, san))
                out.setdefault(_key(pos), None)
            out[_key(pos)] = (zh, en)
        _book.update(out)
    return _book


def opening(moves: list) -> tuple[bool, Optional[str]]:
    """(現在這個局面還在不在譜上, 走過的最後一個開局名)。"""
    names, pos, here, last = book(), Chess(), True, None
    for m in moves[:24]:
        pos.push(pos.parse(*m))
        key = _key(pos)
        here = key in names
        if names.get(key):
            last = names[key][0]
    return here and 0 < len(moves) <= 24, last
