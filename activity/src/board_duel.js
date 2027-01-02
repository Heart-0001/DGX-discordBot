// 象棋、西洋棋：左邊大棋盤、右邊棋譜。兩款只差棋盤線和棋子怎麼畫；規則全在後端(games/duel.py)，前端只照 legal 標可以走的點、照 moves[].e 回放。
import { act, art, esc, render, ui } from './boards.js';
import { arrowsHtml, clearMarks, initMarks, justWiped, markClass, syncMarks } from './duel_marks.js';
import { badgeHtml, barHtml, coachArrows, coachClick, coachHtml, hintSquare, leaveTry, openingOf, playTry, recordMark, retry, reviewing } from './duel_coach.js';
import { SPRITE, piece, upper } from './duel_pieces.js';

const NAMES = {
  xiangqi: { K: '帥', A: '仕', E: '相', H: '傌', R: '俥', C: '炮', P: '兵', k: '將', a: '士', e: '象', h: '馬', r: '車', c: '包', p: '卒' },
  chess: { k: '國王', q: '皇后', r: '城堡', b: '主教', n: '騎士', p: '士兵' },
};
const SIZE = { xiangqi: [9, 10], chess: [8, 8] };
const WORTH = { q: 9, r: 5, b: 3, n: 3, p: 1 };          // 西洋棋子力差
const ORDER = { xiangqi: 'RCHEAPKrcheapk', chess: 'QRBNPqrbnp' };
const HAN = '零一二三四五六七八九';
const SLIDE = 200;
const STAMP = 1300;

const sideOf = (c) => (c === '.' ? -1 : upper(c) ? 0 : 1);
const label = (key, c) => (key === 'chess' ? NAMES.chess[c.toLowerCase()] : NAMES.xiangqi[c]);

// ── 目前要畫哪個盤面 ──
const total = (g) => g.moves.length;
const shownPly = (g) => (ui.keepPly == null ? total(g) : Math.min(ui.keepPly, total(g)));
const isLive = (g) => shownPly(g) === total(g);
const flipped = (g) => (g.me === 1) !== !!ui.keepFlip;

function boardAt(g, n) {
  const b = [...g.start];
  for (const m of g.moves.slice(0, n)) for (const [i, c] of m.e) b[i] = c;
  return b;
}
const trying = (g) => { const t = retry(g); return t && t.legal && !t.d && !t.wait ? t : null; };      // 復盤時重試某一步
const legalOf = (g) => trying(g)?.legal || g.legal;
const cellOf = (g, i) => (retry(g) ? boardAt(g, retry(g).ply - 1)[i] : g.cells[i]);
const canPick = (g, i) => (retry(g) ? !!trying(g)?.legal[i] : g.pending?.kind === 'move' && g.pending.mine && isLive(g) && !ui.sent && sideOf(g.cells[i]) === g.me);

function marks(g) {
  const sel = ui.sel != null && canPick(g, ui.sel) ? ui.sel : null;
  return { sel, to: new Set(sel == null ? [] : legalOf(g)[sel] || []) };
}
// 選子只改 class，不重畫整盤(動畫和拖曳才不會斷)
function paint(g) {
  const { sel, to } = marks(g);
  for (const el of document.querySelectorAll('.du-cell')) {
    const i = Number(el.dataset.sq);
    el.classList.toggle('is-sel', i === sel);
    el.classList.toggle('is-to', to.has(i));
  }
}

let seen = { key: '', n: 0, at: -9999 };                 // 上次畫到第幾步、什麼時候開始滑(重畫時接著滑)

