// 桌遊丟表情：boards.js 與 frontier.js 共用。
// 展開後點別人的座位就拋一個表情過去，打中時座位抖動、播 WebAudio 搞笑短音（不受 🔔 靜音影響）。
import { onEmote, toast } from './live.js';
import { withAudio } from './sound.js';

export const EMOTE_LIST = ['⏰', '🐢', '🍅', '💩', '🐔', '💣', '👏', '😂'];
const MAX_ACTIVE = 30;
const MAX_VOICES = 6;
const RATE_MS = 1000;
const RATE_LIMIT = 2;

let selected = EMOTE_LIST[0];
let openPanel = null;          // 正在丟表情的面板(座位有虛線框)
let choosing = false;          // 表情列開著。選好就收起來，才不會蓋住右上角的座位
let knownMyUid = null;
let layer = null;
let activeVoices = 0;
let noiseCache = null;          // { ctx, buf }：共用的白噪音 buffer
const sentTimes = [];
const panels = new Map();       // panel → { getCtx, send }

const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

export function setMyUid(uid) {
  if (uid) knownMyUid = String(uid);
}

/** 標題列的 😀 開關按鈕 */
export const emoteBtnHtml = (cls = '') => `<button class="em-toggle ${cls}" type="button" data-em-toggle aria-expanded="false" aria-label="丟表情" title="丟表情" hidden>😀</button>`;

function ensureLayer() {
  if (layer && layer.isConnected) return layer;
  layer = document.createElement('div');
  layer.className = 'em-layer';
  layer.setAttribute('aria-hidden', 'true');
  document.body.appendChild(layer);
  return layer;
}

function allowSend() {
  const now = performance.now();
  while (sentTimes.length && now - sentTimes[0] >= RATE_MS) sentTimes.shift();
  if (sentTimes.length >= RATE_LIMIT) return false;
  sentTimes.push(now);
  return true;
}

/** 掛到桌遊面板或荒野槍聲面板上 */
export function attachEmote(panel, { getCtx, send }) {
  if (panels.has(panel)) return;
  panels.set(panel, { getCtx, send });

  const tray = document.createElement('div');
  tray.className = 'em-tray';
  tray.setAttribute('role', 'toolbar');
  tray.setAttribute('aria-label', '選擇要丟的表情');
  tray.hidden = true;
  tray.innerHTML = EMOTE_LIST.map((e) => `<button class="em-opt" type="button" data-em="${e}" aria-pressed="${e === selected}" title="選 ${e}，再點別人座位丟出去">${e}</button>`).join('');
  panel.appendChild(tray);

  // capture 階段攔截：展開時點別人座位只丟表情，不觸發原本的選目標 / 抓人 / 選隊員
  panel.addEventListener('click', (ev) => {
    const tog = ev.target.closest?.('[data-em-toggle]');
    if (tog && panel.contains(tog)) {
      ev.stopImmediatePropagation();
      ev.preventDefault();
      openPanel = openPanel === panel ? null : panel;
      choosing = !!openPanel;
      syncEmote(panel);
      return;
    }
    const opt = ev.target.closest?.('[data-em]');
    if (opt && panel.contains(opt)) {
      ev.stopImmediatePropagation();
      ev.preventDefault();
      const e = opt.dataset.em;
      if (EMOTE_LIST.includes(e)) {
        selected = e;
        choosing = false;
        syncEmote(panel);
      }
      return;
    }
    if (openPanel !== panel) return;
    const ctx = getCtx();
    if (!ctx?.visible || !ctx?.loggedIn || !ctx?.room) return;
    const seat = ev.target.closest?.('[data-uid]');
    if (!seat || !panel.contains(seat)) return;
    const to = seat.dataset.uid;
    if (!to || to === ctx.myUid) return;
    ev.stopImmediatePropagation();
    ev.preventDefault();
    if (choosing) { choosing = false; syncEmote(panel); }
    if (!allowSend()) return;
    send(ctx.room, to, selected);
  }, true);
}

