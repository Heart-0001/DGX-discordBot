// 拉密的牌桌。合不合法最後由後端(games/rummy.py)決定；這裡照搬 read() 只是為了排牌時即時提示。
// 出牌全部在本機排：ui.draft = 排到一半的桌面(每組一個編號清單)、ui.sel = 選起來的牌，換步驟(含時間到)就清掉。
import { act, esc, render, signed, timeBar, ui } from './boards.js';
import { calm } from './cards.js';
import { JOKER, color, num, read, tileHtml, tileName } from './board_rules_rummy.js';

const OPEN = 30;
let sortBy = 'color';
let felt = 60;                                              // 桌上牌的寬(單位)；重畫時沿用，牌才不會先大後小
let done = null;                                            // 演過動畫的最後一件事
let drag = null;
let spots = new Map();                                      // 牌 → 上次畫在哪(相對於桌面)，電腦搬牌時從那裡滑過去
let shown = null;                                           // 正在演的那一步；剛演完的那一手不用再飛一次
let get = () => null;

const who = (g, seat) => (seat === g.me ? '你' : esc(g.players[seat].name));
const myTurn = (g) => !!g.pending?.mine && !g.show;           // show = 電腦(含代打)正在一張一張排
const tableIds = (g) => g.table.map((s) => s.map((f) => f[0]));
const handIds = (g) => g.hand.map((f) => f[0]);
const draft = (g) => g.show?.table || ui.draft || tableIds(g);
const sel = () => ui.sel || [];
const shape = (sets) => JSON.stringify(sets.map((s) => [...s].sort((a, b) => a - b)).sort((a, b) => a[0] - b[0]));
const dirty = (g) => !!ui.draft && shape(ui.draft) !== shape(tableIds(g));
const byNum = (a, b) => (a >= JOKER) - (b >= JOKER) || num(a) - num(b) || color(a) - color(b) || a - b;

/** 放進一組之後排到對的位置。原本的順序能成立就保留(鬼牌代替誰不亂跳) */
function arrange(rest, add, atStart) {
  const a = [...add].sort(byNum);
  const tries = [[...rest, ...a], [...a, ...rest]];
  if (atStart) tries.reverse();
  const all = tries[0];
  const real = all.filter((t) => t < JOKER);
  if (real.length > 1 && real.every((t) => num(t) === num(real[0]))) all.sort(byNum);      // 同號組照顏色排
  const keep = tries.find((x) => { const r = read(x); return r && r.tiles.every((t, i) => t === x[i]); });
  return keep || read(all)?.tiles || [...all].sort(byNum);
}

/** 從一組裡拿走幾張。順子中間被抽掉、剩下的不成組時，分成前後兩段 */
function remove(set, ids) {
  const rest = set.filter((t) => !ids.has(t));
  if (!rest.length) return [];
  if (read(rest)) return [read(rest).tiles];
  const run = read(set) && new Set(set.filter((t) => t < JOKER).map(color)).size === 1 && new Set(set.filter((t) => t < JOKER).map(num)).size > 1;
  if (!run) return [rest];
  const parts = [[]];
  for (const t of set) {
    if (!ids.has(t)) parts.at(-1).push(t);
    else if (parts.at(-1).length) parts.push([]);
  }
  return parts.filter((p) => p.length).map((p) => read(p)?.tiles || p);
}

/** 排到一半的狀態：每一組成不成立、放了幾張、破冰分數、能不能送出 */
function judge(g) {
  const sets = draft(g);
  const before = new Set(tableIds(g).flat());
  const used = sets.flat().filter((t) => !before.has(t));
  const reads = sets.map(read);
  const points = sets.reduce((n, s, i) => n + (reads[i] && s.every((t) => !before.has(t)) ? reads[i].points : 0), 0);
  const bad = reads.filter((r) => !r).length;
  const why = !used.length ? (dirty(g) ? '至少要從手上放一張牌' : '')
    : bad ? `還有 ${bad} 組湊不成`
      : !g.opened && points < OPEN ? `第一次出牌要 ${OPEN} 分，現在 ${points} 分` : '';
  return { sets, before, used, reads, points, why, ok: !!used.length && !why };
}