function lines(flip) {
  const L = [];
  const p = (x, y) => (flip ? [9 - x, 10 - y] : [x, y]);
  const seg = (x1, y1, x2, y2) => { const [a, b] = p(x1, y1); const [c, d] = p(x2, y2); L.push(`M${a} ${b}L${c} ${d}`); };
  for (let r = 0; r < 10; r++) seg(0.5, r + 0.5, 8.5, r + 0.5);
  for (let c = 0; c < 9; c++) {
    if (c % 8 === 0) seg(c + 0.5, 0.5, c + 0.5, 9.5);
    else { seg(c + 0.5, 0.5, c + 0.5, 4.5); seg(c + 0.5, 5.5, c + 0.5, 9.5); }
  }
  for (const y of [0.5, 7.5]) { seg(3.5, y, 5.5, y + 2); seg(5.5, y, 3.5, y + 2); }
  const ticks = [];                                      // 兵、炮位的小角
  for (const [r, c] of [[2, 1], [2, 7], [7, 1], [7, 7], ...[3, 6].flatMap((y) => [0, 2, 4, 6, 8].map((x) => [y, x]))]) {
    for (const sx of [-1, 1]) {
      if (c + sx < 0 || c + sx > 8) continue;
      for (const sy of [-1, 1]) {
        const x = c + 0.5 + sx * 0.09;
        const y = r + 0.5 + sy * 0.09;
        ticks.push(`M${x + sx * 0.17} ${y}H${x}V${y + sy * 0.17}`);
      }
    }
  }
  const word = (chars, x) => [...chars].map((c, i) => `<use href="#xq-${c}" x="${x + i * 0.95}" y="4.7" width=".6" height=".6"/>`).join('');
  return `<svg class="du-lines" viewBox="0 0 9 10" aria-hidden="true"><path d="${L.join('')}"/><path d="${ticks.join('')}"/><rect x=".4" y=".4" width="8.2" height="9.2"/>
    <g class="du-river">${flip ? word('漢界', 1.35) + word('楚河', 6.1) : word('楚河', 1.35) + word('漢界', 6.1)}</g></svg>`;
}

// 深色格一次畫完：同一條格線一定在同一個像素，不會有缺口
const SQUARES = `<svg class="du-sq" viewBox="0 0 8 8" aria-hidden="true"><path d="${Array.from({ length: 64 }, (_, i) => [i % 8, i >> 3]).filter(([x, y]) => (x + y) % 2).map(([x, y]) => `M${x} ${y}h1v1h-1z`).join('')}"/></svg>`;