/** 每次 render 或收合時更新按鈕、表情列、可丟座位的虛線框 */
export function syncEmote(panel) {
  const entry = panels.get(panel);
  if (!entry) return;
  const ctx = entry.getCtx();
  if (ctx?.myUid) knownMyUid = String(ctx.myUid);
  const canUse = !!(ctx?.visible && ctx?.loggedIn && ctx?.room);
  if (!canUse && openPanel === panel) openPanel = null;
  const isOpen = openPanel === panel && canUse;
  const tog = panel.querySelector('[data-em-toggle]');
  if (tog) {
    tog.hidden = !canUse;
    tog.setAttribute('aria-expanded', String(isOpen));
    tog.classList.toggle('is-on', isOpen);
    tog.textContent = isOpen ? selected : '😀';
    tog.title = isOpen ? '點別人的座位就丟出去，再按這裡結束' : '丟表情';
  }
  const tray = panel.querySelector('.em-tray');
  if (tray) {
    tray.hidden = !isOpen || !choosing;
    for (const b of tray.querySelectorAll('[data-em]')) {
      b.setAttribute('aria-pressed', String(b.dataset.em === selected));
    }
  }
  for (const el of panel.querySelectorAll('[data-uid]')) {
    el.classList.toggle('em-pick', isOpen && !!el.dataset.uid && el.dataset.uid !== ctx?.myUid);
  }
}

export function closeEmote(panel) {
  if (!panel || openPanel === panel) {
    openPanel = null;
    if (panel) syncEmote(panel);
  }
}

// ── WebAudio 搞笑短音合成（每種 0.15–0.5s，峰值 ≤ 0.15，隨機音高微調） ──
function getNoise(ctx) {
  if (noiseCache && noiseCache.ctx === ctx) return noiseCache.buf;
  const len = Math.floor(ctx.sampleRate * 0.5);
  const buf = ctx.createBuffer(1, len, ctx.sampleRate);
  const data = buf.getChannelData(0);
  for (let i = 0; i < len; i++) data[i] = Math.random() * 2 - 1;
  noiseCache = { ctx, buf };
  return buf;
}

