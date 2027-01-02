// 桌遊共用外殼：選單、大廳、倒數、大字提示、規則頁入口。各款的畫面在 board_<代號>.js(象棋和西洋棋共用 board_duel.js)。
// 協定見 tools/BOARD_PROTOCOL.md。瀏覽器測試：tools/board_devserver.py。
import { clock, sendBoard, onBoard } from './live.js';
import { frontierBrief, openFrontier, setFrontierFab } from './frontier.js';
import { closeRules, openRules } from './board_rules.js';
import { harbor } from './board_harbor.js';
import { dusk } from './board_dusk.js';
import { castle } from './board_castle.js';
import { island } from './board_island.js';
import { rummy } from './board_rummy.js';
import { bigtwo } from './board_bigtwo.js';
import { uno } from './board_uno.js';
import { riichi } from './board_riichi.js';
import { chess, xiangqi } from './board_duel.js';
import { CARD_SPRITE } from './cards.js';
import { lockPortrait } from './phone.js';
import { isBad, picBack, picFailed } from './pic.js';
import { briefText, homeButton, hostOf, listHtml, tracker } from './rooms.js';
import { bellHtml, turn } from './turn_alert.js';
import { attachEmote, closeEmote, emoteBtnHtml, setMyUid, syncEmote } from './emote.js';

export const signed = (n) => (n > 0 ? `+${n}` : n < 0 ? `−${-n}` : '0');
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const GAMES = {
  harbor: { ...harbor, name: '霧港議會', icon: '🏛️', players: '2–8 人', time: '30–60 分', tag: '選角色、蓋城市', art: 'hb', hero: '偷偷選一個角色，蓋出最值錢的城市' },
  dusk: { ...dusk, name: '暮影王庭', icon: '🌆', players: '5–10 人', time: '20–40 分', tag: '抓內鬼、組隊投票', art: 'dk', hero: '圓桌上有人在說謊，靠討論和投票找出來' },
  castle: { ...castle, name: '拼城記', icon: '🏰', players: '2–5 人', time: '30–45 分', tag: '卡卡頌的玩法', art: 'cs', hero: '一人一張把地圖拼出來，派人佔城、佔路、佔草地' },
  island: { ...island, name: '拓荒島', icon: '🏝️', players: '2–4 人', time: '40–70 分', tag: '卡坦島的玩法', art: 'il', hero: '擲骰子收資源，跟大家交易，先蓋到 10 分的人贏' },
  rummy: { ...rummy, name: '拉密', icon: '🔢', players: '2–6 人', time: '一局 15 分', tag: '數字湊組、重排桌面', art: 'rk', hero: '湊順子、湊同號，把桌上的牌拆開重組，先出完的人贏' },
  bigtwo: { ...bigtwo, name: '大老二', icon: '🃏', players: '2–4 人', time: '一局 5 分', tag: '先把手牌出完', art: 'bt', hero: '三最小、二最大，先把 13 張出完的人贏' },
  uno: { ...uno, name: 'UNO', icon: '🎴', players: '2–10 人', time: '一局 5–10 分', tag: '對顏色、對數字', art: 'un', nobg: true, hero: '跟著顏色或數字出牌，剩一張記得喊 UNO' },
  riichi: { ...riichi, name: '日本麻將', icon: '🀄', players: '3–4 人', time: '15–30 分', tag: '三人、四人都能開', art: 'mj', hero: '搶著湊出一副好牌。三個人開三麻，四個人開四麻' },
  xiangqi: { ...xiangqi, name: '象棋', icon: '帥', players: '2 人對弈', time: '其他人可以觀戰', tag: '將死對方的將帥', art: 'xq', hero: '兩個人下，其他人開著就能觀戰' },
  chess: { ...chess, name: '西洋棋', icon: '♞', players: '2 人對弈', time: '其他人可以觀戰', tag: '將死對方的國王', art: 'ch', hero: '兩個人下，其他人開著就能觀戰' },
};
const FRONTIER = { name: '荒野槍聲', icon: '🤠', players: '4–7 人（擴充 3–8）', time: '30–60 分', tag: '隱藏身分、互相開火', logo: 'frontier_art/logo.webp' };