function boardHtml(g) {
  const key = g.key;
  const [W, H] = SIZE[key];
  const flip = flipped(g);
  let n = shownPly(g);
  const b = boardAt(g, n);
  let last = g.moves[n - 1];
  let check = !!last?.c;
  if (ui.sent && ui.sent.n === total(g) && isLive(g)) {   // 剛送出、伺服器還沒回：先把棋子移過去
    last = ui.sent;
    b[last.t] = last.p ? (g.me ? last.p : last.p.toUpperCase()) : b[last.f];
    b[last.f] = '.';
    n += 1;
    check = false;
  }
  const tried = retry(g)?.d;
  if (tried) {                                            // 重試剛走完：直接擺出那一步
    last = tried;
    for (const [i, c] of tried.edits) b[i] = c;
    n += 1;
    check = false;
  }
  const ply = shownPly(g);
  const spot = hintSquare(g, ply);
  if (key === 'chess') syncMarks(n);
  const now = performance.now();
  if (seen.key !== key || n < seen.n) seen = { key, n, at: -9999 };
  else if (n > seen.n) seen = { key, n, at: n === seen.n + 1 ? now : -9999 };
  const age = now - seen.at;
  const { sel, to } = marks(g);
  const mover = n % 2;                                    // 這個盤面輪到誰
  const cells = [];
  for (let i = 0; i < W * H; i++) {
    const r = Math.floor(i / W);
    const c = i % W;
    const x = flip ? W - 1 - c : c;
    const y = flip ? H - 1 - r : r;
    const pc = b[i];
    let cls = '';
    if (key === 'chess') cls += ((r + c) % 2 ? ' is-dark' : ' is-light') + markClass(i);
    if (last && (i === last.f || i === last.t)) cls += ' is-last';
    if (i === sel) cls += ' is-sel';
    if (i === spot) cls += ' is-hint';
    if (to.has(i)) cls += ' is-to';
    if (pc !== '.') cls += ' has-pc';
    if (check && pc.toLowerCase() === 'k' && sideOf(pc) === mover) cls += ' is-check';
    let inner = '';
    if (pc !== '.') {
      let st = '';
      if (last && i === last.t && age < SLIDE) {
        const s = flip ? -1 : 1;
        st = ` style="--dx:${s * ((last.f % W) - (last.t % W))};--dy:${s * (Math.floor(last.f / W) - Math.floor(last.t / W))};animation-delay:-${Math.round(age)}ms"`;
      }
      inner = piece(key, pc, st ? 'is-mv' : '', st);
    }
    const where = key === 'chess' ? 'abcdefgh'[c] + (8 - r) : `第 ${r + 1} 列第 ${c + 1} 行`;
    const co = key === 'chess' ? `${x === 0 ? `<i class="du-rank">${8 - r}</i>` : ''}${y === 7 ? `<i class="du-file">${'abcdefgh'[c]}</i>` : ''}` : '';
    cells.push([y * W + x, `<button class="du-cell${cls}" style="--x:${x};--y:${y}" data-act="sq" data-sq="${i}" data-k="q${i}" aria-label="${where}${pc === '.' ? '' : ` ${g.players[sideOf(pc)].side}${label(key, pc)}`}">${co}${inner}${last && i === last.t && last !== ui.sent ? badgeHtml(g, ply) : ''}</button>`]);
  }
  cells.sort((a, z) => a[0] - z[0]);                      // Tab 順序照畫面
  const files = key === 'xiangqi' ? [0, 1].map((bottom) => `<div class="du-files ${bottom ? 'is-bottom' : ''}">${Array.from({ length: 9 }, (_, k) => {
    const red = !!bottom !== flip;                        // 紅方那側用國字，兩邊都從自己的右手邊數起
    const f = bottom ? 9 - k : k + 1;
    return `<span>${red ? HAN[f] : f}</span>`;
  }).join('')}</div>`).join('') : '';
  const stamp = check && age < STAMP && g.phase !== 'gameover' ? `<div class="du-stamp" style="animation-delay:-${Math.round(age)}ms">將軍</div>` : '';
  return `<div class="du-board du-${key}">${files}<div class="du-grid">${key === 'xiangqi' ? lines(flip) : SQUARES}${cells.map((x) => x[1]).join('')}${key === 'chess' ? arrowsHtml(flip, tried ? [] : coachArrows(g, ply)) : ''}${stamp}${promoHtml(g)}</div>${barHtml(g, ply, flip)}</div>`;
}

function promoHtml(g) {
  if (!ui.promo || !(g.pending?.mine || trying(g))) return '';
  const dark = retry(g) ? (retry(g).ply - 1) % 2 : g.me;
  return `<div class="du-promo"><b>升變成什麼？</b><div>${['q', 'n', 'r', 'b'].map((c) => `<button data-act="promo" data-p="${c}" data-k="promo${c}">${piece('chess', dark ? c : c.toUpperCase())}<span>${NAMES.chess[c]}</span></button>`).join('')}</div>
    <button class="bd-btn bd-quiet" data-act="nopromo">取消</button></div>`;
}