const locked = (g, set) => !g.opened && set.some((t) => g.table.some((s) => s.some((f) => f[0] === t)));

/** 把幾張牌搬到 to = 第幾組 | 'new' | 'hand' */
function move(g, ids, to, atStart = false) {
  let sets = draft(g);
  const before = new Set(tableIds(g).flat());
  delete ui.why;
  delete ui.sel;
  const target = typeof to === 'number' ? sets[to] : null;
  if (to === 'hand' && ids.some((t) => before.has(t))) ui.why = '桌上原本的牌不能收回手上';
  else if ((target && locked(g, target)) || sets.some((s) => locked(g, s) && s.some((t) => ids.includes(t)))) ui.why = '破冰之前不能動桌上原本的牌';
  if (ui.why) return render();
  const set = new Set(ids);
  if (target && ids.every((t) => target.includes(t))) {      // 同一組裡換位置(調鬼牌)
    const rest = target.filter((t) => !set.has(t));
    sets = sets.map((s) => (s === target ? arrange(rest, ids, atStart) : s));
  } else {
    sets = sets.flatMap((s) => {
      if (s === target) return [arrange(s.filter((t) => !set.has(t)), ids, atStart)];
      return ids.some((t) => s.includes(t)) ? remove(s, set) : [s];
    });
    if (to === 'new') sets.push(arrange([], ids));
  }
  ui.draft = sets;
  return render();
}

// ── 畫面 ──
function seatsHtml(g, v) {
  const n = g.players.length;
  const from = g.me === null ? 0 : g.me + 1;
  const list = Array.from({ length: g.me === null ? n : n - 1 }, (_, i) => g.players[(from + i) % n]);
  return `<ol class="rk-seats" data-n="${list.length}">${list.map((p) => {
    const last = g.acts.findLast((a) => a.seat === p.seat);
    const did = !last ? '' : last.do === 'play' ? `${last.open ? '破冰，' : ''}放了 ${last.n} 張` : last.do === 'draw' ? '抽了 1 張' : '沒出牌';
    const total = v.members.find((m) => m.uid === p.uid)?.total || 0;
    return `<li class="rk-seat${p.active ? ' is-active' : ''}" data-seat="${p.seat}" data-uid="${esc(p.uid)}">
      <b class="rk-name">${p.bot ? '🤖 ' : ''}${esc(p.name)}</b><strong class="rk-n">${p.n}<small>張</small></strong>
      <span class="rk-info"><em class="${p.opened ? 'is-open' : ''}">${p.opened ? '已破冰' : '未破冰'}</em><small>${p.active ? '出牌中' : did || (total ? `累計 ${signed(total)}` : '')}</small></span></li>`;
  }).join('')}</ol>`;
}

function setsHtml(g, j) {
  const fresh = new Set(g.fresh);
  const picked = new Set(sel());
  const mine = myTurn(g);
  const sets = j.sets.map((s, i) => {
    const lock = mine && locked(g, s);
    const bad = !g.show && !j.reads[i];
    const target = mine && picked.size && !lock && !s.every((t) => picked.has(t));
    const tiles = s.map((t) => {
      const cls = `${fresh.has(t) ? 'is-fresh' : ''}${!j.before.has(t) ? ' is-mine' : ''}${picked.has(t) ? ' is-sel' : ''}${mine && !lock ? ' is-drag' : ''}${g.show?.t === t ? ' is-moving' : ''}`.trim();
      return tileHtml(t, mine ? { tag: 'button', cls, attr: `data-act="tile" data-any data-t="${t}" data-k="t${t}" aria-label="${tileName(t)}"` } : { cls, attr: `data-t="${t}" aria-label="${tileName(t)}"` });
    }).join('');
    return `<div class="rk-set${bad ? ' is-bad' : ''}${lock ? ' is-lock' : ''}${target ? ' is-target' : ''}" data-g="${i}"${mine ? ' data-act="group" data-any' : ''}>${tiles}${bad ? `<span class="rk-flag">${s.length < 3 ? '不到 3 張' : '湊不成'}</span>` : ''}</div>`;
  }).join('');
  const slot = mine ? `<button class="rk-new${picked.size ? ' is-on' : ''}" data-act="new" data-any data-k="new" aria-label="放成新的一組">＋<small>新的一組</small></button>` : '';
  return sets + slot || '<p class="rk-empty">桌上還沒有牌</p>';
}

