// 桌遊共用外殼：選單、大廳、倒數、大字提示、規則頁入口。霧港議會 / 暮影王庭的牌桌在 board_harbor.js / board_dusk.js。
// 協定見 tools/BOARD_PROTOCOL.md。瀏覽器測試：tools/board_devserver.py。
import { sendBoard, onBoard } from './live.js';
import { frontierBrief, openFrontier, setFrontierFab } from './frontier.js';
import { closeRules, openRules } from './board_rules.js';
import { harbor } from './board_harbor.js';
import { dusk } from './board_dusk.js';

export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const GAMES = {
  harbor: { ...harbor, name: '霧港議會', icon: '🌫️', players: '2–8 人', time: '30–60 分', tag: '選角色、蓋城市', art: 'hb', hero: '偷偷選一個角色，蓋出最值錢的城市' },
  dusk: { ...dusk, name: '暮影王庭', icon: '🌆', players: '5–10 人', time: '20–40 分', tag: '抓內鬼、組隊投票', art: 'dk', hero: '圓桌上有人在說謊，靠討論和投票找出來' },
};
const FRONTIER = { name: '荒野槍聲', icon: '🤠', players: '4–7 人（擴充 3–8）', time: '30–60 分', tag: '隱藏身分、互相開火', logo: 'frontier_art/logo.webp' };

// ── 插圖(缺圖自動退回 emoji) ──
const badArt = new Set();
export function art(name, fallback, cls = '') {
  const src = name.includes('/') ? name : `board_art/${name}.webp`;
  const fb = `<span class="bd-fb" aria-hidden="true">${esc(fallback)}</span>`;
  return badArt.has(src) ? `<span class="bd-art ${cls} bd-noart">${fb}</span>`
    : `<span class="bd-art ${cls}"><img src="${src}" alt="" draggable="false">${fb}</span>`;
}

let hub, panel, fab;
let cur = null;                 // 目前打開的遊戲 key
const views = {};               // key → 最後一份 RoomView
const seenEvent = {};           // key → 已播過的大字提示 seq
let skew = 0;                   // 伺服器時間 - 本機時間(秒)
let busy = false;
let hubRooms = {};
let errTimer, bannerTimer;
export const ui = {};           // 目前遊戲的暫存選取狀態(換步驟就清空)
let uiSeq = null;

const $ = (sel) => panel.querySelector(sel);

export async function send(op, args = {}, game = cur) {
  if (busy) return;
  busy = true;
  panel.classList.add('bd-busy');
  try {
    apply(game, await sendBoard(game, op, args));
  } catch (e) {
    showErr(e.message || '操作失敗');
    if (op === 'act') sendBoard(game, 'state').then((v) => apply(game, v)).catch(() => {});
  } finally {
    busy = false;
    panel.classList.remove('bd-busy');
  }
}
export const act = (action) => send('act', { seq: views[cur]?.game?.step_seq, action });

function showErr(text) {
  const el = $('.bd-err');
  el.textContent = text;
  el.hidden = false;
  clearTimeout(errTimer);
  errTimer = setTimeout(() => { el.hidden = true; }, 3500);
}