// ── 右邊 ──
function whoHtml(g, seat) {
  const p = g.players[seat];
  const took = g.moves.slice(0, shownPly(g)).filter((m, i) => m.x && i % 2 === seat).map((m) => m.x);
  took.sort((a, z) => ORDER[g.key].indexOf(a) - ORDER[g.key].indexOf(z));
  const piles = [];                                       // 同一種放一起，再多也只佔一行(象棋標數量，西洋棋疊著排)
  for (const c of took) if (piles.at(-1)?.[0] === c) piles.at(-1).push(c); else piles.push([c]);
  let plus = 0;
  if (g.key === 'chess') {
    for (const c of boardAt(g, shownPly(g))) if (c !== '.') plus += (sideOf(c) === seat ? 1 : -1) * (WORTH[c.toLowerCase()] || 0);
  }
  const run = p.active && p.left !== null;
  const won = g.result && g.result.winner === seat;
  const state = won ? '🏆 獲勝' : p.active ? (seat === g.me ? '輪到你' : p.bot ? '電腦想棋中…' : '思考中…') : '';
  return `<div class="du-who${p.active ? ' is-active' : ''}${won ? ' is-won' : ''}" data-uid="${esc(p.uid)}">${piece(g.key, seat ? 'k' : 'K', 'du-badge')}
    <div class="du-name"><b>${p.bot ? '🤖 ' : ''}${esc(p.name)}</b><span class="du-side-t">${p.side}</span><span class="du-took">${piles.map((x) => (g.key === 'chess' ? `<span>${x.map((c) => piece(g.key, c)).join('')}</span>` : `<span>${piece(g.key, x[0])}${x.length > 1 ? `<i>${x.length}</i>` : ''}</span>`)).join('')}${plus > 0 ? `<em>+${plus}</em>` : ''}</span></div>
    ${p.left === null ? `<span class="du-state">${state}</span>` : `<span class="du-clock" data-left="${p.left}"${run ? ' data-run="1"' : ''}></span>`}</div>`;
}

function moveText(g, m, i) {
  if (g.key !== 'chess') return m.n;
  const k = /^[KQRBN]/.test(m.n) ? m.n[0] : '';
  const fig = (c) => `<svg class="du-fig" viewBox="0 0 84 92"><use href="#ch-${i % 2 ? c.toLowerCase() : c}"/></svg>`;
  return (k ? fig(k) + esc(m.n.slice(1)) : esc(m.n)).replace(/=([QRBN])/, (_, c) => `=${fig(c)}`);
}
function recordHtml(g) {
  const n = total(g);
  const at = shownPly(g);
  if (!n) return `<p class="du-empty">還沒開始走。${g.players[0].side}先走。</p>`;
  const cell = (i) => (i < n ? `<button class="${i + 1 === at ? 'is-at' : ''}" data-act="ply" data-n="${i + 1}" data-k="m${i}">${moveText(g, g.moves[i], i)}${recordMark(g, i + 1)}</button>` : '<span></span>');
  return Array.from({ length: Math.ceil(n / 2) }, (_, r) => `<li><i>${r + 1}</i>${cell(r * 2)}${cell(r * 2 + 1)}</li>`).join('');
}

function talkHtml(g, v) {
  const b = (a, text, cls = '', dis = false, extra = '') => `<button class="bd-btn ${cls}" data-act="${a}" data-k="${a}"${dis ? ' disabled' : ''}${extra}>${text}</button>`;
  const flip = b('flip', '⇅ 翻轉');
  if (g.phase === 'gameover') {
    const r = g.result;
    const head = `<p class="du-result"><b>${r.winner === null ? '和局' : `${g.players[r.winner].side}獲勝`}</b><span>${esc(r.why)}</span></p>`;
    let more = '';
    if (v.joined) {
      more = v.why ? '<button class="bd-btn bd-pri" data-op="lobby">回大廳找對手</button>'
        : '<button class="bd-btn bd-pri" data-op="start">再來一局</button><button class="bd-btn" data-op="leave" title="把座位讓給觀戰的人">讓位</button><button class="bd-btn" data-op="lobby">回大廳</button>';
    } else if (v.members.length < v.max) more = '<button class="bd-btn bd-pri" data-op="join">換我下</button>';
    return `<div class="du-talk">${head}<div class="du-btns">${more}${flip}</div></div>`;
  }
  if (g.me === null) return `<div class="du-talk"><div class="du-btns"><span class="du-watch">👀 你在觀戰</span>${flip}</div></div>`;
  const o = g.offer;
  const what = { draw: '和棋', undo: '悔棋' }[o?.kind];
  let box = '';                                           // 有問題要回答時，問題直接換掉按鈕那一列，棋譜才不會被擠扁
  if (o && o.seat !== g.me) box = `<div class="du-ask"><p>${esc(g.players[o.seat].name)} 想${what}，同意嗎？</p>${b('yes', '同意', 'bd-pri')}${b('no', '不要')}</div>`;
  else if (o) box = `<div class="du-btns"><span class="du-watch">已經問對方要不要${what}，等他回覆…</span>${flip}</div>`;
  else if (ui.keepResign) box = `<div class="du-ask"><p>確定認輸？</p>${b('resign!', '認輸', 'bd-danger')}${b('noresign', '繼續下')}</div>`;
  return `<div class="du-talk">${box || `<div class="du-btns">${b('undo', '↩ 悔棋', '', !g.can_undo)}${b('draw', '🤝 求和', '', !total(g))}${b('resign', '🏳 認輸')}${flip}</div>`}</div>`;
}

