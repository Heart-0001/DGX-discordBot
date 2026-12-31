// 拓荒島的牌桌。規則全在後端(games/island.py)：能蓋哪裡、能用哪張卡看 g.can，最近發生的事看 g.acts(演動畫用)。
import { act, art, esc, render, timeBar, ui } from './boards.js';
import { calm } from './cards.js';
import { RULES_DATA } from './board_rules_data.js';
import { COST, DEV, RES, ri } from './board_rules_island.js';

const LAND = ['wood', 'brick', 'sheep', 'wheat', 'ore', 'desert'];
export const SEAT = ['#e04b3f', '#2f86e0', '#f4f0e6', '#8d5bd0'];
const BUILD = [['road', '道路', 0], ['town', '村莊', 1], ['city', '城鎮', 2], ['card', '發展卡']];
const PIPS = [0, 0, 1, 2, 3, 4, 5, 0, 5, 4, 3, 2, 1];

// 資源圖示：形狀和顏色都不同(圓木、磚牆、綿羊、麥穗、晶石)
const SPRITE = `<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
<symbol id="il-r0" viewBox="0 0 40 40"><g stroke="#3d2412" stroke-width="2" stroke-linejoin="round"><path d="M9 6h22a6.5 6.5 0 0 1 0 13H9z" fill="#9a6232"/><circle cx="9" cy="12.5" r="6.5" fill="#e8c088"/><path d="M9 21h22a6.5 6.5 0 0 1 0 13H9z" fill="#84522a"/><circle cx="9" cy="27.5" r="6.5" fill="#dcae74"/></g><g fill="none" stroke="#8a5a2c" stroke-width="1.5"><circle cx="9" cy="12.5" r="2.6"/><circle cx="9" cy="27.5" r="2.6"/></g></symbol>
<symbol id="il-r1" viewBox="0 0 40 40"><g fill="#d4573b" stroke="#57170c" stroke-width="2" stroke-linejoin="round"><path d="M3 22h16v11H3zM21 22h16v11H21zM12 9h16v11H12z"/></g></symbol>
<symbol id="il-r2" viewBox="0 0 40 40"><g stroke="#38423a" stroke-width="2.2" stroke-linecap="round"><path d="M14 28v7M26 28v7"/><path fill="#fbfaf3" d="M9 27c-6-1-7-9-1-11-1-7 8-10 11-6 3-4 12-3 12 3 7 0 8 11 1 13 0 6-9 7-12 3-3 4-10 4-11-2z"/><ellipse cx="31" cy="17" rx="5.5" ry="6.5" fill="#3b3a36"/></g><circle cx="33" cy="15.5" r="1.4" fill="#fff"/></symbol>
<symbol id="il-r3" viewBox="0 0 40 40"><path d="M20 38V14" stroke="#8a6112" stroke-width="2.6" stroke-linecap="round"/><g fill="#f4bf2c" stroke="#7a5208" stroke-width="1.6"><path d="M20 2c5 4 5 9 0 12-5-3-5-8 0-12z"/><path d="M19 17C11 18 8 14 8 8c7 0 11 3 11 9zM21 17c8 1 11-3 11-9-7 0-11 3-11 9zM19 28c-8 1-11-3-11-9 7 0 11 3 11 9zM21 28c8 1 11-3 11-9-7 0-11 3-11 9z"/></g></symbol>
<symbol id="il-r4" viewBox="0 0 40 40"><g stroke="#232c36" stroke-width="2" stroke-linejoin="round"><path fill="#8d9db0" d="M3 30 9 14l12-9 12 8 4 17-8 6H11z"/><path fill="#c3d0de" d="M9 14 21 5l-2 14z"/><path fill="#5f6f83" d="M33 13 19 19l10 17 8-6z"/><path fill="none" d="M9 14l10 5L11 36M19 19l10 17"/></g></symbol>
</defs></svg>`;

const who = (g, seat) => (seat === g.me ? '你' : esc(g.players[seat].name));
const btn = (a, text, cls = '', extra = '') => `<button class="bd-btn ${cls}" data-act="${a}" data-k="${a}" ${extra}>${text}</button>`;
const costHtml = (cost) => cost.map((n, i) => ri(i).repeat(n)).join('');
const sum = (a) => a.reduce((x, y) => x + y, 0);
const pile = (cards) => cards.map((n, i) => (n ? `<span class="il-amt">${ri(i)}<b>${n}</b><small>${RES[i]}</small></span>` : '')).join('');

// ── 棋盤 ──
const GEO = RULES_DATA.island_geo;
const XY = ([x, y]) => [x * Math.sqrt(3) / 2, y / 2];
const HEX = GEO.hex.map(XY);
const SPOT = GEO.spot.map(XY);
const f = (n) => +n.toFixed(3);
const hexPath = (r) => `M0 ${-r}L${f(r * 0.866)} ${-r / 2}V${r / 2}L0 ${r}L${f(-r * 0.866)} ${r / 2}V${-r / 2}Z`;
const mid = (e) => { const [a, b] = GEO.edge[e].map((v) => SPOT[v]); return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]; };
const HOUSE = 'M-.25 .23V-.05L0-.29L.25-.05V.23Z';
const CITY = 'M-.38 .27V-.24L-.2-.42L-.02-.24V-.07L.17-.23L.38-.05V.27Z';

