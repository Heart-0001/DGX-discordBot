// 「荒野槍聲」(frontier) 前端面板（支援基本版 + 邊城擴充 + 事件牌堆 + 插圖框架）。
// 協定見 tools/FRONTIER_PROTOCOL.md；透過 live.js 的 sendFrontier / onFrontier 收發。
// ?mode=frontier&mock=1（可加 &exp=1）時改走 frontier_mock.js。

import { clock, sendFrontier, onFrontier } from './live.js';
import { brief, homeButton, hostOf, listHtml, tracker } from './rooms.js';
import { openRules } from './board_rules.js';
import { mockFrontier, setMockFrontierPush } from './frontier_mock.js';
import { isMobile, lockPortrait } from './phone.js';
import { bellHtml, turn } from './turn_alert.js';
import { attachEmote, closeEmote, emoteBtnHtml, setMyUid, syncEmote } from './emote.js';
import { isBad, picBack, picFailed } from './pic.js';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const isRedSuit = (suit) => suit === '♥' || suit === '♦';

// ── 插圖路徑對照表（同源相對路徑，符合 Activity CSP；缺圖自動退回 emoji） ──
const ART = {
  logo: 'frontier_art/logo.webp',
  back: 'frontier_art/back.webp',
  table_bg: 'frontier_art/table_bg.webp',
  cards: {
    // 基本版 22 張
    bang: 'frontier_art/card_bang.webp',
    dodge: 'frontier_art/card_dodge.webp',
    whiskey: 'frontier_art/card_whiskey.webp',
    campfire: 'frontier_art/card_campfire.webp',
    stagecoach: 'frontier_art/card_stagecoach.webp',
    mailbag: 'frontier_art/card_mailbag.webp',
    market: 'frontier_art/card_market.webp',
    pilfer: 'frontier_art/card_pilfer.webp',
    disarm: 'frontier_art/card_disarm.webp',
    barrage: 'frontier_art/card_barrage.webp',
    raid: 'frontier_art/card_raid.webp',
    duel: 'frontier_art/card_duel.webp',
    cover: 'frontier_art/card_cover.webp',
    scope: 'frontier_art/card_scope.webp',
    mustang: 'frontier_art/card_mustang.webp',
    jail: 'frontier_art/card_jail.webp',
    keg: 'frontier_art/card_keg.webp',
    repeater: 'frontier_art/card_repeater.webp',
    revolver: 'frontier_art/card_revolver.webp',
    shotgun: 'frontier_art/card_shotgun.webp',
    carbine: 'frontier_art/card_carbine.webp',
    rifle: 'frontier_art/card_rifle.webp',
    // 邊城擴充 16 種新牌
    punch: 'frontier_art/card_punch.webp',
    sidestep: 'frontier_art/card_sidestep.webp',
    snipe: 'frontier_art/card_snipe.webp',
    moonshine: 'frontier_art/card_moonshine.webp',
    heist: 'frontier_art/card_heist.webp',
    brawl: 'frontier_art/card_brawl.webp',
    spare_mag: 'frontier_art/card_spare_mag.webp',
    boot_knife: 'frontier_art/card_boot_knife.webp',
    iron_plate: 'frontier_art/card_iron_plate.webp',
    canteen: 'frontier_art/card_canteen.webp',
    pigeon: 'frontier_art/card_pigeon.webp',
    horseshoe: 'frontier_art/card_horseshoe.webp',
    lasso: 'frontier_art/card_lasso.webp',
    smoke_bomb: 'frontier_art/card_smoke_bomb.webp',
    cellar: 'frontier_art/card_cellar.webp',
    bipod: 'frontier_art/card_bipod.webp',
  },
  chars: {
    // 基本版 16 名角色
    grant: 'frontier_art/char_grant.webp',
    lena: 'frontier_art/char_lena.webp',
    duke: 'frontier_art/char_duke.webp',
    martha: 'frontier_art/char_martha.webp',
    joe: 'frontier_art/char_joe.webp',
    daisy: 'frontier_art/char_daisy.webp',
    bruno: 'frontier_art/char_bruno.webp',
    ann: 'frontier_art/char_ann.webp',
    vera: 'frontier_art/char_vera.webp',
    howard: 'frontier_art/char_howard.webp',
    monte: 'frontier_art/char_monte.webp',
    elise: 'frontier_art/char_elise.webp',
    taka: 'frontier_art/char_taka.webp',
    lulu: 'frontier_art/char_lulu.webp',
    rex: 'frontier_art/char_rex.webp',
    owen: 'frontier_art/char_owen.webp',
    // 邊城擴充 8 名新角色
    carlos: 'frontier_art/char_carlos.webp',
    grace: 'frontier_art/char_grace.webp',
    oba: 'frontier_art/char_oba.webp',
    nora: 'frontier_art/char_nora.webp',
    fitz: 'frontier_art/char_fitz.webp',
    hank: 'frontier_art/char_hank.webp',
    mira: 'frontier_art/char_mira.webp',
    todd: 'frontier_art/char_todd.webp',
  },
  roles: {
    sheriff: 'frontier_art/role_sheriff.webp',
    deputy: 'frontier_art/role_deputy.webp',
    outlaw: 'frontier_art/role_outlaw.webp',
    renegade: 'frontier_art/role_renegade.webp',
  },
  events: {
    sandstorm: 'frontier_art/event_sandstorm.webp',
    gold_rush: 'frontier_art/event_gold_rush.webp',
    drought: 'frontier_art/event_drought.webp',
    curfew: 'frontier_art/event_curfew.webp',
    fiesta: 'frontier_art/event_fiesta.webp',
    truce: 'frontier_art/event_truce.webp',
    railroad: 'frontier_art/event_railroad.webp',
    carnival: 'frontier_art/event_carnival.webp',
    bounty: 'frontier_art/event_bounty.webp',
    night_raid: 'frontier_art/event_night_raid.webp',
    supply_wagon: 'frontier_art/event_supply_wagon.webp',
    fog: 'frontier_art/event_fog.webp',
    headwind: 'frontier_art/event_headwind.webp',
    ammo_shortage: 'frontier_art/event_ammo_shortage.webp',
    heatwave: 'frontier_art/event_heatwave.webp',
    calm_day: 'frontier_art/event_calm_day.webp',
    last_dusk: 'frontier_art/event_last_dusk.webp',
  },
};

// 載入失敗的圖先退回 emoji，pic.js 會在背景重抓、抓到了再補回來
const artImg = (src) => `<img src="${esc(src)}" alt="" loading="lazy" decoding="async" data-art-src="${esc(src)}">`;
const artBack = picBack('fr-art-missing', artImg);

const ROLE_EMOJI_MAP = { sheriff: '⭐', deputy: '🛡️', outlaw: '💀', renegade: '🎭' };

function artHtml(src, fallbackEmoji = '', cls = '') {
  const hasFb = fallbackEmoji !== '' && fallbackEmoji != null;
  const fb = hasFb ? `<span class="fr-art-fb">${esc(fallbackEmoji)}</span>` : '';
  if (!src || isBad(src)) {
    return hasFb ? `<span class="fr-art-box ${cls} fr-art-missing" data-pic="${esc(src || '')}">${fb}</span>` : '';
  }
  return `<span class="fr-art-box ${cls}">${artImg(src)}${fb}</span>`;
}

let panel = null;
let fab = null;
let state = null;               // 畫面上的那一桌(= T.view)
const T = tracker();            // 在看哪一桌、坐哪一桌(rooms.js)
let mockMode = false;
let busy = false;
let selectedCardId = null;     // 準備打出的手牌 id
let zoomCardId = null;         // 放大檢視中的手牌 id（再點一次縮回）
let selectedGreenId = null;    // 準備主動發動的綠色裝備 id
let abilityMode = null;        // null | 'cycle_one' | 'peek_role'
let zoneModal = null;          // {card, target, isLasso}
let costModal = null;          // {card, target, baseAction} 💰 牌選成本手牌彈窗
let joePickState = null;       // {keepId, rest}
let miraPickState = null;      // {top: [], bottom: []}
let owenPickState = null;      // {cardId}
let lastEventSeq = 0;
let eventFlash = false;
let lastPlaySeen = null;
let lastJudgeSeen = null;
let market = null;             // {cards:[card], taken:{id:{uid,name}}, picker:{uid,name}, until} 市集挑牌追蹤
const PLAYER_COLORS = ['#ff8a5c', '#5ab4ff', '#7cf0a0', '#ffd65a', '#d38cff', '#ff6fa8', '#5ee6e0', '#c8e66b'];
let trailShow = null;          // {from, tos, kind, label, until} 出牌軌跡 3 秒
const TRAIL_KIND = {
  bang: 'atk', punch: 'atk', snipe: 'atk', boot_knife: 'atk',
  duel: 'duel',
  pilfer: 'take', disarm: 'take', heist: 'take', lasso: 'take',
  jail: 'jail',
  barrage: 'area', raid: 'area', brawl: 'area',
  whiskey: 'help', moonshine: 'help', canteen: 'help', campfire: 'help',
};
let judgeShow = null;          // {j, until} 判定結果顯示 5 秒
let lastPlayFresh = false;
let tipUid = null;               // 手機：正在看誰的角色說明
let logsOpen = typeof window !== 'undefined' ? window.innerWidth > 680 : true;
let errText = '';
let errTimer = null;
let tickTimer = null;
let lastRenderMode = 'none';
let wsDisconnected = false;
let pendingLock = null;        // {seq, key}
let submittedSeq = null;
const submittedKeys = new Set();

function actKey(action = {}) {
  const name = action.action || '';
  if (['end_play', 'dodge', 'take_hit', 'give_up', 'discard_bang', 'choose_char'].includes(name)) return name;
  if (['play_card', 'use_green', 'whiskey', 'discard'].includes(name)) return `${name}:${action.card_id ?? ''}`;
  return JSON.stringify(action);
}

function isMustRespondPending() {
  return !!(state?.game?.pending?.for_me && state.game.pending.kind !== 'play');
}

function updateConnBadge() {
  const el = $('fr-conn');
  if (!el) return;
  el.hidden = mockMode || !wsDisconnected;
}

function setActLocked(locked) {
  if (panel) panel.classList.toggle('fr-act-locked', !!locked);
}

function callApi(op, args = {}) {
  return mockMode ? mockFrontier(op, args) : sendFrontier(op, { room: T.at, ...args });
}

function showErr(msg) {
  errText = msg || '';
  const el = $('fr-err');
  if (el) { el.textContent = errText; el.hidden = !errText; }
  clearTimeout(errTimer);
  if (errText) errTimer = setTimeout(() => { errText = ''; if ($('fr-err')) $('fr-err').hidden = true; }, 3500);
}

const MOVES = new Set(['new', 'join', 'leave', 'disband']);        // 做完會換到另一桌
async function run(op, args = {}) {
  let lockSeq = null;
  let lockKey = null;
  if (op === 'act') {
    lockSeq = state?.game?.step_seq ?? null;
    lockKey = actKey(args?.action || {});
    if (pendingLock && pendingLock.seq === lockSeq) return;
    if (lockSeq !== null && submittedSeq === lockSeq && submittedKeys.has(lockKey)) return;
    pendingLock = { seq: lockSeq, key: lockKey };
    if (lockSeq !== null) {
      if (submittedSeq !== lockSeq) {
        submittedKeys.clear();
        submittedSeq = lockSeq;
      }
      submittedKeys.add(lockKey);
    }
    setActLocked(true);
  } else if (busy) {
    return;
  }
  busy = true;
  try {
    const view = await callApi(op, args);
    applyState(view, MOVES.has(op));
    if (op === 'act' && args?.action?.action === 'use_green' && pendingLock?.seq === lockSeq) {
      pendingLock = null;
      setActLocked(false);
    }
  } catch (e) {
    if (op === 'act') {
      pendingLock = null;
      if (lockKey !== null && submittedSeq === lockSeq) submittedKeys.delete(lockKey);
      setActLocked(false);
    }
    showErr(e?.message || '操作失敗');
  } finally {
    busy = false;
  }
}

