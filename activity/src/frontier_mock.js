// 荒野槍聲前端 Mock 模式：網址帶 ?mode=frontier&mock=1 時使用；加 &exp=1 可直接開啟擴充與事件牌堆展示。
// 會自動執行假玩家回合（攻擊你、喝威士忌、出掃射），讓試玩可以一路玩到結算。

const rnd = (n) => Math.floor(Math.random() * n);
const pick = (a) => a[rnd(a.length)];
const clone = (o) => JSON.parse(JSON.stringify(o));
const URL_EXP = new URLSearchParams(location.search).has('exp');

const CHARS = [
  { key: 'grant', title: '鐵匠', name: '葛蘭特', full_name: '鐵匠 葛蘭特', hp: 4, emoji: '⚒️', desc: '裝備武器時射程 +1。' },
  { key: 'lena', title: '賭徒', name: '莉娜', full_name: '賭徒 莉娜', hp: 4, emoji: '🎲', desc: '出牌階段限一次：棄 1 抽 1。' },
  { key: 'duke', title: '獵犬', name: '杜克', full_name: '獵犬 杜克', hp: 4, emoji: '🐕', desc: '開火被擋下時抽 1 張。' },
  { key: 'nora', title: '偵探', name: '諾拉', full_name: '偵探 諾拉', hp: 3, emoji: '🕵️', desc: '出牌階段限一次：偷看一名玩家身分。' },
  { key: 'fitz', title: '商人', name: '費茲', full_name: '商人 費茲', hp: 4, emoji: '💼', desc: '打出 💰 牌免棄牌成本。' },
  { key: 'hank', title: '老兵', name: '漢克', full_name: '老兵 漢克', hp: 4, emoji: '🎖️', desc: '綠色牌當回合就能發動。' },
  { key: 'oba', title: '拳擊手', name: '歐巴', full_name: '拳擊手 歐巴', hp: 4, emoji: '🥊', desc: '拳擊距離 2，需 2 張閃身。' },
  { key: 'vera', title: '神槍手', name: '薇拉', full_name: '神槍手 薇拉', hp: 3, emoji: '🎯', desc: '每回合第一張開火無視掩體。' },
];

const CARD_TEMPLATES = [
  // 基本版 12 種
  ['bang', '開火', 'brown', 'instant', null, '🔫', '射程內一名玩家需閃身，否則扣 1 血。', 0],
  ['dodge', '閃身', 'brown', 'instant', null, '💨', '抵銷一次開火或掃射。', 0],
  ['whiskey', '威士忌', 'brown', 'instant', null, '🥃', '自己回 1 血（剩 2 人無效）。', 0],
  ['mailbag', '郵包', 'brown', 'instant', null, '📨', '抽 2 張牌。', 0],
  ['stagecoach', '銀行馬車', 'brown', 'instant', null, '🐎', '抽 3 張牌。', 0],
  ['campfire', '營火', 'brown', 'instant', null, '🔥', '所有活人各回 1 血。', 0],
  ['disarm', '繳械', 'brown', 'instant', null, '🧲', '任一玩家棄 1 張手牌或裝備。', 0],
  ['barrage', '掃射', 'brown', 'instant', null, '💥', '其他所有玩家各吃一發。', 0],
  ['keg', '火藥桶', 'blue', 'delay', null, '💣', '黑桃 2–9 爆炸扣 3 血。', 0],
  ['repeater', '連發短槍', 'blue', 'weapon', 1, '🔥', '射程 1，開火不限張數。', 0],
  ['shotgun', '獵槍', 'blue', 'weapon', 3, '🎯', '射程 3。', 0],
  ['carbine', '卡賓槍', 'blue', 'weapon', 4, '📏', '射程 4。', 0],
  // 邊城擴充 7 種
  ['punch', '拳擊', 'brown', 'instant', null, '👊', '對距離 1 玩家出擊，不佔額度。', 0],
  ['snipe', '遠距狙擊', 'brown', 'instant', null, '🔭', '💰 棄 1 張：任意距離開火。', 1],
  ['moonshine', '烈酒', 'brown', 'instant', null, '🍶', '💰 棄 1 張：回 2 血。', 1],
  ['canteen', '水壺', 'green', 'green', null, '🫗', '下回合起隨時棄掉：回 1 血。', 0],
  ['pigeon', '信鴿', 'green', 'green', null, '🕊️', '下回合起可棄掉：抽 2 張。', 0],
  ['smoke_bomb', '煙霧彈', 'green', 'green', null, '💨', '下回合起隨時棄掉：距離 +2。', 0],
  ['cellar', '地窖', 'blue', 'equip', null, '🚪', '別人看你距離 +1。', 0],
];
const BASE_CARD_COUNT = 12;

const EVENTS = [
  { key: 'gold_rush', name: '淘金熱', emoji: '✨', desc: '這一輪抽牌階段多抽 1 張。', hooks: { draw_bonus: 1 } },
  { key: 'fiesta', name: '慶典', emoji: '🎉', desc: '這一輪開火不限張數。', hooks: { bang_unlimited: true } },
  { key: 'ammo_shortage', name: '彈藥短缺', emoji: '⚠️', desc: '這一輪所有攻擊需 2 張閃身。', hooks: { dodges_needed: 2 } },
  { key: 'curfew', name: '宵禁', emoji: '🏮', desc: '這一輪每人每回合最多打出 3 張牌。', hooks: { max_plays_turn: 3 } },
  { key: 'last_dusk', name: '最後的黃昏', emoji: '🌅', desc: '每人回合開始時扣 1 血。', hooks: { turn_start_hp: -1 } },
];