export const piece = (kind, seat) => `<svg class="il-pc" viewBox="-.45 -.48 .9 .8" aria-hidden="true"><path d="${kind === 2 ? CITY : HOUSE}" fill="${SEAT[seat]}" stroke="#15181b" stroke-width=".07" stroke-linejoin="round"/></svg>`;

function road(e, color, cls = '') {
  const [a, b] = GEO.edge[e].map((v) => SPOT[v]);
  const at = (t) => `${f(a[0] + (b[0] - a[0]) * t)} ${f(a[1] + (b[1] - a[1]) * t)}`;
  const d = `M${at(0.17)}L${at(0.83)}`;
  return `<g class="${cls}" stroke-linecap="round" fill="none"><path d="${d}" stroke="#15181b" stroke-width=".24"/><path d="${d}" stroke="${color}" stroke-width=".14"/></g>`;
}
const house = (v, seat, kind, cls = '') => `<g transform="translate(${f(SPOT[v][0])} ${f(SPOT[v][1])})"><path class="${cls}" d="${kind === 2 ? CITY : HOUSE}" fill="${SEAT[seat]}" stroke="#15181b" stroke-width=".06" stroke-linejoin="round"/></g>`;

function ports(g) {
  return GEO.port.map(([e, h], i) => {
    const m = mid(e);
    const d = [m[0] - HEX[h][0], m[1] - HEX[h][1]];
    const len = Math.hypot(...d);
    const x = f(m[0] + d[0] / len * 0.73), y = f(m[1] + d[1] / len * 0.73);
    const kind = g.ports[i];
    const piers = GEO.edge[e].map((v) => `M${f(SPOT[v][0])} ${f(SPOT[v][1])}L${x} ${y}`).join('');
    return `<path d="${piers}" class="il-pier"/><g class="il-port" transform="translate(${x} ${y})"><circle r=".47"/>${kind === null
      ? '<text y=".13" class="is-any">3:1</text>' : `<use href="#il-r${kind}" x="-.26" y="-.42" width=".52" height=".52"/><text y=".35">2:1</text>`}</g>`;
  }).join('');
}

const chip = (n) => {
  const red = n === 6 || n === 8;
  const dots = Array.from({ length: PIPS[n] }, (_, i) => `<circle cx="${f((i - (PIPS[n] - 1) / 2) * 0.1)}" cy=".22" r=".042"/>`).join('');
  return `<g class="il-chip${red ? ' is-red' : ''}"><circle class="il-disc" r=".4"/><text y=".09">${n}</text>${dots}</g>`;
};

const ROBBER = '<g class="il-robber"><path d="M-.25 .36Q-.25-.04-.1-.1A.18 .18 0 1 1 .1-.1Q.25-.04 .25 .36Z"/><path class="il-eyes" d="M-.085-.25h.05M.035-.25h.05"/></g>';

const touch = () => matchMedia('(pointer: coarse)').matches;      // 手指容易點錯隔壁，先預覽再確定

/** 目前棋盤上可以點哪裡：{ kind: spot | road | hex, list } */
function targets(g) {
  const p = g.pending;
  if (!p?.mine || !g.can) return {};
  if (p.kind === 'town0') return { kind: 'spot', list: g.can.towns };
  if (p.kind === 'road0' || p.kind === 'roads') return { kind: 'road', list: g.can.roads };
  if (p.kind === 'robber') return { kind: 'hex', list: g.can.hexes.map(([h]) => h) };
  if (p.kind !== 'main' || !ui.build) return {};
  if (ui.build === 'road') return { kind: 'road', list: g.can.roads };
  return { kind: 'spot', list: ui.build === 'town' ? g.can.towns : g.can.cities };
}

