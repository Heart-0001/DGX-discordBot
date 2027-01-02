// 西洋棋教練「馬哥」：對局中講評每一步、攔下失誤、給提示，下完整盤復盤、重試。分析和台詞都在後端(games/coach.py、coach_talk.py)，這裡只負責問和顯示。
import { art, ask, esc, render, ui } from './boards.js';

const FACE = { calm: '🐴', happy: '😆', wow: '🤩', shock: '😱', palm: '🤦', think: '🤔' };
export const INK = { good: '#7fbf2e', bad: '#f0503c' };
const notes = new Map();                                 // 棋譜 → { d: 講評, newest: 問的時候是最新一步 } | { wait } | { err }
const MAX_NOTES = 800;

const moveSig = (m) => `${m.f}-${m.t}${m.p || ''}`;
const sigOf = (g, n) => `${g.me}|${g.coach ? 1 : 0}${g.phase === 'gameover' ? 1 : 0}|${g.moves.slice(0, n).map(moveSig).join(' ')}`;
const lastOf = (g, n) => (n ? [g.moves[n - 1].f, g.moves[n - 1].t] : null);
const live = (g) => !!g.coach && g.phase !== 'gameover';
const halted = (g) => g.pending?.kind === 'halt';

/** 整盤講評：只有跟現在這盤棋譜一樣時才算數(再來一局就自動沒了) */
const review = (g) => (g.phase === 'gameover' && ui.keepReview?.sig === sigOf(g, g.moves.length) ? ui.keepReview : null);
export const reviewing = (g) => g.key === 'chess' && !!review(g);
export const retry = (g) => (review(g) && ui.keepTry ? ui.keepTry : null);
export const coached = (g) => g.key === 'chess' && (live(g) || !!review(g)?.notes);

/** 第 n 步的講評；還沒有就去問，回來會重畫 */
export function noteOf(g, n, fetchIt = false) {
  if (!n) return null;
  const r = review(g);
  if (r?.notes) return { d: r.notes[n - 1] };
  const key = sigOf(g, n);
  const hit = notes.get(key);
  const stale = hit?.d && n === g.moves.length && !hit.newest;          // 回看時問的沒有「對手接著想幹嘛」，走到這步時要重問
  if ((hit && !stale) || !fetchIt || !live(g)) return hit;
  const x = { wait: true, d: hit?.d, newest: n === g.moves.length };
  notes.set(key, x);
  if (notes.size > MAX_NOTES) notes.delete(notes.keys().next().value);
  ask('coach', { what: 'note', ply: n, last: lastOf(g, n) })
    .then((d) => { x.d = d; }, (e) => { x.err = e.message; setTimeout(() => { if (notes.get(key) === x) notes.delete(key); render(); }, 4000); })
    .finally(() => { delete x.wait; render(); });
  return x;
}