/** 換到第 no 桌(0 = 房間列表) */
function go(no) {
  T.at = no;
  callApi('watch').then(applyState).catch((e) => showErr(e?.message || '操作失敗'));
}

function applyState(next, moved = false) {
  if (!next) return;
  if (mockMode) { const no = next.exists ? 1 : 0; next = { ...next, room: no, my_room: no, rooms: no ? [{ no }] : [] }; }
  const was = state?.room;
  T.take(next, moved === true);
  state = T.view;
  if (state.my_uid) setMyUid(state.my_uid);
  if (was !== state.room) {      // 換桌：之前那桌的動畫、選到一半的牌都不算
    lastPlaySeen = lastJudgeSeen = submittedSeq = null;
    market = judgeShow = trailShow = joePickState = miraPickState = owenPickState = zoneModal = costModal = null;
    selectedCardId = selectedGreenId = zoomCardId = abilityMode = null;
    lastEventSeq = state.game?.event_flip_seq || 0;
    lastRenderMode = 'none';
  }
  const g = state.game;
  const nextSeq = g?.step_seq ?? null;
  if (nextSeq !== submittedSeq || state.status !== 'playing' || !g?.pending?.for_me) {
    pendingLock = null;
    submittedSeq = nextSeq;
    submittedKeys.clear();
    setActLocked(false);
  }
  if (!g || g.pending?.kind !== 'play' || !g.pending.for_me) {
    selectedCardId = null;
    selectedGreenId = null;
    abilityMode = null;
    zoneModal = null;
    costModal = null;
  } else {
    if (selectedCardId && !g.my_hand.some((c) => c.id === selectedCardId)) {
      selectedCardId = null;
      zoneModal = null;
      costModal = null;
    }
    const me = g.players.find((p) => p.is_me);
    if (selectedGreenId && (!me || !me.equips.some((e) => e.id === selectedGreenId))) {
      selectedGreenId = null;
    }
  }
  if (g?.pending?.kind !== 'joe_pick') joePickState = null;
  if (g?.pending?.kind !== 'owen_give') owenPickState = null;
  if (g?.pending?.kind !== 'mira_scry') miraPickState = null;
  // 市集：記錄每張牌被誰拿走(公開資訊)
  if (g?.pending?.kind === 'market_pick' && g.pending.pool) {
    const pool = g.pending.pool;
    const ids = new Set(pool.map((c) => c.id));
    if (!market || market.done || !pool.every((c) => market.cards.some((m) => m.id === c.id))) {
      market = { cards: pool.slice(), taken: {}, picker: null, until: 0, done: false };
    }
    for (const c of market.cards) {
      if (!ids.has(c.id) && !market.taken[c.id] && market.picker) market.taken[c.id] = market.picker;
    }
    market.picker = { uid: g.pending.uid, name: g.pending.name };
  } else if (market && !market.done) {
    // 市集結束：最後一位拿走的那張 + 剩下的進棄牌堆
    const left = market.cards.filter((c) => !market.taken[c.id]);
    if (left.length && market.picker) market.taken[left[0].id] = market.picker;
    for (const c of left.slice(1)) market.taken[c.id] = { uid: null, name: '棄牌堆' };
    market.done = true;
    market.until = Date.now() + 5000;
    setTimeout(() => { if (market && market.done && Date.now() >= market.until - 50) { market = null; render(); } }, 5050);
  }
  if (g?.last_judge && g.last_judge.seq !== lastJudgeSeen) {
    if (lastJudgeSeen !== null) {
      judgeShow = { j: g.last_judge, until: Date.now() + 5000 };
      setTimeout(() => { if (judgeShow && Date.now() >= judgeShow.until - 50) { judgeShow = null; render(); } }, 5050);
    }
    lastJudgeSeen = g.last_judge.seq;
  } else if (g && !g.last_judge && lastJudgeSeen === null) {
    lastJudgeSeen = 0;
  }
  if (g?.last_play && g.last_play.seq !== lastPlaySeen) {
    if (lastPlaySeen !== null) {
      const lp = g.last_play;
      const key = lp.card?.key;
      let kind = TRAIL_KIND[key];
      let tos = [];
      if (kind === 'area') {
        tos = g.players.filter((p) => p.alive && p.uid !== lp.by_uid).map((p) => p.uid);
      } else if (lp.target_uid) {
        tos = [lp.target_uid];
        kind = kind || 'other';
      }
      if (tos.length) {
        // 拿牌 / 拆牌：從紀錄找出拿走什麼、去了哪
        let ret = null;
        if (kind === 'take' && tos.length === 1) {
          const toDiscard = key === 'disarm';
          const line = (g.logs || []).slice(-8).reverse().find((l) => l.includes(lp.card.name) && l.includes(lp.by_name)) || '';
          const m = line.match(/的 (.+?)[。！]?$/);
          const what = m ? m[1] : (line.includes('手牌') ? '1 張手牌' : '1 張牌');
          ret = { toDiscard, text: toDiscard ? `棄掉 ${lp.target_name} 的 ${what} → 棄牌堆` : `拿走 ${lp.target_name} 的 ${what} → ${lp.by_name} 的手牌` };
        }
        trailShow = { from: lp.by_uid, tos, kind, ret, label: `${lp.card.emoji || ''} ${lp.card.name}`, until: Date.now() + (ret ? 4000 : 3000), fresh: true };
        setTimeout(() => { if (trailShow && Date.now() >= trailShow.until - 50) { trailShow = null; placeTrail(); } }, ret ? 4050 : 3050);
      }
    }
    lastPlayFresh = lastPlaySeen !== null;
    lastPlaySeen = g.last_play.seq;
    setTimeout(() => { lastPlayFresh = false; }, 700);
  }
  if (g && g.event_flip_seq && g.event_flip_seq !== lastEventSeq) {
    lastEventSeq = g.event_flip_seq;
    eventFlash = true;
    setTimeout(() => { eventFlash = false; const ev = document.querySelector('.fr-event-bar'); if (ev) ev.classList.remove('fr-ev-flash'); }, 1800);
  }
  updateFabBadge();
  if (panel && !panel.hidden) render();
}

const secsTo = (deadline) => deadline - Date.now() / 1000 - clock.skew;
const myTurn = () => T.seat?.status === 'playing' && !!T.seat.game?.pending?.for_me && !T.seat.auto;
function updateFabBadge() {
  if (!fab) return;
  const mine = myTurn(), seat = T.seat;
  fab.classList.toggle('fr-fab-ping', mine);
  turn('frontier', { mine, left: seat?.deadline ? secsTo(seat.deadline) : undefined, shown: !panel.hidden && seat?.room === state?.room });
}

function build() {
  if (panel) return;
  fab = document.createElement('button');
  fab.id = 'fr-fab';
  fab.className = 'fr-fab';
  fab.title = '桌遊：霧港議會、暮影王庭、荒野槍聲';
  fab.innerHTML = '🤠 桌遊';
  document.body.appendChild(fab);

  panel = document.createElement('section');
  panel.id = 'fr-panel';
  panel.className = 'fr-panel';
  panel.hidden = true;
  panel.innerHTML = `
    <div class="fr-bg-layer" aria-hidden="true">${artHtml(ART.table_bg, '', 'fr-bg-img')}</div>
    <header class="fr-head">
      <button id="fr-back" class="fr-btn fr-sm" hidden>‹<span>&nbsp;房間</span></button>
      <div class="fr-title">${artHtml(ART.logo, '🤠', 'fr-tlogo')}<b>荒野槍聲</b><span id="fr-sub" class="fr-sub"></span></div>
      <div id="fr-say" class="fr-say" role="status" aria-live="polite"></div>
      <div class="fr-head-r">
        <span id="fr-conn" class="fr-conn" role="status" aria-live="polite" hidden>⚠️ 連線中斷，重新連線中…</span>
        <span id="fr-timer" class="fr-timer" hidden></span>
        <button id="fr-home" class="fr-btn fr-sm fr-gold" hidden></button>
        <label id="fr-auto-wrap" class="fr-auto" hidden title="開啟後，被開火或掃射時手上有「閃身」會自動打出">
          <input type="checkbox" id="fr-auto-cb"><span>自動閃身</span>
        </label>
        <button id="fr-disband" class="fr-btn fr-sm fr-disband" hidden title="解散牌桌（所有人回到未開房）">解散</button>
        <button id="fr-auto-play" class="fr-btn fr-sm fr-auto-btn" type="button" aria-pressed="false" title="電腦代打" aria-label="電腦代打" hidden>🤖<span>&nbsp;代打</span></button>
        ${emoteBtnHtml('fr-btn fr-sm')}
        ${bellHtml('fr-btn fr-sm')}
        <button id="fr-rules-btn" class="fr-btn fr-sm" title="完整規則" aria-label="完整規則">📖<span>&nbsp;規則</span></button>
        <button id="fr-close" class="fr-hbtn" title="關閉" aria-label="關閉荒野槍聲">✕</button>
      </div>
    </header>
    <div id="fr-err" class="fr-err" hidden></div>
    <div id="fr-body" class="fr-body"></div>
    <div id="fr-overlay" class="fr-overlay" hidden></div>
  `;
  document.body.appendChild(panel);
  // 視窗大小變了、或從小視窗回來：放大的手牌和子彈軌跡的位置是程式算的，要重新對
  new ResizeObserver(() => {
    if (!panel.clientWidth) return;
    document.getElementById('fr-trail')?.remove();
    placeZoom();
    placeTrail();
  }).observe(panel);

  // CSP 相容：不用 inline onerror，以 capture 監聽圖片載入失敗自動退回 emoji
  panel.addEventListener('error', (ev) => {
    const img = ev.target;
    if (!img || img.tagName !== 'IMG') return;
    const src = img.dataset.artSrc, box = img.closest('.fr-art-box');
    if (!src || !box) return;
    box.classList.add('fr-art-missing'); box.dataset.pic = src; picFailed(src, artBack);
  }, true);

  fab.onclick = () => (panel.hidden ? open() : close());
  $('fr-close').onclick = close;
  $('fr-back').onclick = () => { if (state?.room) go(0); else { fab.onclick(); close(); } };      // 房間 → 房間列表 → 桌遊選單
  $('fr-rules-btn').onclick = () => openRules('frontier');
  panel.addEventListener('click', (ev) => { if (ev.target.closest('[data-rules]')) openRules('frontier'); });
  $('fr-disband').onclick = () => {
    const b = $('fr-disband');
    if (b.dataset.arm === '1') {
      b.dataset.arm = ''; b.textContent = '解散';
      run('disband');
    } else {
      b.dataset.arm = '1'; b.textContent = '確定解散？';
      setTimeout(() => { if (b.dataset.arm === '1') { b.dataset.arm = ''; b.textContent = '解散'; } }, 3000);
    }
  };
  $('fr-auto-cb').onchange = (e) => { run('auto_dodge', { enabled: !!e.target.checked }); };
  $('fr-auto-play').onclick = () => { run('auto', { on: !state?.auto }); };
  attachEmote(panel, {
    getCtx: () => ({
      visible: !panel.hidden && !mockMode,
      game: 'frontier',
      room: state?.room || 0,
      myUid: state?.my_uid || null,
      loggedIn: !!state?.logged_in,
    }),
    send: (room, to, emoji) => { sendFrontier('emote', { room, to, emoji }).catch(() => {}); },
  });
  panel.addEventListener('click', onPanelClick);
  panel.addEventListener('change', onPanelChange);
  document.addEventListener('keydown', onKeyDown);
  updateConnBadge();
}

function open() {
  panel.hidden = false;
  lockPortrait('frontier', true);
  document.documentElement.classList.add('fr-open');
  T.at = 'auto';                  // 有坐下就直接回自己那桌
  if (mockMode) run('state'); else go('auto');
  startTick();
  render();
}