function playSound(emoji) {
  if (activeVoices >= MAX_VOICES) return;
  const p = 0.91 + Math.random() * 0.18;       // 每次音高微調，連按才好笑
  const durMap = { '⏰': 0.36, '🐢': 0.48, '🍅': 0.22, '💩': 0.30, '🐔': 0.36, '💣': 0.48, '👏': 0.26, '😂': 0.44 };
  const dur = durMap[emoji] || 0.3;
  activeVoices += 1;
  setTimeout(() => { activeVoices = Math.max(0, activeVoices - 1); }, Math.ceil(dur * 1000) + 60);

  withAudio((ctx, dest) => {
    const t0 = ctx.currentTime + 0.01;
    const osc = (type, f0, f1, start, len, vol) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.type = type;
      o.frequency.setValueAtTime(f0, start);
      if (f1 !== f0) o.frequency.exponentialRampToValueAtTime(Math.max(30, f1), start + len);
      g.gain.setValueAtTime(0.0001, start);
      g.gain.exponentialRampToValueAtTime(vol, start + Math.min(0.012, len * 0.25));
      g.gain.exponentialRampToValueAtTime(0.0001, start + len);
      o.connect(g).connect(dest);
      o.start(start);
      o.stop(start + len + 0.02);
    };
    const noise = (filterType, f0, f1, q, start, len, vol) => {
      const src = ctx.createBufferSource(), flt = ctx.createBiquadFilter(), g = ctx.createGain();
      src.buffer = getNoise(ctx);
      flt.type = filterType;
      flt.Q.value = q;
      flt.frequency.setValueAtTime(f0, start);
      if (f1 !== f0) flt.frequency.exponentialRampToValueAtTime(Math.max(40, f1), start + len);
      g.gain.setValueAtTime(0.0001, start);
      g.gain.exponentialRampToValueAtTime(vol, start + Math.min(0.008, len * 0.2));
      g.gain.exponentialRampToValueAtTime(0.0001, start + len);
      src.connect(flt).connect(g).connect(dest);
      src.start(start);
      src.stop(start + len + 0.02);
    };

    if (emoji === '⏰') {
      // 鬧鐘鈴鈴：雙金屬高頻快速連敲
      for (let i = 0; i < 5; i++) {
        const s = t0 + i * 0.062;
        osc('sine', 1760 * p, 1760 * p, s, 0.052, 0.11);
        osc('triangle', 2380 * p, 2320 * p, s, 0.045, 0.065);
      }
    } else if (emoji === '🐢') {
      // 慢吞吞往下滑的嗚～
      osc('triangle', 430 * p, 155 * p, t0, 0.45, 0.14);
      osc('sine', 860 * p, 310 * p, t0, 0.42, 0.04);
    } else if (emoji === '🍅') {
      // 啪嘰：濕糊糊的拍扁聲
      noise('bandpass', 1500 * p, 260 * p, 2.2, t0, 0.17, 0.15);
      osc('sine', 240 * p, 78 * p, t0, 0.14, 0.11);
    } else if (emoji === '💩') {
      // 噗：搞笑低頻抖動噗聲
      const o = ctx.createOscillator(), lfo = ctx.createOscillator(), lg = ctx.createGain();
      const flt = ctx.createBiquadFilter(), g = ctx.createGain();
      o.type = 'sawtooth';
      o.frequency.setValueAtTime(145 * p, t0);
      o.frequency.exponentialRampToValueAtTime(62 * p, t0 + 0.27);
      lfo.frequency.value = 26 * p;
      lg.gain.value = 28;
      lfo.connect(lg).connect(o.frequency);
      flt.type = 'lowpass';
      flt.frequency.setValueAtTime(520 * p, t0);
      flt.frequency.exponentialRampToValueAtTime(220 * p, t0 + 0.27);
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(0.14, t0 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.28);
      o.connect(flt).connect(g).connect(dest);
      o.start(t0); lfo.start(t0);
      o.stop(t0 + 0.3); lfo.stop(t0 + 0.3);
      noise('lowpass', 700 * p, 260 * p, 1, t0 + 0.02, 0.18, 0.05);
    } else if (emoji === '🐔') {
      // 咯咯：兩聲雞叫
      for (const off of [0, 0.155]) {
        const s = t0 + off;
        const o = ctx.createOscillator(), flt = ctx.createBiquadFilter(), g = ctx.createGain();
        o.type = 'sawtooth';
        o.frequency.setValueAtTime(340 * p, s);
        o.frequency.exponentialRampToValueAtTime(760 * p, s + 0.045);
        o.frequency.exponentialRampToValueAtTime(290 * p, s + 0.125);
        flt.type = 'bandpass';
        flt.frequency.value = 980 * p;
        flt.Q.value = 3.2;
        g.gain.setValueAtTime(0.0001, s);
        g.gain.exponentialRampToValueAtTime(0.14, s + 0.015);
        g.gain.exponentialRampToValueAtTime(0.0001, s + 0.135);
        o.connect(flt).connect(g).connect(dest);
        o.start(s);
        o.stop(s + 0.15);
      }
    } else if (emoji === '💣') {
      // 咻～碰：先降調口哨再低沉爆炸
      osc('sine', 940 * p, 260 * p, t0, 0.17, 0.09);
      const boom = t0 + 0.17;
      osc('sine', 135 * p, 36 * p, boom, 0.27, 0.15);
      noise('lowpass', 950 * p, 140 * p, 1.2, boom, 0.29, 0.14);
    } else if (emoji === '👏') {
      // 拍手：兩下清脆掌聲
      for (const base of [0, 0.115]) {
        for (const micro of [0, 0.011, 0.022]) {
          noise('bandpass', 1350 * p, 900 * p, 1.8, t0 + base + micro, 0.055, 0.11);
        }
      }
    } else if (emoji === '😂') {
      // 哈哈哈：四聲亂跳音高
      const hops = [1.0, 1.24, 0.92, 1.35];
      for (let i = 0; i < hops.length; i++) {
        const s = t0 + i * 0.095;
        const f = (460 + Math.random() * 240) * hops[i] * p;
        osc('triangle', f, f * 0.72, s, 0.075, 0.13);
      }
    }
  }, Math.max(900, Math.ceil(dur * 1000) + 400));
}

// ── 畫面特效（只在 .em-layer 裡動 transform / opacity，不受 .bd-body 重畫影響） ──
function findSeat(panel, uid) {
  if (!uid) return null;
  for (const el of panel.querySelectorAll(`[data-uid="${CSS.escape(String(uid))}"]`)) {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) return el;
  }
  return null;
}

function seatCenter(panel, uid) {
  const el = findSeat(panel, uid);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return [r.left + r.width / 2, r.top + r.height / 2];
}

