// 大老二的牌桌。規則全在後端(games/bigtwo.py)：g.combos = 手牌組得出來的每一手 [牌型, 牌, 現在能不能出]，g.hints = 提示按鈕輪流跳的組合。
import { act, esc, render, signed, timeBar, ui } from './boards.js';
import { calm, handAttrs, poker, pokerClass, pokerFace, pokerName, slideIn } from './cards.js';

const KIND = { single: '單張', pair: '一對', straight: '順子', full: '葫蘆', iron: '鐵支', sf: '同花順', dragon: '一條龍' };
const AUTO = 'btAutoPass';                                 // 記住「自動 PASS」有沒有開
let autoPass = false;
try { autoPass = !!localStorage.getItem(AUTO); } catch { /* 被擋就只記到關掉 Activity */ }
function setAuto(on) {
  autoPass = on;
  try { if (on) localStorage.setItem(AUTO, '1'); else localStorage.removeItem(AUTO); } catch { /* 同上 */ }
}

const picked = (g) => (ui.keepSel || []).filter((c) => g.hand.includes(c)).sort((a, b) => a - b);
const swapping = (g) => g.pending?.kind === 'swap';
const stuck = (g) => g.pending?.mine && !swapping(g) && !Object.keys(g.hints).length;      // 輪到我，但沒有牌壓得過

/** 選的牌現在能不能出、按鈕上要寫什麼 */
function judge(g) {
  const s = picked(g);
  if (swapping(g)) return { ok: s.length <= 3, text: s.length ? `換這 ${s.length} 張` : '不換', why: s.length > 3 ? '最多換 3 張' : '' };
  if (!s.length) return { text: '出牌' };
  const hit = g.combos.find(([, c]) => c.join() === s.join());
  if (!hit) return { text: '出牌', why: '這幾張湊不成牌型' };
  const [kind, , ok] = hit;
  if (ok || !g.pending?.mine) return { ok, text: `出${KIND[kind]}` };
  if (g.pending.first) return { text: '出牌', why: '第一手要有梅花 3' };
  if (g.table && kind !== g.table.kind && !['iron', 'sf', 'dragon'].includes(kind)) return { text: '出牌', why: `這一輪要出${KIND[g.table.kind]}` };
  if (kind === 'single' && g.pending.guard && (!g.table || s[0] > g.table.cards[0])) return { text: '出牌', why: '下家剩 1 張，單張要出最大的' };
  return { text: '出牌', why: '要比桌上的大' };
}

function tip(g) {
  const p = g.pending;
  const j = judge(g);
  if (j.why) return `<b class="is-no">${j.why}</b>`;
  if (swapping(g)) {
    if (g.me === null || !p.mine) return `<span>等大家選好要換的牌，還差 ${p.seats.length} 人</span>`;
    return '<b>要換牌嗎？</b><span>選 0 到 3 張，跟別人放出來的牌交換</span>';
  }
  if (!p.mine) return `<span>等 ${esc(g.players[p.seats[0]].name)} 出牌</span>`;
  if (p.first) return '<b>你先出</b><span>第一手要有梅花 3</span>';
  if (p.free) return `<b>你最大</b><span>${p.guard ? '下家剩 1 張，出單張要出最大的' : '想出什麼牌型都可以'}</span>`;
  if (stuck(g)) return '<b>沒有牌壓得過</b>';
  if (p.guard && p.no_pass) return '<b>輪到你</b><span>下家剩 1 張，壓得過就要出</span>';
  return `<b>輪到你</b><span>壓過這手${KIND[g.table.kind]}，或 PASS</span>`;
}