function close() {
  closeEmote(panel);
  if (!mockMode) sendFrontier('watch', { on: false }).catch(() => {});
  T.at = 'auto';
  panel.hidden = true;
  lockPortrait('frontier', false);
  document.documentElement.classList.remove('fr-open');
  stopTick();
}

function startTick() {
  stopTick();
  tickTimer = setInterval(updateTimer, 250);
  updateTimer();
}
function stopTick() {
  if (tickTimer) { clearInterval(tickTimer); tickTimer = null; }
}
function updateTimer() {
  const topEl = $('fr-timer');
  const modalEl = $('fr-modal-timer');
  const dl = state?.deadline;
  if (!dl || state?.status !== 'playing') {
    if (topEl) topEl.hidden = true;
    if (modalEl) modalEl.hidden = true;
    return;
  }
  const raw = secsTo(dl);
  const waiting = raw <= 0;
  const left = Math.max(0, Math.ceil(raw));
  const text = waiting ? '⏳ 等待中…' : `⏱ ${left}s`;
  const urgent = waiting || left <= 6;
  for (const el of [topEl, modalEl]) {
    if (!el) continue;
    el.hidden = false;
    el.textContent = text;
    el.classList.toggle('fr-urgent', urgent);
    el.classList.toggle('fr-waiting', waiting);
  }
}

// ── 卡片、角色、身分渲染（插圖優先，失敗自動退回 emoji） ──
function cardHtml(c, { playable = true, selected = false, mini = false, interactive = !mini, attrs = '' } = {}) {
  const red = isRedSuit(c.suit) ? ' fr-red' : '';
  const colorCls = c.color === 'blue' ? ' fr-c-blue' : c.color === 'green' ? ' fr-c-green' : ' fr-c-brown';
  const cls = `fr-card${colorCls}${mini ? ' fr-mini' : ''}${playable ? '' : ' fr-dim'}${selected ? ' fr-sel' : ''}`;
  const rng = c.range ? `<span class="fr-c-rng">射程${c.range}</span>` : '';
  const cost = c.cost_discard ? `<span class="fr-c-cost" title="需額外棄 ${c.cost_discard} 張手牌">💰${c.cost_discard}</span>` : '';
  const artSrc = ART.cards[c.key] || '';
  const a11y = interactive
    ? ` role="button" tabindex="0" aria-pressed="${selected ? 'true' : 'false'}"${playable ? '' : ' aria-disabled="true"'} aria-label="${esc(`${c.name}（${c.suit}${c.rank}）：${c.desc}${playable ? '' : '（目前無法打出）'}`)}"`
    : '';
  return `<div class="${cls}"${a11y} ${attrs} title="${esc(c.name)}：${esc(c.desc)}">
    <div class="fr-c-top"><span class="fr-c-suit${red}">${esc(c.suit)}${esc(c.rank)}</span>${cost || rng}</div>
    <div class="fr-c-art">${artHtml(artSrc, c.emoji || '🃏', 'fr-art-card')}</div>
    <div class="fr-c-name">${esc(c.name)}</div>
    ${mini ? '' : `<div class="fr-c-desc">${esc(c.desc)}</div>`}
  </div>`;
}

function roleBadgeHtml(role, roleName, roleEmoji, { peeked = false, prefix = '' } = {}) {
  if (!role) return '<span class="fr-role fr-r-hide">？ 未知</span>';
  const ic = artHtml(ART.roles[role] || '', roleEmoji || ROLE_EMOJI_MAP[role] || '⭐', 'fr-role-ic');
  const pk = peeked ? ' <em>(偷看)</em>' : '';
  return `<span class="fr-role fr-r-${esc(role)}">${ic}<span>${esc(prefix)}${esc(roleName)}${pk}</span></span>`;
}

function equipTitle(eq) {
  const off = eq.ready === false;
  const note = eq.color === 'green' ? (off ? '（下回合起可用）' : '（可使用，點擊發動）') : (off ? '（夜襲失效中）' : '');
  return `${eq.name}${eq.range ? `（射程 ${eq.range}）` : ''}${note}：${eq.desc}`;
}
const useAttrs = (eq, selected) => ` data-green-id="${eq.id}" role="button" tabindex="0" aria-pressed="${selected ? 'true' : 'false'}" aria-label="${esc(equipTitle(eq))}"`;

function equipChipHtml(eq, { usable = false, selected = false } = {}) {
  const isGreen = eq.color === 'green';
  const cooling = isGreen && eq.ready === false;
  const disabledBlue = eq.color === 'blue' && eq.ready === false;
  const cls = `fr-eq${eq.key === 'jail' ? ' fr-eq-jail' : eq.key === 'keg' ? ' fr-eq-keg' : eq.subtype === 'weapon' ? ' fr-eq-wpn' : isGreen ? ' fr-eq-green' : ''}${cooling ? ' fr-eq-cool' : ''}${disabledBlue ? ' fr-eq-off' : ''}${usable ? ' fr-eq-usable' : ''}${selected ? ' fr-eq-sel' : ''}`;
  const stateTag = isGreen ? (cooling ? ' ⏳' : ' ✨') : (disabledBlue ? ' (失效)' : '');
  const ic = artHtml(ART.cards[eq.key] || '', eq.emoji || '🃏', 'fr-eq-ic');
  return `<span class="${cls}"${usable ? useAttrs(eq, selected) : ''} title="${esc(equipTitle(eq))}">${ic}<span>${esc(eq.name)}${eq.range ? `(${eq.range})` : ''}${stateTag}</span></span>`;
}

// 桌上的裝備牌：擺在主人面前、牌底朝著主人(方向在 frontier.css 依左 / 上 / 右排決定)。canUse = 我自己現在能發動的綠牌
function tableEquipsHtml(p, canUse = () => false) {
  const cards = (p.equips || []).map((eq) => {
    const usable = canUse(eq);
    const cls = `fr-tcard${eq.color === 'green' ? ' fr-tc-green' : ''}${eq.key === 'jail' ? ' fr-tc-jail' : eq.key === 'keg' ? ' fr-tc-keg' : ''}${eq.ready === false ? ' fr-tc-off' : ''}${usable ? ' fr-tc-use' : ''}${selectedGreenId === eq.id ? ' fr-tc-sel' : ''}`;
    return `<span class="fr-tslot"><span class="${cls}"${usable ? useAttrs(eq, selectedGreenId === eq.id) : ''} title="${esc(`${p.name}：${equipTitle(eq)}`)}">${artHtml(ART.cards[eq.key] || '', eq.emoji || '🃏', 'fr-tc-art')}<b>${esc(eq.name)}</b></span></span>`;
  }).join('');
  return `<div class="fr-tequips${p.is_me ? ' fr-tequips-me' : ''}">${cards}</div>`;
}

function hpDots(hp, maxHp) {
  const cap = Math.max(maxHp || 0, hp || 0);
  let s = '';
  for (let i = 0; i < cap; i++) {
    s += `<i class="fr-hp ${i < hp ? 'fr-hp-on' : 'fr-hp-off'}"></i>`;
  }
  return s;
}

// ── 渲染主入口 ──
function render() {
  const body = $('fr-body');
  const sub = $('fr-sub');
  const say = $('fr-say');
  const autoWrap = $('fr-auto-wrap');
  if (!body) return;

  if (!state) {
    sub.textContent = '連線中…'; say.innerHTML = '';
    lastRenderMode = 'none';
    body.innerHTML = '<div class="fr-loading"><p class="fr-muted">正在載入荒野槍聲…</p></div>';
    return;
  }

  const g = state.game;
  autoWrap.hidden = !(g && state.status === 'playing' && g.players.some((p) => p.is_me));
  const dis = $('fr-disband');
  if (dis) dis.hidden = !(state.exists && (state.can_disband || mockMode));
  const ap = $('fr-auto-play');
  if (ap) {
    ap.hidden = !state.can_auto;
    ap.setAttribute('aria-pressed', String(!!state.auto));
    ap.classList.toggle('is-on', !!state.auto);
  }
  $('fr-back').hidden = mockMode;
  const back = state.room ? '房間列表' : '桌遊選單';
  $('fr-back').title = `回${back}`;
  $('fr-back').setAttribute('aria-label', `回${back}`);
  $('fr-back').querySelector('span').textContent = state.room ? '\u00a0房間' : '\u00a0桌遊';
  homeButton($('fr-home'), T, myTurn());
  if (g) $('fr-auto-cb').checked = !!g.auto_dodge;

  const nextMode = (state.status === 'none' || state.status === 'lobby') ? 'lobby'
    : (state.status === 'gameover' && g) ? 'gameover'
    : g ? 'table' : 'none';
  const sameMode = nextMode === lastRenderMode;
  const saved = sameMode ? {
    bodyTop: body.scrollTop,
    tableTop: body.querySelector('.fr-felt-area')?.scrollTop ?? 0,
    upperTop: body.querySelector('.fr-upper')?.scrollTop ?? 0,        // 手機是整個上半部一起捲
    handLeft: body.querySelector('.fr-hand')?.scrollLeft ?? 0,
    logAtNewest: (() => {
      const ul = body.querySelector('.fr-logs ul');
      return !ul || ul.scrollTop <= 4;
    })(),
    logTop: body.querySelector('.fr-logs ul')?.scrollTop ?? 0,
  } : null;

  if (nextMode !== 'table') say.innerHTML = '';
  if (nextMode === 'lobby') {
    sub.textContent = '';
    renderLobby(body);
  } else if (nextMode === 'gameover') {
    sub.textContent = `結算・${g.winner_name || ''}勝`;
    renderGameOver(body, g);
  } else if (nextMode === 'table') {
    sub.innerHTML = state.paused ? '玩的人都離開了，牌局先暫停' : g.phase === 'choose_char' ? '選擇角色中' : `<span>第 ${g.round} 輪</span><i>・</i><span>存活 ${g.alive_count} 人</span>`;
    renderTable(body, g);
  }
  lastRenderMode = nextMode;

  if (saved) {
    body.scrollTop = saved.bodyTop;
    const tblScroll = body.querySelector('.fr-felt-area');
    if (tblScroll) tblScroll.scrollTop = saved.tableTop;
    const upper = body.querySelector('.fr-upper');
    if (upper) upper.scrollTop = saved.upperTop;
    const handEl = body.querySelector('.fr-hand');
    if (handEl) handEl.scrollLeft = saved.handLeft;
    const logEl = body.querySelector('.fr-logs ul');
    if (logEl) logEl.scrollTop = saved.logAtNewest ? 0 : saved.logTop;
  }

  placeZoom();
  placeTrail();
  renderOverlay();
  updateTimer();
  updateConnBadge();
  syncEmote(panel);
}

/** 名單右邊那一欄：勝敗，下面一行是最強和最常玩的角色 */
function recordHtml(m) {
  if (m.bot) return '電腦玩家';
  const st = m.stats;
  if (!st?.games) return '還沒有紀錄';
  const chars = [st.best_char && `最強 ${esc(st.best_char.name)} ${st.best_char.rate}%`, st.top_char && `最常玩 ${esc(st.top_char.name)}`].filter(Boolean).join('，');
  return `${st.games} 場 ${st.wins} 勝，勝率 ${st.rate}%${chars ? `<small>${chars}</small>` : ''}`;
}

