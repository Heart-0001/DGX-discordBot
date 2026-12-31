// 拼城記的牌桌。規則全在後端(games/castle.py)：g.spots = 能放的格子和方向、每個方向能派人的特徵。
// 地圖是一張 SVG，用 viewBox 做拖曳和縮放；畫面每次推播整塊重畫，所以看哪裡(view)和演到哪(done、flashes)放模組變數。
import { act, esc, render, timeBar, ui } from './boards.js';
import { COLORS, KIND, TILES, WHO, grass, man, manIcon, tileArt, turnAt } from './board_rules_castle.js';

const MEN = 7;
const edge = (seat) => (seat === 4 ? '#b9b9b9' : COLORS[seat]);       // 黑色的色條在深色底看不到
const tall = () => matchMedia('(max-aspect-ratio: 1/1)').matches;
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

let view = null;            // { x, y, k }：畫面中央在地圖的哪裡、1 單位幾個像素
let moved = false;          // 使用者自己拖過 / 縮放過：就別自己跑掉
let done = null;            // 演過的最後一件事
let flashes = [];           // 剛算完分的地方 { cells, pts, seats, t0 }
let tiles = 0;              // 上次畫的時候有幾張板塊
let drop = null;            // 剛落下的板塊 { key, t0 }

const reset = () => { view = null; moved = false; done = null; flashes = []; tiles = 0; drop = null; };
const active = (g) => (g.pending ? g.players[g.pending.seats[0]] : null);

// ── 選取 ──
const rots = (g, key) => Object.keys(g.spots[key] || {}).map(Number).sort();
/** 目前選的那格能派人的特徵 */
const free = (g) => (ui.sel ? g.spots[`${ui.sel.x},${ui.sel.y}`]?.[ui.sel.r] || [] : []);
const picking = (g) => !!(g.pending?.mine && ui.sel && g.spots[`${ui.sel.x},${ui.sel.y}`]?.[ui.sel.r]);
const rot = (g) => (picking(g) ? ui.sel.r : (ui.r || 0) % g.spin);
function select(g, x, y, from) {
  const can = rots(g, `${x},${y}`);
  if (!can.length) return;
  ui.sel = { x, y, r: can.find((r) => r >= from) ?? can[0] };
  if (!free(g).includes(ui.man)) delete ui.man;
}

/** 派人的圓鈕：照特徵的位置擺，太擠的互相推開。座標是板塊上的 0–100，rad = 圓鈕半徑 */
function spotsOn(letter, r, ids, rad) {
  const pts = ids.map((i) => ({ i, f: TILES[letter].f[i], p: turnAt(TILES[letter].f[i].at, r).slice() }));
  const min = rad * 2 + 1.5, rim = rad * 0.95;
  for (let n = 0; n < 60; n++) {
    let hit = false;
    for (let a = 0; a < pts.length; a++) {
      for (let b = a + 1; b < pts.length; b++) {
        const p = pts[a].p, q = pts[b].p;
        const dx = q[0] - p[0] || 0.1, dy = q[1] - p[1] || 0.1, d = Math.hypot(dx, dy);
        if (d >= min) continue;
        const push = (min - d) / 2 / d;
        p[0] -= dx * push; p[1] -= dy * push; q[0] += dx * push; q[1] += dy * push;
        hit = true;
      }
    }
    for (const { p } of pts) for (const k of [0, 1]) p[k] = Math.min(100 - rim, Math.max(rim, p[k]));
    if (!hit) break;
  }
  return pts;
}
function manSpots(g, rad) {
  const r = ui.sel.r;
  return spotsOn(g.tile, r, free(g), rad).map(({ i, f, p: [x, y] }) => {
    const on = ui.man === i;
    return `<g class="cs-put${on ? ' is-on' : ''}" data-act="man" data-any data-m="${i}" transform="translate(${x.toFixed(1)} ${y.toFixed(1)})" role="button" aria-label="${on ? '取消' : '派'}${WHO[f.k]}" aria-pressed="${on}">
      <circle r="${rad}"/>${on ? `<g transform="scale(${(rad / 13.5).toFixed(2)})">${man(g.me, f.k === 'field')}</g>` : `<text style="font-size:${(rad * 1.15).toFixed(1)}px">${KIND[f.k]}</text>`}</g>`;
  }).join('');
}