// ── 插圖(缺圖自動退回 emoji) ──
const artImg = (src) => `<img src="${src}" alt="" draggable="false">`;
const artBack = picBack('bd-noart', artImg);
export function art(name, fallback, cls = '') {
  const src = name.includes('/') ? name : `board_art/${name}.webp`;
  const fb = `<span class="bd-fb" aria-hidden="true">${esc(fallback)}</span>`;
  return isBad(src) ? `<span class="bd-art ${cls} bd-noart" data-pic="${src}">${fb}</span>` : `<span class="bd-art ${cls}">${artImg(src)}${fb}</span>`;
}

let hub, panel, fab;
let cur = null;                 // 目前打開的遊戲 key
const views = {};               // key → 畫面上的 RoomView(= T[key].view)
const T = Object.fromEntries(Object.keys(GAMES).map((k) => [k, tracker()]));      // key → 在看哪一桌、坐哪一桌(rooms.js)
const seenEvent = {};           // key → { room, seq }：已播過的大字提示
const lastSig = {};             // key → 上次畫面的內容(回覆和推播常常一樣，不用畫兩次)
let busy = false;
let hubRooms = {};
let hold = null;                // 滑鼠按著按鈕時 { late }：先不重畫，不然按鈕被換掉，那一下點擊就失效
let press = null;               // 按下去那一刻的 [步驟, 時間]；放開前換了步驟、或才剛換步驟就按下去，那一下不算
let seqAt = 0;                  // 上次換步驟的時間
let errTimer, bannerTimer;
export const ui = {};           // 目前遊戲的暫存選取狀態(換步驟就清空)
let uiSeq = null;

const $ = (sel) => panel.querySelector(sel);

const MOVES = new Set(['new', 'join', 'leave', 'disband']);        // 做完會換到另一桌
const QUICK = new Set(['options', 'add_bot', 'remove_bot', 'auto']);      // 大廳的這幾個可以連點，後端照順序做
export async function send(op, args = {}, game = cur, rush = false) {
  if (busy && !rush && !QUICK.has(op)) return;
  busy = true;
  panel.classList.add('bd-busy');
  try {
    apply(game, await sendBoard(game, op, { room: T[game].at, ...args }), MOVES.has(op));
  } catch (e) {
    showErr(e.message || '操作失敗');
    if (op === 'act') sendBoard(game, 'state', { room: T[game].at }).then((v) => apply(game, v)).catch(() => {});
  } finally {
    busy = false;
    panel.classList.remove('bd-busy');
  }
}
// rush = 比手快的動作(喊 UNO、抓人、搶出)：上一個還沒回來也照送
export const act = (action, { seq = views[cur]?.game?.step_seq, rush = false } = {}) => send('act', { seq, action }, cur, rush);

/** 只問問題，不動牌局(西洋棋教練)：不會鎖住畫面，答案直接回傳 */
export const ask = (op, args) => sendBoard(cur, op, { room: T[cur].at, ...args });

function showErr(text) {
  const el = $('.bd-err');
  el.textContent = text;
  el.hidden = false;
  clearTimeout(errTimer);
  errTimer = setTimeout(() => { el.hidden = true; }, 3500);
}

