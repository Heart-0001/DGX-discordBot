// 自動產生：python scripts/gen_board_rules.py
export const RULES_DATA = {
 "harbor_roles": [
  {
   "rank": 1,
   "name": "夜刃",
   "emoji": "🗡️",
   "desc": "指定一個角色，他這一輪會被跳過。"
  },
  {
   "rank": 2,
   "name": "扒手",
   "emoji": "🧤",
   "desc": "指定一個角色，輪到他時偷走他全部的金幣。不能偷夜刃或被夜刃盯上的角色。"
  },
  {
   "rank": 3,
   "name": "幻術師",
   "emoji": "🎩",
   "desc": "跟一位玩家交換整副手牌，或把任意張手牌換成新牌。"
  },
  {
   "rank": 4,
   "name": "總督",
   "emoji": "👑",
   "desc": "拿到議長權杖，下一輪先選角色。每座貴族建築收 1 金幣。"
  },
  {
   "rank": 5,
   "name": "祭司",
   "emoji": "🕯️",
   "desc": "這一輪砲手長不能拆你的建築。每座信仰建築收 1 金幣。"
  },
  {
   "rank": 6,
   "name": "船商",
   "emoji": "⚓",
   "desc": "拿資源後多拿 1 金幣。每座商業建築收 1 金幣。"
  },
  {
   "rank": 7,
   "name": "工匠",
   "emoji": "📐",
   "desc": "拿資源後多抽 2 張牌，這一輪最多蓋 3 座。"
  },
  {
   "rank": 8,
   "name": "砲手長",
   "emoji": "💣",
   "desc": "付「造價 − 1」金幣拆掉別人一座建築。每座軍事建築收 1 金幣。"
  },
  {
   "rank": 9,
   "name": "書記官",
   "emoji": "🪶",
   "desc": "這一輪坐在總督旁邊的話，拿 3 金幣。"
  }
 ],
 "districts": [
  {
   "name": "莊園",
   "color": "noble",
   "color_name": "貴族",
   "cost": 3,
   "n": 5,
   "emoji": "🏡",
   "desc": ""
  },
  {
   "name": "城堡",
   "color": "noble",
   "color_name": "貴族",
   "cost": 4,
   "n": 4,
   "emoji": "🏰",
   "desc": ""
  },
  {
   "name": "宮殿",
   "color": "noble",
   "color_name": "貴族",
   "cost": 5,
   "n": 3,
   "emoji": "🏯",
   "desc": ""
  },
  {
   "name": "神龕",
   "color": "faith",
   "color_name": "信仰",
   "cost": 1,
   "n": 3,
   "emoji": "🪔",
   "desc": ""
  },
  {
   "name": "禮拜堂",
   "color": "faith",
   "color_name": "信仰",
   "cost": 2,
   "n": 3,
   "emoji": "⛪",
   "desc": ""
  },
  {
   "name": "修院",
   "color": "faith",
   "color_name": "信仰",
   "cost": 3,
   "n": 3,
   "emoji": "📿",
   "desc": ""
  },
  {
   "name": "大教堂",
   "color": "faith",
   "color_name": "信仰",
   "cost": 5,
   "n": 2,
   "emoji": "🕍",
   "desc": ""
  },
  {
   "name": "酒館",
   "color": "trade",
   "color_name": "商業",
   "cost": 1,
   "n": 5,
   "emoji": "🍺",
   "desc": ""
  },
  {
   "name": "魚市",
   "color": "trade",
   "color_name": "商業",
   "cost": 2,
   "n": 4,
   "emoji": "🐟",
   "desc": ""
  },
  {
   "name": "商行",
   "color": "trade",
   "color_name": "商業",
   "cost": 2,
   "n": 3,
   "emoji": "🧵",
   "desc": ""
  },
  {
   "name": "碼頭",
   "color": "trade",
   "color_name": "商業",
   "cost": 3,
   "n": 3,
   "emoji": "🪝",
   "desc": ""
  },
  {
   "name": "大港",
   "color": "trade",
   "color_name": "商業",
   "cost": 4,
   "n": 3,
   "emoji": "🚢",
   "desc": ""
  },
  {
   "name": "公會大廳",
   "color": "trade",
   "color_name": "商業",
   "cost": 5,
   "n": 2,
   "emoji": "🏛️",
   "desc": ""
  },
  {
   "name": "瞭望塔",
   "color": "war",
   "color_name": "軍事",
   "cost": 1,
   "n": 3,
   "emoji": "🗼",
   "desc": ""
  },
  {
   "name": "監牢",
   "color": "war",
   "color_name": "軍事",
   "cost": 2,
   "n": 3,
   "emoji": "⛓️",
   "desc": ""
  },
  {
   "name": "兵營",
   "color": "war",
   "color_name": "軍事",
   "cost": 3,
   "n": 3,
   "emoji": "🛡️",
   "desc": ""
  },
  {
   "name": "要塞",
   "color": "war",
   "color_name": "軍事",
   "cost": 5,
   "n": 2,
   "emoji": "🏯",
   "desc": ""
  },
  {
   "name": "幽靈街區",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 2,
   "n": 1,
   "emoji": "👻",
   "desc": "結算「五色齊全」時可當任何一種顏色。"
  },
  {
   "name": "舊砲台",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 3,
   "n": 1,
   "emoji": "🧨",
   "desc": "不能被砲手長拆掉。"
  },
  {
   "name": "鍛造坊",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 5,
   "n": 1,
   "emoji": "⚒️",
   "desc": "每回合一次：付 2 金幣抽 3 張牌。"
  },
  {
   "name": "當鋪",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 5,
   "n": 1,
   "emoji": "⚖️",
   "desc": "每回合一次：棄 1 張手牌換 2 金幣。"
  },
  {
   "name": "觀星塔",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 4,
   "n": 1,
   "emoji": "🔭",
   "desc": "抽牌時看 3 張(原本 2 張)。"
  },
  {
   "name": "藏書閣",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 6,
   "n": 1,
   "emoji": "📚",
   "desc": "抽牌時看到的牌全部留下。"
  },
  {
   "name": "祕法學院",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 6,
   "n": 1,
   "emoji": "🔮",
   "desc": "角色收入時可當任何一種顏色。"
  },
  {
   "name": "巨燈塔",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 6,
   "n": 1,
   "emoji": "🗽",
   "desc": "結算時多 2 分。"
  },
  {
   "name": "金庫",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 5,
   "n": 1,
   "emoji": "💰",
   "desc": "結算時每 1 金幣多 1 分。"
  },
  {
   "name": "海圖室",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 5,
   "n": 1,
   "emoji": "🗺️",
   "desc": "結算時每張手牌多 1 分。"
  },
  {
   "name": "防波長城",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 6,
   "n": 1,
   "emoji": "🧱",
   "desc": "砲手長拆你其他建築要多付 1 金幣。"
  },
  {
   "name": "採石場",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 5,
   "n": 1,
   "emoji": "⛏️",
   "desc": "可以蓋跟自己城裡重複的建築。"
  },
  {
   "name": "機械工廠",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 5,
   "n": 1,
   "emoji": "⚙️",
   "desc": "你蓋其他奇觀便宜 1 金幣。"
  },
  {
   "name": "許願井",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 5,
   "n": 1,
   "emoji": "🪙",
   "desc": "結算時你城裡每座奇觀(含自己)多 1 分。"
  },
  {
   "name": "濟貧院",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 4,
   "n": 1,
   "emoji": "🥣",
   "desc": "回合結束時沒有金幣的話，拿 1 金幣。"
  },
  {
   "name": "空中花園",
   "color": "wonder",
   "color_name": "奇觀",
   "cost": 6,
   "n": 1,
   "emoji": "🌿",
   "desc": "回合結束時沒有手牌的話，抽 2 張。"
  }
 ],
 "dusk_roles": [
  {
   "name": "先知",
   "evil": false,
   "emoji": "🔮",
   "desc": "你知道誰是暗影陣營（暗主除外）。別太明顯，最後被刺客猜中就輸了。"
  },
  {
   "name": "守誓者",
   "evil": false,
   "emoji": "🛡️",
   "desc": "你看得到先知，但如果有魅影，你分不出哪個才是真的。"
  },
  {
   "name": "晨曦騎士",
   "evil": false,
   "emoji": "⚔️",
   "desc": "你沒有特殊情報，靠投票和討論找出內鬼。"
  },
  {
   "name": "刺客",
   "evil": true,
   "emoji": "🗡️",
   "desc": "晨曦完成 3 次任務後，你可以猜誰是先知，猜中就逆轉獲勝。"
  },
  {
   "name": "魅影",
   "evil": true,
   "emoji": "🎭",
   "desc": "守誓者會把你當成先知候選人，好好演。"
  },
  {
   "name": "暗主",
   "evil": true,
   "emoji": "👑",
   "desc": "先知看不到你。"
  },
  {
   "name": "孤狼",
   "evil": true,
   "emoji": "🐺",
   "desc": "你跟其他暗影互相不認識，但先知看得到你。"
  },
  {
   "name": "爪牙",
   "evil": true,
   "emoji": "🦇",
   "desc": "你認得其他暗影同伴（孤狼除外）。"
  }
 ],
 "dusk_sizes": {
  "5": [
   2,
   3,
   2,
   3,
   3
  ],
  "6": [
   2,
   3,
   4,
   3,
   4
  ],
  "7": [
   2,
   3,
   3,
   4,
   4
  ],
  "8": [
   3,
   4,
   4,
   5,
   5
  ],
  "9": [
   3,
   4,
   4,
   5,
   5
  ],
  "10": [
   3,
   4,
   4,
   5,
   5
  ]
 },
 "dusk_evil": {
  "5": 2,
  "6": 2,
  "7": 3,
  "8": 3,
  "9": 3,
  "10": 4
 },
 "duel_clocks": {
  "5": [
   300,
   3
  ],
  "10": [
   600,
   5
  ],
  "20": [
   1200,
   10
  ]
 },
 "duel_move": 900,
 "frontier_cards": [
  {
   "emoji": "🔫",
   "name": "開火",
   "desc": "射程內一名玩家需出「閃身」或掩體判定，否則扣 1 血。每回合限 1 張。",
   "exp": false
  },
  {
   "emoji": "💨",
   "name": "閃身",
   "desc": "被「開火」或「掃射」時打出，抵銷該次攻擊。",
   "exp": false
  },
  {
   "emoji": "🥃",
   "name": "威士忌",
   "desc": "回復 1 血（可在自己回合或瀕死時出；剩 2 人時無效）。",
   "exp": false
  },
  {
   "emoji": "🔥",
   "name": "營火",
   "desc": "所有存活玩家各回復 1 血。",
   "exp": false
  },
  {
   "emoji": "🐎",
   "name": "銀行馬車",
   "desc": "抽 3 張牌。",
   "exp": false
  },
  {
   "emoji": "📨",
   "name": "郵包",
   "desc": "抽 2 張牌。",
   "exp": false
  },
  {
   "emoji": "🏪",
   "name": "市集",
   "desc": "翻出與活人數相同的牌，從你開始順時針每人挑 1 張。",
   "exp": false
  },
  {
   "emoji": "🦊",
   "name": "順手牽羊",
   "desc": "對距離 ≤ 1 的玩家，拿走 1 張隨機手牌或指定場上裝備。",
   "exp": false
  },
  {
   "emoji": "🧲",
   "name": "繳械",
   "desc": "對任一玩家，棄掉 1 張隨機手牌或指定場上裝備。",
   "exp": false
  },
  {
   "emoji": "💥",
   "name": "掃射",
   "desc": "其他所有玩家各吃一發（可用閃身／掩體擋），不佔開火額度。",
   "exp": false
  },
  {
   "emoji": "🐎",
   "name": "馬賊突襲",
   "desc": "其他所有玩家必須棄 1 張「開火」，否則扣 1 血。",
   "exp": false
  },
  {
   "emoji": "⚔️",
   "name": "對決",
   "desc": "指定任一玩家，對方先棄「開火」，輪流棄牌；棄不出來者扣 1 血。",
   "exp": false
  },
  {
   "emoji": "🪵",
   "name": "掩體",
   "desc": "被開火／掃射時可判定：紅心等同閃身，失敗仍可出閃身。",
   "exp": false
  },
  {
   "emoji": "🔭",
   "name": "望遠鏡",
   "desc": "你看別人的距離 -1（最低 1）。",
   "exp": false
  },
  {
   "emoji": "🐴",
   "name": "快馬",
   "desc": "別人看你的距離 +1。",
   "exp": false
  },
  {
   "emoji": "⛓️",
   "name": "牢房",
   "desc": "放在任一非警長玩家面前；判定非紅心則跳過該回合。",
   "exp": false
  },
  {
   "emoji": "💣",
   "name": "火藥桶",
   "desc": "回合判定黑桃 2–9 爆炸扣 3 血；否則傳給左手邊下一位活人。",
   "exp": false
  },
  {
   "emoji": "🔥",
   "name": "連發短槍",
   "desc": "武器（射程 1）：每回合「開火」不限張數。",
   "exp": false
  },
  {
   "emoji": "🔫",
   "name": "左輪",
   "desc": "武器（射程 2）。",
   "exp": false
  },
  {
   "emoji": "🎯",
   "name": "獵槍",
   "desc": "武器（射程 3）。",
   "exp": false
  },
  {
   "emoji": "📏",
   "name": "卡賓槍",
   "desc": "武器（射程 4）。",
   "exp": false
  },
  {
   "emoji": "🦅",
   "name": "長管步槍",
   "desc": "武器（射程 5）。",
   "exp": false
  },
  {
   "emoji": "👊",
   "name": "拳擊",
   "desc": "對距離 1 的一名玩家出擊（同開火），不佔開火額度。",
   "exp": true
  },
  {
   "emoji": "🤸",
   "name": "側翻",
   "desc": "等同閃身，而且打出後抽 1 張牌。",
   "exp": true
  },
  {
   "emoji": "🔭",
   "name": "遠距狙擊",
   "desc": "💰 棄 1 張手牌：對任意距離一名玩家開火，不佔額度。",
   "exp": true
  },
  {
   "emoji": "🍶",
   "name": "烈酒",
   "desc": "💰 棄 1 張手牌：回 2 血（限自己回合；剩 2 人無效）。",
   "exp": true
  },
  {
   "emoji": "🧤",
   "name": "突擊搶劫",
   "desc": "💰 棄 1 張手牌：無視距離，隨機拿任一玩家 1 張手牌。",
   "exp": true
  },
  {
   "emoji": "💢",
   "name": "大亂鬥",
   "desc": "💰 棄 1 張手牌：其他人各棄 1 張（由你指定手牌或某件裝備）。",
   "exp": true
  },
  {
   "emoji": "🧰",
   "name": "備用彈匣",
   "desc": "下回合起可棄掉：本回合開火額度 +1（限出牌階段）。",
   "exp": true
  },
  {
   "emoji": "🗡️",
   "name": "綁腿匕首",
   "desc": "下回合起可棄掉：對距離 1 的玩家開火，不佔額度。",
   "exp": true
  },
  {
   "emoji": "🛡️",
   "name": "舊鐵板",
   "desc": "下回合起可棄掉：被開火／掃射時等同閃身。",
   "exp": true
  },
  {
   "emoji": "🫗",
   "name": "水壺",
   "desc": "下回合起可隨時棄掉：回 1 血（含瀕死；剩 2 人無效）。",
   "exp": true
  },
  {
   "emoji": "🕊️",
   "name": "信鴿",
   "desc": "下回合起可棄掉：抽 2 張牌（限出牌階段）。",
   "exp": true
  },
  {
   "emoji": "🧲",
   "name": "幸運馬蹄鐵",
   "desc": "下回合起可棄掉：判定時改翻 2 張，選 1 張當結果。",
   "exp": true
  },
  {
   "emoji": "🪢",
   "name": "套索",
   "desc": "下回合起可棄掉：無視距離拿走任一玩家 1 件藍／綠裝備。",
   "exp": true
  },
  {
   "emoji": "💨",
   "name": "煙霧彈",
   "desc": "下回合起可隨時棄掉：至你下回合開始前別人看你距離 +2。",
   "exp": true
  },
  {
   "emoji": "🚪",
   "name": "地窖",
   "desc": "別人看你的距離 +1（可與快馬疊加）。",
   "exp": true
  },
  {
   "emoji": "📐",
   "name": "狙擊架",
   "desc": "你看別人的距離 -1（可與望遠鏡疊加）。",
   "exp": true
  }
 ],
 "frontier_chars": [
  {
   "emoji": "⚒️",
   "name": "鐵匠 葛蘭特",
   "hp": 4,
   "desc": "裝備任何武器時，射程額外 +1（預設射程不受影響）。"
  },
  {
   "emoji": "🎲",
   "name": "賭徒 莉娜",
   "hp": 4,
   "desc": "出牌階段限一次：棄 1 張手牌，抽 1 張。"
  },
  {
   "emoji": "🐕",
   "name": "獵犬 杜克",
   "hp": 4,
   "desc": "你的開火被閃身或掩體擋下時，你抽 1 張。"
  },
  {
   "emoji": "✝️",
   "name": "修女 瑪莎",
   "hp": 4,
   "desc": "你打出威士忌時，可改為讓任一活人回 1 血（不看距離）。"
  },
  {
   "emoji": "🛠️",
   "name": "鐵路工 喬",
   "hp": 4,
   "desc": "抽牌階段可改成：看牌堆頂 3 張，拿 1 張，其餘 2 張依你選的順序放回牌堆頂。"
  },
  {
   "emoji": "🤠",
   "name": "牧場女 黛西",
   "hp": 4,
   "desc": "在別人的回合被某人造成傷害後（沒死的話），可立即對傷害來源打出 1 張開火，無視距離、不佔額度。每個別人回合限一次。"
  },
  {
   "emoji": "⛏️",
   "name": "礦工 布魯諾",
   "hp": 4,
   "desc": "棄牌階段手牌上限 = 目前血量 + 2。"
  },
  {
   "emoji": "📬",
   "name": "郵差 小安",
   "hp": 3,
   "desc": "你的回合開始時（判定之後、抽牌之前），若手牌少於 2 張，補到 2 張。"
  },
  {
   "emoji": "🎯",
   "name": "神槍手 薇拉",
   "hp": 3,
   "desc": "每回合你的第一張開火，目標不能用掩體判定。"
  },
  {
   "emoji": "🩺",
   "name": "醫生 霍華",
   "hp": 4,
   "desc": "回合結束時，若本回合你沒有打出任何開火，回 1 血。"
  },
  {
   "emoji": "🧥",
   "name": "走私客 蒙特",
   "hp": 4,
   "desc": "可以把手牌中的任一張藍色牌當作閃身打出。"
  },
  {
   "emoji": "📖",
   "name": "說書人 伊莉絲",
   "hp": 4,
   "desc": "你的判定若翻出黑桃，可以重判一次（每次判定限一次）。"
  },
  {
   "emoji": "🪶",
   "name": "嚮導 塔卡",
   "hp": 4,
   "desc": "不受馬賊突襲影響；別人打出馬賊突襲時你抽 1 張。"
  },
  {
   "emoji": "🍾",
   "name": "酒保 露露",
   "hp": 4,
   "desc": "任何人打出威士忌或營火時，你抽 1 張（營火只抽 1 張）。"
  },
  {
   "emoji": "🗝️",
   "name": "逃犯 雷克斯",
   "hp": 3,
   "desc": "不能被放牢房；你場上的裝備被別人拿走或棄掉時，你抽 1 張。"
  },
  {
   "emoji": "📯",
   "name": "驛站長 歐文",
   "hp": 4,
   "desc": "抽牌階段抽 3 張，然後必須把其中 1 張面朝下交給另一名活人。"
  },
  {
   "emoji": "🐎",
   "name": "馴馬師 卡洛斯",
   "hp": 4,
   "desc": "裝備快馬或地窖時，你抽 1 張。"
  },
  {
   "emoji": "🥀",
   "name": "寡婦 葛蕾絲",
   "hp": 4,
   "desc": "每當有其他玩家死亡，你回 1 血。"
  },
  {
   "emoji": "🥊",
   "name": "拳擊手 歐巴",
   "hp": 4,
   "desc": "你的拳擊可打距離 2 以內；目標需要 2 張閃身才擋得下。"
  },
  {
   "emoji": "🕵️",
   "name": "偵探 諾拉",
   "hp": 3,
   "desc": "出牌階段限一次：偷看一名玩家的身分（僅你看得到；警長不需看）。"
  },
  {
   "emoji": "💼",
   "name": "商人 費茲",
   "hp": 4,
   "desc": "打出 💰 成本牌時不用付棄牌成本。"
  },
  {
   "emoji": "🎖️",
   "name": "老兵 漢克",
   "hp": 4,
   "desc": "綠色延遲裝備牌放下的那一回合就能直接發動。"
  },
  {
   "emoji": "🔮",
   "name": "吉普賽人 米拉",
   "hp": 3,
   "desc": "回合開始抽牌前，可看牌堆頂 2 張並任意排在牌堆頂或牌堆底。"
  },
  {
   "emoji": "⛓️",
   "name": "囚犯 塔德",
   "hp": 4,
   "desc": "被牢房判定失敗時，仍可抽 1 張牌（其餘回合跳過）。"
  }
 ],
 "frontier_events": [
  {
   "emoji": "🌪️",
   "name": "沙塵暴",
   "desc": "這一輪所有距離 +1。"
  },
  {
   "emoji": "✨",
   "name": "淘金熱",
   "desc": "這一輪抽牌階段多抽 1 張。"
  },
  {
   "emoji": "🏜️",
   "name": "乾旱",
   "desc": "這一輪威士忌、烈酒、水壺皆無效。"
  },
  {
   "emoji": "🏮",
   "name": "宵禁",
   "desc": "這一輪每人每回合最多打出 3 張牌。"
  },
  {
   "emoji": "🎉",
   "name": "慶典",
   "desc": "這一輪開火不限張數。"
  },
  {
   "emoji": "🕊️",
   "name": "停火協議",
   "desc": "這一輪不能打出對決、馬賊突襲、大亂鬥。"
  },
  {
   "emoji": "🚂",
   "name": "鐵路通車",
   "desc": "這一輪所有距離 -1（最少 1）。"
  },
  {
   "emoji": "🎆",
   "name": "狂歡夜",
   "desc": "這一輪每人回合開始時回 1 血。"
  },
  {
   "emoji": "📜",
   "name": "懸賞告示",
   "desc": "這一輪擊殺任何人，擊殺者額外抽 2 張。"
  },
  {
   "emoji": "🌑",
   "name": "夜襲",
   "desc": "這一輪所有藍色裝備失效（武器射程除外）。"
  },
  {
   "emoji": "🛞",
   "name": "補給車",
   "desc": "翻開時所有活人各抽 1 張。"
  },
  {
   "emoji": "🌫️",
   "name": "大霧",
   "desc": "這一輪不能指定距離大於 1 的目標（含無視距離的牌與修女瑪莎給遠處玩家的威士忌）。"
  },
  {
   "emoji": "💨",
   "name": "逆風",
   "desc": "這一輪改為逆時針輪流行動，群體效果的結算順序也反過來。"
  },
  {
   "emoji": "⚠️",
   "name": "彈藥短缺",
   "desc": "這一輪所有攻擊需 2 張閃身（掩體成功算 1 張）。"
  },
  {
   "emoji": "🔥",
   "name": "熱浪",
   "desc": "這一輪棄牌階段手牌上限 -1（最少 0）。"
  },
  {
   "emoji": "☀️",
   "name": "平靜的一天",
   "desc": "沒有特殊效果。"
  },
  {
   "emoji": "🌅",
   "name": "最後的黃昏",
   "desc": "直到遊戲結束：每人回合開始時扣 1 血（不算任何人造成的）。"
  }
 ]
};