// 房間列表和大廳：排法、樣式跟其他桌遊共用(boards.css 的 .bd-lobby、.bd-card…)，改這裡要跟 boards.js 的 lobbyHtml 對一下
function renderLobby(body) {
  const v = state;
  const loggedIn = v.logged_in || mockMode;
  const members = v.members || [];
  const opts = v.options || {};
  const host = v.is_host || mockMode;
  const full = members.length >= v.max_players, bot = members.some((m) => m.bot);
  const opt = (k, name, text) => `<label><input type="checkbox" data-opt="${k}"${opts[k] ? ' checked' : ''}${host ? '' : ' disabled'}><span><b>${name}</b><small>${text}</small></span></label>`;
  const btn = (op, text, cls = '', off = false) => `<button class="bd-btn ${cls}" data-op="${op}"${off ? ' disabled' : ''}>${text}</button>`;

  let card;
  if (!loggedIn) {
    card = '<h3>房間</h3><p class="bd-note">要先授權登入才能玩。重開 Activity，在跳出的視窗按「授權」。</p>';
  } else if (v.status === 'none') {
    card = `<h3>房間</h3>${mockMode ? btn('create', '＋ 開新房間', 'bd-pri') : listHtml(v, 'bd-btn', 'bd-pri')}`;
  } else {
    const need = v.min_players - members.length, over = members.length - v.max_players;
    const hint = v.joined ? (need > 0 ? `還差 ${need} 個人才能開始` : over > 0 ? `最多 ${v.max_players} 個人，多了 ${over} 個` : host ? '' : '等房主開始遊戲') : full ? '座位滿了，留在這裡就能觀戰。' : '';
    const btns = (v.is_host ? btn('start', '開始遊戲', 'bd-pri', !v.can_start) + btn('add_bot', '🤖 加電腦', '', full) + (bot ? btn('remove_bot', '減電腦') : '') : '')
      + (v.joined ? btn('leave', '離開') : full && !bot ? '' : btn('join', full ? '加入，電腦讓位' : '加入', 'bd-pri'));
    card = `<h3><span class="bd-room"><span>${esc(hostOf(v))}</span> 的房間</span><small>${members.length}/${v.max_players}</small></h3>
      <ol class="bd-members">${members.map((m, i) => `<li data-uid="${esc(m.uid)}"><span class="bd-no">${i + 1}</span><span class="bd-mname">${m.bot ? '🤖 ' : ''}${esc(m.name.replace(/^🤖\s*/u, ''))}${m.uid === v.my_uid ? '（你）' : ''}</span>
        ${m.uid === v.host ? '<span class="bd-chip">房主</span>' : ''}<span class="bd-rate">${recordHtml(m)}</span></li>`).join('')}</ol>
      <fieldset class="bd-opts"><legend>擴充${host ? '' : '（房主決定）'}</legend>
        ${opt('exp_frontier', '🌵 邊城擴充', '多 25 張牌、8 名角色，3–8 人')}${opt('exp_events', '📜 事件牌堆', '第 2 輪起，每輪翻一張事件')}</fieldset>
      ${hint ? `<p class="bd-note">${hint}</p>` : ''}${v.watchers?.length ? `<p class="bd-note">👀 ${v.watchers.map(esc).join('、')} 在看</p>` : ''}
      <div class="bd-row">${btns}</div>`;
  }
  // 手機的名單旁邊放不下戰績，放在最下面另一張卡片
  const played = v.status === 'none' ? [] : members.filter((m) => m.stats?.games);
  const rec = played.length ? `<div class="bd-card fr-rec"><h3>戰績</h3><ol class="bd-members">${played.map((m) => `<li><span class="bd-mname">${esc(m.name)}</span><span class="fr-rec-t">${recordHtml(m)}</span></li>`).join('')}</ol></div>` : '';
  const listTop = body.querySelector('.rm-list')?.scrollTop || 0;
  body.innerHTML = `<div class="fr-bd"><div class="bd-lobby" data-n="${members.length}">
    <div class="bd-hero">${artHtml(ART.logo, '🤠', 'bd-art bd-logo')}<h2>荒野槍聲</h2><p>藏好身分、挑對時機，跟你的陣營一起活到最後</p>
      <p class="bd-facts">4–7 人（擴充 3–8），30–60 分</p><button class="bd-btn bd-quiet" data-rules>📖 看規則</button></div>
    <div class="bd-card">${card}</div>${rec}
  </div></div>`;
  if (listTop) { const ul = body.querySelector('.rm-list'); if (ul) ul.scrollTop = listTop; }
}

function arrangeOthers(players, myUid) {
  const meIdx = players.findIndex((p) => p.uid === myUid || p.is_me);
  if (meIdx < 0) return players;
  const others = [];
  for (let i = 1; i < players.length; i++) {
    others.push(players[(meIdx + i) % players.length]);
  }
  return others;
}

function getValidTargets(g) {
  if (g.pending?.kind !== 'play' || !g.pending.for_me) return new Set();
  if (abilityMode === 'peek_role') return new Set(g.pending.ability_targets || []);
  if (selectedGreenId) {
    const gi = g.pending.ready_greens?.[String(selectedGreenId)];
    return gi?.usable ? new Set(gi.targets || []) : new Set();
  }
  if (!selectedCardId) return new Set();
  const info = g.pending.playable?.[String(selectedCardId)];
  if (!info || !info.playable) return new Set();
  return new Set(info.targets || []);
}

// 對手照順時針繞桌坐：左排由下往上、上排由左到右、右排由上往下。每排幾個人依對手總數(8 = 我在旁觀)
const SIDES = { 1: [0, 1, 0], 2: [1, 0, 1], 3: [1, 1, 1], 4: [1, 2, 1], 5: [2, 1, 2], 6: [2, 2, 2], 7: [2, 3, 2], 8: [3, 2, 3] };
function seatsHtml(others, seatOpts) {
  let i = 0;
  return (SIDES[others.length] || SIDES[1]).map((n, k) => {
    const spots = others.slice(i, i += n).map((p) => `<div class="fr-spot">${playerSeatHtml(p, seatOpts(p))}${tableEquipsHtml(p)}</div>`).join('');
    return n ? `<div class="fr-side fr-side-${'ltr'[k]}" data-n="${n}">${spots}</div>` : '';
  }).join('');
}

function playerSeatHtml(p, { isTarget = false, isThreeTarget = false, col2 = false } = {}) {
  const roleTag = roleBadgeHtml(p.role, p.role_name, p.role_emoji, { peeked: p.peeked });
  const charAv = p.char ? artHtml(ART.chars[p.char.key] || '', p.char.emoji, 'fr-char-av') : artHtml('', '？', 'fr-char-av');
  const charName = p.char ? esc(p.char.full_name) : '選角中…';
  const charTitle = p.char ? ` title="${esc(p.char.desc)}"` : '';
  const equips = (p.equips || []).map((eq) => equipChipHtml(eq)).join('');
  const smokeTag = p.smoke_active ? '<span class="fr-smoke-tag" title="煙霧彈：距離 +2">💨+2</span>' : '';
  const threeTag = isThreeTarget ? '<span class="fr-tgt-badge">🎯你的目標</span>' : '';
  const cls = `fr-seat${tipUid === p.uid ? ' fr-tip-on' : ''}${p.is_turn ? ' fr-turn' : ''}${p.alive ? '' : ' fr-dead'}${isTarget ? ' fr-target' : ''}`;
  const distTag = p.alive && p.distance != null ? `<span class="fr-dist" title="與你的距離">距離 ${p.distance}</span>` : '';
  const deadTag = p.alive ? '' : '<span class="fr-dead-tag">陣亡</span>';
  const targetA11y = isTarget ? ` role="button" tabindex="0" aria-label="${esc(`指定目標 ${p.name}`)}"` : '';
  return `<div class="${cls}${col2 ? ' fr-col2' : ''}" data-target-uid="${esc(p.uid)}" data-uid="${esc(p.uid)}"${targetA11y}>
    <div class="fr-shead">
      ${charAv}
      <div class="fr-shead-txt">
        <div class="fr-sh"><b>${esc(p.name)}</b>${roleTag}${deadTag}</div>
        <div class="fr-pchar${p.char ? '' : ' fr-muted'}"${charTitle}><span>${charName}</span></div>
      </div>
    </div>
    <div class="fr-smeta">
      <span class="fr-hps">${hpDots(p.hp, p.max_hp)}</span>
      <span class="fr-hcnt">🃏 ${p.hand_count}</span>
      ${distTag}${smokeTag}${threeTag}
      <span class="fr-rng" title="攻擊射程">🎯${p.range || 0}</span>
    </div>
    ${equips ? `<div class="fr-eqs">${equips}</div>` : ''}
    ${isTarget ? '<div class="fr-tgt-hint">點擊指定</div>' : ''}
    ${p.char ? `<div class="fr-seat-tip" role="tooltip"><b>${esc(p.char.full_name)}</b>（${p.char.hp ?? p.max_hp} 血）<span>${esc(p.char.desc)}</span>
      ${(p.equips || []).map((eq) => `<span class="fr-tip-eq"><b>${esc(eq.name)}</b>${eq.range ? `（射程 ${eq.range}）` : ''}：${esc(eq.desc)}</span>`).join('')}</div>` : ''}
  </div>`;
}