function boardSvg(g) {
  const t = targets(g);
  const me = g.me ?? 0;
  const now = performance.now();
  const age = lit ? now - lit.at : 1e9;
  const hexes = HEX.map(([x, y], h) => {
    const land = LAND[g.land[h]];
    const hot = age < 2600 && g.nums[h] === lit.n;
    return `<g class="il-hex${g.robber === h ? ' is-robbed' : ''}" transform="translate(${f(x)} ${f(y)})">
      <path class="il-sand" d="${hexPath(1.005)}"/><path class="il-land il-t-${land}" d="${hexPath(0.945)}"/>
      <image href="board_art/il_${land}.webp" x="-.87" y="-.97" width="1.74" height="1.94" preserveAspectRatio="xMidYMid slice" clip-path="url(#il-clip)"/>
      ${g.robber === h ? `<path class="il-shade" d="${hexPath(0.945)}"/>` : ''}
      ${hot ? `<path class="il-hot${g.robber === h ? ' is-no' : ''}" d="${hexPath(0.9)}" style="animation-delay:${-Math.round(age)}ms"/>` : ''}
      ${g.nums[h] ? chip(g.nums[h]) : ''}${g.robber === h ? `<g transform="translate(${g.nums[h] ? '-.47 -.04' : '0 0'})">${ROBBER}</g>` : ''}</g>`;
  }).join('');
  const roads = g.roads.map(([e, s]) => road(e, SEAT[s], fresh('road', e, now))).join('');
  const towns = g.spots.map(([v, s, k]) => house(v, s, k, fresh(k === 2 ? 'city' : 'town', v, now))).join('');

  let marks = '';
  if (t.kind === 'hex') {
    marks = t.list.map((h) => `<g class="il-hit il-hit-hex" data-act="hex" data-i="${h}" transform="translate(${f(HEX[h][0])} ${f(HEX[h][1])})"><path d="${hexPath(0.88)}"/></g>`).join('');
  } else if (t.kind === 'road') {
    marks = t.list.map((e) => {
      const [x, y] = mid(e);
      const [a, b] = GEO.edge[e].map((v) => SPOT[v]);
      const d = `M${f(a[0] + (b[0] - a[0]) * 0.22)} ${f(a[1] + (b[1] - a[1]) * 0.22)}L${f(a[0] + (b[0] - a[0]) * 0.78)} ${f(a[1] + (b[1] - a[1]) * 0.78)}`;
      return `<g class="il-hit il-hit-road${ui.pick === e ? ' is-on' : ''}" data-act="edge" data-i="${e}"><path class="il-mark" d="${d}"/><circle class="il-area" cx="${f(x)}" cy="${f(y)}" r=".44"/></g>`;
    }).join('');
  } else if (t.kind === 'spot') {
    marks = t.list.map((v) => `<g class="il-hit il-hit-spot${ui.pick === v ? ' is-on' : ''}${ui.build === 'city' ? ' is-city' : ''}" data-act="spot" data-i="${v}" transform="translate(${f(SPOT[v][0])} ${f(SPOT[v][1])})">
      <circle class="il-mark" r="${ui.build === 'city' ? 0.44 : 0.23}"/><circle class="il-area" r=".5"/></g>`).join('');
  }
  const ghost = ui.pick === undefined ? '' : t.kind === 'spot' ? `<g class="il-ghost">${house(ui.pick, me, ui.build === 'city' ? 2 : 1)}</g>`
    : t.kind === 'road' ? `<g class="il-ghost is-road">${road(ui.pick, SEAT[me])}</g>` : '';
  return `<svg class="il-map${t.kind ? ` is-pick-${t.kind}` : ''}" viewBox="-5.55 -5.1 11.1 10.2" role="img" aria-label="棋盤">
    <defs><clipPath id="il-clip"><path d="${hexPath(0.945)}"/></clipPath></defs>
    ${ports(g)}${hexes}${t.kind === 'hex' ? marks : ''}<g class="${t.kind === 'hex' ? 'il-still' : ''}">${roads}${towns}</g>${t.kind === 'hex' ? '' : marks}${ghost}</svg>`;
}

// ── 動畫 ──
let seen = null;                  // 看過的最後一件事
let lit = null;                   // 剛擲出的點數 { n, at }
let built = new Map();            // 剛蓋的東西 → 時間
let queue = [];                   // 等畫完要飛的東西
let layer;

const fresh = (kind, at, now) => (now - (built.get(`${kind}:${at}`) ?? -1e9) < 500 ? 'il-new' : '');

/** 在畫之前看有沒有新的事，重畫時動畫才接得上 */
function see(g) {
  const last = g.acts.at(-1)?.id || 0;
  if (seen !== null && last > seen && last - seen < 9) {
    const now = performance.now();
    for (const a of g.acts) {
      if (a.id <= seen) continue;
      if (a.do === 'roll') lit = { n: a.dice[0] + a.dice[1], at: now };
      if (['road', 'town', 'city'].includes(a.do)) built.set(`${a.do}:${a.at}`, now);
      queue.push(a);
    }
  }
  seen = last;
}

const center = (el) => { const r = el.getBoundingClientRect(); return r.width ? [r.left + r.width / 2, r.top + r.height / 2] : null; };

function pop([x, y], html, cls = '', delay = 0) {
  const el = document.createElement('div');
  el.className = `il-pop ${cls}`;
  el.innerHTML = html;
  layer.append(el);
  const half = el.offsetWidth / 2 + 6;
  el.style.left = `${Math.max(half, Math.min(innerWidth - half, x))}px`;
  el.style.top = `${y}px`;
  el.animate([{ opacity: 0, transform: 'translate(-50%, -30%) scale(.7)' }, { opacity: 1, transform: 'translate(-50%, -50%) scale(1)', offset: 0.12 },
    { opacity: 1, offset: 0.8 }, { opacity: 0, transform: 'translate(-50%, -80%)' }], { duration: 1900, delay, fill: 'both' }).onfinish = () => el.remove();
}

function fly(from, to, k, delay) {
  if (calm()) return;
  const el = document.createElement('span');
  el.className = 'il-fly';
  el.innerHTML = ri(k);
  layer.append(el);
  el.animate([{ transform: `translate(${from[0]}px, ${from[1]}px) translate(-50%, -50%) scale(1.2)`, opacity: 0 }, { opacity: 1, offset: 0.15 },
    { transform: `translate(${to[0]}px, ${to[1]}px) translate(-50%, -50%) scale(.8)`, opacity: 1 }],
  { duration: 650, delay, easing: 'cubic-bezier(.4, 0, .3, 1)', fill: 'both' }).onfinish = () => el.remove();
}