// ── 棋盤上的東西 ──
/** 目前這個盤面要畫的箭頭：[起點, 終點, 顏色] */
export function coachArrows(g, n) {
  const t = retry(g);
  if (t) return t.hint?.stage > 1 ? [[t.hint.d.f, t.hint.d.t, INK.good]] : [];
  if (!coached(g)) return [];
  const d = noteOf(g, n)?.d;
  const out = [];
  const now = n === g.moves.length && live(g);
  if (now && ui.hint?.stage > 1) return [[ui.hint.d.f, ui.hint.d.t, INK.good]];
  if (!d) return out;
  if (now && halted(g)) return d.reply ? [[d.reply.f, d.reply.t, INK.bad]] : [];
  if (now && d.threat) out.push([d.threat.f, d.threat.t, INK.bad]);
  if (!now && d.best) out.push([d.best.f, d.best.t, INK.good]);
  if (!now && d.reply) out.push([d.reply.f, d.reply.t, INK.bad]);
  return out;
}
/** 提示的第一段：只標出要動哪個子 */
export function hintSquare(g, n) {
  const h = retry(g) ? retry(g).hint : n === g.moves.length && live(g) ? ui.hint : null;
  return h?.d ? h.d.f : null;
}
export function badgeHtml(g, n) {
  const d = coached(g) && !retry(g) ? noteOf(g, n)?.d : retry(g)?.d;
  return d ? `<i class="du-grade is-${d.grade}" title="${esc(d.label)}">${esc(d.icon)}</i>` : '';
}
export function recordMark(g, n) {
  const d = coached(g) ? noteOf(g, n)?.d : null;
  return d ? `<i class="du-mark is-${d.grade}" title="${esc(d.label)}">${esc(d.icon)}</i>` : '';
}
export const scoreText = (d) => (d.mate === 0 ? '#' : d.mate != null ? `${d.mate > 0 ? '' : '−'}M${Math.abs(d.mate)}` : `${d.cp > 0 ? '+' : d.cp < 0 ? '−' : ''}${(Math.abs(d.cp) / 100).toFixed(1)}`);
let lastWin = 50;
export function barHtml(g, n, flip) {
  if (!coached(g)) return '';
  const d = noteOf(g, n)?.d;
  if (d) lastWin = d.win; else if (!n) lastWin = 53;      // 還在算：先停在上一步的位置
  return `<div class="du-eval${flip ? ' is-flip' : ''}" style="--w:${lastWin}%" title="白色越長，白方越好"><i style="height:${lastWin}%"></i></div>`;
}

// ── 教練的框 ──
const btn = (a, text, cls = '', extra = '') => `<button class="bd-btn ${cls}" data-act="co-${a}" data-k="co-${a}"${extra}>${text}</button>`;
function card(mood, head, body, btns = '', key = '', wide = '') {
  return `<section class="du-coach" aria-live="polite"><div class="du-co-face">${art(`coach_${mood}`, FACE[mood])}</div>
    <div class="du-co-body">${head ? `<header>${head}</header>` : ''}<div class="du-co-text" data-scroll="co-${esc(key)}">${body}</div></div>${wide}${btns ? `<div class="du-co-btns">${btns}</div>` : ''}</section>`;
}
const chip = (d) => `<span class="du-chip is-${d.grade}"><i>${esc(d.icon)}</i>${esc(d.label)}</span><b>${esc(d.say)}</b><span class="du-co-score">${scoreText(d)}</span>`;
const p = (text, cls = '') => (text ? `<p${cls ? ` class="${cls}"` : ''}>${esc(text)}</p>` : '');

function liveCard(g, n) {
  const total = g.moves.length;
  const x = noteOf(g, n, true);
  const turn = n === total && !!g.pending?.mine && !halted(g);
  const h = turn ? ui.hint : null;
  const hintBtn = turn ? btn('hint', h?.stage === 1 ? '💡 直接說' : '💡 提示', '', h?.stage > 1 || h?.wait ? ' disabled' : '') : '';
  if (h?.d) return card('think', '<b>提示</b>', p(h.stage > 1 ? h.d.full : h.d.first), hintBtn, `h${n}`);
  if (!n) return card('calm', '', p(turn ? '開局！先搶中央，把騎士和主教叫出來，國王早點入堡。' : g.me === null ? '開局，來看他們怎麼下。' : '對手先走，看他出什麼招。'), hintBtn, 'start');
  const halt = n === total && halted(g);
  const haltBtns = halt && g.pending.mine ? btn('again', '↩ 重想一次', 'bd-pri') + btn('go', '就這樣走') : '';
  if (h?.err) return card('palm', '', p(h.err), hintBtn, 'err');
  if (x?.err) return card('palm', '', p(x.err), haltBtns || hintBtn, 'err');
  const mine = turn && n > 1 ? noteOf(g, n - 1)?.d : null;                // 輪到你：上面留一行你剛剛那步的評等
  if (!x?.d) return card('think', '', p('我看一下……'), haltBtns || hintBtn, 'wait');
  const d = x.d;
  if (halt) return card(d.mood, chip(d), p(d.text), haltBtns, `s${n}`);
  const told = g.coach === 'stop' && mine && ['mistake', 'miss', 'blunder'].includes(mine.grade);      // 攔下來的時候講過原因了
  const old = mine ? `<div class="du-co-old" title="你剛剛那步">${chip(mine)}</div>${OOPS.has(mine.grade) ? p(told ? '' : mine.text) + p(mine.better, 'is-better') : ''}` : '';
  return card(d.mood, chip(d), p(d.text) + p(d.warn, 'is-warn') + p(d.better, 'is-better') + old, hintBtn, `n${n}`);
}