function renderTable(body, g) {
  const me = g.players.find((p) => p.is_me);
  const others = arrangeOthers(g.players, state.my_uid);
  const targets = getValidTargets(g);
  const isMyPlay = g.pending?.kind === 'play' && g.pending.for_me;
  const playableMap = isMyPlay ? (g.pending.playable || {}) : {};
  const greenMap = isMyPlay ? (g.pending.ready_greens || {}) : {};
  const selCard = selectedCardId ? g.my_hand.find((c) => c.id === selectedCardId) : null;
  const selInfo = selCard ? playableMap[String(selCard.id)] : null;
  const selGreen = selectedGreenId && me ? me.equips.find((e) => e.id === selectedGreenId) : null;

  // 目前事件卡條
  let eventBar = '';
  if (g.options?.exp_events) {
    if (g.active_event) {
      const ev = g.active_event;
      const evArt = artHtml(ART.events[ev.key] || '', ev.emoji, 'fr-ev-ic');
      eventBar = `<div class="fr-event-bar${eventFlash ? ' fr-ev-flash' : ''}${ev.key === 'last_dusk' ? ' fr-ev-dusk' : ''}">
        ${evArt}
        <div class="fr-ev-txt"><b>目前事件：${esc(ev.name)}</b><span>${esc(ev.desc)}</span></div>
        <small class="fr-ev-left">剩 ${g.event_deck_count} 張</small>
      </div>`;
    } else {
      eventBar = `<div class="fr-event-bar fr-ev-idle"><div class="fr-ev-txt"><b>事件牌堆</b><span>第 2 輪起每輪翻開 1 張事件</span></div><small class="fr-ev-left">剩 ${g.event_deck_count} 張</small></div>`;
    }
  }

  // 狀態提示條
  let statusBar = '';
  if (isMyPlay) {
    if (abilityMode === 'cycle_one') {
      statusBar = `<div class="fr-bar fr-bar-me">🎲 莉娜能力：請點選 1 張手牌棄掉並抽 1 張 <button class="fr-mini-btn" data-ui="cancel-sel">取消</button></div>`;
    } else if (abilityMode === 'peek_role') {
      statusBar = `<div class="fr-bar fr-bar-me">🕵️ 諾拉能力：請點選上方高亮的玩家暗中查驗身分 <button class="fr-mini-btn" data-ui="cancel-sel">取消</button></div>`;
    } else if (selGreen) {
      statusBar = `<div class="fr-bar fr-bar-me">發動【${esc(selGreen.name)}】→ 請點選上方高亮的目標玩家 <button class="fr-mini-btn" data-ui="cancel-sel">取消</button></div>`;
    } else if (selCard && selInfo && ['player', 'player_zone', 'any_alive'].includes(selInfo.target_mode)) {
      statusBar = `<div class="fr-bar fr-bar-me">已選【${esc(selCard.name)}】→ 請點選上方高亮的目標玩家 <button class="fr-mini-btn" data-ui="cancel-sel">取消</button></div>`;
    } else {
      const lim = g.pending.hand_limit ?? (me?.hp || 0);
      const q = g.pending.bang_quota ?? 1;
      const bText = g.pending.bang_unlimited ? '開火不限' : `開火 ${g.pending.bang_used}/${q}`;
      const pText = g.pending.max_plays_turn != null ? `・出牌 ${g.pending.cards_played_turn ?? 0}/${g.pending.max_plays_turn}` : '';
      statusBar = `<div class="fr-bar fr-bar-me"><b>輪到你出牌！</b><span>${bText}${pText}・手牌上限 ${lim}</span></div>`;
    }
  } else if (g.pending) {
    const nm = g.pending.name || '';
    const myLabelMap = {
      choose_char: '請選擇你的角色！',
      play: '輪到你出牌！',
      respond_dodge: `遭到「${g.pending.label || '開火'}」攻擊（還需 ${g.pending.dodges_left || 1} 張閃身）！`,
      respond_raid: '馬賊突襲！請決定是否棄掉「開火」！',
      respond_duel: '輪到你在對決中棄掉「開火」！',
      dying: '瀕死！請決定是否打出「威士忌／水壺」自救！',
      daisy_counter: '牧場女反擊！請決定是否開火反擊！',
      market_pick: '輪到你在市集挑牌！',
      brawl_pick: '大亂鬥！請指定對方要棄手牌或裝備！',
      discard: `請棄掉超過上限的手牌（還需 ${g.pending.need ?? 0} 張）！`,
      judge_reroll: '說書人判定翻出黑桃，請決定是否重判！',
      judge_horseshoe: '你要發動「幸運馬蹄鐵」嗎？',
      horseshoe_pick: '請從 2 張判定牌中選 1 張當結果！',
      mira_scry: '吉普賽人預視！請安排這 2 張牌放頂或放底！',
      joe_choice: '鐵路工抽牌！請選擇一般抽 2 張或看頂 3 拿 1！',
      joe_pick: '輪到你從牌堆頂挑選並排序！',
      owen_give: '輪到你挑選 1 張牌交給其他玩家！',
    };
    const otherLabelMap = {
      choose_char: '等待大家選擇角色…',
      play: `輪到 ${nm} 出牌`,
      respond_dodge: `等待 ${nm} 閃身`,
      respond_raid: `等待 ${nm} 回應馬賊突襲`,
      respond_duel: `等待 ${nm} 對決出牌`,
      dying: `等待 ${nm} 瀕死自救`,
      daisy_counter: `等待 ${nm} 是否反擊`,
      market_pick: `等待 ${nm} 在市集挑牌`,
      brawl_pick: `等待 ${nm} 結算大亂鬥`,
      discard: `等待 ${nm} 棄牌`,
      judge_reroll: `等待 ${nm} 是否重判`,
      judge_horseshoe: `等待 ${nm} 是否使用馬蹄鐵`,
      horseshoe_pick: `等待 ${nm} 選擇判定牌`,
      mira_scry: `等待 ${nm} 預視牌堆`,
      joe_choice: `等待 ${nm} 決定抽牌方式`,
      joe_pick: `等待 ${nm} 查看牌堆頂`,
      owen_give: `等待 ${nm} 交付手牌`,
    };
    const isMine = !!g.pending.for_me;
    const text = isMine
      ? (myLabelMap[g.pending.kind] || '輪到你操作！')
      : (otherLabelMap[g.pending.kind] || '等待中…');
    statusBar = `<div class="fr-bar${isMine ? ' fr-bar-me' : ''}">${isMine ? `<b>${esc(text)}</b>` : esc(text)}</div>`;
  }
  $('fr-say').innerHTML = statusBar;

  const logsHtml = (g.logs || []).slice(-40).reverse().map((l) => `<li>${esc(l)}</li>`).join('');

  const handHtml = (g.my_hand || []).map((c) => {
    const can = abilityMode === 'cycle_one' ? true : (isMyPlay && !abilityMode && !!playableMap[String(c.id)]?.playable);
    const sel = selectedCardId === c.id || zoomCardId === c.id;
    return `<div class="fr-slot">${cardHtml(c, { playable: can, selected: sel, attrs: `data-card-id="${c.id}"` })}</div>`;
  }).join('') || `<span class="fr-muted fr-nohand">${me ? (me.alive ? '沒有手牌' : '💀 你陣亡了，留下來看結果吧') : '👀 你在旁邊看這一局'}</span>`;

  const myRoleInfo = g.my_role
    ? roleBadgeHtml(g.my_role, g.my_role_name, null, { prefix: '你的身分：' })
    : '';
  const threeHint = g.is_three_player && g.my_target_name
    ? `<span class="fr-tgt-badge">🎯 目標：${esc(g.my_target_name)}</span>`
    : '';

  let abilityBtn = '';
  if (isMyPlay && g.pending.can_ability) {
    if (g.pending.ability_kind === 'cycle_one') {
      abilityBtn = `<button class="fr-btn fr-sm${abilityMode === 'cycle_one' ? ' fr-primary' : ''}" data-ui="toggle-ability" data-ab="cycle_one">🎲 棄1抽1</button>`;
    } else if (g.pending.ability_kind === 'peek_role') {
      abilityBtn = `<button class="fr-btn fr-sm${abilityMode === 'peek_role' ? ' fr-primary' : ''}" data-ui="toggle-ability" data-ab="peek_role">🕵️ 偷看身分</button>`;
    }
  }
  const playBtns = isMyPlay
    ? `<div class="fr-play-btns">${abilityBtn}<button class="fr-btn fr-sm fr-gold" data-act='{"action":"end_play"}'>結束出牌</button></div>`
    : '';

  const instantGreenSet = new Set(g.my_instant_greens || []);
  const canUse = (eq) => eq.color === 'green' && (isMyPlay ? !!greenMap[String(eq.id)]?.usable : instantGreenSet.has(eq.id));
  const myEquipsHtml = (me?.equips || []).map((eq) => equipChipHtml(eq, { usable: canUse(eq), selected: selectedGreenId === eq.id })).join('');

  const meCharAv = me?.char ? artHtml(ART.chars[me.char.key] || '', me.char.emoji, 'fr-char-av') : '';
  const selfRow = me ? `<div class="fr-me-zone" data-uid="${esc(me.uid)}">
    <div class="fr-me-info">
      <div class="fr-me-top">
        <b>${esc(me.name)}</b>${myRoleInfo}${threeHint}
        ${me.char ? `<span class="fr-pchar" title="${esc(me.char.desc)}">${meCharAv}<span>${esc(me.char.full_name)}</span></span>` : ''}
      </div>
      <div class="fr-me-stats">
        <span class="fr-hps">${hpDots(me.hp, me.max_hp)}</span>
        <span class="fr-rng">🎯射程 ${me.range}</span>
        ${me.smoke_active ? '<span class="fr-smoke-tag">💨煙霧+2</span>' : ''}
        ${myEquipsHtml}
      </div>
      ${me.char ? `<div class="fr-me-skill">${esc(me.char.desc)}</div>` : ''}
    </div>
  </div>` : '';

  const selfAsTarget = me && targets.has(me.uid);

  if (zoomCardId !== null && !(g.my_hand || []).some((c) => c.id === zoomCardId)) zoomCardId = null;
  let zoomHtml = '';
  if (zoomCardId !== null) {
    const zc = g.my_hand.find((c) => c.id === zoomCardId);
    const zi = isMyPlay ? playableMap[String(zc.id)] : null;
    let foot;
    if (!isMyPlay) foot = '<span class="fr-zoom-note">再點一次手牌縮回</span>';
    else if (!zi?.playable) foot = `<span class="fr-zoom-note">${esc(zi?.reason || '這張牌現在不能打出')}</span>`;
    else if (['none', 'self'].includes(zi.target_mode)) foot = `<button class="fr-btn fr-gold" data-zoom-play="${zc.id}">🃏 出牌</button>`;
    else foot = '<span class="fr-zoom-note fr-note-tgt">👉 點選桌上高亮的玩家當目標</span>';
    zoomHtml = `<div class="fr-zoom" data-zoom-for="${zc.id}">${cardHtml(zc, { playable: true, interactive: false })}<div class="fr-zoom-foot">${foot}</div></div>`;
  }
  let marketHtml = '';
  if (market && (!market.done || Date.now() < market.until)) {
    const colorOf = (uid) => {
      const i = g.players.findIndex((p) => p.uid === uid);
      return i < 0 ? '#9a8c78' : PLAYER_COLORS[i % PLAYER_COLORS.length];
    };
    marketHtml = `<div class="fr-market">
      <b class="fr-market-h">🏪 市集${market.done ? '（結束）' : market.picker ? `・輪到 ${esc(market.picker.name)} 挑` : ''}</b>
      <div class="fr-market-row">${market.cards.map((c) => {
        const t = market.taken[c.id];
        const col = t ? colorOf(t.uid) : '';
        return `<div class="fr-mk-slot${t ? ' fr-mk-taken' : ''}"${t ? ` style="--pc:${col}"` : ''}>
          ${cardHtml(c, { mini: true, playable: true, interactive: false })}
          ${t ? `<span class="fr-mk-tag">→ ${esc(t.name)}</span>` : ''}
        </div>`;
      }).join('')}</div>
    </div>`;
  }
  const lp = g.last_play;
  const lpCaption = lp
    ? `<b>${esc(lp.by_name)}</b>${lp.target_name ? ` → <b>${esc(lp.target_name)}</b>` : ''}：${esc(lp.card.name)}`
    : '還沒有人出牌';
  const centerCard = lp
    ? `<div class="fr-lp-card${lastPlayFresh ? ' fr-lp-new' : ''}">${cardHtml(lp.card, { playable: true, interactive: false })}</div>`
    : `<div class="fr-lp-card"><div class="fr-deck-back">${artHtml(ART.back, '', 'fr-back-art')}</div></div>`;

  body.innerHTML = `<div class="fr-table${isMyPlay ? '' : ' fr-idle'}">
    <div class="fr-upper">
    <div class="fr-logs${logsOpen ? '' : ' fr-logs-closed'}">
      <button class="fr-logs-h" data-ui="toggle-logs" aria-expanded="${logsOpen}"><b>📜 事件紀錄</b><em>${esc((g.logs || []).at(-1) || '還沒有紀錄')}</em><span>${logsOpen ? '▾' : '▸'}</span></button>
      ${logsOpen ? `<ul>${logsHtml}</ul>` : ''}
    </div>
    <div class="fr-upper-main">
    <div class="fr-topbars">${eventBar}${statusBar}${marketHtml}</div>
    <div class="fr-felt-area${others.length % 2 ? ' fr-odd' : ''}">
      <div class="fr-felt"></div>
      ${seatsHtml(others, (p) => ({ isTarget: targets.has(p.uid), isThreeTarget: g.is_three_player && p.uid === g.my_target_uid, col2: (others.indexOf(p) + others.length) % 2 === 1 }))}
      ${me ? tableEquipsHtml(me, canUse) : ''}
      ${judgeShow && Date.now() < judgeShow.until ? `<div class="fr-judge ${judgeShow.j.ok ? 'fr-judge-ok' : 'fr-judge-bad'}">
        <div class="fr-judge-h">🎲 ${esc(judgeShow.j.name)} 的${({ jail: '牢房', keg: '火藥桶', cover: '掩體' })[judgeShow.j.kind] || ''}判定</div>
        ${cardHtml(judgeShow.j.card, { playable: true, interactive: false })}
        <div class="fr-judge-r">${judgeShow.j.ok ? '✅' : '❌'} ${esc(judgeShow.j.text)}</div>
      </div>` : ''}
      <div class="fr-center">
        ${centerCard}
        <div class="fr-lp-cap">${lpCaption}</div>${lp ? `<p class="fr-lp-desc">${esc(lp.card.desc)}</p>` : ''}
        <div class="fr-center-piles"><span>🂠 牌堆 <b>${g.deck_count}</b></span><span>🗑️ 棄牌 <b>${g.discard_count}</b></span></div>
      </div>
    </div>
    </div>
    </div>
    ${zoomHtml}
    <div class="fr-bottom-row">
      <div class="fr-bottom${selfAsTarget ? ' fr-target' : ''}"${selfAsTarget ? ` data-target-uid="${esc(me.uid)}" role="button" tabindex="0" aria-label="${esc(`指定自己 ${me.name}`)}"` : ''}>
        ${selfRow}
        <div class="fr-hand">${handHtml}</div>
        ${playBtns}
      </div>
    </div>
  </div>`;
}