const SUITS = ['♠', '♥', '♦', '♣'];
const RANKS = ['2', '3', '4', '5', '6', '7', '8', '9', '10', 'J', 'Q', 'K', 'A'];
const ROLE_NAME = { sheriff: '警長', deputy: '副警長', outlaw: '歹徒', renegade: '叛徒' };
const ROLE_EMOJI = { sheriff: '⭐', deputy: '🛡️', outlaw: '💀', renegade: '🎭' };
const ROLE_DESC = {
  sheriff: '消滅所有歹徒與叛徒',
  deputy: '協助警長消滅所有歹徒與叛徒',
  outlaw: '消滅警長',
  renegade: '成為最後存活者',
};

let seq = 200;
function makeCard(keyOverride, ready = true) {
  const pool = room?.options?.exp_frontier ? CARD_TEMPLATES : CARD_TEMPLATES.slice(0, BASE_CARD_COUNT);
  const tpl = keyOverride ? CARD_TEMPLATES.find((t) => t[0] === keyOverride) : pick(pool);
  const [key, name, color, subtype, range, emoji, desc, cost_discard] = tpl;
  return { id: seq++, key, name, color, subtype, suit: pick(SUITS), rank: pick(RANKS), range, emoji, desc, cost_discard, ready };
}

const MY_UID = '100001';
const MEMBERS = [
  { uid: MY_UID, name: '你（試玩）' },
  { uid: '100002', name: '阿明' },
  { uid: '100003', name: '小美' },
  { uid: '100004', name: '老王' },
  { uid: '100005', name: '杰倫' },
];

let onPush = null;
let room = null;
let botTimer = null;
let botQueue = [];          // 待執行的假玩家 uid 清單
let resumeAfterResp = null; // 玩家回應閃身／瀕死後要做的事（'next_bot'）
let pendingAttack = null;   // 暫停中的攻擊上下文 { sourceUid, label, dodgesLeft }

function push() {
  if (onPush) onPush(buildView());
}

function initLobby(opts) {
  clearTimeout(botTimer);
  botTimer = null;
  botQueue = [];
  resumeAfterResp = null;
  pendingAttack = null;
  room = {
    status: 'lobby',
    host: MY_UID,
    members: clone(MEMBERS),
    options: opts || { exp_frontier: URL_EXP, exp_events: URL_EXP },
    deadline: null,
    game: null,
  };
}

function addLog(text) {
  if (!room?.game) return;
  room.game.logs.push(text);
  if (room.game.logs.length > 40) room.game.logs = room.game.logs.slice(-40);
}

function alivePlayers() {
  return room.game.players.filter((p) => p.alive);
}

function playerByUid(uid) {
  return room.game.players.find((p) => p.uid === uid);
}

function dist(fromUid, toUid) {
  const alive = alivePlayers();
  const fi = alive.findIndex((p) => p.uid === fromUid);
  const ti = alive.findIndex((p) => p.uid === toUid);
  if (fi < 0 || ti < 0 || fi === ti) return null;
  return Math.max(1, Math.min((ti - fi + alive.length) % alive.length, (fi - ti + alive.length) % alive.length));
}

function discardCard(c) {
  if (!c || !room?.game) return;
  room.game.discard_top = c;
  room.game.discard_count += 1;
  const g = room.game;
  const by = g.players.find((p) => String(p.uid) === String(g.turn_uid)) || g.players[0];
  g.last_play = { card: c, by_uid: by.uid, by_name: by.name, target_uid: null, target_name: null, seq: (g.last_play?.seq || 0) + 1 };
}

function drawFromDeck(p, n) {
  const g = room.game;
  let got = 0;
  for (let i = 0; i < n; i++) {
    p.hand.push(makeCard());
    if (g.deck_count > 1) g.deck_count -= 1;
    got += 1;
  }
  return got;
}

function hasEquipKey(p, key) {
  return p.equips.some((e) => e.key === key);
}

function myInstantGreenIds(inDying = false) {
  const g = room?.game;
  if (!g || g.phase !== 'playing') return [];
  const me = g.players[0];
  if (!me.alive) return [];
  const disabled = g.active_event?.key === 'drought';
  const aliveN = alivePlayers().length;
  return me.equips.filter((eq) => {
    if (eq.color !== 'green' || eq.ready === false) return false;
    if (eq.key === 'canteen') return !disabled && aliveN > 2;
    if (eq.key === 'smoke_bomb') return !inDying;
    return false;
  }).map((eq) => eq.id);
}

function myInstantGreenCards(inDying = false) {
  const ids = new Set(myInstantGreenIds(inDying));
  return room.game.players[0].equips.filter((e) => ids.has(e.id));
}

function trueDodgeCount(p) {
  const handD = p.hand.filter((c) => c.key === 'dodge' || c.key === 'sidestep').length;
  const ironP = p.equips.filter((e) => e.key === 'iron_plate' && e.ready !== false).length;
  return handD + ironP;
}

function bangUnlimited(p) {
  return hasEquipKey(p, 'repeater') || room.game.active_event?.key === 'fiesta';
}