function effect(panel, g, a) {
  const seat = panel.querySelector(`.il-pl[data-seat="${a.seat}"]`);
  const to = seat && center(seat);
  if (!to) return;                                         // 小視窗時面板藏著，量不到位置
  if (a.do === 'get' && sum(a.res)) {
    const hexes = [...panel.querySelectorAll('.il-map .il-hex')];
    let i = 0;
    a.res.forEach((n, k) => {
      for (let j = 0; j < Math.min(n, 4); j++) {
        const h = g.land.findIndex((l, x) => l === k && lit && g.nums[x] === lit.n && x !== g.robber);
        const from = hexes[h] && center(hexes[h]);
        if (from) fly(from, to, k, 250 + i++ * 90);
      }
    });
    pop(to, a.res.map((n, k) => (n ? `<span>+${n}${ri(k)}</span>` : '')).join(''), '', 700);
  } else if (a.do === 'steal') {
    const victim = panel.querySelector(`.il-pl[data-seat="${a.to}"]`);
    if (victim) pop(center(victim), '被偷 1 張', 'is-bad');
    pop(to, '+1 偷到', '', 250);
  } else if (a.do === 'discard') pop(to, `丟掉 ${a.n} 張`, 'is-bad');
  else if (a.do === 'bank') pop(to, `<span>−${a.n}${ri(a.give)}</span><span>+1${ri(a.get)}</span>`);
  else if (a.do === 'deal') pop(to, '成交！');
  else if (a.do === 'mono') pop(to, `<span>+${a.n}${ri(a.res)}</span>`);
  else if (a.do === 'card') pop(to, '買了發展卡');
  else if (a.do === 'dev') pop(to, `使用${DEV[a.kind][0]}卡`);
}

// ── 畫面各區 ──
/** 現在輪到誰：開局放村莊時 g.turn 還停在第一個人，要看 pending */
const actor = (g) => (g.pending.kind === 'town0' || g.pending.kind === 'road0' ? g.pending.seats[0] : g.turn);

function playerHtml(g, p) {
  const turn = g.pending && actor(g) === p.seat;
  const said = g.offer?.said.find(([s]) => s === p.seat);
  const tag = said ? `<em class="il-say ${said[1] ? 'is-yes' : 'is-no'}">${said[1] ? '願意換' : '不換'}</em>`
    : p.active && !turn ? `<em class="il-say">${g.pending.kind === 'discard' ? '丟牌中' : '行動中'}</em>` : turn ? '<em class="il-say is-turn">回合中</em>' : '';
  const stat = (label, n, cls = '') => `<span class="${cls}"><small>${label}</small><b>${n}</b></span>`;
  return `<li class="il-pl${turn ? ' is-turn' : ''}${p.seat === g.me ? ' is-me' : ''}" data-seat="${p.seat}" data-uid="${esc(p.uid)}" style="--s:${SEAT[p.seat]}">
    <div class="il-pl-h">${piece(1, p.seat)}<b class="il-name">${p.bot ? '🤖 ' : ''}${esc(p.name)}</b><strong aria-label="${p.points} 分">${p.points}<small>分</small></strong></div>
    <div class="il-stats">${stat('資源', p.n, p.n > 7 ? 'is-warn' : '')}${stat('發展', p.dev)}${stat('巡守', p.knights, g.army === p.seat ? 'is-own' : '')}${stat('道路', p.road, g.longest === p.seat ? 'is-own' : '')}</div>
    <div class="il-tags">${tag}${g.longest === p.seat ? '<i>最長道路 +2</i>' : ''}${g.army === p.seat ? '<i>最大巡守隊 +2</i>' : ''}</div></li>`;
}

const bankHtml = (g) => `<div class="il-bank"><small>銀行剩下</small><div>${g.bank.map((n, i) => `<span>${ri(i)}<b>${n}</b></span>`).join('')}<span class="il-deck" title="發展卡">🂠<b>${g.deck}</b></span></div></div>`;

const PIP_AT = { 1: [4], 2: [0, 8], 3: [0, 4, 8], 4: [0, 2, 6, 8], 5: [0, 2, 4, 6, 8], 6: [0, 2, 3, 5, 6, 8] };
function diceHtml(g) {
  const age = lit ? performance.now() - lit.at : 1e9;
  const die = (n, i) => `<svg viewBox="0 0 60 60" class="il-die${age < 700 ? ' is-roll' : ''}" style="animation-delay:${-Math.round(age) + i * 40}ms"><rect x="3" y="3" width="54" height="54" rx="12"/>${
    (PIP_AT[n] || []).map((k) => `<circle cx="${15 + (k % 3) * 15}" cy="${15 + Math.floor(k / 3) * 15}" r="5.6"/>`).join('')}</svg>`;
  const n = g.dice ? g.dice[0] + g.dice[1] : 0;
  return `<div class="il-dice${g.rolled ? '' : ' is-old'}" aria-label="${n ? `骰子 ${n}` : '還沒擲骰子'}">${die(g.dice?.[0], 0)}${die(g.dice?.[1], 1)}<b class="${n === 7 || n === 6 || n === 8 ? 'is-red' : ''}">${n || ''}</b></div>`;
}

const stolenText = (g) => (!g.stole ? '' : g.stole.seat === g.me ? `你偷到 ${esc(g.players[g.stole.to].name)} 的${RES[g.stole.res]}`
  : `${esc(g.players[g.stole.seat].name)} 偷走你的${RES[g.stole.res]}`);

function topHtml(g) {
  const stole = stolenText(g);
  return `<div class="il-top">${diceHtml(g)}${stole ? `<p class="il-stole">${ri(g.stole.res)}<span>${stole}</span></p>` : ''}
    <div class="bd-log il-log"><ol data-scroll="il-log">${g.logs.slice(-30).reverse().map((t) => `<li>${esc(t)}</li>`).join('')}</ol></div></div>`;
}