function sortHand(ids) {
  if (sortBy === 'num') return [...ids].sort(byNum);
  const seen = {};                                          // 同色同號的第二張排到後面，連號才不會被拆開
  const copy = new Map([...ids].sort((a, b) => a - b).map((t) => { const k = `${color(t)}-${num(t)}`; seen[k] = (seen[k] || 0) + 1; return [t, seen[k]]; }));
  return [...ids].sort((a, b) => color(a) - color(b) || (a < JOKER ? copy.get(a) - copy.get(b) : 0) || num(a) - num(b) || a - b);
}

function handHtml(g, j) {
  const onTable = new Set(j.sets.flat());
  const ids = sortHand(handIds(g).filter((t) => !onTable.has(t)));
  const picked = new Set(sel());
  const mine = myTurn(g);
  const n = ids.length;
  const wide = n <= 16 ? Math.max(n, 1) : Math.max(16, Math.ceil(n / 2));       // 橫的：兩排
  const tall = n <= 24 ? 8 : n <= 36 ? 9 : 10;                                  // 手機：一排 8–10 張
  const tiles = ids.map((t) => {
    const cls = `${t === g.drew ? 'is-drew' : ''}${picked.has(t) ? ' is-sel' : ''}${mine ? ' is-drag' : ''}`.trim();
    return tileHtml(t, mine ? { tag: 'button', cls, attr: `data-act="tile" data-any data-t="${t}" data-k="t${t}" aria-label="${tileName(t)}${t === g.drew ? '，剛抽到' : ''}"` } : { cls, attr: `data-t="${t}" aria-label="${tileName(t)}"` });
  }).join('');
  return `<div class="rk-hand" data-rows="${Math.ceil(n / tall)}"><div class="rk-tiles" style="--cols:${wide};--pcols:${tall}">${tiles || '<p>手牌都放上桌了</p>'}</div></div>`;
}

function tipHtml(g, j) {
  if (ui.why) return `<p class="rk-tip is-no"><b>${ui.why}</b></p>`;
  if (!myTurn(g)) {
    const cur = g.players[g.pending.seats[0]];
    const next = g.me !== null && (cur.seat + 1) % g.players.length === g.me;
    if (g.show) return `<p class="rk-tip"><span class="rk-wait">${cur.seat === g.me ? '電腦正在替你排牌' : `${esc(cur.name)} 正在排牌`}</span></p>`;
    return `<p class="rk-tip"><span class="rk-wait">等 ${esc(cur.name)} 出牌${next ? '，下一個就是你' : ''}</span>${g.me !== null && !g.opened ? `<span>你還沒破冰(${OPEN} 分)</span>` : ''}</p>`;
  }
  const picked = sel();
  if (picked.length) {
    const before = new Set(tableIds(g).flat());
    const back = picked.every((t) => !before.has(t)) && draft(g).some((s) => s.some((t) => picked.includes(t)));
    return `<div class="rk-tip is-sel"><b>選了 ${picked.length} 張</b><button class="bd-btn bd-pri" data-act="new" data-any data-k="new2">放成新的一組</button>
      ${back ? '<button class="bd-btn" data-act="back" data-any data-k="back">放回手上</button>' : ''}<button class="bd-btn bd-quiet" data-act="unsel" data-any data-k="unsel">取消</button><span>或點桌上的一組</span></div>`;
  }
  const head = !g.opened ? `第一次出牌 ${j.points} / ${OPEN} 分` : '輪到你';
  if (j.why) return `<p class="rk-tip is-no"><b>${head}</b><span>${j.why}</span></p>`;
  const text = j.ok ? `放了 ${j.used.length} 張，按「出好了」` : g.opened ? '出牌、重排桌面，或抽一張' : '只能用手牌湊新的組';
  return `<p class="rk-tip"><b>${head}</b><span>${text}</span></p>`;
}