function checkWin() {
  const g = room.game;
  if (g.winner) return true;
  const alive = alivePlayers();
  const sheriffAlive = alive.some((p) => p.role === 'sheriff');
  if (!sheriffAlive) {
    const aliveRen = alive.filter((p) => p.role === 'renegade');
    if (alive.length === 1 && aliveRen.length === 1) {
      g.winner = 'renegade';
      g.winner_name = '叛徒';
      g.winner_uids = [aliveRen[0].uid];
      addLog(`🏆 警長陣亡，場上只剩叛徒 ${aliveRen[0].name}——叛徒獲勝！`);
    } else {
      g.winner = 'outlaw';
      g.winner_name = '歹徒陣營';
      g.winner_uids = g.players.filter((p) => p.role === 'outlaw').map((p) => p.uid);
      addLog('🏆 警長陣亡——歹徒陣營獲勝！');
    }
  } else if (!alive.some((p) => p.role === 'outlaw' || p.role === 'renegade')) {
    g.winner = 'law';
    g.winner_name = '警長與副警長';
    g.winner_uids = g.players.filter((p) => p.role === 'sheriff' || p.role === 'deputy').map((p) => p.uid);
    addLog('🏆 所有歹徒與叛徒都已出局——警長與副警長獲勝！');
  }
  if (g.winner) {
    clearTimeout(botTimer);
    botTimer = null;
    botQueue = [];
    resumeAfterResp = null;
    pendingAttack = null;
    g.players.forEach((p) => { p.role_revealed = true; });
    g.phase = 'gameover';
    g.pending = null;
    g.step_seq += 1;
    room.status = 'gameover';
    room.deadline = null;
    return true;
  }
  return false;
}

function killPlayer(victim, sourceUid) {
  if (!victim.alive) return;
  victim.alive = false;
  victim.hp = 0;
  victim.role_revealed = true;
  victim.smoke_active = false;
  victim.hand.forEach(discardCard);
  victim.equips.forEach(discardCard);
  victim.hand = [];
  victim.equips = [];
  addLog(`☠️ ${victim.name} 陣亡了！身分是【${ROLE_NAME[victim.role]}】。`);
  if (checkWin()) return;
  const killer = sourceUid ? playerByUid(sourceUid) : null;
  if (killer && killer.alive && victim.role === 'outlaw') {
    const got = drawFromDeck(killer, 3);
    addLog(`🎁 ${killer.name} 擊殺歹徒，獎勵抽 ${got} 張。`);
  }
}

function applyDamageToBot(target, sourceUid, label) {
  if (!target.alive) return;
  target.hp -= 1;
  addLog(`❤️‍🩹 ${target.name} 受到 1 點傷害（${label}），血量 ${Math.max(0, target.hp)}/${target.max_hp}。`);
  if (target.hp <= 0) {
    const wh = target.hand.find((c) => c.key === 'whiskey');
    if (wh && alivePlayers().length > 2) {
      target.hand = target.hand.filter((c) => c.id !== wh.id);
      discardCard(wh);
      target.hp = 1;
      addLog(`🥃 ${target.name} 瀕死打出「威士忌」自救！`);
      return;
    }
    killPlayer(target, sourceUid);
  }
}

function applyDamageToMe(sourceUid, label) {
  const g = room.game;
  const me = g.players[0];
  me.hp -= 1;
  addLog(`❤️‍🩹 ${me.name} 受到 1 點傷害（${label}），血量 ${Math.max(0, me.hp)}/${me.max_hp}。`);
  if (me.hp > 0) return false;
  const whiskeys = me.hand.filter((c) => c.key === 'whiskey');
  const canteens = myInstantGreenCards(true).filter((e) => e.key === 'canteen');
  const needed = 1 - me.hp;
  if (alivePlayers().length > 2 && whiskeys.length + canteens.length >= needed) {
    addLog(`🆘 ${me.name} 瀕死！請打出「威士忌／水壺」自救。`);
    g.pending = {
      kind: 'dying', for_me: true, uid: MY_UID, name: me.name, timeout_sec: 20,
      needed, card_ids: whiskeys.map((c) => c.id),
      source_uid: sourceUid, instant_greens: canteens,
    };
    g.step_seq += 1;
    room.deadline = Date.now() / 1000 + 20;
    return true;
  }
  killPlayer(me, sourceUid);
  return true;
}