function apply(key, v, mine = false) {
  if (!v || !GAMES[key]) return;
  T[key].take(v, mine);
  const seat = T[key].seat;
  v = views[key] = T[key].view;
  if (v.my_uid) setMyUid(v.my_uid);
  if (v.now) clock.skew = v.now - Date.now() / 1000;
  const sig = JSON.stringify({ ...v, now: 0 });
  if (sig === lastSig[key] && cur === key && !panel.querySelector('.bd-loading')) return;
  lastSig[key] = sig;
  const g = v.game;
  const ev = g?.event;
  const saw = seenEvent[key]?.room === v.room ? seenEvent[key].seq : undefined;      // 換桌：那桌之前發生的事不補播
  if (saw === undefined) GAMES[key].opened?.();
  if (ev && saw !== undefined && ev.seq > saw && cur === key) banner(ev);
  seenEvent[key] = { room: v.room, seq: ev?.seq ?? 0 };
  badge();
  turn(key, { mine: !!seat && isMine(seat), left: seat?.deadline ? secsTo(seat.deadline) : undefined, shown: cur === key && seat?.room === v.room });
  if (cur === key) {
    const seq = `${key}:${v.room}:${v.status}:${g?.step_seq}`;
    if (seq !== uiSeq) {
      uiSeq = seq;
      seqAt = performance.now();
      for (const k of Object.keys(ui)) if (!k.startsWith('keep')) delete ui[k];
      if (g) GAMES[key].step?.(g, v);
    }
    render();
  }
}

function banner(ev) {
  const el = $('.bd-banner');
  el.className = `bd-banner bd-tone-${ev.tone || 'plain'}`;
  el.innerHTML = `<span class="bd-bn-ic">${esc(ev.icon)}</span><span><b>${esc(ev.title)}</b>${ev.text ? `<small>${esc(ev.text)}</small>` : ''}</span>`;
  el.hidden = false;
  el.style.animation = 'none';
  void el.offsetWidth;
  el.style.animation = '';
  clearTimeout(bannerTimer);
  bannerTimer = setTimeout(() => { el.hidden = true; }, 2600);
}

const isMine = (v) => v.status === 'playing' && !!v.game?.pending?.mine && !v.away && !v.auto;
const secsTo = (deadline) => deadline - Date.now() / 1000 - clock.skew;
function badge() {
  fab?.classList.toggle('bd-ping', !cur && Object.values(T).some((t) => t.seat && isMine(t.seat)));
}