function barHtml(g, j) {
  const seg = [['color', '照顏色'], ['num', '照數字']];
  const sort = g.me === null ? '' : `<div class="rk-sort" role="group" aria-label="手牌排序">${seg.map(([k, t]) => `<button data-act="sort" data-any data-by="${k}" data-k="s${k}" aria-pressed="${sortBy === k}">${t}</button>`).join('')}</div>`;
  let go = '';
  if (myTurn(g)) {
    const d = dirty(g);
    go = `<button class="bd-btn" data-act="reset" data-k="reset"${ui.draft ? '' : ' disabled'}>還原</button>
      <button class="bd-btn${d ? ' is-wait' : j.ok ? '' : ' bd-pri'}" data-act="draw" data-k="draw">${g.left ? '抽一張' : '不出'}</button>
      <button class="bd-btn rk-done${j.ok ? ' bd-pri' : ''}" data-act="done" data-k="done"${j.ok ? '' : ' disabled'}>出好了</button>`;
  }
  return `<div class="rk-bar">${g.me === null ? '<p class="rk-tip"><b>觀戰中</b></p>' : tipHtml(g, j)}${sort}<div class="rk-go">${go}</div></div>`;
}

function sideHtml(g) {
  const can = myTurn(g) && !dirty(g) && g.left;
  return `<aside class="rk-side"><button class="rk-deck" ${can ? 'data-act="draw" data-k="deck"' : 'disabled'} aria-label="牌堆剩 ${g.left} 張"><i></i><i></i><i></i><span>牌堆<b>${g.left}</b></span></button>
    <div class="bd-log"><h4>紀錄</h4><ol data-scroll="log">${[...g.logs].reverse().map((t) => `<li>${esc(t)}</li>`).join('')}</ol></div></aside>`;
}

// ── 桌上的牌縮到放得下 ──
function fit(panel) {
  const box = panel.querySelector('.rk-felt');
  const list = panel.querySelector('.rk-sets');
  if (!box?.clientHeight) return;                           // 小視窗時面板藏著
  const phone = matchMedia('(max-aspect-ratio: 1/1)').matches;
  const top = box.scrollTop;
  for (let s = phone ? 48 : 64; s >= (phone ? 30 : 32); s -= 2) {
    felt = s;
    list.style.setProperty('--tw', `calc(${s} * var(--u))`);
    if (box.scrollHeight <= box.clientHeight + 1) break;
  }
  box.classList.toggle('is-over', box.scrollHeight > box.clientHeight + 1);
  box.scrollTop = top;
}

// ── 動畫 ──
const mid = (el) => { const r = el.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; };

function animate(panel, g, a) {
  if (calm()) return;
  const seat = panel.querySelector(`.rk-seat[data-seat="${a.seat}"]`);
  if (a.do === 'play' && seat) {
    const [x, y] = mid(seat);
    g.fresh.forEach((t, i) => {
      const el = panel.querySelector(`.rk-felt [data-t="${t}"]`);
      if (!el?.offsetWidth) return;
      const [tx, ty] = mid(el);
      el.animate([{ transform: `translate(${x - tx}px, ${y - ty}px) scale(.6)`, opacity: 0.2 }, { transform: 'none', opacity: 1 }],
        { duration: 420, delay: Math.min(i, 10) * 50, easing: 'cubic-bezier(.2, .7, .3, 1)', fill: 'backwards' });
    });
  } else if (a.do === 'draw') {
    const deck = panel.querySelector('.rk-deck, .rk-felt');
    if (a.seat === g.me) {
      panel.querySelector('.rk-hand .is-drew')?.animate([{ transform: 'translateY(-60%)', opacity: 0 }, { transform: 'none', opacity: 1 }], { duration: 380, easing: 'ease-out' });
    } else if (seat && deck?.offsetWidth) {
      const [x, y] = mid(deck);
      const [tx, ty] = mid(seat);
      const el = document.createElement('i');
      el.className = 'rk-fly';
      panel.append(el);
      el.animate([{ transform: `translate(${x}px, ${y}px) translate(-50%, -50%)` }, { transform: `translate(${tx}px, ${ty}px) translate(-50%, -50%) scale(.6)`, opacity: 0.4 }],
        { duration: 420, easing: 'ease-in-out', fill: 'both' }).onfinish = () => el.remove();
    }
  }
}