function setPlayPending() {
  const g = room.game;
  const me = g.players[0];
  if (!me.alive || g.winner) return;
  const others = alivePlayers().filter((p) => p.uid !== MY_UID);
  const unlimited = bangUnlimited(me);
  const maxPlays = g.active_event?.key === 'curfew' ? 3 : null;
  const played = g.cards_played || 0;
  const playable = {};
  for (const c of me.hand) {
    if (maxPlays !== null && played >= maxPlays) {
      playable[c.id] = { card_id: c.id, playable: false, target_mode: 'none', targets: [], cost_discard: c.cost_discard || 0, reason: '宵禁上限 3 張' };
    } else if (c.key === 'dodge' || c.key === 'sidestep') {
      playable[c.id] = { card_id: c.id, playable: false, target_mode: 'none', targets: [], cost_discard: 0, reason: '只能回應攻擊' };
    } else if (c.key === 'bang') {
      const ok = (g.bang_used < 1 || unlimited) && others.length > 0;
      playable[c.id] = { card_id: c.id, playable: ok, target_mode: 'player', targets: ok ? others.map((o) => o.uid) : [], cost_discard: 0, reason: ok ? '' : '本回合開火額度已用完' };
    } else if (c.key === 'punch' || c.key === 'snipe') {
      const needCost = c.cost_discard || 0;
      const ok = (needCost === 0 || me.hand.length > 1) && others.length > 0;
      playable[c.id] = { card_id: c.id, playable: ok, target_mode: 'player', targets: ok ? others.map((o) => o.uid) : [], cost_discard: needCost, reason: needCost && me.hand.length <= 1 ? '手牌不足支付成本' : '' };
    } else if (c.key === 'disarm') {
      const tgts = others.filter((o) => o.hand.length > 0 || o.equips.length > 0);
      playable[c.id] = { card_id: c.id, playable: tgts.length > 0, target_mode: 'player_zone', targets: tgts.map((o) => o.uid), cost_discard: 0, reason: '' };
    } else if (c.key === 'moonshine') {
      const ok = me.hand.length > 1 && alivePlayers().length > 2;
      playable[c.id] = { card_id: c.id, playable: ok, target_mode: 'self', targets: [], cost_discard: 1, reason: alivePlayers().length <= 2 ? '剩 2 人無效' : '手牌不足支付成本' };
    } else if (c.key === 'whiskey') {
      const ok = alivePlayers().length > 2;
      playable[c.id] = { card_id: c.id, playable: ok, target_mode: 'self', targets: [], cost_discard: 0, reason: ok ? '' : '剩 2 人無效' };
    } else {
      playable[c.id] = { card_id: c.id, playable: true, target_mode: c.color === 'brown' ? 'none' : 'self', targets: [], cost_discard: c.cost_discard || 0, reason: '' };
    }
  }
  const ready_greens = {};
  for (const eq of me.equips) {
    if (eq.color === 'green') {
      const usable = eq.ready !== false && (eq.key !== 'canteen' || alivePlayers().length > 2);
      ready_greens[eq.id] = { card_id: eq.id, usable, target_mode: 'self', targets: [], reason: eq.ready === false ? '下回合起才能使用' : '' };
    }
  }
  g.turn_uid = MY_UID;
  g.step_seq += 1;
  g.pending = {
    kind: 'play', for_me: true, uid: MY_UID, name: me.name, timeout_sec: 90,
    playable, ready_greens,
    can_ability: !g.ability_used && (me.char?.key === 'nora' || (me.char?.key === 'lena' && me.hand.length > 0)),
    ability_kind: me.char?.key === 'nora' ? 'peek_role' : me.char?.key === 'lena' ? 'cycle_one' : null,
    ability_targets: others.filter((o) => !o.role_revealed && !o.peeked).map((o) => o.uid),
    bang_used: g.bang_used, bang_quota: 1, bang_unlimited: unlimited,
    cards_played_turn: played, max_plays_turn: maxPlays,
    hand_limit: me.hp,
  };
  room.deadline = Date.now() / 1000 + 90;
}

function beginMyTurn() {
  const g = room.game;
  if (g.winner) return;
  const me = g.players[0];
  if (!me.alive) {
    startBotTurns();
    return;
  }
  g.round += 1;
  if (g.options.exp_events) {
    g.active_event = clone(EVENTS[g.round % EVENTS.length]);
    g.event_flip_seq += 1;
    addLog(`📣 事件翻開：${g.active_event.emoji}【${g.active_event.name}】——${g.active_event.desc}`);
  }
  g.bang_used = 0;
  g.cards_played = 0;
  g.ability_used = false;
  me.smoke_active = false;
  me.equips.forEach((e) => { if (e.color === 'green') e.ready = true; });
  addLog(`── 輪到 ${me.name} 的回合（第 ${g.round} 輪）──`);
  if (g.active_event?.key === 'last_dusk') {
    if (applyDamageToMe(null, '最後的黃昏')) {
      resumeAfterResp = 'my_draw';
      push();
      return;
    }
  }
  const drawN = g.active_event?.key === 'gold_rush' ? 3 : 2;
  drawFromDeck(me, drawN);
  addLog(`${me.name} 抽了 ${drawN} 張牌。`);
  setPlayPending();
  push();
}

function startBotTurns() {
  const g = room.game;
  if (g.winner) return;
  botQueue = g.players.slice(1).filter((p) => p.alive).map((p) => p.uid);
  scheduleNextBot(650);
}

function scheduleNextBot(delay = 700) {
  clearTimeout(botTimer);
  if (room?.game?.winner) return;
  botTimer = setTimeout(runNextBot, delay);
}

function promptAttackMe(source, label, dodgesNeeded) {
  const g = room.game;
  const me = g.players[0];
  let left = dodgesNeeded;
  // 與引擎相同：真閃身總數 >= 還需要的張數才自動出，避免白白浪費
  if (me.auto_dodge && left > 0 && trueDodgeCount(me) >= left) {
    while (left > 0) {
      const idx = me.hand.findIndex((c) => c.key === 'dodge');
      if (idx < 0) break;
      const [used] = me.hand.splice(idx, 1);
      discardCard(used);
      left -= 1;
      addLog(left > 0
        ? `💨 ${me.name} 自動打出「閃身」，還需 ${left} 張。`
        : `💨 ${me.name} 自動打出「閃身」，擋下「${label}」！`);
    }
  }
  if (left <= 0) return false;
  const dodgeIds = me.hand.filter((c) => c.key === 'dodge' || c.key === 'sidestep').map((c) => c.id);
  if (dodgeIds.length === 0) {
    return applyDamageToMe(source.uid, label);
  }
  pendingAttack = { sourceUid: source.uid, label, dodgesLeft: left };
  resumeAfterResp = 'next_bot';
  g.pending = {
    kind: 'respond_dodge', for_me: true, uid: MY_UID, name: me.name, timeout_sec: 20,
    source_name: source.name, label, dodges_left: left, card_ids: dodgeIds,
    instant_greens: myInstantGreenCards(false),
  };
  g.step_seq += 1;
  room.deadline = Date.now() / 1000 + 20;
  push();
  return true;
}