const TALLY = ['brilliant', 'great', 'best', 'inaccuracy', 'mistake', 'miss', 'blunder'];
const ICON = { brilliant: ['!!', '神之一手'], great: ['!', '關鍵好棋'], best: ['★', '最佳'], inaccuracy: ['?!', '不夠準'], mistake: ['?', '失誤'], miss: ['✕', '錯過'], blunder: ['??', '大漏著'] };
const KEY_MOVES = new Set(['brilliant', 'great', 'mistake', 'miss', 'blunder']);
const OOPS = new Set(['inaccuracy', 'mistake', 'miss', 'blunder']);
function tallyHtml(g, r) {
  const row = (i) => `<tr><th>${g.players[i].side}</th><td class="du-acc">${r.sides[i].acc == null ? '–' : r.sides[i].acc.toFixed(1)}</td>${TALLY.map((k) => `<td>${r.sides[i].count[k] || 0}</td>`).join('')}</tr>`;
  const order = g.me === 1 ? [1, 0] : [0, 1];
  return `<table class="du-tally"><thead><tr><th></th><th>準確率</th>${TALLY.map((k) => `<th><i class="du-mark is-${k}" title="${ICON[k][1]}">${ICON[k][0]}</i></th>`).join('')}</tr></thead><tbody>${order.map(row).join('')}</tbody></table>`;
}
/** 從第 n 步往後找下一個值得看的(下棋的人只看自己的，觀戰看兩邊)；到底了就從頭找 */
function nextKey(g, r, n) {
  const ok = (d) => KEY_MOVES.has(d.grade) && (g.me === null || d.side === g.me);
  return (r.notes.slice(n).find(ok) || r.notes.find(ok))?.ply ?? null;
}

function overCard(g, n) {
  const r = review(g);
  if (!g.moves.length) return '';
  if (!r) return card('calm', '', p('下完了。要不要我從頭講一遍？'), btn('review', '🐴 整盤講評', 'bd-pri'), 'ask');
  if (r.err) return card('palm', '', p(r.err), btn('review', '再試一次', 'bd-pri'), 'err');
  if (!r.notes) return card('think', '', `${p(`我從頭看一遍……${r.done || 0} / ${r.total || g.moves.length} 步`)}<div class="du-co-bar"><i style="width:${Math.round(((r.done || 0) * 100) / (r.total || 1))}%"></i></div>`, '', 'busy');
  const t = retry(g);
  if (t) {
    const back = btn('leave', '回到講評');
    if (t.err) return card('palm', '', p(t.err), back, 'err');
    if (t.wait || !t.legal) return card('think', '<b>重試</b>', p('我看一下……'), back, 'wait');
    if (t.d) return card(t.d.mood, chip(t.d), p(t.d.text), (t.ok ? '' : btn('retry', '再想一次', 'bd-pri')) + back, 'done');
    const h = t.hint;
    return card('think', '<b>重試</b>', p(h?.err ? h.err : h?.d ? (h.stage > 1 ? h.d.full : h.d.first) : `這裡你走了「${r.notes[t.ply - 1].say}」。再給你一次機會，換一步走走看。`),
      btn('hint', h?.stage === 1 ? '💡 直接說' : '💡 提示', '', h?.stage > 1 || h?.wait ? ' disabled' : '') + back, 'try');
  }
  const next = nextKey(g, r, ui.keepPly == null ? 0 : n);
  const nextBtn = next ? btn('next', '下一個重點 ▶', 'bd-pri', ` data-n="${next}"`) : '';
  if (ui.keepPly == null || !n) return card(r.mood, '<b>整盤講評</b>', p(r.text), nextBtn, 'sum', tallyHtml(g, r));
  const d = r.notes[n - 1];
  return card(d.mood, chip(d), p(d.text) + p(d.better, 'is-better') + (d.opening && d.grade === 'book' ? p(d.opening, 'is-dim') : ''),
    (OOPS.has(d.grade) && (g.me === null || d.side === g.me) ? btn('retry', '↩ 重試這步', '', ` data-n="${n}"`) : '') + nextBtn, `r${n}`);
}
export function coachHtml(g, n) {
  if (g.key !== 'chess') return '';
  return live(g) ? liveCard(g, n) : g.phase === 'gameover' ? overCard(g, n) : '';
}
/** 棋譜標題旁的開局名稱 */
export function openingOf(g, n) {
  if (!coached(g)) return '';
  for (let i = n; i > 0; i--) { const d = noteOf(g, i)?.d; if (d) return d.opening || ''; }
  return '';
}