function sideHtml(g, v) {
  const top = flipped(g) ? 0 : 1;
  const at = shownPly(g);
  const n = total(g);
  const nav = (a, text, name, dis) => `<button data-act="nav" data-to="${a}" data-k="nav${a}" aria-label="${name}" title="${name}"${dis ? ' disabled' : ''}>${text}</button>`;
  return `<aside class="du-side${reviewing(g) ? ' is-review' : ''}">${whoHtml(g, top)}${coachHtml(g, at)}
    <section class="du-record"><header><b>棋譜</b><span class="du-op">${esc(openingOf(g, at))}</span><span>${at < n ? `正在看第 ${at} 步，共 ${n} 步` : n ? `${n} 步` : ''}</span></header>
      <ol data-scroll="rec">${recordHtml(g)}</ol>
      <nav>${nav('first', '⏮', '開局', !at)}${nav('prev', '◀', '上一步', !at)}${nav('next', '▶', '下一步', at >= n)}${nav('last', '⏭', '回到現在', at >= n)}</nav></section>
    ${whoHtml(g, 1 - top)}${talkHtml(g, v)}
    ${v.watchers.length ? `<p class="du-crowd">👀 ${v.watchers.map(esc).join('、')} 在看</p>` : ''}</aside>`;
}

// ── 走棋 ──
function tryMove(g, f, t, p) {
  if (g.key === 'chess' && !p && cellOf(g, f).toLowerCase() === 'p' && (t < 8 || t >= 56)) {
    ui.promo = { f, t };
    render();
    return;
  }
  delete ui.promo;
  if (retry(g)) { playTry(g, f, t, p); return; }
  const mine = { f, t, p, n: total(g) };
  ui.sent = mine;
  ui.sel = null;
  render();
  act({ action: 'move', f, t, ...(p ? { p } : {}) }).then(() => {
    if (ui.sent === mine) { delete ui.sent; render(); }    // 沒走成：棋子放回去
  });
}
function goTo(g, to, stay = false) {                     // stay = 就算是最後一步也算「正在看這一步」(復盤)
  leaveTry();
  const n = total(g);
  const at = shownPly(g);
  const x = { first: 0, prev: at - 1, next: at + 1, last: n }[to] ?? to;
  const y = Math.max(0, Math.min(n, x));
  ui.keepPly = y === n && !stay ? null : y;
  ui.sel = null;
  render();
}