function runNextBot() {
  const g = room?.game;
  if (!g || g.winner) return;
  while (botQueue.length > 0 && !playerByUid(botQueue[0])?.alive) botQueue.shift();
  if (botQueue.length === 0) {
    beginMyTurn();
    return;
  }
  const buid = botQueue.shift();
  const bot = playerByUid(buid);
  g.turn_uid = buid;
  g.step_seq += 1;
  g.pending = { kind: 'play', for_me: false, uid: buid, name: bot.name, timeout_sec: 90 };
  room.deadline = Date.now() / 1000 + 90;
  addLog(`── 輪到 ${bot.name} 的回合 ──`);

  if (g.active_event?.key === 'last_dusk') {
    applyDamageToBot(bot, null, '最後的黃昏');
    if (g.winner) { push(); return; }
    if (!bot.alive) { push(); scheduleNextBot(650); return; }
  }

  drawFromDeck(bot, g.active_event?.key === 'gold_rush' ? 3 : 2);
  // 假玩家受傷時試著喝威士忌
  if (bot.hp < bot.max_hp && alivePlayers().length > 2 && g.active_event?.key !== 'drought') {
    const wh = bot.hand.find((c) => c.key === 'whiskey');
    if (wh) {
      bot.hand = bot.hand.filter((c) => c.id !== wh.id);
      discardCard(wh);
      bot.hp = Math.min(bot.max_hp, bot.hp + 1);
      addLog(`🥃 ${bot.name} 喝了「威士忌」，回復 1 血。`);
    }
  }

  // 選擇攻擊目標：歹徒/叛徒高機率打你，副警長打歹徒或叛徒
  const aliveOthers = alivePlayers().filter((p) => p.uid !== buid);
  if (aliveOthers.length > 0) {
    const me = g.players[0];
    let target = null;
    if ((bot.role === 'outlaw' || bot.role === 'renegade') && me.alive && Math.random() < 0.72) {
      target = me;
    } else if (bot.role === 'deputy') {
      const foes = aliveOthers.filter((p) => p.role === 'outlaw' || p.role === 'renegade');
      target = foes.length ? pick(foes) : pick(aliveOthers);
    } else {
      target = pick(aliveOthers);
    }

    const attackLabel = Math.random() < 0.2 ? '掃射' : '開火';
    const dodgesNeeded = g.active_event?.key === 'ammo_shortage' ? 2 : 1;
    addLog(`${attackLabel === '掃射' ? '💥' : '🔫'} ${bot.name} 對 ${target.name} 打出「${attackLabel}」！`);

    if (target.uid === MY_UID) {
      if (promptAttackMe(bot, attackLabel, dodgesNeeded)) {
        return; // 等待玩家回應閃身或瀕死
      }
    } else {
      const hasDodge = target.hand.findIndex((c) => c.key === 'dodge');
      if (hasDodge >= 0 && dodgesNeeded === 1) {
        const [used] = target.hand.splice(hasDodge, 1);
        discardCard(used);
        addLog(`💨 ${target.name} 打出「閃身」，擋下「${attackLabel}」。`);
      } else {
        applyDamageToBot(target, bot.uid, attackLabel);
      }
    }
  }

  if (g.winner) { push(); return; }
  push();
  scheduleNextBot(750);
}

function afterResponseResume() {
  const g = room.game;
  if (g.winner) return;
  const next = resumeAfterResp;
  resumeAfterResp = null;
  pendingAttack = null;
  if (next === 'my_draw') {
    const me = g.players[0];
    if (me.alive) {
      const drawN = g.active_event?.key === 'gold_rush' ? 3 : 2;
      drawFromDeck(me, drawN);
      addLog(`${me.name} 抽了 ${drawN} 張牌。`);
      setPlayPending();
    } else {
      startBotTurns();
    }
    return;
  }
  scheduleNextBot(500);
}