/** 電腦一張一張搬牌：位置變了的牌從舊位置滑過來，剛從手上拿出來的從那個人的座位(或自己的手牌)飛過來 */
function slide(panel, g) {
  const list = panel.querySelector('.rk-sets');
  if (!list?.clientWidth) return;
  const step = g.show ? `${g.step_seq}:${JSON.stringify(g.show.table)}` : null;
  const box = panel.querySelector('.rk-felt');
  const hot = step && step !== shown && list.querySelector('.is-moving');
  if (hot) {                                                // 桌面捲得動時，跟著搬的那張走
    const a = hot.getBoundingClientRect(), b = box.getBoundingClientRect();
    if (a.top < b.top || a.bottom > b.bottom) box.scrollTop += (a.top + a.bottom - b.top - b.bottom) / 2;
  }
  const o = list.getBoundingClientRect();
  const now = new Map([...panel.querySelectorAll('.rk-felt [data-t], .rk-hand [data-t]')].map((el) => {
    const [x, y] = mid(el);
    return [Number(el.dataset.t), [x - o.left, y - o.top, el]];
  }));
  if (hot && !calm()) {
    const seat = panel.querySelector(`.rk-seat[data-seat="${g.pending?.seats[0]}"]`);
    const home = seat && mid(seat);
    for (const [t, [x, y, el]] of now) {
      const from = spots.get(t) || (t === g.show.t && home ? [home[0] - o.left, home[1] - o.top] : null);
      if (from && Math.hypot(from[0] - x, from[1] - y) > 2) {
        el.animate([{ transform: `translate(${from[0] - x}px, ${from[1] - y}px)` }, { transform: 'none' }], { duration: t === g.show.t ? 380 : 220, easing: 'cubic-bezier(.3, .7, .3, 1)' });
      }
    }
  }
  spots = now;
  if (step) shown = step;
}

// ── 拖曳 ──
/** 放開的位置算哪裡：第幾組 | 'new' | 'hand' | null。貼著某一組旁邊放也算那一組 */
function dropAt(panel, x, y) {
  const hit = document.elementFromPoint(x, y);
  if (!hit) return null;
  if (hit.closest('.rk-hand')) return { to: 'hand', el: hit.closest('.rk-hand') };
  if (!hit.closest('.rk-felt')) return null;
  let set = hit.closest('.rk-set');
  if (!set && !hit.closest('.rk-new')) {
    let best = felt * 0.5;
    for (const s of panel.querySelectorAll('.rk-set')) {
      const r = s.getBoundingClientRect();
      const d = Math.max(r.left - x, x - r.right);
      if (y >= r.top && y <= r.bottom && d < best * (r.height / (felt * 1.36))) { best = d; set = s; }
    }
  }
  if (set) {
    const r = set.getBoundingClientRect();
    return { to: Number(set.dataset.g), el: set, start: x < r.left + r.width / 2 };
  }
  return { to: 'new', el: panel.querySelector('.rk-new') };
}

function endDrag() {
  if (!drag) return;
  clearInterval(drag.timer);
  drag.ghost?.remove();
  for (const el of drag.panel.querySelectorAll('.is-drop, .is-lift, .is-dragging')) el.classList.remove('is-drop', 'is-lift', 'is-dragging');
  drag = null;
}