function renderGameOver(body, g) {
  const winSet = new Set(g.winner_uids || []);
  const rows = g.players.map((p) => {
    const won = winSet.has(p.uid);
    const charAv = p.char ? artHtml(ART.chars[p.char.key] || '', p.char.emoji, 'fr-char-av') : '';
    return `<div class="fr-gorow${won ? ' fr-gowin' : ''}" data-uid="${esc(p.uid)}">
      <span class="fr-goname">${won ? '🏆 ' : ''}${esc(p.name)}${p.is_me ? ' <em>(你)</em>' : ''}</span>
      ${roleBadgeHtml(p.role, p.role_name, p.role_emoji)}
      <span class="fr-gochar">${p.char ? `${charAv}<span>${esc(p.char.full_name)}</span>` : ''}</span>
      <span class="fr-gohp">${p.alive ? `存活 ${p.hp}/${p.max_hp}` : '陣亡'}</span>
    </div>`;
  }).join('');

  body.innerHTML = `<div class="fr-lobby">
    <div class="fr-hero">
      <div class="fr-hero-logo">${artHtml(ART.logo, '🏆', 'fr-logo-art')}</div>
      <h2>${esc(g.winner_name || '')} 獲勝！</h2>
      <p class="fr-muted">共進行 ${g.round} 輪</p>
    </div>
    <div class="fr-cardbox">
      <div class="fr-golist">${rows}</div>
      ${state.joined ? `<div class="fr-actions">
        <button class="fr-btn fr-gold" data-op="rematch">再來一局</button>
        <button class="fr-btn" data-op="lobby">回到大廳</button>
      </div>` : ''}
    </div>
  </div>`;
}

// ── 彈出回應視窗 ──
function instantGreenBarHtml(p) {
  const ig = p.instant_greens || [];
  if (!ig.length) return '';
  return `<div class="fr-ig-bar"><small>隨時可用綠色裝備：</small>${ig.map((c) =>
    `<button class="fr-btn fr-sm fr-green-btn" data-act='${JSON.stringify({ action: 'use_green', card_id: c.id })}'>${esc(c.emoji)} ${esc(c.name)}</button>`
  ).join('')}</div>`;
}

function seatElFor(uid) {
  if (uid === state?.my_uid) return document.querySelector('#fr-body .fr-me-zone') || document.querySelector('#fr-body .fr-bottom');
  return document.querySelector(`#fr-body .fr-seat[data-target-uid="${CSS.escape(String(uid))}"]`);
}

// 畫面放大幾倍(1280×720 = 1)，給 SVG 和用程式算的位置用
const unit = () => parseFloat(getComputedStyle(panel).getPropertyValue('--u')) || 1;

function placeTrail() {
  let svg = document.getElementById('fr-trail');
  if (!trailShow || Date.now() >= trailShow.until || !panel?.clientWidth) { if (svg) svg.remove(); return; }      // 寬 0 = 小視窗時整個藏著
  const a = seatElFor(trailShow.from);
  if (!a) { if (svg) svg.remove(); return; }
  const pr = panel.getBoundingClientRect();
  const ctr = (el) => { const r = el.getBoundingClientRect(); return [r.left + r.width / 2 - pr.left, r.top + r.height / 2 - pr.top]; };
  const [x1, y1] = ctr(a), u = unit();
  const segs = trailShow.tos.map((u) => seatElFor(u)).filter(Boolean).map((el) => {
    const [x2, y2] = ctr(el);
    return { x2, y2, d: `M ${x1.toFixed(1)} ${y1.toFixed(1)} L ${x2.toFixed(1)} ${y2.toFixed(1)}` };
  });
  if (!segs.length) { if (svg) svg.remove(); return; }
  let retSeg = null;
  if (trailShow.ret && segs.length === 1) {
    const dEl = trailShow.ret.toDiscard ? document.querySelector('#fr-body .fr-center-piles') : a;
    if (dEl) {
      const [dx, dy] = ctr(dEl);
      const sx = segs[0].x2, sy = segs[0].y2;
      // 往回的弧線，跟去程分開一點
      const mx = (sx + dx) / 2 + (dy - sy) * 0.18, my = (sy + dy) / 2 - (dx - sx) * 0.18;
      retSeg = { d: `M ${sx.toFixed(1)} ${sy.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${dx.toFixed(1)} ${dy.toFixed(1)}`, dx, dy };
    }
  }
  const lx = segs.length === 1 ? (x1 + segs[0].x2) / 2 : x1;
  const ly = segs.length === 1 ? (y1 + segs[0].y2) / 2 : y1 - 46 * u;
  if (!svg || trailShow.fresh || svg.dataset.n !== String(segs.length)) {
    if (svg) svg.remove();
    trailShow.fresh = false;
    svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.id = 'fr-trail';
    svg.dataset.n = String(segs.length);
    svg.setAttribute('class', `fr-trail fr-trail-${trailShow.kind}${trailShow.ret ? ' fr-trail-hasret' : ''}`);
    const help = trailShow.kind === 'help';
    svg.innerHTML = segs.map((sg) => help
      ? `<path class="fr-trail-line" d="${sg.d}"/>
      <text class="fr-trail-heart" text-anchor="middle" dominant-baseline="middle">💚<animateMotion dur="1.2s" repeatCount="indefinite" path="${sg.d}"/></text>
      <circle class="fr-trail-hit" r="${16 * u}" cx="${sg.x2.toFixed(1)}" cy="${sg.y2.toFixed(1)}"/>`
      : `<path class="fr-trail-line" d="${sg.d}"/>
      <circle class="fr-trail-bullet" r="${6 * u}"><animateMotion dur="0.5s" repeatCount="indefinite" path="${sg.d}"/></circle>
      <circle class="fr-trail-hit" r="${16 * u}" cx="${sg.x2.toFixed(1)}" cy="${sg.y2.toFixed(1)}"/>`).join('')
      + `<text class="fr-trail-label" x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="middle" dominant-baseline="middle">${esc(trailShow.label)}</text>`
      + (retSeg ? `<path class="fr-trail-ret" d="${retSeg.d}"/>
        <g class="fr-trail-card" visibility="hidden"><set attributeName="visibility" to="visible" begin="0.7s"/><rect x="${-11 * u}" y="${-15 * u}" width="${22 * u}" height="${30 * u}" rx="${3 * u}"/><animateMotion dur="1.1s" begin="0.7s" repeatCount="indefinite" path="${retSeg.d}"/></g>
        <text class="fr-trail-label fr-trail-ret-label" x="${lx.toFixed(1)}" y="${(ly + 26 * u).toFixed(1)}" text-anchor="middle" dominant-baseline="middle">${esc(trailShow.ret.text)}</text>` : '');
    panel.appendChild(svg);
  } else {
    const lines = svg.querySelectorAll('.fr-trail-line');
    const motions = svg.querySelectorAll('animateMotion');
    const hits = svg.querySelectorAll('.fr-trail-hit');
    segs.forEach((sg, i) => {
      lines[i]?.setAttribute('d', sg.d);
      motions[i]?.setAttribute('path', sg.d);
      hits[i]?.setAttribute('cx', sg.x2.toFixed(1));
      hits[i]?.setAttribute('cy', sg.y2.toFixed(1));
    });
    const lb = svg.querySelector('.fr-trail-label');
    if (lb) { lb.setAttribute('x', lx.toFixed(1)); lb.setAttribute('y', ly.toFixed(1)); }
  }
}

function placeZoom() {
  const z = document.querySelector('#fr-body .fr-zoom');
  if (!z) return;
  const src = document.querySelector(`#fr-body .fr-hand [data-card-id="${z.dataset.zoomFor}"]`);
  const host = document.querySelector('#fr-body .fr-table');
  if (!src || !host) return;
  const r = src.getBoundingClientRect();
  const h = host.getBoundingClientRect();
  const w = z.offsetWidth;
  const cw = z.querySelector('.fr-card')?.offsetWidth || w;
  // 放大的牌對齊原本那張的正上方，出牌按鈕凸在右邊
  const gap = 6 * unit();
  z.style.left = `${Math.max(gap, Math.min(h.width - w - gap, r.left + r.width / 2 - cw / 2 - h.left))}px`;
  z.style.bottom = `${h.bottom - r.top + gap}px`;
}