// ── 地圖 ──
function bounds(g, over) {
  const at = g.board.map(([x, y]) => [x, y]);
  if (!over) at.push(...Object.keys(g.spots).map((k) => k.split(',').map(Number)));
  const xs = at.map((c) => c[0]), ys = at.map((c) => c[1]);
  return [Math.min(...xs) * 100, Math.min(...ys) * 100, (Math.max(...xs) + 1) * 100, (Math.max(...ys) + 1) * 100];
}

function draw(panel, g) {
  const box = panel.querySelector('.cs-map');
  const w = box?.clientWidth, h = box?.clientHeight;
  if (!w || !h) return;                                     // 小視窗時面板藏著，量不到
  const over = g.phase === 'gameover';
  const u = parseFloat(getComputedStyle(box).getPropertyValue('--u')) || 1;
  if (!moved || !view) {
    const [x0, y0, x1, y1] = bounds(g, over);
    const pad = 16 * u;
    view = { x: (x0 + x1) / 2, y: (y0 + y1) / 2, k: Math.min((w - pad) / (x1 - x0), (h - pad) / (y1 - y0), (tall() ? 1.3 : 1.7) * u) };
  }
  const k = view.k, px = (n) => (n * u) / k;               // 畫面上 n 個單位 = 地圖上多少
  const now = performance.now();
  flashes = flashes.filter((f) => now - f.t0 < 3000);
  const mine = !over && !!g.pending?.mine;
  const last = g.acts.findLast((a) => a.do === 'place');
  let out = '';
  for (const [x, y, t, r] of g.board) {
    const fresh = drop && drop.key === `${x},${y}` && now - drop.t0 < 600;
    out += `<g transform="translate(${x * 100} ${y * 100})">${grass()}<g${fresh ? ` class="cs-drop" style="animation-delay:-${((now - drop.t0) / 1000).toFixed(2)}s"` : ''}>${tileArt(t, r)}</g><rect class="cs-edge" width="100" height="100"/></g>`;
  }
  // 大家最後放的那張框起來，最新的那張粗一點
  const latest = new Map();
  for (const a of g.acts) if (a.do === 'place' && a.seat !== g.me) latest.set(a.seat, a);
  if (last) latest.set(last.seat, last);
  if (!over) {
    for (const a of latest.values()) {
      const big = a.id === last.id;
      const inset = px(big ? 2.5 : 1.5);
      const sq = `x="${a.x * 100 + inset}" y="${a.y * 100 + inset}" width="${100 - 2 * inset}" height="${100 - 2 * inset}"`;
      if (big) out += `<rect class="cs-last-bg" ${sq} stroke-width="${px(8)}"/>`;
      out += `<rect class="cs-last${big ? ' is-new' : ''}" ${sq} stroke="${COLORS[a.seat]}" stroke-width="${px(big ? 5 : 3)}"/>`;
    }
  }
  if (mine) {
    for (const key of Object.keys(g.spots)) {
      const [x, y] = key.split(',').map(Number);
      const on = ui.sel && ui.sel.x === x && ui.sel.y === y;
      out += `<g class="cs-free${on ? ' is-on' : ''}" data-act="cell" data-x="${x}" data-y="${y}" transform="translate(${x * 100} ${y * 100})" role="button" aria-label="放在這格">
        <rect x="4" y="4" width="92" height="92" rx="8" stroke-width="${px(2.5)}"/>${on ? '' : '<path d="M50 34V66M34 50H66"/>'}</g>`;
    }
  }
  const size = Math.max(1.25, px(20) / 22);                 // 縮很小的時候小人也要看得到
  for (const [x, y, t, r, f, seat] of g.board) {
    if (f === null) continue;
    const [ax, ay] = turnAt(TILES[t].f[f].at, r);
    out += `<g transform="translate(${x * 100 + ax} ${y * 100 + ay}) scale(${size.toFixed(3)})">${man(seat, TILES[t].f[f].k === 'field')}</g>`;
  }
  for (const f of flashes) {
    const late = `style="animation-delay:-${((now - f.t0) / 1000).toFixed(2)}s"`;
    out += f.cells.map(([x, y]) => `<rect class="cs-flash" x="${x * 100}" y="${y * 100}" width="100" height="100" fill="${COLORS[f.seats[0]]}" ${late}/>`).join('');
  }
  for (const f of flashes) {
    const cx = (f.cells.reduce((a, c) => a + c[0], 0) / f.cells.length) * 100 + 50;
    const cy = (f.cells.reduce((a, c) => a + c[1], 0) / f.cells.length) * 100 + 50;
    out += `<g transform="translate(${cx} ${cy})"><text class="cs-plus" fill="${COLORS[f.seats[0]]}" style="font-size:${px(40)}px;stroke-width:${px(7)}px;animation-delay:-${((now - f.t0) / 1000).toFixed(2)}s">+${f.pts}</text></g>`;
  }
  if (picking(g)) {
    const { x, y, r } = ui.sel;
    // 預覽不放大，才看得到跟旁邊接得怎樣；地圖縮小時圓鈕只放在大圖上
    const spots = 100 * k >= 130 * u ? manSpots(g, Math.max(10.5, (17 * u) / k)) : '';
    out += `<g class="cs-ghost" transform="translate(${x * 100} ${y * 100})">
      <g data-act="turn" data-any role="button" aria-label="轉一下"><rect class="cs-shadow" x="3" y="6" width="100" height="100" rx="3"/><g class="cs-float">${grass()}${tileArt(g.tile, r)}</g>
      <rect class="cs-ring" width="100" height="100" stroke="${COLORS[g.me]}" stroke-width="${px(4).toFixed(2)}"/></g>${spots}</g>`;
  }
  const svg = box.querySelector('svg');
  svg.innerHTML = out;
  frame(box);
}