// ── 畫面 ──
export function render() {
  const v = views[cur];
  if (!cur || panel.hidden) return;
  if (hold) { hold.late = true; return; }
  panel.dataset.game = cur;
  const G = GAMES[cur];
  const name = $('.bd-name');
  if (name.dataset.of !== cur) { name.dataset.of = cur; name.innerHTML = `${art(`${G.art}_logo`, G.icon)}<span>${G.name}</span>`; }
  $('.bd-disband').hidden = !v?.can_disband;
  const ab = $('.bd-auto-btn');
  ab.hidden = !v?.can_auto;
  ab.setAttribute('aria-pressed', String(!!v?.auto));
  ab.classList.toggle('is-on', !!v?.auto);
  const back = v?.room ? '房間列表' : '桌遊選單';
  const hubBtn = $('.bd-head [data-ui="hub"]');
  hubBtn.title = `回${back}`;
  hubBtn.setAttribute('aria-label', `回${back}`);
  hubBtn.querySelector('span').textContent = v?.room ? '\u00a0房間' : '\u00a0桌遊';
  homeButton($('.bd-home'), T[cur], !!T[cur].seat && isMine(T[cur].seat));
  const body = $('.bd-body');
  const keep = [...panel.querySelectorAll('[data-scroll]')].map((e) => [e.dataset.scroll, e.scrollTop, e.scrollLeft]);
  const top = body.scrollTop;
  const focus = document.activeElement?.closest?.('.bd-panel [data-k]')?.dataset.k;
  if (!v) body.innerHTML = '<p class="bd-loading">讀取牌桌…</p>';
  else if (v.status === 'playing') body.innerHTML = G.table(v.game, v) + awayHtml(v);
  else if (v.status === 'gameover' && G.live) body.innerHTML = G.table(v.game, v);
  else if (v.status === 'gameover') { body.innerHTML = overHtml(v, G); $('.bd-banner').hidden = true; }
  else body.innerHTML = lobbyHtml(v, G);
  $('.bd-sub').textContent = v?.game ? G.sub(v.game) : '';
  const modal = v?.status === 'playing' && !v.away ? G.modal(v.game, v) : '';
  const ov = $('.bd-modal-wrap');
  ov.hidden = !modal || !!ui.peek;
  ov.innerHTML = modal ? `<div class="bd-modal" role="dialog" data-scroll="modal"><button class="bd-peek" data-ui="peek" data-k="peek">先看牌桌</button>${modal}</div>` : '';
  $('.bd-back').hidden = !(modal && ui.peek);
  body.scrollTop = top;
  for (const [k, t, l] of keep) {
    const e = panel.querySelector(`[data-scroll="${k}"]`);
    if (e) { e.scrollTop = t; e.scrollLeft = l; }
  }
  if (v?.game) G.after?.(panel, v.game);
  syncEmote(panel);
  if (focus) panel.querySelector(`[data-k="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  tick();
}

const awayHtml = (v) => (v.paused ? `<div class="bd-away"><p>玩的人都離開了，牌局先暫停。</p>${v.can_disband ? '<button class="bd-btn bd-pri" data-op="disband">收掉這桌</button>' : ''}</div>`
  : v.away && !v.auto ? '<div class="bd-away"><p>你太久沒動作，現在由電腦代打。</p><button class="bd-btn bd-pri" data-op="join">我回來了</button></div>' : '');

/** 輪到我時手牌上方的倒數條；total = 這一步剛開始時剩幾秒 */
export function timeBar(v) {
  if (!v.game?.pending?.mine || !v.deadline) return '<i class="bd-tbar"></i>';
  const left = Math.max(0, secsTo(v.deadline));
  ui.barTotal = Math.max(ui.barTotal || 1, left);
  return `<i class="bd-tbar is-on" style="animation-duration:${ui.barTotal.toFixed(2)}s;animation-delay:${(left - ui.barTotal).toFixed(2)}s"></i>`;
}

function memberHtml(m, v, i) {
  const rate = m.games ? `${m.games} 場 ${m.wins} 勝${m.draws ? ` ${m.draws} 和` : ''}，勝率 ${Math.round((m.wins * 100) / m.games)}%` : m.bot ? '電腦玩家' : '還沒有紀錄';
  return `<li data-uid="${esc(m.uid)}"><span class="bd-no">${i + 1}</span><span class="bd-mname">${m.bot ? '🤖 ' : ''}${esc(m.name)}${m.uid === v.my_uid ? '（你）' : ''}</span>
    ${m.uid === v.host ? '<span class="bd-chip">房主</span>' : ''}<span class="bd-rate">${rate}</span>${v.members.some((x) => x.total) ? `<span class="bd-total" title="這一桌的累計分數">${signed(m.total)}</span>` : ''}</li>`;
}

function lobbyHtml(v, G) {
  let btns = '';
  if (!v.logged_in) btns = '<p class="bd-note">要先授權登入才能玩。重開 Activity，在跳出的視窗按「授權」。</p>';
  else if (v.room) {
    const full = v.members.length >= v.max;
    const bot = v.members.some((m) => m.bot);
    btns = (v.is_host ? `<button class="bd-btn bd-pri" data-op="start"${v.why ? ' disabled' : ''}>開始遊戲</button>
        <button class="bd-btn" data-op="add_bot"${full ? ' disabled' : ''}>🤖 加電腦</button>
        ${bot ? '<button class="bd-btn" data-op="remove_bot">減電腦</button>' : ''}` : '')
      + (v.joined ? '<button class="bd-btn" data-op="leave">離開</button>' : full && !bot ? '' : `<button class="bd-btn bd-pri" data-op="join">${full ? '加入，電腦讓位' : '加入'}</button>`);
  }
  const list = `<ol class="bd-members">${v.members.map((m, i) => memberHtml(m, v, i)).join('')}</ol>`;
  const hint = v.status !== 'lobby' ? '' : v.joined ? (v.why || (v.is_host ? '' : '等房主開始遊戲')) : v.members.length >= v.max ? '座位滿了，留在這裡就能觀戰。' : '';
  const reset = v.is_host && v.members.some((m) => m.total) ? '<button class="bd-btn bd-quiet" data-op="reset">分數歸零</button>' : '';
  const crowd = v.watchers?.length ? `<p class="bd-note">👀 ${v.watchers.map(esc).join('、')} 在看</p>` : '';
  return `<div class="bd-lobby" data-n="${v.members.length}">
    <div class="bd-hero">${art(`${G.art}_logo`, G.icon, 'bd-logo')}<h2>${G.name}</h2><p>${G.hero}</p>
      <p class="bd-facts">${G.players}，${G.time}</p><button class="bd-btn bd-quiet" data-ui="rules">📖 看規則</button></div>
    ${!v.room ? `<div class="bd-card"><h3>房間</h3>${v.logged_in ? listHtml(v, 'bd-btn', 'bd-pri') : btns}</div>`
      : `<div class="bd-card"><h3><span class="bd-room"><span>${esc(hostOf(v))}</span> 的房間</span><small>${v.members.length}/${v.max}</small>${reset}</h3>${list}
      ${G.options ? G.options(v) : ''}
      ${hint ? `<p class="bd-note">${esc(hint)}</p>` : ''}${crowd}<div class="bd-row">${btns}</div></div>`}
  </div>`;
}

function overHtml(v, G) {
  const g = v.game;
  const won = g.me !== null && g.winners.includes(g.me);
  return `<div class="bd-over"><div class="bd-over-h"><div><h2>${won ? '你贏了！' : '這局結束'}</h2><p>${esc(g.win_text)}</p></div>
    ${v.joined ? '<div class="bd-row"><button class="bd-btn bd-pri" data-op="start">再來一局</button><button class="bd-btn" data-op="lobby">回大廳</button></div>' : ''}</div>
    ${G.result(g, v)}</div>`;
}

const mmss = (left) => `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`;
function tick() {
  if (!panel || panel.hidden) return;
  const el = $('.bd-timer');
  const v = views[cur];
  const left = v?.deadline ? Math.max(0, Math.ceil(secsTo(v.deadline))) : 0;
  const urgent = left <= 15 && !!v?.game?.pending?.mine;
  for (const c of panel.querySelectorAll('[data-left]')) {        // 對弈：兩個人各自的鐘
    c.textContent = mmss(c.dataset.run ? left : Number(c.dataset.left));
    c.classList.toggle('bd-urgent', !!c.dataset.run && left <= 15);
  }
  // 對弈有自己的鐘；不計時的局只有快超時才提醒
  const hide = GAMES[cur]?.ownClock && (v?.game?.players[0].left !== null || left > 60);
  el.hidden = !(v?.status === 'playing' && v.deadline) || hide;
  if (el.hidden) return;
  el.textContent = left >= 60 ? mmss(left) : `${left} 秒`;
  el.classList.toggle('bd-urgent', urgent);
}

// ── 選單 ──
function hubHtml() {
  const box = (key, G, room, logo) => {
    const st = briefText(room);
    return `<article class="hub-game" data-game="${key}"><button class="hub-open" data-open="${key}">${art(logo, G.icon, 'hub-logo')}
      <span class="hub-t"><b>${G.name}</b><span>${G.tag}</span><small><i>${G.players}</i><i>${G.time}</i></small></span>${st ? `<em>${st}</em>` : ''}</button>
      <button class="hub-rules" data-hrules="${key}">📖 規則</button></article>`;
  };
  return `<div class="hub-box"><header><h2>桌遊</h2>${bellHtml('hub-bell', true)}<button class="hub-close" aria-label="關閉桌遊選單">✕</button></header>
    <div class="hub-shelf">${box('frontier', FRONTIER, frontierBrief(), FRONTIER.logo)}${Object.entries(GAMES).map(([k, G]) => box(k, G, hubRooms[k], `${G.art}_logo`)).join('')}</div></div>`;
}
function openHub() {
  hub.hidden = false;
  lockPortrait('hub', true);
  hub.innerHTML = hubHtml();
  sendBoard('', 'hub').then((d) => { hubRooms = d.rooms || {}; if (!hub.hidden) hub.innerHTML = hubHtml(); }).catch(() => {});
}
function closeHub() {
  hub.hidden = true;
  lockPortrait('hub', false);
}
function openGame(key) {
  if (key === 'frontier') openFrontier(); else lockPortrait('boards', true);
  closeHub();
  if (key === 'frontier') return;
  cur = key;
  T[key].at = 'auto';                 // 有坐下就直接回自己那桌
  uiSeq = null;
  for (const k of Object.keys(ui)) delete ui[k];
  panel.hidden = false;
  $('.bd-bg').innerHTML = GAMES[key].nobg ? '' : `<img src="board_art/${GAMES[key].art}_bg.webp" alt="">`;
  render();
  badge();
  refresh(key);
}
function closePanel() {
  closeEmote(panel);
  if (cur) { sendBoard(cur, 'watch', { on: false }).catch(() => {}); T[cur].at = 'auto'; }
  panel.hidden = true;
  cur = null;
  lockPortrait('boards', false);
  badge();
}
/** 換到第 no 桌(0 = 房間列表) */
function go(no) {
  T[cur].at = no;
  refresh(cur);
}
const refresh = (key) => sendBoard(key, key === cur ? 'watch' : 'state', { room: T[key].at }).then((v) => apply(key, v)).catch((e) => { if (cur === key && !e.offline) showErr(e.message); });   // 還沒連上：連上後 ready 會再抓

function release() {
  const late = hold?.late;
  hold = null;
  if (late) setTimeout(render);                   // 等這一下的 click 先處理完
}

function onClick(ev) {
  const t = ev.target.closest('button, [data-act]');
  if (!t || t.disabled) return;
  // 剛換步驟 150ms 內的點擊是衝著舊畫面來的(連點兩下「抽牌」，第二下不能變成「留著」)。data-any：什麼時候按都算(選牌、喊 UNO)
  if (ev.detail && !t.dataset.ui && !('any' in t.dataset) && (press?.[0] !== uiSeq || press[1] - seqAt < 150)) return;
  $('.bd-banner').hidden = true;      // 開始操作就別擋著
  if (t.dataset.op) { send(t.dataset.op); return; }
  if (t.dataset.room) { go(Number(t.dataset.room)); return; }
  if (t.dataset.roomJoin) { send('join', { room: Number(t.dataset.roomJoin) }); return; }
  if ('roomNew' in t.dataset) { send('new'); return; }
  const u = t.dataset.ui;
  if (u === 'rules') { openRules(cur); return; }
  if (u === 'auto') { send('auto', { on: !views[cur]?.auto }); return; }
  if (u === 'peek') { ui.peek = !ui.peek; render(); return; }
  if (u === 'close') { closePanel(); return; }
  if (u === 'hub') { if (views[cur]?.room) go(0); else { openHub(); closePanel(); } return; }
  if (u === 'disband') {
    if (t.dataset.arm) { delete t.dataset.arm; t.textContent = '解散'; send('disband'); return; }
    t.dataset.arm = '1';
    t.textContent = '確定解散？';
    setTimeout(() => { delete t.dataset.arm; t.textContent = '解散'; }, 3000);
    return;
  }
  const v = views[cur];
  if (v?.game && t.dataset.act) GAMES[cur].click(t.dataset, v.game);
}

export function initBoards(openKey = '') {
  hub = document.createElement('section');
  hub.className = 'hub';
  hub.hidden = true;
  hub.setAttribute('role', 'dialog');
  hub.setAttribute('aria-label', '桌遊選單');
  panel = document.createElement('section');
  panel.className = 'bd-panel';
  panel.hidden = true;
  panel.innerHTML = `<div class="bd-bg" aria-hidden="true"></div>
    <header class="bd-head"><button class="bd-btn bd-quiet" data-ui="hub" title="回桌遊選單" aria-label="回桌遊選單">‹<span>&nbsp;桌遊</span></button><b class="bd-name"></b><span class="bd-sub"></span>
      <span class="bd-timer" hidden></span><button class="bd-btn bd-pri bd-home" hidden></button><button class="bd-btn bd-quiet bd-disband" data-ui="disband" hidden>解散</button><button class="bd-btn bd-quiet bd-auto-btn" data-ui="auto" aria-pressed="false" title="電腦代打" aria-label="電腦代打" hidden>🤖<span>&nbsp;代打</span></button>${emoteBtnHtml('bd-btn bd-quiet')}${bellHtml('bd-btn bd-quiet')}
      <button class="bd-btn bd-quiet" data-ui="rules" aria-label="規則">📖<span>&nbsp;規則</span></button><button class="bd-btn bd-quiet" data-ui="close" aria-label="關閉">✕</button></header>
    <div class="bd-err" role="alert" hidden></div><div class="bd-body"></div>
    <div class="bd-modal-wrap" hidden></div><button class="bd-btn bd-pri bd-back" data-ui="peek" hidden>回到選擇</button>
    <div class="bd-banner" role="status" hidden></div>`;
  document.body.append(hub, panel);
  attachEmote(panel, {
    getCtx: () => ({
      visible: !panel.hidden && !!cur,
      game: cur,
      room: views[cur]?.room || 0,
      myUid: views[cur]?.my_uid || null,
      loggedIn: !!views[cur]?.logged_in,
    }),
    send: (room, to, emoji) => {
      if (cur) sendBoard(cur, 'emote', { room, to, emoji }).catch(() => {});
    },
  });
  for (const el of [hub, panel]) {
    el.addEventListener('error', (ev) => {
      if (ev.target.tagName !== 'IMG') return;
      const box = ev.target.closest('.bd-art'), src = ev.target.getAttribute('src');
      if (!box) { ev.target.remove(); return; }
      box.classList.add('bd-noart'); box.dataset.pic = src; picFailed(src, artBack);
    }, true);
  }
  panel.addEventListener('pointerdown', (ev) => {
    press = [uiSeq, performance.now()];
    if (ev.target.closest('button, label, [data-act]')) hold = { late: false };
  }, true);
  window.addEventListener('pointerup', release, true);
  window.addEventListener('pointercancel', release, true);
  window.addEventListener('pointermove', (ev) => { if (hold && !ev.buttons) release(); }, true);
  window.addEventListener('blur', release);
  // 視窗大小變了要重新對尺寸。只聽 resize 不夠：從小視窗放大回來時，resize 比解除隱藏(html.pip)早發生，那時量到的都是 0
  const refit = () => { if (cur && panel.clientWidth && views[cur]?.game) GAMES[cur].after?.(panel, views[cur].game); };
  window.addEventListener('resize', refit);
  new ResizeObserver(refit).observe(panel);
  panel.addEventListener('click', onClick);
  panel.addEventListener('change', (ev) => {
    const o = ev.target.dataset?.opt;
    if (o) send('options', { options: { [o]: ev.target.type === 'radio' ? ev.target.value : ev.target.checked } });
  });
  hub.addEventListener('click', (ev) => {
    const o = ev.target.closest('[data-open]');
    const r = ev.target.closest('[data-hrules]');
    if (o) openGame(o.dataset.open);
    else if (r) openRules(r.dataset.hrules);
    else if (ev.target === hub || ev.target.closest('.hub-close')) closeHub();
  });
  document.addEventListener('keydown', (ev) => {
    if (ev.key !== 'Escape') return;
    if (closeRules()) { ev.stopImmediatePropagation(); return; }
    if (!hub.hidden) { closeHub(); return; }
    if (cur && views[cur]?.game && ui.look) { delete ui.look; render(); }      // 放大看的牌
  }, true);
  document.body.insertAdjacentHTML('beforeend', CARD_SPRITE);
  for (const f of new Set(Object.values(GAMES).map((G) => G.init).filter(Boolean))) f(panel, () => (panel.hidden ? null : views[cur]?.game));
  fab = setFrontierFab(openHub);
  setInterval(tick, 500);
  onBoard({
    push: apply,
    ready: () => {              // 登入完成 / 重新連線：抓最新狀態
      for (const k of Object.keys(GAMES)) refresh(k);
    },
  });
  if (GAMES[openKey]) openGame(openKey);
}