function shakeSeat(panel, uid) {
  if (calm()) return;
  const el = findSeat(panel, uid);
  if (!el || typeof el.animate !== 'function') return;
  // 保留原本的 transform（例如暮影圓桌座位的 translate(-50%, -50%)），也不加 class，重畫就不會卡住
  const base = getComputedStyle(el).transform;
  const pre = base && base !== 'none' ? `${base} ` : '';
  el.animate([
    { transform: `${pre}translate3d(0, 0, 0)` },
    { transform: `${pre}translate3d(-7px, -2px, 0) rotate(-2deg)` },
    { transform: `${pre}translate3d(7px, 2px, 0) rotate(2deg)` },
    { transform: `${pre}translate3d(-5px, 1px, 0) rotate(-1deg)` },
    { transform: `${pre}translate3d(4px, -1px, 0)` },
    { transform: `${pre}translate3d(0, 0, 0)` },
  ], { duration: 260, easing: 'ease-out' });
}

function spawnParticles(item, [x, y], specs) {
  for (const { cls, text, dx, dy, rot = 0, scale0 = 0.6, scale1 = 1, dur = 480, delay = 0 } of specs) {
    const p = document.createElement('span');
    p.className = `em-p ${cls || ''}`;
    if (text) p.textContent = text;
    item.appendChild(p);
    p.animate([
      { transform: `translate3d(${x}px, ${y}px, 0) translate(-50%, -50%) scale(${scale0}) rotate(0deg)`, opacity: 1 },
      { transform: `translate3d(${x + dx}px, ${y + dy}px, 0) translate(-50%, -50%) scale(${scale1}) rotate(${rot}deg)`, opacity: 0 },
    ], { duration: dur, delay, easing: 'cubic-bezier(.15, .75, .3, 1)', fill: 'forwards' });
  }
}