function renderOverlay() {
  const ov = $('fr-overlay');
  if (!ov) return;

  const modalTimerHead = '<div class="fr-modal-head"><span id="fr-modal-timer" class="fr-timer fr-modal-timer" hidden></span></div>';

  if (costModal) {
    const g = state?.game;
    const { card } = costModal;
    const choices = (g?.my_hand || []).filter((c) => c.id !== card.id);
    ov.hidden = false;
    ov.innerHTML = `<div class="fr-modal">
      ${modalTimerHead}
      <h3>💰 支付成本：${esc(card.emoji)} ${esc(card.name)}</h3>
      <p class="fr-muted">請選擇要額外棄掉的 1 張手牌作為成本。</p>
      <div class="fr-pick-row">${choices.map((c) => cardHtml(c, { attrs: `data-cost-card="${c.id}"` })).join('')}</div>
      <div class="fr-mbtns"><button class="fr-btn" data-ui="close-cost">取消</button></div>
    </div>`;
    updateTimer();
    return;
  }

  if (zoneModal) {
    const { card, target, isLasso } = zoneModal;
    const equips = isLasso ? (target.equips || []).filter((eq) => eq.color === 'blue' || eq.color === 'green') : (target.equips || []);
    const eqBtns = equips.map((eq) =>
      `<button class="fr-btn" data-zone="equip" data-eq-id="${eq.id}">${esc(eq.emoji)} ${esc(eq.name)}（${esc(eq.suit)}${esc(eq.rank)}）</button>`
    ).join('');
    ov.hidden = false;
    ov.innerHTML = `<div class="fr-modal">
      ${modalTimerHead}
      <h3>${esc(card.emoji)} ${esc(card.name)} → ${esc(target.name)}</h3>
      <p class="fr-muted">要從哪裡${card.key === 'pilfer' || isLasso ? '拿走' : '棄掉'} 1 張牌？</p>
      <div class="fr-mbtns fr-col">
        ${!isLasso && target.hand_count > 0 ? `<button class="fr-btn fr-primary" data-zone="hand">🃏 隨機 1 張手牌（共 ${target.hand_count} 張）</button>` : ''}
        ${eqBtns}
        <button class="fr-btn" data-ui="close-zone">取消</button>
      </div>
    </div>`;
    updateTimer();
    return;
  }

  const g = state?.game;
  const p = g?.pending;
  if (!g || !p || !p.for_me || p.kind === 'play') {
    ov.hidden = true;
    ov.innerHTML = '';
    return;
  }

  const me = g.players.find((pl) => pl.is_me);
  const handById = new Map((g.my_hand || []).map((c) => [c.id, c]));
  const eqById = new Map(((me?.equips) || []).map((c) => [c.id, c]));
  let html = '';

  if (p.kind === 'choose_char') {
    html = `<h3>選擇你的角色</h3>
      <p class="fr-muted">你的身分是 <b>${esc(g.my_role_name || '')}</b>（${esc(g.my_role_desc || '')}）</p>
      <div class="fr-char-grid">
        ${(p.choices || []).map((ch) => `<button class="fr-char-opt" data-act='${JSON.stringify({ action: 'choose_char', char: ch.key })}'>
          <div class="fr-co-art">${artHtml(ART.chars[ch.key] || '', ch.emoji, 'fr-art-char')}</div>
          <div class="fr-co-name">${esc(ch.full_name)}</div>
          <div class="fr-co-hp">基礎血量 ${ch.hp}${!g.is_three_player && g.my_role === 'sheriff' ? ' +1' : ''}</div>
          <div class="fr-co-desc">${esc(ch.desc)}</div>
        </button>`).join('')}
      </div>`;
  } else if (p.kind === 'respond_dodge') {
    const opts = (p.card_ids || []).map((id) => handById.get(id) || eqById.get(id)).filter(Boolean);
    const left = p.dodges_left || 1;
    html = `<h3>💨 遭到「${esc(p.label || '開火')}」攻擊！</h3>
      <p class="fr-muted">來自 ${esc(p.source_name || '')}，還需要打出 <b>${left}</b> 張閃身牌（含側翻／舊鐵板）。</p>
      <div class="fr-pick-row">${opts.map((c) => cardHtml(c, { attrs: `data-act='${JSON.stringify({ action: 'dodge', card_id: c.id })}'` })).join('')}</div>
      <div class="fr-mbtns"><button class="fr-btn fr-danger" data-act='{"action":"take_hit"}'>承受傷害（-1 血）</button></div>`;
  } else if (p.kind === 'respond_raid' || p.kind === 'respond_duel') {
    const opts = (p.card_ids || []).map((id) => handById.get(id)).filter(Boolean);
    const title = p.kind === 'respond_raid' ? '🐎 馬賊突襲！' : `⚔️ ${esc(p.source_name || '')} 的對決！`;
    html = `<h3>${title}</h3>
      <p class="fr-muted">請棄掉 1 張「開火」，否則承受 1 點傷害。</p>
      <div class="fr-pick-row">${opts.map((c) => cardHtml(c, { attrs: `data-act='${JSON.stringify({ action: 'discard_bang', card_id: c.id })}'` })).join('')}</div>
      <div class="fr-mbtns"><button class="fr-btn fr-danger" data-act='{"action":"take_hit"}'>不出了（-1 血）</button></div>`;
  } else if (p.kind === 'dying') {
    const opts = (p.card_ids || []).map((id) => handById.get(id)).filter(Boolean);
    html = `<h3>🆘 瀕死！</h3>
      <p class="fr-muted">你還需要回復 <b>${p.needed}</b> 血（可打出威士忌或使用水壺）。</p>
      <div class="fr-pick-row">${opts.map((c) => cardHtml(c, { attrs: `data-act='${JSON.stringify({ action: 'whiskey', card_id: c.id })}'` })).join('')}</div>
      <div class="fr-mbtns"><button class="fr-btn fr-danger" data-act='{"action":"give_up"}'>放棄自救</button></div>`;
  } else if (p.kind === 'daisy_counter') {
    const opts = (p.card_ids || []).map((id) => handById.get(id)).filter(Boolean);
    html = `<h3>🤠 牧場女反擊！</h3>
      <p class="fr-muted">可立即對 ${esc(p.source_name || '')} 打出 1 張「開火」（無視距離、不佔額度）。</p>
      <div class="fr-pick-row">${opts.map((c) => cardHtml(c, { attrs: `data-act='${JSON.stringify({ action: 'counter', card_id: c.id })}'` })).join('')}</div>
      <div class="fr-mbtns"><button class="fr-btn" data-act='{"action":"pass"}'>放棄反擊</button></div>`;
  } else if (p.kind === 'market_pick') {
    html = `<h3>🏪 市集挑牌</h3>
      <p class="fr-muted">請從翻開的牌裡挑 1 張加入手牌。</p>
      <div class="fr-pick-row">${(p.pool || []).map((c) => cardHtml(c, { attrs: `data-act='${JSON.stringify({ action: 'pick', card_id: c.id })}'` })).join('')}</div>`;
  } else if (p.kind === 'brawl_pick') {
    const eqBtns = (p.target_equips || []).map((eq) =>
      `<button class="fr-btn" data-act='${JSON.stringify({ action: 'brawl_pick', target_zone: 'equip', target_equip_id: eq.id })}'>棄掉 ${esc(eq.emoji)} ${esc(eq.name)}</button>`
    ).join('');
    html = `<h3>💢 大亂鬥 → ${esc(p.target_name || '')}</h3>
      <p class="fr-muted">請指定要棄掉對方哪一張牌。</p>
      <div class="fr-mbtns fr-col">
        ${p.target_hand_count > 0 ? `<button class="fr-btn fr-primary" data-act='{"action":"brawl_pick","target_zone":"hand"}'>🃏 隨機 1 張手牌（共 ${p.target_hand_count} 張）</button>` : ''}
        ${eqBtns}
      </div>`;
  } else if (p.kind === 'discard') {
    html = `<h3>棄牌階段</h3>
      <p class="fr-muted">手牌超過上限，還需要棄掉 <b>${p.need}</b> 張牌。</p>
      <div class="fr-pick-row">${(g.my_hand || []).map((c) => cardHtml(c, { attrs: `data-act='${JSON.stringify({ action: 'discard', card_id: c.id })}'` })).join('')}</div>`;
  } else if (p.kind === 'judge_reroll') {
    html = `<h3>📖 說書人重判機會</h3>
      <p class="fr-muted">剛翻出黑桃判定牌，是否重判一次？</p>
      <div class="fr-pick-row">${p.card ? cardHtml(p.card, { interactive: false }) : ''}</div>
      <div class="fr-mbtns">
        <button class="fr-btn fr-primary" data-act='{"action":"reroll"}'>重判一次</button>
        <button class="fr-btn" data-act='{"action":"keep"}'>保留結果</button>
      </div>`;
  } else if (p.kind === 'judge_horseshoe') {
    html = `<h3>🧲 幸運馬蹄鐵</h3>
      <p class="fr-muted">即將進行判定，是否棄掉「幸運馬蹄鐵」翻 2 張擇 1？</p>
      <div class="fr-mbtns">
        <button class="fr-btn fr-primary" data-act='{"action":"use_horseshoe"}'>發動（翻 2 選 1）</button>
        <button class="fr-btn" data-act='{"action":"skip"}'>不使用</button>
      </div>`;
  } else if (p.kind === 'horseshoe_pick') {
    html = `<h3>🧲 選擇判定結果</h3>
      <p class="fr-muted">請從翻出的 2 張牌中選 1 張作為本次判定結果。</p>
      <div class="fr-pick-row">${(p.cards || []).map((c) => cardHtml(c, { attrs: `data-act='${JSON.stringify({ action: 'pick', card_id: c.id })}'` })).join('')}</div>`;
  } else if (p.kind === 'mira_scry') {
    const cards = p.cards || [];
    if (!miraPickState) miraPickState = { order: cards.map((c) => c.id), pos: Object.fromEntries(cards.map((c) => [c.id, 'top'])) };
    const ordered = miraPickState.order.map((id) => cards.find((c) => c.id === id)).filter(Boolean);
    const topNames = ordered.filter((c) => miraPickState.pos[c.id] !== 'bottom').map((c) => esc(c.name));
    const botNames = ordered.filter((c) => miraPickState.pos[c.id] === 'bottom').map((c) => esc(c.name));
    html = `<h3>🔮 吉普賽人預視牌堆</h3>
      <p class="fr-muted">點擊卡片切換要放回「牌堆頂」或「牌堆底」。</p>
      <div class="fr-pick-row">${ordered.map((c) => {
        const where = miraPickState.pos[c.id] === 'bottom' ? '放底' : '放頂';
        return `<div class="fr-mira-item" data-mira-id="${c.id}" role="button" tabindex="0" aria-label="${esc(`${c.name}：目前${where}，點擊切換`)}">${cardHtml(c, { selected: where === '放頂', interactive: false })}<span class="fr-badge ${where === '放頂' ? 'fr-b-gold' : 'fr-b-info'}">${where}</span></div>`;
      }).join('')}</div>
      ${topNames.length ? `<p class="fr-muted">牌堆頂順序（左邊最先抽到）：${topNames.join(' → ')}</p>` : ''}
      ${botNames.length ? `<p class="fr-muted">牌堆底順序（左邊最底端）：${botNames.join(' → ')}</p>` : ''}
      <div class="fr-mbtns">
        ${ordered.length === 2 ? '<button class="fr-btn" data-ui="mira-swap">對調順序</button>' : ''}
        <button class="fr-btn fr-primary" data-ui="mira-confirm">確認放回</button>
      </div>`;
  } else if (p.kind === 'joe_choice') {
    html = `<h3>🛠️ 鐵路工抽牌</h3>
      <p class="fr-muted">選擇一般抽牌，或看牌堆頂 3 張拿 1 張並排回其餘順序。</p>
      <div class="fr-mbtns">
        <button class="fr-btn fr-primary" data-act='{"action":"peek3"}'>看頂 3 拿 1</button>
        <button class="fr-btn" data-act='{"action":"draw_normal"}'>一般抽牌</button>
      </div>`;
  } else if (p.kind === 'joe_pick') {
    const cards = p.cards || [];
    if (!joePickState) joePickState = { keepId: cards[0]?.id ?? null, rest: cards.slice(1).map((c) => c.id) };
    const restCards = joePickState.rest.map((id) => cards.find((c) => c.id === id)).filter(Boolean);
    html = `<h3>🛠️ 選擇要拿走的 1 張</h3>
      <div class="fr-pick-row">${cards.map((c) => cardHtml(c, { selected: joePickState.keepId === c.id, attrs: `data-joe-keep="${c.id}"` })).join('')}</div>
      <p class="fr-muted">其餘放回牌堆頂的順序（左邊最先抽到）：${restCards.map((c) => esc(c.name)).join(' → ')}</p>
      <div class="fr-mbtns">
        ${restCards.length === 2 ? '<button class="fr-btn" data-ui="joe-swap">對調放回順序</button>' : ''}
        <button class="fr-btn fr-primary" data-ui="joe-confirm">確認</button>
      </div>`;
  } else if (p.kind === 'owen_give') {
    const cards = p.cards || [];
    if (!owenPickState) owenPickState = { cardId: cards[0]?.id ?? null };
    html = `<h3>📯 驛站長交牌</h3>
      <p class="fr-muted">先選 1 張要面朝下交出去的牌，再選對象（其餘留給你）。</p>
      <div class="fr-pick-row">${cards.map((c) => cardHtml(c, { selected: owenPickState.cardId === c.id, attrs: `data-owen-card="${c.id}"` })).join('')}</div>
      <div class="fr-mbtns">${(p.targets || []).map((t) => `<button class="fr-btn fr-primary" data-owen-target="${esc(t.uid)}">交給 ${esc(t.name)}</button>`).join('')}</div>`;
  }

  if (html) html += instantGreenBarHtml(p);
  ov.hidden = !html;
  ov.innerHTML = html ? `<div class="fr-modal">${modalTimerHead}${html}</div>` : '';
  if (html) updateTimer();
}

function onKeyDown(ev) {
  if (!panel || panel.hidden) return;
  if (ev.key === 'Escape') {
    if (costModal) {
      costModal = null; renderOverlay(); ev.preventDefault(); ev.stopPropagation();
    } else if (zoneModal) {
      zoneModal = null; renderOverlay(); ev.preventDefault(); ev.stopPropagation();
    } else if (isMustRespondPending()) {
      ev.preventDefault(); ev.stopPropagation();
    } else if (selectedCardId !== null || selectedGreenId !== null || abilityMode !== null) {
      selectedCardId = null; selectedGreenId = null; abilityMode = null; render(); ev.preventDefault(); ev.stopPropagation();
    }
    return;
  }
  if ((ev.key === 'Enter' || ev.key === ' ') && panel.contains(ev.target)) {
    const tag = ev.target.tagName;
    if (tag === 'BUTTON' || tag === 'INPUT' || tag === 'A' || tag === 'SELECT' || tag === 'TEXTAREA') return;
    const el = ev.target.closest('[role="button"][tabindex="0"]');
    if (el && panel.contains(el)) {
      ev.preventDefault();
      el.click();
    }
  }
}

function submitPlayAction(card, info, baseAction) {
  if ((info.cost_discard || 0) > 0) {
    costModal = { card, baseAction };
    renderOverlay();
  } else {
    run('act', { action: baseAction });
  }
}