function onMove(ev) {
  if (!drag || ev.pointerId !== drag.id) return;
  if (!drag.ghost) {
    if (Math.hypot(ev.clientX - drag.x, ev.clientY - drag.y) < (ev.pointerType === 'mouse' ? 5 : 9)) return;
    const { panel, ids } = drag;
    const ghost = drag.ghost = document.createElement('div');
    ghost.className = 'rk-ghost';
    const els = ids.map((t) => panel.querySelector(`.rk-t[data-t="${t}"]`)).filter(Boolean);
    const w = drag.el.getBoundingClientRect().width;
    ghost.style.setProperty('--tw', `${w}PX`);
    for (const el of els) {
      const copy = el.cloneNode(true);
      copy.classList.remove('is-sel');
      ghost.append(copy);
      el.classList.add('is-lift');
    }
    panel.append(ghost);
    panel.classList.add('is-dragging');
    drag.timer = setInterval(edgeScroll, 40);
  }
  const lift = ev.pointerType === 'mouse' ? 0 : drag.ghost.offsetHeight * 0.9;       // 手指會蓋住牌，往上抬
  drag.at = [ev.clientX, ev.clientY - lift];
  drag.ghost.style.transform = `translate(${drag.at[0]}px, ${drag.at[1]}px) translate(-50%, -50%)`;
  const drop = dropAt(drag.panel, ...drag.at);
  for (const el of drag.panel.querySelectorAll('.is-drop')) el.classList.remove('is-drop');
  drop?.el?.classList.add('is-drop');
}

/** 拖著牌停在桌面上下緣：桌面自己捲 */
function edgeScroll() {
  const box = drag?.panel.querySelector('.rk-felt');
  if (!box || !drag.at) return;
  const [x, y] = drag.at;
  const r = box.getBoundingClientRect();
  const edge = Math.min(36, r.height / 4);
  if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) box.scrollTop += y < r.top + edge ? -10 : y > r.bottom - edge ? 10 : 0;
}

function onUp(ev) {
  if (!drag || ev.pointerId !== drag.id) return;
  const { panel, ids, seq, ghost, at } = drag;
  const g = get();
  const drop = ghost && ev.type === 'pointerup' ? dropAt(panel, ...at) : null;
  endDrag();
  if (!ghost) return;
  panel.dataset.dragged = '1';                              // 放開後瀏覽器還會補一個 click，擋掉
  setTimeout(() => { delete panel.dataset.dragged; }, 50);
  if (!drop || !g || g.step_seq !== seq || !myTurn(g)) return;
  const onTable = new Set(draft(g).flat());
  if (drop.to === 'hand' && !ids.some((t) => onTable.has(t))) return;
  move(g, ids, drop.to, drop.start);
}