function barHtml(g) {
  const p = g.pending;
  if (g.me === null) return `<div class="bt-bar"><p class="cd-tip">${tip(g)}</p></div>`;
  const j = judge(g);
  const s = picked(g);
  const swap = swapping(g);
  const hints = swap ? '' : `<div class="bt-hints" role="group" aria-label="提示：點一下選起來，再點換下一組">${Object.entries(KIND).filter(([k]) => k !== 'dragon' || g.hints.dragon)
    .map(([k, name]) => `<button data-act="hint" data-kind="${k}" data-k="h${k}"${g.hints[k] ? '' : ' disabled'}${ui.hint?.k === k ? ' class="is-on"' : ''}>${name}</button>`).join('')}</div>`;
  const auto = swap ? '' : `<label class="bt-auto"><input type="checkbox" data-act="auto"${autoPass ? ' checked' : ''}><span><i>壓不過</i>自動 PASS</span></label>`;
  const pass = swap ? '' : `<button class="bd-btn${stuck(g) ? ' bd-pri' : ''}" data-act="pass" data-k="pass"${p.mine && !p.no_pass ? '' : ' disabled'}>PASS</button>`;
  return `<div class="bt-bar"><p class="cd-tip">${tip(g)}</p>${auto}${hints}
    <div class="bt-go"><button class="bd-btn" data-act="clear" data-k="clear"${s.length ? '' : ' disabled'}>重選</button>${pass}
      <button class="bd-btn bd-pri" data-act="go" data-k="go"${p.mine && j.ok ? '' : ' disabled'}>${p.mine ? j.text : '出牌'}</button></div></div>`;
}

function handHtml(g) {
  if (g.me === null) return '';
  const s = new Set(picked(g));
  const give = new Set(g.pending?.give || []);
  return `<div class="cd-hand bt-hand" ${handAttrs(g.hand.length)}>${g.hand.map((c) => `<button class="${pokerClass(c)}${s.has(c) || give.has(c) ? ' is-sel' : ''}${g.got.includes(c) ? ' is-new' : ''}" data-act="card" data-any data-c="${c}" data-k="c${c}" aria-label="${pokerName(c)}" aria-pressed="${s.has(c)}">${pokerFace(c)}</button>`).join('')}</div>`;
}

function seatHtml(g, v, p, pos) {
  const say = p.said ? (p.said.cards.length ? KIND[p.said.kind] : 'PASS') : '';
  const mine = p.seat === g.me;
  const total = v.members.find((m) => m.uid === p.uid)?.total || 0;
  return `<section class="bt-seat bt-${pos}${p.active ? ' is-active' : ''}${p.passed ? ' is-pass' : ''}" data-seat="${p.seat}" data-uid="${esc(p.uid)}">
    <b class="bt-name">${p.bot ? '<span class="un-bot">🤖 </span>' : ''}${esc(p.name)}</b><small class="bt-total">${signed(total)} 分</small>
    <span class="bt-fan" aria-hidden="true">${mine ? '' : '<i class="cd cd-back is-bag"></i>'.repeat(p.n)}</span>
    <span class="bt-n${p.n === 1 ? ' is-last' : ''}">${p.n === 1 ? '剩 1 張' : `${p.n} 張`}</span>
    <span class="bt-say${say === 'PASS' ? ' is-pass' : ''}">${say || (p.active ? '…' : '')}</span></section>`;
}

const cards = (list, cls, attr = '') => `<div class="bt-cards ${cls}" style="--k:${list.length - 1}"${attr}>${list.map((c) => poker(c)).join('')}</div>`;
function pileHtml(g) {
  const plays = g.trick.filter((t) => t.cards.length);
  const top = plays.at(-1);
  if (!top) return `<div class="bt-pile is-empty"><p>${swapping(g) ? '🔄 開局換牌' : `${esc(g.players[g.pending?.seats[0] ?? 0].name)} 有梅花 3，先出`}</p></div>`;
  const prev = plays.at(-2);
  const name = esc(g.players[top.seat].name);
  const bomb = ['iron', 'sf', 'dragon'].includes(top.kind) ? ' is-bomb' : '';
  return `<div class="bt-pile${g.table ? '' : ' is-done'}">${prev ? cards(prev.cards, 'is-prev') : ''}${cards(top.cards, `is-top${bomb}`, ` data-from="${top.seat}" data-id="${g.trick.length}:${top.cards}"`)}
    <p><b class="${bomb}">${KIND[top.kind]}</b><span>${g.table ? name : `${name} 最大，換他出`}</span></p></div>`;
}