function startGame() {
  clearTimeout(botTimer);
  botTimer = null;
  botQueue = [];
  resumeAfterResp = null;
  pendingAttack = null;
  const opts = room.options;
  const roles = ['sheriff', 'deputy', 'outlaw', 'outlaw', 'renegade'];
  const players = MEMBERS.map((m, i) => ({
    uid: m.uid, name: m.name, seat: i, alive: true, role: roles[i],
    role_revealed: roles[i] === 'sheriff', peeked: false, smoke_active: false,
    char: i === 0 ? null : CHARS[(i + 1) % CHARS.length],
    hp: i === 0 ? 0 : 3, max_hp: i === 0 ? 0 : 4,
    hand: [], equips: i === 2 ? [makeCard('shotgun')] : [], auto_dodge: false,
  }));
  room.status = 'playing';
  room.deadline = Date.now() / 1000 + 30;
  room.game = {
    options: clone(opts),
    is_three_player: false,
    my_target_uid: null, my_target_name: null,
    active_event: opts.exp_events ? clone(EVENTS[0]) : null,
    event_deck_count: opts.exp_events ? 12 : 0,
    event_flip_seq: opts.exp_events ? 1 : 0,
    phase: 'choose_char', step_seq: 1, round: opts.exp_events ? 2 : 1, turn_uid: MY_UID,
    deck_count: opts.exp_frontier ? 78 : 54, discard_count: 0, discard_top: null,
    players, my_choices: [CHARS[3], CHARS[0]], bang_used: 0, cards_played: 0, ability_used: false,
    logs: ['牌局開始（Mock 模式），你是警長，請選擇角色。結束出牌後假玩家會自動行動並攻擊你！'],
    pending: { kind: 'choose_char', for_me: true, waiting_uids: [MY_UID], timeout_sec: 30, choices: [CHARS[3], CHARS[0]] },
    winner: null, winner_name: null, winner_uids: [],
  };
}

function buildView() {
  if (!room) {
    return { exists: false, status: 'none', logged_in: true, my_uid: MY_UID, host: null, members: [],
      options: { exp_frontier: URL_EXP, exp_events: URL_EXP },
      joined: false, is_host: false, can_start: false, min_players: 4, max_players: 7, deadline: null, game: null };
  }
  const opts = room.options;
  const g = room.game;
  if (!g) {
    return { exists: true, status: 'lobby', logged_in: true, my_uid: MY_UID, host: MY_UID,
      members: clone(room.members), options: clone(opts),
      joined: true, is_host: true, can_start: true, min_players: opts.exp_frontier ? 3 : 4, max_players: opts.exp_frontier ? 8 : 7, deadline: null, game: null };
  }
  const me = g.players[0];
  const inDying = g.pending?.kind === 'dying' && g.pending.for_me;
  return {
    exists: true, status: room.status, logged_in: true, my_uid: MY_UID, host: MY_UID,
    members: clone(room.members), options: clone(opts),
    joined: true, is_host: true, can_start: false, min_players: opts.exp_frontier ? 3 : 4, max_players: opts.exp_frontier ? 8 : 7,
    deadline: room.deadline,
    game: {
      options: clone(opts),
      is_three_player: false, my_target_uid: null, my_target_name: null,
      active_event: clone(g.active_event), event_deck_count: g.event_deck_count, event_flip_seq: g.event_flip_seq,
      phase: g.phase, step_seq: g.step_seq, round: g.round, turn_uid: g.turn_uid,
      deck_count: g.deck_count, discard_count: g.discard_count, discard_top: clone(g.discard_top), last_play: clone(g.last_play || null),
      players: g.players.map((p) => {
        const showRole = p.role_revealed || p.uid === MY_UID || p.peeked || g.phase === 'gameover';
        return {
          uid: p.uid, name: p.name, seat: p.seat, alive: p.alive, hp: p.hp, max_hp: p.max_hp,
          role: showRole ? p.role : null,
          role_name: showRole ? ROLE_NAME[p.role] : null,
          role_emoji: showRole ? ROLE_EMOJI[p.role] : null,
          role_revealed: p.role_revealed, peeked: !!p.peeked, smoke_active: !!p.smoke_active,
          char: clone(p.char), hand_count: p.hand.length, equips: clone(p.equips),
          distance: p.alive && me.alive && p.uid !== MY_UID ? dist(MY_UID, p.uid) : null,
          range: p.alive ? 2 : 0, is_turn: g.phase === 'playing' && g.turn_uid === p.uid, is_me: p.uid === MY_UID,
        };
      }),
      my_hand: clone(me.hand),
      my_instant_greens: myInstantGreenIds(inDying),
      my_role: me.role, my_role_name: ROLE_NAME[me.role], my_role_desc: ROLE_DESC[me.role],
      auto_dodge: me.auto_dodge, alive_count: alivePlayers().length, pending: clone(g.pending), logs: clone(g.logs),
      winner: g.winner, winner_name: g.winner_name, winner_uids: clone(g.winner_uids),
    },
  };
}

export function setMockFrontierPush(fn) { onPush = fn; }