function frame(box) {
  const w = box.clientWidth / view.k, h = box.clientHeight / view.k;
  box.querySelector('svg').setAttribute('viewBox', `${view.x - w / 2} ${view.y - h / 2} ${w} ${h}`);
}

/** 以畫面上的 (cx, cy) 為中心縮放 */
function zoom(box, factor, cx, cy) {
  const r = box.getBoundingClientRect();
  const u = parseFloat(getComputedStyle(box).getPropertyValue('--u')) || 1;
  const k = Math.min(3 * u, Math.max(0.22 * u, view.k * factor));
  const dx = cx - r.left - r.width / 2, dy = cy - r.top - r.height / 2;
  view.x += dx / view.k - dx / k;
  view.y += dy / view.k - dy / k;
  view.k = k;
  moved = true;
}

// ── 版面 ──
function playersHtml(g) {
  return `<ol class="cs-players" data-n="${g.players.length}">${g.players.map((p) => `<li class="${p.active ? 'is-active' : ''}${p.seat === g.me ? ' is-me' : ''}" data-uid="${esc(p.uid)}" style="--p:${edge(p.seat)}">
    <b class="cs-name">${p.bot ? '🤖 ' : ''}${esc(p.name)}</b><strong class="cs-score" aria-label="${p.score} 分">${p.score}</strong>
    <span class="cs-men" aria-label="剩 ${p.men} 個小人">${Array.from({ length: MEN }, (_, i) => manIcon(p.seat, i < p.men ? '' : 'is-out')).join('')}</span>
    <span class="cs-few">${manIcon(p.seat)}×${p.men}</span>
    <small class="cs-turn">${p.active ? (p.seat === g.me ? '輪到你' : '放板塊中') : p.seat === g.me ? '你' : ''}</small></li>`).join('')}</ol>`;
}

const HELP = `<dl class="cs-help"><dt>城</dt><dd>每張 2 分，盾牌再 2 分</dd><dt>路</dt><dd>每張 1 分</dd><dt>修道院</dt><dd>周圍放滿 9 分</dd><dt>草地</dt><dd>結束時，旁邊每座完成的城 3 分</dd></dl>`;

function tipHtml(g) {
  const p = g.pending;
  if (!p) return '';
  if (!p.mine) return `<p class="cs-tip"><b>等 <span>${esc(active(g).name)}</span></b><small>${g.me === null ? '觀戰中' : '點一下板塊可以轉著看'}</small></p>`;
  const me = g.players[g.me];
  if (!picking(g)) return `<p class="cs-tip is-mine"><b>輪到你</b><small>${me.men ? '點地圖上亮起來的格子' : '人都派出去了，這次只放板塊'}</small></p>`;
  const can = free(g);
  const text = !me.men ? '你的人都派出去了，只放板塊' : !can.length ? '這張上面的地方都有人了' : can.includes(ui.man) ? `派${WHO[TILES[g.tile].f[ui.man].k]}${TILES[g.tile].f[ui.man].k === 'field' ? '，收不回來喔' : ''}` : `要派人就點${tall() ? '下面' : ''}大圖上的圓鈕`;
  return `<p class="cs-tip is-mine"><b>放這裡？</b><small>${text}</small></p>`;
}