function impactEffect(item, fly, emoji, [x, y]) {
  const pos = (dx, dy, s = '1', r = 0) => `translate3d(${x + dx}px, ${y + dy}px, 0) translate(-50%, -50%) scale(${s}) rotate(${r}deg)`;
  let anim;
  if (emoji === '🍅' || emoji === '💩') {
    // 拍扁 + 噴汁 + 慢慢流下來
    const cls = emoji === '🍅' ? 'em-red' : 'em-brown';
    spawnParticles(item, [x, y], Array.from({ length: 6 }, (_, i) => {
      const a = (i / 6) * Math.PI * 2 + Math.random() * 0.4;
      const dist = 28 + Math.random() * 24;
      return { cls, dx: Math.cos(a) * dist, dy: Math.sin(a) * dist + 8, scale0: 0.9, scale1: 0.3, dur: 520 };
    }));
    anim = fly.animate([
      { transform: pos(0, 0, '1.45, 0.55', 0), opacity: 1 },
      { transform: pos(0, 4, '1.25, 0.72', 0), opacity: 1, offset: 0.22 },
      { transform: pos(0, 26, '1.05, 0.9', 3), opacity: 0.85, offset: 0.7 },
      { transform: pos(0, 46, '0.9, 1.05', 5), opacity: 0 },
    ], { duration: 760, easing: 'ease-in', fill: 'forwards' });
  } else if (emoji === '💣') {
    // 炸開：衝擊波圈 + 火星四射
    const ring = document.createElement('span');
    ring.className = 'em-ring';
    item.appendChild(ring);
    ring.animate([
      { transform: `translate3d(${x}px, ${y}px, 0) translate(-50%, -50%) scale(0.3)`, opacity: 0.95 },
      { transform: `translate3d(${x}px, ${y}px, 0) translate(-50%, -50%) scale(2.3)`, opacity: 0 },
    ], { duration: 420, easing: 'ease-out', fill: 'forwards' });
    spawnParticles(item, [x, y], Array.from({ length: 8 }, (_, i) => {
      const a = (i / 8) * Math.PI * 2 + Math.random() * 0.25;
      const dist = 42 + Math.random() * 28;
      return { cls: i % 2 ? 'em-fire' : 'em-gold', dx: Math.cos(a) * dist, dy: Math.sin(a) * dist, scale0: 1.1, scale1: 0.2, dur: 460 };
    }));
    fly.textContent = '💥';
    anim = fly.animate([
      { transform: pos(0, 0, '0.8'), opacity: 1 },
      { transform: pos(0, 0, '1.65', 8), opacity: 1, offset: 0.3 },
      { transform: pos(0, -10, '1.9', -6), opacity: 0 },
    ], { duration: 460, easing: 'ease-out', fill: 'forwards' });
  } else if (emoji === '⏰') {
    // 鬧鐘在頭上瘋狂震動響鈴
    spawnParticles(item, [x, y], [
      { cls: 'em-gold', dx: -30, dy: -26, dur: 380 },
      { cls: 'em-gold', dx: 30, dy: -26, dur: 380 },
      { cls: 'em-gold', dx: 0, dy: -38, dur: 400 },
    ]);
    anim = fly.animate([
      { transform: pos(0, 0, '1.25', -18), opacity: 1 },
      { transform: pos(-6, -6, '1.3', 18), opacity: 1, offset: 0.18 },
      { transform: pos(6, -8, '1.3', -16), opacity: 1, offset: 0.36 },
      { transform: pos(-5, -6, '1.25', 16), opacity: 1, offset: 0.54 },
      { transform: pos(4, -8, '1.2', -10), opacity: 0.9, offset: 0.72 },
      { transform: pos(0, -18, '0.9', 0), opacity: 0 },
    ], { duration: 640, easing: 'ease-out', fill: 'forwards' });
  } else if (emoji === '🐢') {
    // 懶洋洋彈一下再慢慢滑落
    const dir = Math.random() < 0.5 ? -1 : 1;
    anim = fly.animate([
      { transform: pos(0, 0, '1.15', 0), opacity: 1 },
      { transform: pos(dir * 16, -14, '1.05', dir * 18), opacity: 1, offset: 0.3 },
      { transform: pos(dir * 26, 10, '1', dir * 32), opacity: 0.85, offset: 0.68 },
      { transform: pos(dir * 32, 34, '0.85', dir * 42), opacity: 0 },
    ], { duration: 760, easing: 'ease-out', fill: 'forwards' });
  } else if (emoji === '🐔') {
    // 彈跳撲翅 + 羽毛飛出
    const dir = Math.random() < 0.5 ? -1 : 1;
    spawnParticles(item, [x, y], Array.from({ length: 5 }, (_, i) => ({
      cls: 'em-white', dx: (i - 2) * 16 + Math.random() * 8, dy: -22 - Math.random() * 20, scale0: 0.9, scale1: 0.4, dur: 520,
    })));
    anim = fly.animate([
      { transform: pos(0, 0, '1.25, 0.8', 0), opacity: 1 },
      { transform: pos(dir * 18, -32, '1.15', -dir * 20), opacity: 1, offset: 0.35 },
      { transform: pos(dir * 34, -8, '1.05', dir * 15), opacity: 0.9, offset: 0.68 },
      { transform: pos(dir * 46, 16, '0.8', dir * 35), opacity: 0 },
    ], { duration: 640, easing: 'ease-out', fill: 'forwards' });
  } else if (emoji === '👏') {
    // 雙拍放大 + 金色星點
    spawnParticles(item, [x, y], Array.from({ length: 6 }, (_, i) => {
      const a = (i / 6) * Math.PI * 2;
      return { cls: 'em-gold', dx: Math.cos(a) * 38, dy: Math.sin(a) * 38 - 6, scale0: 1, scale1: 0.3, dur: 480 };
    }));
    anim = fly.animate([
      { transform: pos(0, 0, '0.9', -10), opacity: 1 },
      { transform: pos(0, -6, '1.45', 8), opacity: 1, offset: 0.25 },
      { transform: pos(0, -8, '1.05', -8), opacity: 1, offset: 0.48 },
      { transform: pos(0, -14, '1.4', 6), opacity: 0.95, offset: 0.7 },
      { transform: pos(0, -24, '1.1', 0), opacity: 0 },
    ], { duration: 580, easing: 'ease-out', fill: 'forwards' });
  } else {
    // 😂：邊笑邊彈跳 + 笑淚飛出
    spawnParticles(item, [x, y], [
      { cls: 'em-blue', dx: -32, dy: -16, dur: 460 },
      { cls: 'em-blue', dx: 32, dy: -16, dur: 460 },
      { cls: 'em-blue', dx: -24, dy: -28, dur: 500, delay: 80 },
      { cls: 'em-blue', dx: 24, dy: -28, dur: 500, delay: 80 },
    ]);
    anim = fly.animate([
      { transform: pos(0, 0, '1.3', -12), opacity: 1 },
      { transform: pos(0, -22, '1.25', 14), opacity: 1, offset: 0.25 },
      { transform: pos(0, -4, '1.3', -14), opacity: 1, offset: 0.5 },
      { transform: pos(0, -20, '1.15', 10), opacity: 0.9, offset: 0.75 },
      { transform: pos(0, -28, '0.9', 0), opacity: 0 },
    ], { duration: 640, easing: 'ease-out', fill: 'forwards' });
  }
  anim.onfinish = () => item.remove();
}