export async function mockFrontier(op, args = {}) {
  if (!room) initLobby();
  if (op === 'state') return buildView();
  if (op === 'set_options') {
    if ('exp_frontier' in args) room.options.exp_frontier = !!args.exp_frontier;
    if ('exp_events' in args) room.options.exp_events = !!args.exp_events;
    return buildView();
  }
  if (op === 'disband' || op === 'add_bot' || op === 'remove_bot') { initLobby(room.options); return buildView(); }
  if (op === 'lobby' || op === 'create' || op === 'join') { initLobby(room.options); return buildView(); }
  if (op === 'start' || op === 'rematch') { startGame(); return buildView(); }
  if (op === 'auto_dodge') { if (room.game) room.game.players[0].auto_dodge = !!args.enabled; return buildView(); }
  if (op === 'act') {
    const g = room.game;
    const me = g.players[0];
    const act = args.action || {};

    // 隨時可用的綠色牌：水壺 / 煙霧彈
    if (act.action === 'use_green') {
      const eq = me.equips.find((e) => e.id === act.card_id);
      if (!eq || eq.color !== 'green' || eq.ready === false) throw new Error('這張綠色裝備目前不能發動');
      if (eq.key === 'canteen') {
        if (g.active_event?.key === 'drought') throw new Error('乾旱期間「水壺」無效');
        if (alivePlayers().length <= 2) throw new Error('剩 2 人時「水壺」無效');
        me.equips = me.equips.filter((e) => e.id !== eq.id);
        discardCard(eq);
        if (g.pending?.kind === 'dying' && g.pending.for_me) {
          me.hp += 1;
          addLog(`🫗 你瀕死飲用「水壺」，血量回到 ${me.hp}/${me.max_hp}。`);
          if (me.hp >= 1) {
            addLog('✨ 你挺過鬼門關！');
            afterResponseResume();
          } else {
            g.pending.needed = 1 - me.hp;
            g.pending.instant_greens = myInstantGreenCards(true);
            g.step_seq += 1;
          }
        } else {
          me.hp = Math.min(me.max_hp, me.hp + 1);
          addLog(`🫗 你使用「水壺」，回復至 ${me.hp}/${me.max_hp}。`);
          if (g.pending?.kind === 'play' && g.pending.for_me) setPlayPending();
        }
        return buildView();
      }
      if (eq.key === 'smoke_bomb') {
        if (g.pending?.kind === 'dying' && g.pending.for_me) throw new Error('瀕死時請先自救');
        me.equips = me.equips.filter((e) => e.id !== eq.id);
        discardCard(eq);
        me.smoke_active = true;
        addLog('💨 你丟出「煙霧彈」，別人看你距離 +2！');
        if (g.pending?.kind === 'play' && g.pending.for_me) setPlayPending();
        return buildView();
      }
      if (g.pending?.kind === 'play' && g.pending.for_me) {
        me.equips = me.equips.filter((e) => e.id !== eq.id);
        discardCard(eq);
        if (eq.key === 'pigeon') { drawFromDeck(me, 2); addLog('🕊️ 放出信鴿，抽 2 張！'); }
        else addLog(`${eq.emoji} 發動了「${eq.name}」。`);
        setPlayPending();
        return buildView();
      }
      throw new Error('現在不是使用這張裝備的時機');
    }

    if (g.pending?.kind === 'choose_char') {
      const ch = g.my_choices.find((c) => c.key === act.char) || g.my_choices[0];
      me.char = ch; me.hp = ch.hp + 1; me.max_hp = me.hp;
      me.hand = g.options.exp_frontier
        ? [makeCard('bang'), makeCard('dodge'), makeCard('snipe'), makeCard('whiskey'), makeCard('canteen'), makeCard('barrage')]
        : [makeCard('bang'), makeCard('dodge'), makeCard('whiskey'), makeCard('mailbag'), makeCard('barrage')];
      if (g.options.exp_frontier) me.equips = [makeCard('pigeon', true), makeCard('canteen', true), makeCard('smoke_bomb', false)];
      g.players.slice(1).forEach((p) => { p.hand = [makeCard(), makeCard(), makeCard()]; });
      g.phase = 'playing';
      addLog(`你選擇了【${ch.full_name}】（${me.hp} 血）。`);
      setPlayPending();
      return buildView();
    }

    if (g.pending?.kind === 'respond_dodge' && g.pending.for_me) {
      if (act.action === 'take_hit') {
        const atk = pendingAttack;
        pendingAttack = null;
        if (!atk) { afterResponseResume(); return buildView(); }   // 攻擊上下文已被瀕死流程清掉
        if (applyDamageToMe(atk.sourceUid, atk.label)) {
          return buildView();
        }
        afterResponseResume();
        return buildView();
      }
      if (act.action === 'dodge') {
        if (!pendingAttack) { afterResponseResume(); return buildView(); }
        const c = me.hand.find((x) => x.id === act.card_id);
        if (!c) throw new Error('手牌沒有這張牌');
        me.hand = me.hand.filter((x) => x.id !== c.id);
        discardCard(c);
        if (c.key === 'sidestep') { drawFromDeck(me, 1); addLog('🤸 你打出「側翻」閃避並抽 1 張！'); }
        else addLog('💨 你打出「閃身」！');
        pendingAttack.dodgesLeft -= 1;
        if (pendingAttack.dodgesLeft <= 0) {
          addLog(`擋下了「${pendingAttack.label}」！`);
          afterResponseResume();
        } else {
          const leftIds = me.hand.filter((x) => x.key === 'dodge' || x.key === 'sidestep').map((x) => x.id);
          if (!leftIds.length) {
            const atk = pendingAttack;
            pendingAttack = null;
            if (applyDamageToMe(atk.sourceUid, atk.label)) return buildView();
            afterResponseResume();
          } else {
            g.pending.dodges_left = pendingAttack.dodgesLeft;
            g.pending.card_ids = leftIds;
            g.step_seq += 1;
          }
        }
        return buildView();
      }
    }

    if (g.pending?.kind === 'dying' && g.pending.for_me) {
      if (act.action === 'give_up') {
        killPlayer(me, g.pending.source_uid);
        if (!g.winner) afterResponseResume();
        return buildView();
      }
      if (act.action === 'whiskey') {
        const wh = me.hand.find((c) => c.id === act.card_id && c.key === 'whiskey');
        if (!wh) throw new Error('沒有威士忌');
        me.hand = me.hand.filter((c) => c.id !== wh.id);
        discardCard(wh);
        me.hp += 1;
        addLog(`🥃 你瀕死喝下「威士忌」，血量回到 ${me.hp}/${me.max_hp}。`);
        if (me.hp >= 1) {
          addLog('✨ 你挺過鬼門關！');
          afterResponseResume();
        } else {
          g.pending.needed = 1 - me.hp;
          g.pending.card_ids = me.hand.filter((c) => c.key === 'whiskey').map((c) => c.id);
          g.step_seq += 1;
        }
        return buildView();
      }
    }

    if (g.pending?.kind === 'discard' && g.pending.for_me && act.action === 'discard') {
      const c = me.hand.find((x) => x.id === act.card_id);
      if (!c) throw new Error('手牌沒有這張牌');
      me.hand = me.hand.filter((x) => x.id !== c.id);
      discardCard(c);
      addLog(`你棄掉「${c.name}」。`);
      const need = me.hand.length - me.hp;
      if (need > 0) {
        g.pending.need = need;
        g.step_seq += 1;
      } else {
        g.step_seq += 1;
        g.pending = { kind: 'play', for_me: false, uid: g.players[1].uid, name: '等待中', timeout_sec: 90 };
        startBotTurns();
      }
      return buildView();
    }

    if (act.action === 'end_play') {
      const need = me.hand.length - me.hp;
      if (need > 0) {
        g.step_seq += 1;
        g.pending = { kind: 'discard', for_me: true, uid: MY_UID, name: me.name, timeout_sec: 20, need };
        room.deadline = Date.now() / 1000 + 20;
        return buildView();
      }
      g.step_seq += 1;
      g.pending = { kind: 'play', for_me: false, uid: MY_UID, name: '假玩家行動中', timeout_sec: 90 };
      startBotTurns();
      return buildView();
    }

    if (act.action === 'ability' && g.pending?.kind === 'play' && g.pending.for_me) {
      if (act.target) {
        const t = playerByUid(act.target);
        if (t) { t.peeked = true; g.ability_used = true; addLog(`🕵️ 你暗中調查了 ${t.name} 的身分！`); }
      } else if (act.card_id) {
        me.hand = me.hand.filter((x) => x.id !== act.card_id);
        drawFromDeck(me, 1);
        g.ability_used = true;
        addLog('🎲 你棄 1 抽 1。');
      }
      setPlayPending();
      return buildView();
    }

    if (act.action === 'play_card' && g.pending?.kind === 'play' && g.pending.for_me) {
      const c = me.hand.find((x) => x.id === act.card_id);
      if (!c) throw new Error('手牌沒有這張牌');
      me.hand = me.hand.filter((x) => x.id !== c.id && x.id !== act.cost_card_id);
      discardCard(c);
      g.cards_played = (g.cards_played || 0) + 1;

      if (c.color === 'green') { me.equips.push({ ...c, ready: false }); addLog(`${c.emoji} 放置綠色裝備「${c.name}」。`); }
      else if (c.color === 'blue') { me.equips.push(c); addLog(`${c.emoji} 裝備「${c.name}」。`); }
      else if (c.key === 'mailbag' || c.key === 'stagecoach') {
        const n = c.key === 'stagecoach' ? 3 : 2;
        drawFromDeck(me, n);
        addLog(`${c.emoji} 打出「${c.name}」，抽 ${n} 張！`);
      } else if (c.key === 'whiskey' || c.key === 'moonshine') {
        const heal = c.key === 'moonshine' ? 2 : 1;
        me.hp = Math.min(me.max_hp, me.hp + heal);
        addLog(`${c.emoji} 喝了「${c.name}」，回復 ${heal} 血。`);
      } else if (c.key === 'campfire') {
        alivePlayers().forEach((p) => { p.hp = Math.min(p.max_hp, p.hp + 1); });
        addLog('🔥 點燃「營火」，所有活人各回 1 血。');
      } else if (c.key === 'disarm') {
        const t = playerByUid(act.target);
        if (t && act.target_zone === 'equip' && act.target_equip_id) {
          t.equips = t.equips.filter((e) => e.id !== act.target_equip_id);
          addLog(`🧲 繳械棄掉 ${t.name} 的裝備。`);
        } else if (t && t.hand.length > 0) {
          t.hand.pop();
          addLog(`🧲 繳械棄掉 ${t.name} 的 1 張手牌。`);
        }
      } else if (c.key === 'barrage') {
        addLog('💥 你打出「掃射」！其他所有玩家各吃一發。');
        for (const t of alivePlayers().filter((p) => p.uid !== MY_UID)) {
          const di = t.hand.findIndex((x) => x.key === 'dodge');
          if (di >= 0) {
            const [used] = t.hand.splice(di, 1);
            discardCard(used);
            addLog(`💨 ${t.name} 打出「閃身」擋下掃射。`);
          } else {
            applyDamageToBot(t, MY_UID, '掃射');
            if (g.winner) return buildView();
          }
        }
      } else if (c.key === 'bang' || c.key === 'punch' || c.key === 'snipe') {
        const t = playerByUid(act.target);
        if (c.key === 'bang') g.bang_used += 1;
        if (t) {
          addLog(`${c.emoji} 對 ${t.name} 打出「${c.name}」！`);
          applyDamageToBot(t, MY_UID, c.name);
        }
      } else {
        addLog(`${c.emoji} 打出「${c.name}」。`);
      }

      if (!g.winner) setPlayPending();
      return buildView();
    }
  }
  return buildView();
}