const WAIT = { town0: '放村莊', road0: '放道路', roll: '擲骰子', discard: '丟牌', robber: '移動盜賊', roads: '鋪路', main: '行動' };
const tip = (title, text = '') => `<p class="il-tip"><b>${title}</b>${text ? `<span>${text}</span>` : ''}</p>`;

/** 出價中：出價的人看誰答應，其他人按換不換 */
function offerHtml(g) {
  const o = g.offer;
  const mine = g.me === o.seat;
  const want = `<div class="il-deal"><div><small>${mine ? '你給' : '你會拿到'}</small><p>${pile(o.give)}</p></div><div><small>${mine ? '你要' : '你要給'}</small><p>${pile(o.want)}</p></div></div>`;
  if (mine) {
    const rows = g.players.filter((p) => p.seat !== g.me).map((p) => {
      const said = o.said.find(([s]) => s === p.seat)?.[1];
      return `<li style="--s:${SEAT[p.seat]}"><b>${esc(p.name)}</b>${said ? btn('deal', '成交', 'bd-pri', `data-seat="${p.seat}" data-k="deal${p.seat}"`) : `<span>${said === false ? '不換' : '考慮中…'}</span>`}</li>`;
    }).join('');
    return `${tip('你在問大家', o.said.some(([, y]) => y) ? '挑一個人成交' : '等大家回答')}${want}<ol class="il-said">${rows}</ol>${btn('cancel', '收回出價')}`;
  }
  const head = tip(`${esc(g.players[o.seat].name)} 想交易`);
  if (g.me === null) return `${head}${want.replace('你會拿到', '他給').replace('你要給', '他要')}`;
  const said = o.said.find(([s]) => s === g.me)?.[1];
  const note = said === true ? '你答應了，等對方決定' : said === false ? '你回了不要' : o.can ? '' : '你的資源不夠，換不了';
  return `${head}${want}${note ? `<p class="il-note">${note}</p>` : ''}<div class="il-yn">${btn('yes', said ? '✓ 已答應' : '換', 'bd-pri', `data-any${o.can ? '' : ' disabled'}`)}${btn('no', '不要', said === false ? 'is-on' : '', 'data-any')}</div>`;
}

function actionsHtml(g) {
  const p = g.pending;
  const cur = g.players[p.seats[0]];
  if (g.offer && p.kind === 'main') return offerHtml(g);
  if (!p.mine) {
    if (p.kind === 'discard') return tip('擲出 7', `等 ${p.seats.map((s) => esc(g.players[s].name)).join('、')} 丟牌`);
    return `${tip(`等 ${esc(cur.name)} ${WAIT[p.kind]}`, g.me === null ? '你在觀戰' : '')}`;
  }
  const why = ui.why ? `<p class="il-why">${ui.why}</p>` : '';
  if (ui.pick !== undefined && targets(g).kind) {
    const spot = targets(g).kind === 'spot';
    return `${tip(ui.build === 'city' ? '升級這個村莊？' : spot ? '放在這裡？' : '鋪在這裡？', spot && ui.build !== 'city' ? spotInfo(g, ui.pick) : '')}<div class="il-yn">${btn('put', '確定', 'bd-pri')}${btn('unpick', '換一個')}</div>`;
  }
  switch (p.kind) {
    case 'town0': return tip('輪到你放村莊', '點棋盤上的白圈');
    case 'road0': return tip('放一段道路', '接在剛蓋的村莊旁邊');
    case 'roll': return `${tip('輪到你', g.can.dev.length ? '也可以先用發展卡再擲' : '')}<div class="il-main">${btn('roll', '🎲 擲骰子', 'bd-pri il-big')}${g.can.dev.includes('knight') ? btn('knight', '先派巡守') : ''}</div>`;
    case 'discard': return `${tip('手牌超過 7 張', `要丟掉 ${p.need} 張`)}`;
    case 'robber': return tip('移動盜賊', '點一塊亮起來的地');
    case 'roads': return `${tip('免費鋪路', `還能鋪 ${g.free} 段`)}${btn('skip', '不鋪了')}`;
    default:
  }
  const left = g.players[g.me].left;
  const builds = BUILD.map(([k, name, li]) => {
    const ok = k === 'card' ? g.can.card : g.can[`${k === 'city' ? 'citie' : k}s`].length > 0;
    return `<button class="il-build${ok ? '' : ' is-off'}${ui.build === k ? ' is-on' : ''}" data-act="build" data-any data-v="${k}" data-k="b${k}" aria-pressed="${ui.build === k}">
      <b>${name}</b><span>${costHtml(COST[k])}</span><small>${k === 'card' ? `剩 ${g.deck} 張` : `剩 ${left[li]} 個`}</small></button>`;
  }).join('');
  const hint = ui.build ? tip({ road: '鋪道路', town: '蓋村莊', city: '升級城鎮' }[ui.build], ui.build === 'city' ? '點自己的村莊' : '點棋盤上亮起來的地方')
    : tip('輪到你', '蓋東西、交易，或結束回合');
  return `${why || hint}<div class="il-builds">${builds}</div><div class="il-yn">${btn('trade', '交易')}${btn('end', '結束回合', 'bd-pri')}</div>`;
}

/** 路口旁邊有什麼，放開局村莊時幫忙看 */
function spotInfo(g, v) {
  const [x, y] = SPOT[v];
  return HEX.map(([hx, hy], h) => (Math.hypot(hx - x, hy - y) < 1.1 && g.land[h] !== 5 ? `<em>${ri(g.land[h])}${g.nums[h]}</em>` : '')).join('') || '旁邊沒有資源';
}