function cardHtml(g) {
  const r = rot(g);
  return `<div class="cs-card"><svg viewBox="0 0 100 100" aria-label="這次的板塊">
    <g data-act="turn" data-any>${grass()}${tileArt(g.tile, r)}</g>${picking(g) ? manSpots(g, tall() ? 13 : 10.5) : ''}</svg><small>剩 ${g.left} 張</small></div>`;
}

function btnsHtml(g) {
  if (!g.pending?.mine) return '';
  const sel = picking(g);
  const only = sel ? rots(g, `${ui.sel.x},${ui.sel.y}`).length < 2 : g.spin < 2;
  const kind = sel && free(g).includes(ui.man) ? TILES[g.tile].f[ui.man].k : null;
  return `<div class="cs-btns"><button class="bd-btn" data-act="turn" data-any data-k="turn"${only ? ' disabled' : ''}>↻ 轉一下</button>
    <button class="bd-btn bd-pri" data-act="ok" data-k="ok"${sel ? '' : ' disabled'}>${kind ? `放好了，派${WHO[kind]}` : sel ? '放好了，不派人' : '放好了'}</button></div>`;
}

const mapHtml = (extra = '') => `<div class="cs-map${extra}"><svg preserveAspectRatio="xMidYMid meet"></svg><button class="bd-btn cs-fit" data-act="fit" data-any data-k="fit">看全部</button></div>`;