function launchEmote(panel, m) {
  // 切到背景、縮成小窗時動畫不會跑，等不到「打中」：直接出聲，催人就是要這時候有用
  if (document.hidden || document.documentElement.classList.contains('pip')) { playSound(m.emoji); return; }
  const host = ensureLayer();
  while (host.childElementCount >= MAX_ACTIVE) host.firstElementChild.remove();
  const fromPos = seatCenter(panel, m.from) || [window.innerWidth / 2, window.innerHeight - 24];
  const toPos = seatCenter(panel, m.to) || [window.innerWidth / 2, window.innerHeight - 28];

  const item = document.createElement('div');
  item.className = 'em-item';
  const fly = document.createElement('span');
  fly.className = 'em-fly';
  fly.textContent = m.emoji;
  item.appendChild(fly);
  host.appendChild(item);

  if (calm()) {
    playSound(m.emoji);
    fly.animate([
      { transform: `translate3d(${toPos[0]}px, ${toPos[1]}px, 0) translate(-50%, -50%) scale(0.85)`, opacity: 0 },
      { transform: `translate3d(${toPos[0]}px, ${toPos[1]}px, 0) translate(-50%, -50%) scale(1.15)`, opacity: 1, offset: 0.18 },
      { transform: `translate3d(${toPos[0]}px, ${toPos[1]}px, 0) translate(-50%, -50%) scale(1.1)`, opacity: 1, offset: 0.72 },
      { transform: `translate3d(${toPos[0]}px, ${toPos[1]}px, 0) translate(-50%, -50%) scale(1)`, opacity: 0 },
    ], { duration: 760, easing: 'ease-out', fill: 'forwards' }).onfinish = () => item.remove();
    return;
  }

  // 二次貝茲拋物線
  const [x0, y0] = fromPos;
  const [x1, y1] = toPos;
  const dist = Math.hypot(x1 - x0, y1 - y0);
  const arc = Math.min(190, Math.max(65, dist * 0.34));
  const cx = (x0 + x1) / 2;
  const cy = Math.min(y0, y1) - arc;
  const spin = m.emoji === '🐢' ? 90 : (x1 >= x0 ? 1 : -1) * 300;
  const steps = 12;
  const frames = [];
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const u = 1 - t;
    const x = u * u * x0 + 2 * u * t * cx + t * t * x1;
    const y = u * u * y0 + 2 * u * t * cy + t * t * y1;
    const s = 0.75 + Math.sin(t * Math.PI) * 0.45 + t * 0.25;
    frames.push({
      transform: `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) translate(-50%, -50%) scale(${s.toFixed(2)}) rotate(${(spin * t).toFixed(0)}deg)`,
      opacity: i === 0 ? 0.5 : 1,
    });
  }
  const flightMs = m.emoji === '🐢' ? 520 : 370;
  const flight = fly.animate(frames, { duration: flightMs, easing: 'linear', fill: 'forwards' });
  flight.onfinish = () => {
    if (!item.isConnected) return;
    const hitPos = seatCenter(panel, m.to) || toPos;
    shakeSeat(panel, m.to);
    playSound(m.emoji);
    impactEffect(item, fly, m.emoji, hitPos);
  };
}

// 收到後端廣播的表情
onEmote((m) => {
  if (!m || typeof m.emoji !== 'string' || !EMOTE_LIST.includes(m.emoji)) return;
  for (const [panel, { getCtx }] of panels) {
    const ctx = getCtx();
    if (ctx?.visible && ctx.game === m.game && ctx.room === m.room) {
      launchEmote(panel, m);
      return;
    }
  }
  // 不在那一桌的畫面上，但被丟的是自己：照樣出聲 + 跳提示
  if (m.to && knownMyUid && String(m.to) === knownMyUid) {
    playSound(m.emoji);
    toast(`${m.from_name || '有人'} 對你丟了 ${m.emoji}`, true);
  }
});