function apply(key, v) {
  if (!v || !GAMES[key]) return;
  views[key] = v;
  if (v.now) skew = v.now - Date.now() / 1000;
  const g = v.game;
  const ev = g?.event;
  if (!g) seenEvent[key] = 0;
  else if (ev && ev.seq !== seenEvent[key]) {
    if (seenEvent[key] !== undefined && ev.seq > seenEvent[key] && cur === key) banner(ev);
    seenEvent[key] = ev.seq;
  } else if (!ev) seenEvent[key] = 0;
  badge();
  if (cur === key) {
    const seq = `${key}:${v.status}:${g?.step_seq}`;
    if (seq !== uiSeq) { uiSeq = seq; for (const k of Object.keys(ui)) if (!k.startsWith('keep')) delete ui[k]; }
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

function badge() {
  const mine = Object.values(views).some((v) => v.status === 'playing' && v.game?.pending?.mine && !v.away);
  fab?.classList.toggle('bd-ping', mine && !cur);
}

// ── 畫面 ──
export function render() {
  const v = views[cur];
  if (!cur || panel.hidden) return;
  panel.dataset.game = cur;
  const G = GAMES[cur];
  $('.bd-name').textContent = `${G.icon} ${G.name}`;
  $('.bd-disband').hidden = !v?.can_disband;
  const body = $('.bd-body');
  const keep = [...panel.querySelectorAll('[data-scroll]')].map((e) => [e.dataset.scroll, e.scrollTop, e.scrollLeft]);
  const top = body.scrollTop;
  const focus = document.activeElement?.closest?.('.bd-panel [data-k]')?.dataset.k;
  if (!v) body.innerHTML = '<p class="bd-loading">讀取牌桌…</p>';
  else if (v.status === 'playing') body.innerHTML = G.table(v.game, v) + awayHtml(v);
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
  const now = panel.querySelector('.hb-track .is-now');       // 手機上角色條要捲：跟著目前叫到的角色
  if (now) now.parentElement.scrollLeft = now.offsetLeft - now.parentElement.offsetLeft - 60;
  if (focus) panel.querySelector(`[data-k="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  tick();
}

const awayHtml = (v) => (v.away ? '<div class="bd-away"><p>你太久沒動作，現在由電腦代打。</p><button class="bd-btn bd-pri" data-op="join">我回來了</button></div>' : '');

function memberHtml(m, v, i) {
  const rate = m.games ? `${m.games} 場 ${m.wins} 勝，勝率 ${Math.round((m.wins * 100) / m.games)}%` : m.bot ? '電腦玩家' : '還沒有紀錄';
  return `<li><span class="bd-no">${i + 1}</span><span class="bd-mname">${m.bot ? '🤖 ' : ''}${esc(m.name)}${m.uid === v.my_uid ? '（你）' : ''}</span>
    ${m.uid === v.host ? '<span class="bd-chip">房主</span>' : ''}<span class="bd-rate">${rate}</span></li>`;
}

function lobbyHtml(v, G) {
  let btns;
  if (!v.logged_in) btns = '<p class="bd-note">要先授權登入才能玩。重開 Activity，在跳出的視窗按「授權」。</p>';
  else if (v.status === 'none') btns = '<button class="bd-btn bd-pri" data-op="join">開一桌</button>';
  else {
    const full = v.members.length >= v.max;
    btns = (v.is_host ? `<button class="bd-btn bd-pri" data-op="start"${v.why ? ' disabled' : ''}>開始遊戲</button>
        <button class="bd-btn" data-op="add_bot"${full ? ' disabled' : ''}>🤖 加電腦</button>
        ${v.members.some((m) => m.bot) ? '<button class="bd-btn" data-op="remove_bot">減電腦</button>' : ''}` : '')
      + (v.joined ? '<button class="bd-btn" data-op="leave">離開</button>' : `<button class="bd-btn bd-pri" data-op="join"${full ? ' disabled' : ''}>加入牌桌</button>`);
  }
  const list = v.members.length ? `<ol class="bd-members">${v.members.map((m, i) => memberHtml(m, v, i)).join('')}</ol>` : '<p class="bd-note">還沒有人開桌。</p>';
  const hint = v.status === 'lobby' && v.joined ? (v.why || (v.is_host ? '' : '等房主開始遊戲')) : '';
  return `<div class="bd-lobby">
    <div class="bd-hero">${art(`${G.art}_logo`, G.icon, 'bd-logo')}<h2>${G.name}</h2><p>${G.hero}</p>
      <p class="bd-facts">${G.players}，${G.time}</p><button class="bd-btn bd-quiet" data-ui="rules">📖 看規則</button></div>
    <div class="bd-card"><h3>牌桌（${v.members.length}/${v.max}）</h3>${list}
      ${v.status === 'lobby' && G.options ? G.options(v) : ''}
      ${hint ? `<p class="bd-note">${esc(hint)}</p>` : ''}<div class="bd-row">${btns}</div></div>
  </div>`;
}

function overHtml(v, G) {
  const g = v.game;
  const won = g.me !== null && g.winners.includes(g.me);
  return `<div class="bd-over"><div class="bd-over-h"><h2>${g.me === null ? '這局結束' : won ? '你贏了！' : '這局結束'}</h2><p>${esc(g.win_text)}</p></div>
    ${G.result(g)}
    ${v.joined ? '<div class="bd-row"><button class="bd-btn bd-pri" data-op="start">再來一局</button><button class="bd-btn" data-op="lobby">回大廳</button></div>' : ''}</div>`;
}

function tick() {
  if (!panel || panel.hidden) return;
  const el = $('.bd-timer');
  const v = views[cur];
  el.hidden = !(v?.status === 'playing' && v.deadline);
  if (el.hidden) return;
  const left = Math.max(0, Math.ceil(v.deadline - Date.now() / 1000 - skew));
  el.textContent = left >= 60 ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}` : `${left} 秒`;
  el.classList.toggle('bd-urgent', left <= 10 && !!v.game?.pending?.mine);
}

// ── 選單 ──
function hubHtml() {
  const fr = frontierBrief();
  const row = (key, G, room, logo) => {
    const st = !room || room.status === 'none' ? '' : room.status === 'playing' ? `進行中，${room.n} 人` : `等人中，${room.n} 人`;
    return `<div class="hub-game" data-game="${key}"><button class="hub-open" data-open="${key}">${art(logo, G.icon, 'hub-logo')}
      <span class="hub-t"><b>${G.name}</b><span>${G.tag}</span><small>${G.players}，${G.time}</small>${st ? `<em>${st}</em>` : ''}</span></button>
      <button class="hub-rules" data-hrules="${key}">📖 規則</button></div>`;
  };
  return `<div class="hub-box"><header><h2>桌遊</h2><button class="hub-close" aria-label="關閉桌遊選單">✕</button></header>
    ${row('harbor', GAMES.harbor, hubRooms.harbor, 'hb_logo')}${row('dusk', GAMES.dusk, hubRooms.dusk, 'dk_logo')}${row('frontier', FRONTIER, fr, FRONTIER.logo)}</div>`;
}
function openHub() {
  hub.hidden = false;
  hub.innerHTML = hubHtml();
  sendBoard('', 'hub').then((d) => { hubRooms = d.rooms || {}; if (!hub.hidden) hub.innerHTML = hubHtml(); }).catch(() => {});
}
function openGame(key) {
  hub.hidden = true;
  if (key === 'frontier') { openFrontier(); return; }
  cur = key;
  uiSeq = null;
  for (const k of Object.keys(ui)) delete ui[k];
  panel.hidden = false;
  $('.bd-bg').innerHTML = `<img src="board_art/${GAMES[key].art}_bg.webp" alt="">`;
  render();
  badge();
  refresh(key);
}
function closePanel() {
  panel.hidden = true;
  cur = null;
  badge();
}
const refresh = (key) => sendBoard(key, 'state').then((v) => apply(key, v)).catch((e) => { if (cur === key && !e.offline) showErr(e.message); });   // 還沒連上：連上後 ready 會再抓

function onClick(ev) {
  const t = ev.target.closest('button, [data-act]');
  if (!t || t.disabled) return;
  $('.bd-banner').hidden = true;      // 開始操作就別擋著
  if (t.dataset.op) { send(t.dataset.op); return; }
  const u = t.dataset.ui;
  if (u === 'rules') { openRules(cur); return; }
  if (u === 'peek') { ui.peek = !ui.peek; render(); return; }
  if (u === 'close') { closePanel(); return; }
  if (u === 'hub') { closePanel(); openHub(); return; }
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
    <header class="bd-head"><button class="bd-btn bd-quiet" data-ui="hub" title="回桌遊選單">‹ 桌遊</button><b class="bd-name"></b><span class="bd-sub"></span>
      <span class="bd-timer" hidden></span><button class="bd-btn bd-quiet bd-disband" data-ui="disband" hidden>解散</button>
      <button class="bd-btn bd-quiet" data-ui="rules">📖 規則</button><button class="bd-btn bd-quiet" data-ui="close" aria-label="關閉">✕</button></header>
    <div class="bd-err" role="alert" hidden></div><div class="bd-body"></div>
    <div class="bd-modal-wrap" hidden></div><button class="bd-btn bd-pri bd-back" data-ui="peek" hidden>回到選擇</button>
    <div class="bd-banner" role="status" hidden></div>`;
  document.body.append(hub, panel);
  for (const el of [hub, panel]) {
    el.addEventListener('error', (ev) => {
      if (ev.target.tagName !== 'IMG') return;
      badArt.add(ev.target.getAttribute('src'));
      const box = ev.target.closest('.bd-art');
      if (box) box.classList.add('bd-noart'); else ev.target.remove();
    }, true);
  }
  panel.addEventListener('click', onClick);
  panel.addEventListener('change', (ev) => {
    const o = ev.target.dataset?.opt;
    if (o) send('options', { options: { [o]: ev.target.checked } });
  });
  hub.addEventListener('click', (ev) => {
    const o = ev.target.closest('[data-open]');
    const r = ev.target.closest('[data-hrules]');
    if (o) openGame(o.dataset.open);
    else if (r) openRules(r.dataset.hrules);
    else if (ev.target === hub || ev.target.closest('.hub-close')) hub.hidden = true;
  });
  document.addEventListener('keydown', (ev) => {
    if (ev.key !== 'Escape') return;
    if (closeRules()) { ev.stopImmediatePropagation(); return; }
    if (!hub.hidden) hub.hidden = true;
  }, true);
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