// 拖曳：按住自己的棋子拖過去放。點兩下也可以，兩種都留
let drag = null;
let skipClick = 0;
function initDrag(panel, game) {
  const cellAt = (x, y) => document.elementFromPoint(x, y)?.closest('.du-cell');
  const stop = () => {
    drag?.el?.remove();
    panel.querySelector('.du-cell.is-from')?.classList.remove('is-from');
    drag = null;
  };
  panel.addEventListener('pointerdown', (ev) => {
    const cell = ev.target.closest('.du-cell');
    const g = game();
    if (!cell || ev.button || !g?.legal || !canPick(g, Number(cell.dataset.sq))) return;
    drag = { i: Number(cell.dataset.sq), x: ev.clientX, y: ev.clientY, id: ev.pointerId, el: null };
  });
  panel.addEventListener('pointermove', (ev) => {
    if (!drag || ev.pointerId !== drag.id) return;
    if (!drag.el) {
      if (Math.hypot(ev.clientX - drag.x, ev.clientY - drag.y) < 7) return;
      const cell = panel.querySelector(`.du-cell[data-sq="${drag.i}"]`);
      const pc = cell?.querySelector('.du-pc');
      const g = game();
      if (!pc || !g?.legal || !canPick(g, drag.i)) { stop(); return; }
      ui.sel = drag.i;
      paint(g);
      const box = pc.getBoundingClientRect();
      drag.el = pc.cloneNode(true);
      drag.el.classList.add('du-ghost');
      drag.el.style.width = `${box.width}px`;
      drag.el.style.height = `${box.height}px`;
      cell.classList.add('is-from');
      panel.append(drag.el);
    }
    drag.el.style.left = `${ev.clientX}px`;
    drag.el.style.top = `${ev.clientY}px`;
  });
  panel.addEventListener('pointerup', (ev) => {
    if (!drag || ev.pointerId !== drag.id) return;
    const { i, el } = drag;
    stop();
    if (!el) return;
    skipClick = performance.now() + 80;
    const g = game();
    const t = Number(cellAt(ev.clientX, ev.clientY)?.dataset.sq ?? -1);
    if (g?.legal && legalOf(g)[i]?.includes(t) && canPick(g, i)) tryMove(g, i, t);
    else if (g?.legal) { if (t !== i) ui.sel = null; paint(g); }
  });
  panel.addEventListener('pointercancel', stop);
  panel.addEventListener('click', (ev) => {
    if (performance.now() < skipClick && ev.target.closest('.du-grid')) { ev.stopPropagation(); ev.preventDefault(); }
  }, true);
  document.addEventListener('keydown', (ev) => {
    const g = game();
    if (!g?.legal || !document.querySelector('.du-board') || document.querySelector('.rl-page:not([hidden])')) return;
    const to = { ArrowLeft: 'prev', ArrowRight: 'next', ArrowUp: 'first', ArrowDown: 'last' }[ev.key];
    if (to) { ev.preventDefault(); goTo(g, to); }
  });
}

// 一格取整數個螢幕像素，標顏色的格子才會跟底下的格線對齊
function fit(board) {
  const grid = board.querySelector('.du-grid');
  const d = devicePixelRatio;
  board.style.removeProperty('--s');
  grid.style.left = grid.style.top = '0';
  const w = grid.getBoundingClientRect().width;
  if (!w) return;                                         // 小視窗時整個面板藏著，量不到；回來時 boards.js 會再叫一次
  const s = w / SIZE[board.classList.contains('du-chess') ? 'chess' : 'xiangqi'][0];
  board.style.setProperty('--s', `${Math.floor(s * d + 0.01) / d}px`);
  const { x, y } = grid.getBoundingClientRect();
  grid.style.left = `${(Math.round(x * d) - x * d) / d}px`;
  grid.style.top = `${(Math.round(y * d) - y * d) / d}px`;
}

export const seg = (v, key, choices) => `<div class="bd-seg" role="radiogroup">${choices.map(([val, text]) => `<label class="${v.options[key] === val ? 'is-on' : ''}"><input type="radio" name="o-${key}" data-opt="${key}" value="${val}"${v.options[key] === val ? ' checked' : ''}${v.is_host ? '' : ' disabled'}><span>${text}</span></label>`).join('')}</div>`;