function onPanelChange(ev) {
  const optInput = ev.target.closest('input[data-opt]');
  if (optInput && !optInput.disabled) {
    run('set_options', { [optInput.dataset.opt]: !!optInput.checked });
  }
}

function onPanelClick(ev) {
  // 點擊選區 / 成本 / 規則彈窗背景遮罩 = 關閉；必須回應的彈窗不可關閉
  if (ev.target === $('fr-overlay')) {
    if (costModal) { costModal = null; renderOverlay(); }
    else if (zoneModal) { zoneModal = null; renderOverlay(); }
    return;
  }

  // 手機沒有滑鼠：點對手看他的角色和裝備，再點任何地方就收起來(點的是可以指定的目標就照樣指定)
  const seat = ev.target.closest('.fr-seat');
  const tip = isMobile && seat && !seat.classList.contains('fr-target') && tipUid !== seat.dataset.targetUid ? seat.dataset.targetUid : null;
  if (tip !== tipUid) { tipUid = tip; for (const el of panel.querySelectorAll('.fr-seat')) el.classList.toggle('fr-tip-on', el.dataset.targetUid === tip); }

  const rm = ev.target.closest('[data-room], [data-room-join], [data-room-new]');
  if (rm && !rm.disabled) {
    if (rm.dataset.room) go(Number(rm.dataset.room));
    else if (rm.dataset.roomJoin) run('join', { room: Number(rm.dataset.roomJoin) });
    else run('new');
    return;
  }

  const opBtn = ev.target.closest('[data-op]');
  if (opBtn && !opBtn.disabled) {
    run(opBtn.dataset.op);
    return;
  }

  const uiBtn = ev.target.closest('[data-ui]');
  if (uiBtn) {
    const act = uiBtn.dataset.ui;
    if (act === 'close-zone') { zoneModal = null; renderOverlay(); }
    else if (act === 'close-cost') { costModal = null; renderOverlay(); }
    else if (act === 'toggle-logs') { logsOpen = !logsOpen; render(); }
    else if (act === 'cancel-sel') { selectedCardId = null; selectedGreenId = null; abilityMode = null; render(); }
    else if (act === 'toggle-ability') {
      const ab = uiBtn.dataset.ab;
      abilityMode = abilityMode === ab ? null : ab;
      selectedCardId = null;
      selectedGreenId = null;
      render();
    } else if (act === 'joe-swap' && joePickState) { joePickState.rest.reverse(); renderOverlay(); }
    else if (act === 'joe-confirm' && joePickState) {
      const payload = { action: 'joe_pick', keep_id: joePickState.keepId, top_order: joePickState.rest };
      joePickState = null;
      run('act', { action: payload });
    } else if (act === 'mira-swap' && miraPickState) {
      miraPickState.order.reverse();
      renderOverlay();
    } else if (act === 'mira-confirm' && miraPickState) {
      const top = miraPickState.order.filter((id) => miraPickState.pos[id] !== 'bottom');
      const bottom = miraPickState.order.filter((id) => miraPickState.pos[id] === 'bottom');
      miraPickState = null;
      run('act', { action: { action: 'mira_scry', top, bottom } });
    }
    return;
  }

  const miraItem = ev.target.closest('[data-mira-id]');
  if (miraItem && miraPickState) {
    const id = Number(miraItem.dataset.miraId);
    miraPickState.pos[id] = miraPickState.pos[id] === 'bottom' ? 'top' : 'bottom';
    renderOverlay();
    return;
  }

  const costCard = ev.target.closest('[data-cost-card]');
  if (costCard && costModal) {
    const costId = Number(costCard.dataset.costCard);
    const payload = { ...costModal.baseAction, cost_card_id: costId };
    costModal = null;
    selectedCardId = null;
    run('act', { action: payload });
    return;
  }

  const zoneBtn = ev.target.closest('[data-zone]');
  if (zoneBtn && zoneModal) {
    const { card, target, isLasso } = zoneModal;
    zoneModal = null;
    selectedCardId = null;
    selectedGreenId = null;
    if (isLasso) {
      run('act', { action: { action: 'use_green', card_id: card.id, target: target.uid, target_equip_id: Number(zoneBtn.dataset.eqId) } });
      return;
    }
    const base = { action: 'play_card', card_id: card.id, target: target.uid, target_zone: zoneBtn.dataset.zone };
    if (zoneBtn.dataset.eqId) base.target_equip_id = Number(zoneBtn.dataset.eqId);
    const info = state?.game?.pending?.playable?.[String(card.id)] || {};
    submitPlayAction(card, info, base);
    return;
  }

  const joeKeep = ev.target.closest('[data-joe-keep]');
  if (joeKeep && state?.game?.pending?.kind === 'joe_pick') {
    const kid = Number(joeKeep.dataset.joeKeep);
    const cards = state.game.pending.cards || [];
    joePickState = { keepId: kid, rest: cards.filter((c) => c.id !== kid).map((c) => c.id) };
    renderOverlay();
    return;
  }

  const owenCard = ev.target.closest('[data-owen-card]');
  if (owenCard) {
    owenPickState = { cardId: Number(owenCard.dataset.owenCard) };
    renderOverlay();
    return;
  }

  const owenTarget = ev.target.closest('[data-owen-target]');
  if (owenTarget && owenPickState?.cardId) {
    const payload = { action: 'owen_give', card_id: owenPickState.cardId, target: owenTarget.dataset.owenTarget };
    owenPickState = null;
    run('act', { action: payload });
    return;
  }

  const actEl = ev.target.closest('[data-act]');
  if (actEl) {
    try {
      const action = JSON.parse(actEl.dataset.act);
      run('act', { action });
    } catch { showErr('動作格式錯誤'); }
    return;
  }

  // 點選自己裝備區的可用綠色牌（水壺／煙霧彈在遊戲進行中隨時可點）
  const greenEl = ev.target.closest('[data-green-id]');
  if (greenEl && state?.game?.phase === 'playing') {
    const gid = Number(greenEl.dataset.greenId);
    const isMyPlay = state.game.pending?.kind === 'play' && state.game.pending.for_me;
    if (!isMyPlay) {
      if ((state.game.my_instant_greens || []).includes(gid)) {
        run('act', { action: { action: 'use_green', card_id: gid } });
      }
      return;
    }
    const gi = state.game.pending.ready_greens?.[String(gid)];
    if (!gi || !gi.usable) {
      showErr(gi?.reason || '這張綠色裝備目前不能發動');
      return;
    }
    if (gi.target_mode === 'self') {
      selectedGreenId = null;
      run('act', { action: { action: 'use_green', card_id: gid } });
    } else {
      selectedGreenId = selectedGreenId === gid ? null : gid;
      selectedCardId = null;
      abilityMode = null;
      render();
    }
    return;
  }

  // 點選目標玩家
  const tgtEl = ev.target.closest('[data-target-uid]');
  if (tgtEl && state?.game?.pending?.kind === 'play' && state.game.pending.for_me) {
    const uid = tgtEl.dataset.targetUid;
    const g = state.game;
    if (abilityMode === 'peek_role' && (g.pending.ability_targets || []).includes(uid)) {
      abilityMode = null;
      run('act', { action: { action: 'ability', target: uid } });
      return;
    }
    if (selectedGreenId) {
      const gi = g.pending.ready_greens?.[String(selectedGreenId)];
      const me = g.players.find((p) => p.is_me);
      const eq = me?.equips.find((e) => e.id === selectedGreenId);
      if (eq && gi?.usable && (gi.targets || []).includes(uid)) {
        if (gi.target_mode === 'player_equip') {
          const target = g.players.find((p) => p.uid === uid);
          const stealable = (target?.equips || []).filter((e) => e.color === 'blue' || e.color === 'green');
          if (stealable.length === 1) {
            selectedGreenId = null;
            run('act', { action: { action: 'use_green', card_id: eq.id, target: uid, target_equip_id: stealable[0].id } });
          } else if (stealable.length > 1) {
            zoneModal = { card: eq, target, isLasso: true };
            renderOverlay();
          }
        } else {
          selectedGreenId = null;
          run('act', { action: { action: 'use_green', card_id: eq.id, target: uid } });
        }
        return;
      }
    }
    if (selectedCardId) {
      const card = g.my_hand.find((c) => c.id === selectedCardId);
      const info = g.pending.playable?.[String(selectedCardId)];
      if (card && info?.playable && (info.targets || []).includes(uid)) {
        if (info.target_mode === 'player_zone') {
          const target = g.players.find((p) => p.uid === uid);
          if (target) {
            if (target.equips.length === 0 && target.hand_count > 0) {
              selectedCardId = null;
              submitPlayAction(card, info, { action: 'play_card', card_id: card.id, target: uid, target_zone: 'hand' });
            } else {
              zoneModal = { card, target, isLasso: false };
              renderOverlay();
            }
            return;
          }
        }
        selectedCardId = null;
        submitPlayAction(card, info, { action: 'play_card', card_id: card.id, target: uid });
        return;
      }
    }
  }

  // 打出放大中的牌（不需目標的牌）
  const zoomPlay = ev.target.closest('[data-zoom-play]');
  if (zoomPlay) {
    const g = state?.game;
    const cid = Number(zoomPlay.dataset.zoomPlay);
    const card = g?.my_hand?.find((c) => c.id === cid);
    const info = g?.pending?.playable?.[String(cid)];
    if (card && info?.playable && g.pending.kind === 'play' && g.pending.for_me) {
      zoomCardId = null; selectedCardId = null; selectedGreenId = null;
      submitPlayAction(card, info, { action: 'play_card', card_id: cid });
    }
    return;
  }

  // 點選手牌：放大(往上 2 倍)，再點一次縮回；輪到自己時同時選取
  const cardEl = ev.target.closest('.fr-hand [data-card-id]');
  if (cardEl) {
    const cid = Number(cardEl.dataset.cardId);
    const g = state?.game;
    const myPlay = g?.pending?.kind === 'play' && g.pending.for_me;
    if (myPlay && abilityMode === 'cycle_one') {
      abilityMode = null;
      zoomCardId = null;
      run('act', { action: { action: 'ability', card_id: cid } });
      return;
    }
    if (zoomCardId === cid) {
      zoomCardId = null;
      if (selectedCardId === cid) selectedCardId = null;
      render();
      return;
    }
    zoomCardId = cid;
    selectedGreenId = null;
    abilityMode = null;
    const info = myPlay ? g.pending.playable?.[String(cid)] : null;
    selectedCardId = (info?.playable && !['none', 'self'].includes(info.target_mode)) ? cid : null;
    render();
    return;
  }

  // 點牌桌空白處 = 取消目前選取
  if (
    (selectedCardId !== null || selectedGreenId !== null || abilityMode !== null || zoomCardId !== null) &&
    ev.target.closest('#fr-body') &&
    !ev.target.closest('button, input, label, [data-card-id], [data-green-id], .fr-target, .fr-zoom')
  ) {
    zoomCardId = null;
    selectedCardId = null;
    selectedGreenId = null;
    abilityMode = null;
    render();
  }
}

// ── 給桌遊選單(boards.js)用 ──
export const openFrontier = () => open();
export function setFrontierFab(onClick) { fab.onclick = onClick; return fab; }
export function frontierBrief() {
  return brief(state?.rooms || []);
}

export function initFrontier(autoOpen = false, useMock = false) {
  mockMode = !!useMock;
  build();
  if (mockMode) {
    setMockFrontierPush(applyState);
  } else {
    onFrontier({
      push: (v) => applyState(v),
      auth: () => sendFrontier(panel.hidden ? 'state' : 'watch', { room: T.at }).then((v) => applyState(v)).catch(() => {}),      // 登入、重新連線：選單和「輪到你」都要最新的
      conn: (ok) => { wsDisconnected = !ok; updateConnBadge(); },
    });
  }
  if (autoOpen) open();
}