function handHtml(g) {
  if (g.me === null) return `<div class="il-hand is-watch">${bankHtml(g)}</div>`;
  const res = g.res.map((n, i) => `<div class="il-card il-c${i}${n ? '' : ' is-zero'}">${ri(i)}<b>${n}</b><span>${RES[i]}</span>${g.rates[i] < 4 ? `<em>${g.rates[i]} 換 1</em>` : ''}</div>`).join('');
  const all = [...g.dev, ...g.fresh];
  const devs = Object.keys(DEV).filter((k) => all.includes(k)).map((k) => {
    const n = all.filter((x) => x === k).length;
    const usable = g.can?.dev.includes(k);
    const onlyNew = k !== 'vp' && !g.dev.includes(k);
    return `<button class="il-dev${usable ? ' is-can' : ''}${onlyNew ? ' is-new' : ''}" data-act="dev" data-any data-v="${k}" data-k="d${k}">
      ${art(`il_d_${k}`, DEV[k][1])}<b>${DEV[k][0]}</b>${n > 1 ? `<i>×${n}</i>` : ''}${onlyNew ? '<em>下回合</em>' : ''}</button>`;
  }).join('');
  const hot = g.can?.dev.length ? ' is-can' : '';
  return `<div class="il-hand"><div class="il-res" aria-label="我的資源，共 ${sum(g.res)} 張">${res}</div>
    <div class="il-devs">${devs || '<p>還沒有發展卡</p>'}</div>
    <button class="il-devbtn${hot}" data-act="devs" data-any data-k="devs"${all.length ? '' : ' disabled'}><b>${all.length}</b><span>發展卡</span></button></div>`;
}

// ── 視窗 ──
function stepper(side, cards, i, n, max, note) {
  return `<div class="il-step${n ? ' is-on' : ''}"><button class="il-plus" data-act="add" data-any data-side="${side}" data-i="${i}" data-k="${side}+${i}" aria-label="多一張${RES[i]}"${n >= max ? ' disabled' : ''}>${ri(i)}<b>${n}</b></button>
    <button class="il-minus" data-act="sub" data-any data-side="${side}" data-i="${i}" data-k="${side}-${i}" aria-label="少一張${RES[i]}"${n ? '' : ' disabled'}>−</button><small>${note}</small></div>`;
}

function tradeModal(g) {
  const { give, want } = ui.trade;
  const gi = give.findIndex((n) => n), wi = want.findIndex((n) => n);
  const bank = gi >= 0 && wi >= 0 && sum(give) === g.rates[gi] && sum(want) === 1 && give[gi] === g.rates[gi] && g.bank[wi] > 0;
  const why = !sum(give) || !sum(want) ? '點圖示加一張' : bank ? '' : '可以問大家要不要換';
  return `<h3>交易</h3>
    <h4>我給</h4><div class="il-steps">${give.map((n, i) => stepper('give', give, i, n, want[i] ? 0 : g.res[i], `有 ${g.res[i]}，${g.rates[i]}:1`)).join('')}</div>
    <h4>我要</h4><div class="il-steps">${want.map((n, i) => stepper('want', want, i, n, give[i] ? 0 : 19, `銀行剩 ${g.bank[i]}`)).join('')}</div>
    <p class="il-note">${why || `跟銀行：${g.rates[gi]} ${RES[gi]}換 1 ${RES[wi]}`}</p>
    <div class="il-foot">${btn('bank', '跟銀行換', bank ? 'bd-pri' : '', bank ? '' : 'disabled')}${btn('ask', '問大家', bank || !sum(give) || !sum(want) ? '' : 'bd-pri', sum(give) && sum(want) ? '' : 'disabled')}${btn('close', '關掉', 'bd-quiet')}</div>`;
}

function discardModal(g) {
  const need = g.pending.need;
  const drop = ui.drop || [0, 0, 0, 0, 0];
  const n = sum(drop);
  return `<h3>丟掉 ${need} 張</h3><p>點資源決定丟哪些，已經選了 <b>${n}</b> / ${need}</p>
    <div class="il-steps">${drop.map((d, i) => stepper('drop', drop, i, d, n >= need ? d : g.res[i], `留 ${g.res[i] - d} 張`)).join('')}</div>
    <div class="il-foot">${btn('discard', '丟掉', 'bd-pri', n === need ? '' : 'disabled')}</div>`;
}

function robModal(g) {
  const who2 = g.can.hexes.find(([h]) => h === ui.rob)?.[1] || [];
  return `<h3>要偷誰？</h3><div class="il-victims">${who2.map((s) => `<button class="bd-btn" data-act="victim" data-seat="${s}" data-k="v${s}">${piece(1, s)}<b>${esc(g.players[s].name)}</b><span>${g.players[s].n} 張牌，${g.players[s].points} 分</span></button>`).join('')}</div>
    <div class="il-foot">${btn('close', '換一塊地')}</div>`;
}

function devWhy(g, k) {
  if (k === 'vp') return '這張會自動算分';
  if (!g.dev.includes(k)) return '這回合剛買的，下回合才能用';
  if (g.can?.dev.includes(k)) return '';
  if (!g.pending?.mine) return '輪到你的時候才能用';
  if (g.pending.kind !== 'roll' && g.pending.kind !== 'main') return '現在不能用';
  return g.played ? '一回合只能用一張發展卡' : k === 'road' ? '沒有地方可以鋪路' : '銀行沒有資源了';
}