export const rummy = {
  opened() { done = null; felt = 60; spots = new Map(); shown = null; },
  sub: (g) => (!g.pending ? '' : g.pending.mine ? '輪到你' : `輪到 ${g.players[g.pending.seats[0]].name}`),

  init(panel, getG) {
    get = getG;
    panel.addEventListener('pointerdown', (ev) => {
      endDrag();
      const el = ev.target.closest('.rk-t.is-drag');
      const g = getG();
      if (panel.dataset.game !== 'rummy' || !el || !g || !myTurn(g) || ev.button > 0) return;
      const t = Number(el.dataset.t);
      drag = { panel, el, id: ev.pointerId, x: ev.clientX, y: ev.clientY, seq: g.step_seq, ids: sel().includes(t) ? [...sel()] : [t] };
    });
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onUp);
    panel.addEventListener('click', (ev) => { if (panel.dataset.dragged) { ev.stopPropagation(); ev.preventDefault(); } }, true);
    panel.addEventListener('dragstart', (ev) => { if (panel.dataset.game === 'rummy') ev.preventDefault(); });
  },

  options(v) {
    const off = v.is_host ? '' : ' disabled';
    return `<fieldset class="bd-opts rk-opts"><legend>一回合幾秒${v.is_host ? '' : '（房主決定）'}</legend><div class="bd-seg" role="radiogroup" aria-label="一回合幾秒">${['60', '90', '120', '180']
      .map((t) => `<label class="${v.options.time === t ? 'is-on' : ''}"><input type="radio" name="o-time" data-opt="time" value="${t}"${v.options.time === t ? ' checked' : ''}${off}>${t} 秒</label>`).join('')}</div></fieldset>`;
  },

  table(g, v) {
    const j = judge(g);
    return `<div class="rk-wrap${myTurn(g) ? ' is-mine' : ''}"${g.me === null ? ' data-watch' : ''}>${seatsHtml(g, v)}
      <div class="rk-mid"><div class="rk-felt" data-scroll="felt"><div class="rk-sets" style="--tw:calc(${felt} * var(--u))">${setsHtml(g, j)}</div></div>${sideHtml(g)}</div>
      <div class="rk-me">${timeBar(v)}${barHtml(g, j)}${g.me === null ? '' : handHtml(g, j)}</div></div>`;
  },

  modal: () => '',

  after(panel, g) {
    endDrag();
    fit(panel);
    const last = g.acts.at(-1)?.id || 0;
    if (done !== null && last > done && last - done < 4 && panel.clientWidth) for (const a of g.acts) if (a.id > done && !(a.do === 'play' && shown)) animate(panel, g, a);
    if (last !== done) shown = null;
    done = last;
    slide(panel, g);
  },

  click(d, g) {
    if (d.act === 'sort') { sortBy = d.by; render(); return; }
    if (!myTurn(g)) return;
    const t = Number(d.t);
    const picked = sel();
    delete ui.why;
    switch (d.act) {
      case 'tile': {
        const sets = draft(g);
        const at = sets.findIndex((s) => s.includes(t));
        // 手上已經選了別處的牌，又點桌上某一組：放進去
        if (at >= 0 && picked.length && !picked.some((x) => sets[at].includes(x))) { move(g, picked, at); return; }
        if (at >= 0 && locked(g, sets[at])) ui.why = '破冰之前不能動桌上原本的牌';
        else ui.sel = picked.includes(t) ? picked.filter((x) => x !== t) : [...picked, t];
        render();
        break;
      }
      case 'group': if (picked.length) move(g, picked, Number(d.g)); break;
      case 'new':
        if (picked.length) move(g, picked, 'new');
        else { ui.why = '先點要放的牌，或直接把牌拖過來'; render(); }
        break;
      case 'back': move(g, picked, 'hand'); break;
      case 'unsel': delete ui.sel; render(); break;
      case 'reset': delete ui.draft; delete ui.sel; render(); break;
      case 'draw':
        if (dirty(g)) { ui.why = '桌面排到一半了，先按「還原」才能抽牌'; render(); } else act({ draw: true });
        break;
      case 'done': if (judge(g).ok) { delete ui.sel; act({ table: draft(g) }); } break;
      default:
    }
  },

  result(g, v) {
    const r = g.result;
    const total = (seat) => v.members.find((m) => m.uid === g.players[seat].uid)?.total ?? 0;
    const win = new Set(g.winners);
    const rows = [...r.rows].sort((a, b) => win.has(b.seat) - win.has(a.seat) || b.points - a.points);
    return `<ol class="rk-result" data-n="${rows.length}">${rows.map((x) => {
      const p = g.players[x.seat];
      const note = !x.left ? '出完了' : `剩 ${x.left} 張，手上 ${x.sum} 分${win.has(x.seat) ? '(最少)' : ''}`;
      return `<li class="${win.has(x.seat) ? 'is-win' : ''}${x.seat === g.me ? ' is-me' : ''}" data-uid="${esc(p.uid)}">
        <div class="rk-who"><b>${win.has(x.seat) ? '<i>🏆</i>' : ''}<span>${p.bot ? '🤖 ' : ''}${esc(p.name)}</span>${x.seat === g.me ? '<em>（你）</em>' : ''}</b><small>${note}</small></div>
        <div class="rk-left">${sortHand((p.hand || []).map((f) => f[0])).map((t) => tileHtml(t)).join('')}</div>
        <div class="rk-pts"><strong>${signed(x.points)}</strong><small>累計 ${signed(total(x.seat))}</small></div></li>`;
    }).join('')}</ol>`;
  },
};