let shown = '';                                            // 動畫演過的那一手
const seatPos = (g, seat) => {                             // 逆時針：下一個人坐右手邊
  const n = g.players.length;
  const k = (seat - (g.me ?? 0) + n) % n;
  return k === 0 ? 'bottom' : { 2: ['', 'top'], 3: ['', 'right', 'left'], 4: ['', 'right', 'top', 'left'] }[n][k];
};

// 只改選取狀態，不重畫整桌(拖曳選牌才不會斷)
function paint(panel, g) {
  const s = new Set(picked(g));
  for (const el of panel.querySelectorAll('.bt-hand .cd')) {
    const on = s.has(Number(el.dataset.c));
    el.classList.toggle('is-sel', on);
    el.setAttribute('aria-pressed', on);
  }
  const bar = panel.querySelector('.bt-bar');
  if (bar) bar.outerHTML = barHtml(g);
}
const toggle = (g, c, on = !picked(g).includes(c)) => { ui.keepSel = on ? [...new Set([...picked(g), c])] : picked(g).filter((x) => x !== c); delete ui.hint; };

function submit(g) {
  const s = picked(g);
  if (!g.pending?.mine || !judge(g).ok) return;
  ui.keepSel = [];
  act({ cards: s }).then(() => { if (g.hand.length === s.length) ui.keepSel = []; });
}