function devModal(g) {
  const all = [...g.dev, ...g.fresh];
  if (ui.card === 'list') {
    return `<h3>我的發展卡</h3><div class="il-devlist">${Object.keys(DEV).filter((k) => all.includes(k)).map((k) => `<button class="il-dev${g.can?.dev.includes(k) ? ' is-can' : ''}" data-act="dev" data-any data-v="${k}" data-k="l${k}">${art(`il_d_${k}`, DEV[k][1])}<b>${DEV[k][0]}</b><i>×${all.filter((x) => x === k).length}</i></button>`).join('')}</div>
      <div class="il-foot">${btn('close', '關掉')}</div>`;
  }
  const k = ui.card;
  const why = devWhy(g, k);
  let pick = '', ready = !why;
  if (!why && k === 'plenty') {
    const get = ui.get || [0, 0, 0, 0, 0];
    const need = Math.min(2, sum(g.bank));
    ready = sum(get) === need;
    pick = `<div class="il-steps">${get.map((n, i) => stepper('get', get, i, n, sum(get) >= need ? n : g.bank[i], `銀行剩 ${g.bank[i]}`)).join('')}</div>`;
  }
  if (!why && k === 'mono') {
    ready = ui.res !== undefined;
    pick = `<div class="il-steps">${RES.map((r, i) => `<button class="il-mono${ui.res === i ? ' is-on' : ''}" data-act="mono" data-any data-i="${i}" data-k="m${i}" aria-pressed="${ui.res === i}">${ri(i)}<b>${r}</b></button>`).join('')}</div>`;
  }
  return `<h3>${DEV[k][0]}卡</h3><div class="il-look">${art(`il_d_${k}`, DEV[k][1])}<div><p>${DEV[k][2]}</p>${why ? `<p class="il-why">${why}</p>` : ''}</div></div>${pick}
    <div class="il-foot">${why ? '' : btn('use', '使用', 'bd-pri', ready ? '' : 'disabled')}${btn('close', why ? '知道了' : '先不用')}</div>`;
}

function result(g) {
  const rows = [...g.result.rows].sort((a, b) => b.total - a.total || a.seat - b.seat);
  const cell = (n, pts) => `<td><b>${pts}</b>${n === null ? '' : `<small>${n} 個</small>`}</td>`;
  const rolls = g.result.rolls.slice(2);
  const top = Math.max(1, ...rolls);
  return `<div class="il-end"><table class="il-score"><thead><tr><th></th><th>村莊</th><th>城鎮</th><th>勝利點卡</th><th>最長道路</th><th>最大巡守隊</th><th>總分</th></tr></thead><tbody>${rows.map((r) => `<tr class="${r.seat === g.me ? 'is-me' : ''}${g.winners.includes(r.seat) ? ' is-win' : ''}" data-uid="${esc(g.players[r.seat].uid)}">
      <th><span>${piece(1, r.seat)}<b>${g.winners.includes(r.seat) ? '🏆 ' : ''}${esc(g.players[r.seat].name)}</b></span></th>${cell(r.towns, r.towns)}${cell(r.cities, r.cities * 2)}${cell(null, r.vp)}${cell(null, r.road)}${cell(null, r.army)}<td class="il-total">${r.total}</td></tr>`).join('')}</tbody></table>
    <div class="il-end-low"><figure class="il-rolls"><figcaption>各點數擲出幾次</figcaption><div>${rolls.map((n, i) => `<span${i + 2 === 7 ? ' class="is-seven"' : ''}><b>${n}</b><i style="--h:${(n / top).toFixed(3)}"></i><small>${i + 2}</small></span>`).join('')}</div></figure>
      <div class="il-final">${boardSvg(g)}</div></div></div>`;
}