// ── 按鈕 ──
async function getHint(box, ply, last) {
  if (box.hint?.d) { box.hint.stage = 2; render(); return; }
  const h = box.hint = { wait: true };
  render();
  try { Object.assign(h, { d: await ask('coach', { what: 'hint', ply, last }), stage: 1 }); } catch (e) {
    h.err = e.message;
  }
  delete h.wait;
  render();
}
async function runReview(g) {
  const r = ui.keepReview = { sig: sigOf(g, g.moves.length) };
  ui.keepTry = null;
  ui.keepPly = null;
  render();
  try {
    while (ui.keepReview === r && !r.notes) {
      const x = await ask('coach', { what: 'review', ply: g.moves.length, last: lastOf(g, g.moves.length) });
      Object.assign(r, x);
      const won = g.result?.winner;
      r.mood = won == null || g.me === null ? 'calm' : won === g.me ? 'happy' : 'think';
      if (ui.keepReview === r) render();
    }
  } catch (e) { r.err = e.message; render(); }
}
async function startTry(g, n) {
  const t = ui.keepTry = { ply: n };
  delete ui.promo;
  ui.keepPly = n - 1;
  ui.sel = null;
  render();
  try { t.legal = (await ask('coach', { what: 'try', ply: n, last: lastOf(g, n) })).legal; } catch (e) { t.err = e.message; }
  render();
}
/** 重試時走了一步 */
export async function playTry(g, f, t, p2) {
  const x = ui.keepTry;
  x.wait = true;
  ui.sel = null;
  render();
  try {
    const d = await ask('coach', { what: 'try', ply: x.ply, last: lastOf(g, x.ply), f, t, ...(p2 ? { p: p2 } : {}) });
    Object.assign(x, { d, ok: d.ok });
  } catch (e) { x.err = e.message; }
  delete x.wait;
  render();
}
export function leaveTry() {
  if (!ui.keepTry) return;
  ui.keepPly = ui.keepTry.ply;
  delete ui.promo;
  ui.keepTry = null;
}

export function coachClick(d, g, { act, goTo }) {
  const t = retry(g);
  switch (d.act) {
    case 'co-again': act({ action: 'halt', again: true }); return true;
    case 'co-go': act({ action: 'halt' }); return true;
    case 'co-hint': if (t) getHint(t, t.ply - 1, lastOf(g, t.ply - 1)); else getHint(ui, g.moves.length, lastOf(g, g.moves.length)); return true;
    case 'co-review': runReview(g); return true;
    case 'co-next': goTo(g, Number(d.n), true); return true;
    case 'co-retry': startTry(g, t ? t.ply : Number(d.n)); return true;
    case 'co-leave': leaveTry(); render(); return true;
    default: return false;
  }
}