export const bigtwo = {
  opened() { shown = null; },      // 換桌：動畫重新算
  sub: (g) => (!g.pending ? '' : swapping(g) ? '開局換牌' : g.pending.mine ? '輪到你出牌' : `輪到 ${g.players[g.pending.seats[0]].name}`),

  options(v) {
    const row = (k, name, text) => `<label><input type="checkbox" data-opt="${k}"${v.options[k] ? ' checked' : ''}${v.is_host ? '' : ' disabled'}><span><b>${name}</b><small>${text}</small></span></label>`;
    return `<fieldset class="bd-opts"><legend>玩法${v.is_host ? '' : '（房主決定）'}</legend>
      ${row('guard', '頂大', '下家剩 1 張時，單張要從最大的出，不能放水')}${row('swap', '開局換牌', '出牌前，每人可以拿 0 到 3 張跟別人換')}</fieldset>`;
  },

  init(panel, now) {
    const game = () => { const g = now(); return g?.key === 'bigtwo' && g.hand.length ? g : null; };
    // 按住滑過去，一次選好幾張
    let drag = null;
    let skip = 0;
    const cardAt = (ev) => document.elementFromPoint(ev.clientX, ev.clientY)?.closest?.('.bt-hand .cd');
    panel.addEventListener('pointerdown', (ev) => {
      const el = ev.target.closest('.bt-hand .cd');
      const g = game();
      if (!el || ev.button || !g) return;
      const c = Number(el.dataset.c);
      drag = { id: ev.pointerId, c, on: !picked(g).includes(c), hit: new Set() };
      if (el.hasPointerCapture?.(ev.pointerId)) el.releasePointerCapture(ev.pointerId);      // 手指會自動鎖在第一張上，要放開才滑得過去
    });
    panel.addEventListener('pointermove', (ev) => {
      const g = game();
      if (!drag || ev.pointerId !== drag.id || !g) return;
      const c = Number(cardAt(ev)?.dataset.c ?? -1);
      if (c < 0 || (c === drag.c && !drag.hit.size) || drag.hit.has(c)) return;
      if (!drag.hit.size) { toggle(g, drag.c, drag.on); drag.hit.add(drag.c); }
      toggle(g, c, drag.on);
      drag.hit.add(c);
      paint(panel, g);
    });
    const stop = (ev) => {
      if (drag?.hit.size && ev.type === 'pointerup') skip = performance.now() + 80;
      drag = null;
    };
    panel.addEventListener('pointerup', stop);
    panel.addEventListener('pointercancel', stop);
    panel.addEventListener('click', (ev) => {
      if (performance.now() < skip && ev.target.closest('.bt-hand')) { ev.stopPropagation(); ev.preventDefault(); }
    }, true);
    document.addEventListener('keydown', (ev) => {         // 空白鍵出牌
      const g = game();
      if (ev.key !== ' ' || !g?.pending?.mine || !picked(g).length || document.querySelector('.rl-page:not([hidden])')) return;
      ev.preventDefault();
      if (!ev.repeat) submit(g);
    }, true);
  },

  step(g) {
    if (!stuck(g) || g.pending.no_pass || !autoPass) return;
    const seq = g.step_seq;
    setTimeout(() => { if (ui.auto !== seq) { ui.auto = seq; act({ pass: true }, { seq }); } }, 900);
  },

  table(g, v) {
    const others = g.players.filter((p) => p.seat !== (g.me ?? -1));
    return `<div class="bt-wrap" data-n="${g.players.length}"${g.me === null ? ' data-watch' : ''}>${others.map((p) => seatHtml(g, v, p, seatPos(g, p.seat))).join('')}
      ${pileHtml(g)}<div class="bt-mine${g.pending?.mine ? ' is-active' : ''}">${timeBar(v)}${barHtml(g)}${handHtml(g)}</div></div>`;
  },

  modal: () => '',

  after(panel, g) {
    const top = panel.querySelector('.bt-cards.is-top');
    const id = top?.dataset.id || '';
    if (id && id !== shown && shown !== null) {
      const from = seatPos(g, Number(top.dataset.from));
      slideIn(top, { right: [1, 0], left: [-1, 0], top: [0, -1], bottom: [0, 1] }[from]);
      if (top.classList.contains('is-bomb') && !calm()) panel.querySelector('.bt-pile').animate([0, -9, 8, -6, 4, 0].map((x) => ({ transform: `translate(${x}px, ${x / 3}px)` })), { duration: 380, delay: 180 });
    }
    shown = id;
  },

  click(d, g) {
    const c = Number(d.c);
    switch (d.act) {
      case 'card': if (g.pending?.give) break; toggle(g, c); render(); break;
      case 'hint': {
        const list = g.hints[d.kind];
        const i = ui.hint?.k === d.kind ? (ui.hint.i + 1) % list.length : 0;
        ui.hint = { k: d.kind, i };
        ui.keepSel = [...list[i]];
        render();
        break;
      }
      case 'clear': ui.keepSel = []; delete ui.hint; render(); break;
      case 'pass': ui.keepSel = []; act({ pass: true }); break;
      case 'go': submit(g); break;
      case 'auto': setAuto(!autoPass); render(); bigtwo.step(g); break;
      default:
    }
  },

  result(g, v) {
    const r = g.result;
    const last = g.trick.at(-1);
    const total = (seat) => v.members.find((m) => m.uid === g.players[seat].uid)?.total;
    const row = (seat, list, note, pts, win) => `<li class="${win ? 'is-win' : ''}" data-uid="${esc(g.players[seat].uid)}"><div class="cd-who"><b>${win ? '🏆 ' : ''}${esc(g.players[seat].name)}</b><small>${note}</small></div>
      ${cards(list, '')}<div class="cd-pts"><strong>${signed(pts)}</strong><small>累計 ${signed(total(seat) ?? 0)}</small></div></li>`;
    return `<ol class="cd-result" data-n="${g.players.length}">${row(r.seat, last.cards, `最後出${KIND[last.kind]}${r.bonus ? `，${r.bonus}，大家輸的分數 ×2` : ''}`, r.gain, true)}
      ${[...r.rows].sort((a, b) => b.points - a.points).map((x) => row(x.seat, g.players[x.seat].hand, [`剩 ${x.left} 張`, ...x.why.map(([t, k]) => `${t} ×${k}`)].join('，'), x.points)).join('')}</ol>`;
  },
};