export const island = {
  opened() { seen = null; lit = null; built = new Map(); queue = []; },
  sub: (g) => `${!g.pending ? '' : g.pending.mine ? '輪到你，' : g.pending.kind === 'discard' ? '大家丟牌中，' : `輪到 ${g.players[actor(g)].name}，`}${g.goal} 分獲勝`,

  init(panel) {
    document.body.insertAdjacentHTML('beforeend', SPRITE);
    // 圖留一份在記憶體，每次重畫才不會閃
    island.pics = LAND.map((l) => Object.assign(new Image(), { src: `board_art/il_${l}.webp` }));
    layer = document.createElement('div');
    layer.className = 'il-fx';
    layer.setAttribute('aria-hidden', 'true');
    panel.append(layer);
  },

  options(v) {
    const off = v.is_host ? '' : ' disabled';
    const goal = String(v.options.goal);
    return `<fieldset class="bd-opts il-opts"><legend>玩法${v.is_host ? '' : '（房主決定）'}</legend>
      <div class="il-opt"><b>幾分獲勝</b><div class="bd-seg" role="radiogroup" aria-label="幾分獲勝">${['8', '10', '12'].map((k) => `<label class="${goal === k ? 'is-on' : ''}"><input type="radio" name="o-goal" data-opt="goal" value="${k}"${goal === k ? ' checked' : ''}${off}>${k} 分</label>`).join('')}</div></div>
      <label><input type="checkbox" data-opt="kind"${v.options.kind ? ' checked' : ''}${off}><span><b>不欺負落後的人</b><small>公開分數不到 3 分的，盜賊不能找他</small></span></label></fieldset>`;
  },

  table(g, v) {
    see(g);
    const t = targets(g);
    return `<div class="il-wrap" data-n="${g.players.length}"${g.me === null ? ' data-watch' : ''}>
      <div class="il-left"><ol class="il-players">${g.players.map((p) => playerHtml(g, p)).join('')}</ol>${g.me === null ? '' : bankHtml(g)}</div>
      <div class="il-board${t.kind ? ' is-picking' : ''}">${boardSvg(g)}</div>
      <div class="il-side">${topHtml(g)}<div class="il-act${g.pending.mine || (g.offer?.can && !g.offer.said.some(([s]) => s === g.me)) ? ' is-active' : ''}">${timeBar(v)}${actionsHtml(g)}</div></div>
      ${handHtml(g)}</div>`;
  },

  modal(g) {
    if (g.me === null) return '';
    if (g.pending.mine && g.pending.kind === 'discard') return discardModal(g);
    if (ui.card) return devModal(g);
    if (!g.pending.mine) return '';
    if (ui.rob !== undefined) return robModal(g);
    return ui.trade && g.pending.kind === 'main' && !g.offer ? tradeModal(g) : '';
  },

  after(panel, g) {
    const todo = queue.splice(0);
    if (layer && g.pending) for (const a of todo) effect(panel, g, a);
  },

  click(d, g) {
    const i = Number(d.i);
    const main = g.pending?.kind === 'main';
    delete ui.why;
    switch (d.act) {
      case 'spot':
        if (g.pending.kind === 'town0' || touch()) { ui.pick = i; render(); } else act({ do: ui.build, spot: i });
        break;
      case 'put': act(targets(g).kind === 'road' ? (main ? { do: 'road', edge: ui.pick } : { edge: ui.pick }) : main ? { do: ui.build, spot: ui.pick } : { spot: ui.pick }); break;
      case 'unpick': delete ui.pick; render(); break;
      case 'edge': if (touch()) { ui.pick = i; render(); } else act(main ? { do: 'road', edge: i } : { edge: i }); break;
      case 'hex':
        if (g.can.hexes.find(([h]) => h === i)[1].length > 1) { ui.rob = i; delete ui.peek; render(); } else act({ hex: i });
        break;
      case 'victim': act({ hex: ui.rob, target: Number(d.seat) }); break;
      case 'roll': act({ roll: true }); break;
      case 'knight': act({ dev: 'knight' }); break;
      case 'skip': act({ skip: true }); break;
      case 'end': act({ do: 'end' }); break;
      case 'build': {
        const k = d.v;
        delete ui.pick;
        const can = k === 'card' ? g.can.card : g.can[`${k === 'city' ? 'citie' : k}s`].length > 0;
        if (ui.build === k) delete ui.build;
        else if (can && k === 'card') { delete ui.build; act({ do: 'card' }); return; }
        else if (can) ui.build = k;
        else {
          delete ui.build;
          const short = COST[k].map((n, r) => (n > g.res[r] ? `${n - g.res[r]} ${RES[r]}` : '')).filter(Boolean);
          const left = g.players[g.me].left[{ road: 0, town: 1, city: 2 }[k]];
          ui.why = short.length ? `還缺 ${short.join('、')}` : k === 'card' ? '發展卡買完了' : left === 0 ? `${BUILD.find(([x]) => x === k)[1]}用完了`
            : k === 'town' ? '沒有能蓋的路口，先鋪路' : k === 'city' ? '沒有可以升級的村莊' : '沒有地方可以鋪路';
        }
        render();
        break;
      }
      case 'trade': ui.trade = { give: [0, 0, 0, 0, 0], want: [0, 0, 0, 0, 0] }; delete ui.build; delete ui.peek; render(); break;
      case 'add': case 'sub': {
        const n = d.act === 'add' ? 1 : -1;
        const list = d.side === 'drop' ? (ui.drop ||= [0, 0, 0, 0, 0]) : d.side === 'get' ? (ui.get ||= [0, 0, 0, 0, 0]) : ui.trade[d.side];
        list[i] = Math.max(0, list[i] + n);
        render();
        break;
      }
      case 'bank': act({ do: 'bank', give: ui.trade.give.findIndex((n) => n), get: ui.trade.want.findIndex((n) => n) }); break;
      case 'ask': act({ do: 'offer', give: ui.trade.give, want: ui.trade.want }); break;
      case 'deal': act({ do: 'deal', with: Number(d.seat) }); break;
      case 'cancel': act({ do: 'cancel' }); break;
      case 'yes': case 'no': act({ action: d.act, no: g.offer.no }, { rush: true }); break;
      case 'discard': act({ cards: ui.drop }); break;
      case 'devs': ui.card = 'list'; delete ui.peek; render(); break;
      case 'dev': ui.card = d.v; delete ui.get; delete ui.res; delete ui.peek; render(); break;
      case 'mono': ui.res = i; render(); break;
      case 'use': {
        const k = ui.card;
        const extra = k === 'plenty' ? { get: ui.get } : k === 'mono' ? { res: ui.res } : {};
        delete ui.card;
        act({ dev: k, ...extra });
        render();
        break;
      }
      case 'close': delete ui.trade; delete ui.card; delete ui.rob; delete ui.peek; render(); break;
      default:
    }
  },

  result,
};