export const castle = {
  opened: reset,
  sub: (g) => (!g.pending ? '' : `${g.pending.mine ? '輪到你' : `輪到 ${active(g).name}`}，剩 ${g.left} 張`),

  options(v) {
    const off = v.is_host ? '' : ' disabled';
    return `<fieldset class="bd-opts cs-opts"><legend>玩法${v.is_host ? '' : '（房主決定）'}</legend>
      <label><input type="checkbox" data-opt="farmer"${v.options.farmer ? ' checked' : ''}${off}><span><b>農夫</b><small>可以把人放草地，最後照旁邊蓋好的城算分</small></span></label>
      <div class="cs-opt"><b>一回合</b><div class="bd-seg" role="radiogroup" aria-label="一回合幾秒">${['60', '90', '150'].map((t) => `<label class="${String(v.options.time) === t ? 'is-on' : ''}"><input type="radio" name="o-time" data-opt="time" value="${t}"${String(v.options.time) === t ? ' checked' : ''}${off}>${t} 秒</label>`).join('')}</div></div></fieldset>`;
  },

  table(g, v) {
    const log = g.logs.slice(-12).reverse();
    return `<div class="cs-wrap${g.pending?.mine ? ' is-mine' : ''}"><div class="cs-left">${playersHtml(g)}${HELP}</div>
      <div class="cs-mid">${mapHtml()}<p class="cs-news">${esc(log[0] || '')}</p></div>
      <div class="cs-side">${timeBar(v)}${tipHtml(g)}${g.tile ? cardHtml(g) : ''}${btnsHtml(g)}
        <div class="bd-log"><h4>紀錄</h4><ol data-scroll="log">${log.map((t) => `<li>${esc(t)}</li>`).join('')}</ol></div></div></div>`;
  },

  modal: () => '',

  after(panel, g) {
    const last = g.acts.at(-1)?.id || 0;
    if (g.board.length < tiles) reset();                    // 再來一局
    if (done !== null && last > done && !calm()) {
      for (const a of g.acts) {
        if (a.id <= done) continue;
        if (a.do === 'score') flashes.push({ cells: a.cells, pts: a.pts, seats: a.seats, t0: performance.now() });
        else drop = { key: `${a.x},${a.y}`, t0: performance.now() };
      }
    }
    // 自己縮放過：只有新板塊跑到畫面外才重新對
    const place = g.acts.findLast((a) => a.do === 'place');
    const box = panel.querySelector('.cs-map');
    if (moved && view && box?.clientWidth && place && done !== null && place.id > done) {
      const hw = box.clientWidth / view.k / 2, hh = box.clientHeight / view.k / 2;
      if (place.x * 100 < view.x - hw || place.x * 100 + 100 > view.x + hw || place.y * 100 < view.y - hh || place.y * 100 + 100 > view.y + hh) moved = false;
    }
    done = last;
    tiles = g.board.length;
    draw(panel, g);
  },

  click(d, g) {
    switch (d.act) {
      case 'cell': {
        const x = Number(d.x), y = Number(d.y);
        if (ui.sel && ui.sel.x === x && ui.sel.y === y) select(g, x, y, ui.sel.r + 1);
        else select(g, x, y, ui.sel?.r ?? rot(g));
        break;
      }
      case 'turn':
        if (picking(g)) select(g, ui.sel.x, ui.sel.y, ui.sel.r + 1);
        else ui.r = ((ui.r || 0) + 1) % g.spin;
        break;
      case 'man': {
        const m = Number(d.m);
        if (ui.man === m) delete ui.man; else ui.man = m;
        break;
      }
      case 'ok': if (picking(g)) act({ ...ui.sel, man: free(g).includes(ui.man) ? ui.man : null }); return;
      case 'fit': moved = false; break;
      default: return;
    }
    render();
  },

  init(panel, getG) {
    const pts = new Map();      // 按在地圖上的手指
    let start = null, dragged = false, gap = 0;
    const box = () => panel.querySelector('.cs-map');
    const mineBox = (el) => panel.dataset.game === 'castle' && el.closest?.('.cs-map') && !el.closest('.cs-fit');
    panel.addEventListener('pointerdown', (ev) => {
      if (!mineBox(ev.target) || !view) return;
      if (ev.isPrimary) pts.clear();
      pts.set(ev.pointerId, [ev.clientX, ev.clientY]);
      if (pts.size === 1) { start = [ev.clientX, ev.clientY]; dragged = false; }
      gap = 0;
    });
    window.addEventListener('pointermove', (ev) => {
      const was = pts.get(ev.pointerId);
      const b = box();
      if (!was || !b || !view) return;
      if (ev.pointerType === 'mouse' && !ev.buttons) { pts.clear(); return; }
      pts.set(ev.pointerId, [ev.clientX, ev.clientY]);
      if (pts.size >= 2) {
        const [p, q] = [...pts.values()];
        const d = Math.hypot(p[0] - q[0], p[1] - q[1]);
        if (gap) zoom(b, d / gap, (p[0] + q[0]) / 2, (p[1] + q[1]) / 2);
        gap = d;
        dragged = true;
        frame(b);
        return;
      }
      if (!dragged && Math.hypot(ev.clientX - start[0], ev.clientY - start[1]) < 8) return;
      dragged = true;
      moved = true;
      view.x -= (ev.clientX - was[0]) / view.k;
      view.y -= (ev.clientY - was[1]) / view.k;
      frame(b);
    });
    const up = (ev) => {
      if (!pts.delete(ev.pointerId)) return;
      gap = 0;
      const g = getG();
      if (!pts.size && dragged && g) setTimeout(() => draw(panel, g));      // 放大過的預覽要跟著新的位置重擺
    };
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', up);
    // 拖完放開也會有 click，不能當成選格子
    panel.addEventListener('click', (ev) => { if (dragged && ev.detail && mineBox(ev.target)) ev.stopPropagation(); }, true);
    panel.addEventListener('wheel', (ev) => {
      const g = getG();
      if (!mineBox(ev.target) || !view || !g) return;
      ev.preventDefault();
      zoom(box(), Math.exp(-ev.deltaY * 0.0015), ev.clientX, ev.clientY);
      draw(panel, g);
    }, { passive: false });
  },

  result(g) {
    const rows = [...g.result.rows].sort((a, b) => b.total - a.total);
    const kinds = [['city', '城'], ['road', '路'], ['abbey', '修道院'], ['field', '草地']];
    return `<div class="cs-over"><ol class="cs-result" data-n="${rows.length}">${rows.map((r) => {
      const p = g.players[r.seat];
      const win = g.winners.includes(r.seat);
      return `<li class="${win ? 'is-win' : ''}${r.seat === g.me ? ' is-me' : ''}" data-uid="${esc(p.uid)}" style="--p:${edge(r.seat)}">
        <b class="cs-name">${manIcon(r.seat)}<span>${win ? '🏆 ' : ''}${p.bot ? '🤖 ' : ''}${esc(p.name)}</span>${r.seat === g.me ? '<em>你</em>' : ''}</b><strong>${r.total}<i>分</i></strong>
        <dl>${kinds.map(([k, n]) => `<div><dt>${n}</dt><dd>${r.got[k]}</dd></div>`).join('')}<div class="cs-end"><dt>結束時加</dt><dd>+${r.total - r.base}</dd></div></dl></li>`;
    }).join('')}</ol>${mapHtml(' cs-final')}</div>`;
  },
};