const duel = {
  live: true,                                             // 結束後也留在棋盤上，方便復盤
  ownClock: true,
  init(panel, game) {
    document.body.insertAdjacentHTML('beforeend', SPRITE);
    initDrag(panel, game);
    initMarks(panel, () => flipped(game() || {}));
  },
  sub(g) {
    const n = total(g);
    const p = g.players[g.turn];
    if (g.pending?.kind === 'halt') return g.pending.mine ? '教練喊停：要不要重想？' : '教練喊停，等他決定';
    return g.phase === 'gameover' ? g.win_text : `第 ${Math.floor(n / 2) + 1} 回合，${g.pending.mine ? '輪到你' : `輪到${p.side} ${p.name}`}`;
  },
  options(v) {
    return `<div class="bd-opts du-opts"><div><b>時間</b>${seg(v, 'clock', [['none', '不計時'], ['5', '5 分'], ['10', '10 分'], ['20', '20 分']])}</div>
      <div><b>誰先走</b>${seg(v, 'first', [['swap', '輪流'], ['host', '房主'], ['guest', '對手']])}</div>
      ${v.members.some((m) => m.bot) ? `<div><b>電腦</b>${seg(v, 'level', [['easy', '簡單'], ['normal', '普通'], ['hard', '困難']])}</div>` : ''}
      ${v.game_key !== 'chess' ? '' : v.members.some((m) => m.bot) ? `<div><b>教練</b>${seg(v, 'coach', [['off', '關'], ['stop', '會攔失誤'], ['talk', '只講評']])}</div>${(v.options.coach || 'off') === 'off' ? '' : '<p class="bd-note">🐴 馬哥會在旁邊講評，這局不計時。</p>'}` : '<p class="bd-note">🐴 加一個電腦，就能開教練邊下邊學。</p>'}</div>`;
  },
  opened() {                                              // 換桌：動畫重新算，上一桌的講評和看到第幾步都不算數
    seen = { key: '', n: 0, at: -9999 };
    clearMarks();
    ui.keepReview = ui.keepTry = ui.keepPly = null;
  },

  step(g) {                                               // 換人走了：輪到我就回到現在的盤面
    if (g.pending?.mine || (g.phase === 'gameover' && !ui.keepReview)) ui.keepPly = null;
    delete ui.keepResign;
    if (!total(g)) { clearMarks(); ui.keepReview = ui.keepTry = null; }      // 新的一局
  },
  table: (g, v) => `<div class="du-wrap">${boardHtml(g)}${sideHtml(g, v)}</div>`,
  modal: () => '',
  after(panel, g) {                                       // 棋譜跟著最新一步捲
    const board = panel.querySelector('.du-board');
    if (!board) return;
    fit(board);
    const ol = panel.querySelector('.du-record ol');
    const at = shownPly(g);
    const tag = `${g.key}${at}/${total(g)}/${ol?.clientHeight}`;        // 高度變了(視窗縮放、跳出提問)也要重新對準
    if (!ol || panel.dataset.recAt === tag) return;
    panel.dataset.recAt = tag;
    const el = ol.querySelector('.is-at');
    if (el) ol.scrollTop = el.offsetTop - ol.offsetTop - ol.clientHeight / 2 + el.offsetHeight / 2;
    else ol.scrollTop = 0;
  },
  click(d, g) {
    const i = Number(d.sq);
    if (d.act.startsWith('co-') && coachClick(d, g, { act, goTo })) return;
    switch (d.act) {
      case 'sq': {
        const { sel, to } = marks(g);
        const wiped = justWiped();
        if (to.has(i)) tryMove(g, sel, i);
        else if (!isLive(g) && !retry(g)) { if (!wiped) goTo(g, 'last'); }
        else { ui.sel = canPick(g, i) && sel !== i ? i : null; paint(g); }
        break;
      }
      case 'promo': tryMove(g, ui.promo.f, ui.promo.t, d.p); break;
      case 'nopromo': delete ui.promo; render(); break;
      case 'ply': goTo(g, Number(d.n)); break;
      case 'nav': goTo(g, d.to); break;
      case 'flip': ui.keepFlip = !ui.keepFlip; render(); break;
      case 'undo': case 'draw': act({ action: d.act }); break;
      case 'yes': case 'no': act({ action: 'answer', accept: d.act === 'yes' }); break;
      case 'resign': ui.keepResign = true; render(); break;
      case 'noresign': delete ui.keepResign; render(); break;
      case 'resign!': delete ui.keepResign; act({ action: 'resign' }); break;
      default:
    }
  },
};
export const xiangqi = duel;
export const chess = duel;
