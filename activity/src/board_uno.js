// UNO 的牌桌。規則全在後端(games/uno.py)：g.can = 現在能出的牌，g.jump = 能搶出的牌，g.acts = 最近發生的事(演動畫用)。
// 整張桌子就是現在的顏色，中間的大圖形是同一個意思(看不出顏色也分得出來)。
import { act, esc, render, signed, timeBar, ui } from './boards.js';
import { UNO_COLORS, calm, handAttrs, uno as cardHtml, unoClass, unoFace, unoName } from './cards.js';

const COLORS = Object.keys(UNO_COLORS);
const colorName = (c) => `${UNO_COLORS[c][0]}色`;
const shape = (c) => `<svg viewBox="0 0 100 100" aria-hidden="true"><use href="#us-${c}"/></svg>`;
const back = (cls = '') => `<i class="cd cd-back ${cls}"><svg viewBox="0 0 100 100"><use href="#us-w"/></svg></i>`;
const who = (g, seat) => (seat === g.me ? '你' : esc(g.players[seat].name));

/** 其他人照順時針排(出牌方向 1 就是這個順序) */
function others(g) {
  const n = g.players.length;
  const from = g.me === null ? 0 : g.me + 1;
  return Array.from({ length: g.me === null ? n : n - 1 }, (_, i) => g.players[(from + i) % n]);
}

const DID = {
  play: (a) => `出 ${unoName(a.card)}`, jump: (a) => `搶出 ${unoName(a.card)}`, draw: (a) => `抽 ${a.n} 張`, hit: (a) => `罰抽 ${a.n} 張`,
  color: (a) => `選${colorName(a.color)}`, uno: () => '喊 UNO', catch: () => '抓到人', dare: (a) => (a.ok ? '質疑成功' : '質疑失敗'), rotate: () => '大家傳手牌', swap: () => '換手牌',
};

function seatHtml(g, v, p) {
  const did = g.acts.findLast((a) => a.seat === p.seat);
  const total = v.members.find((m) => m.uid === p.uid)?.total || 0;
  const open = g.open === p.seat && g.me !== null;
  const mark = open ? '<button class="un-catch" data-act="catch" data-any data-k="catch">抓！</button>' : p.uno ? '<span class="un-uno">UNO</span>' : '';
  return `<li class="un-seat${p.active ? ' is-active' : ''}${open ? ' is-open" data-act="catch" data-any="' : ''}" data-seat="${p.seat}" data-uid="${esc(p.uid)}"><b class="un-name">${p.bot ? '<span class="un-bot">🤖 </span>' : ''}${esc(p.name)}</b>
    <span class="un-fan" aria-hidden="true">${back().repeat(Math.min(p.n, 6))}</span><span class="un-n" aria-label="${p.n} 張牌">${p.n}</span>
    ${mark || `<small>${did ? DID[did.do](did) : total ? `累計 ${total}` : ''}</small>`}</li>`;
}

function tip(g) {
  const p = g.pending;
  const cur = g.players[p.seats[0]];
  if (ui.why) return `<b class="is-no">${ui.why}</b>`;
  if (!p.mine) {
    if (g.open !== null && g.open !== g.me && g.me !== null) return '<b>有人沒喊 UNO！</b><span>按「抓！」罰抽 2 張</span>';
    if (g.jump.length) return '<b>可以搶出！</b><span>跟最上面那張一模一樣，比別人快就能出</span>';
    const n = g.players.length;
    const wait = g.me === null ? 0 : (((g.me - cur.seat) * g.dir) % n + n) % n;
    const doing = { dare: '決定要不要質疑', color: '選顏色' }[p.kind] || '出牌';
    return `<span>等 ${esc(cur.name)} ${doing}${wait === 1 ? '，下一個就是你' : ''}</span>`;
  }
  if (p.kind === 'color') return '<b>你先出</b><span>第一張是萬用牌，由你選顏色</span>';
  if (p.kind === 'dare') {
    return `<b>${who(g, p.by)} 對你出 +4</b><span>${p.color ? `對方手上還有${colorName(p.color)}就是違規：質疑成功，對方抽 4 張；沒抓到，你抽 6 張` : '質疑成功對方抽 4 張，沒抓到你抽 6 張'}${g.can.length ? '。也可以再疊一張 +4' : ''}</span>`;
  }
  if (p.kind === 'drawn') return `<b>抽到${unoName(g.hand.find(([id]) => id === p.card))}</b><span>可以馬上出，也可以留著</span>`;
  if (g.draw) return `<b>輪到你</b><span>再疊一張，不然就抽 ${g.draw} 張</span>`;
  if (!g.can.length) return '<b>沒有能出的牌</b><span>抽一張看看</span>';
  const same = /^\d$/.test(g.top[2]) ? `、數字 ${g.top[2]}` : g.top[1] === 'w' ? '' : `、另一張${unoName(['', '', g.top[2]])}`;
  return `<b>輪到你</b><span>出${colorName(g.color)}${same}或萬用牌</span>`;
}

function barHtml(g) {
  const p = g.pending;
  const b = (a, text, cls = '') => `<button class="bd-btn ${cls}" data-act="${a}" data-k="${a}">${text}</button>`;
  let btns = '';
  if (p.mine && p.kind === 'dare') btns = b('dare', '質疑', 'bd-pri') + b('accept', `抽 ${g.draw} 張`);
  else if (p.mine && p.kind === 'drawn') btns = b('out', '出這張', 'bd-pri') + b('keep', '留著');
  else if (p.mine && p.kind === 'turn') btns = b('draw', `抽 ${g.draw || 1} 張`, g.can.length ? '' : 'bd-pri');
  return `<div class="un-bar"><p class="cd-tip">${tip(g)}</p><div class="un-go">${btns}</div></div>`;
}

function handHtml(g) {
  if (g.me === null) return '';
  const can = new Set(g.can);
  const jump = new Set(g.jump);
  const busy = g.pending.mine && g.pending.kind !== 'color';
  return `<div class="cd-hand un-hand" ${handAttrs(g.hand.length)}>${g.hand.map((f) => {
    const cls = jump.has(f[0]) ? ' is-jump' : can.has(f[0]) ? ' is-can' : busy ? ' is-off' : '';
    return `<button class="${unoClass(f)}${cls}" data-act="card" data-any data-c="${f[0]}" data-k="c${f[0]}" aria-label="${unoName(f)}${cls === ' is-off' ? '，不能出' : ''}">${unoFace(f)}</button>`;
  }).join('')}</div>`;
}

function midHtml(g) {
  const old = g.acts.filter((a) => a.card).slice(0, -1).slice(-2);       // 底下露出前兩張
  const tilt = (id) => ((id * 47) % 25) - 12;
  const pile = old.map((a) => `<span class="un-old" style="--r:${tilt(a.card[0])}deg">${cardHtml(a.card)}</span>`).join('');
  const last = g.acts.findLast((a) => a.card);
  const mine = g.pending.mine && g.pending.kind === 'turn';
  return `<div class="un-mid"><ol class="un-log" aria-label="紀錄">${g.logs.slice(-7).reverse().map((t) => `<li>${esc(t)}</li>`).join('')}</ol>
    <div class="un-table">
      <button class="un-deck" data-act="draw" data-k="deck" aria-label="抽牌"${mine ? '' : ' disabled'}>${back()}${back()}${back()}<small>剩 ${g.left} 張</small></button>
      <div class="un-pile">${pile}<span class="un-top" style="--r:${last ? tilt(g.top[0]) / 3 : 0}deg">${cardHtml(g.top)}</span>${g.draw ? `<strong class="un-stack">+${g.draw}</strong>` : ''}</div>
      <p class="un-color">${g.color ? `${shape(g.color)}<b>${colorName(g.color)}</b>` : '<b>還沒選顏色</b>'}</p>
    </div>
    ${g.me === null ? '<span></span>' : `<button class="un-call" data-act="uno" data-any data-k="uno"${g.uno ? '' : ' disabled'}>UNO!</button>`}</div>`;
}

function colorPick(g, title, cancel) {
  return `<h3>${title}</h3><div class="un-colors">${COLORS.map((c) => {
    const n = g.hand.filter((f) => f[1] === c).length;
    return `<button class="un un-${c}" data-act="color" data-color="${c}" data-k="color${c}">${shape(c)}<b>${colorName(c)}</b><small>${n ? `你有 ${n} 張` : '你沒有'}</small></button>`;
  }).join('')}</div>${cancel ? '<div class="bd-row"><button class="bd-btn" data-act="cancel">先不出這張</button></div>' : ''}`;
}

/** 出一張牌；還缺顏色或換牌的對象就先問 */
function play(g, f, extra = {}) {
  const [id, c, v] = f;
  const jump = g.jump.includes(id);
  const last = g.hand.length === 1;
  const swap = v === '7' && g.options.seven0 && !last;
  if (c === 'w' && !last && !extra.color) ui.pick = { id, want: 'color' };
  else if (swap && extra.target === undefined && g.players.length > 2) ui.pick = { id, want: 'target' };
  else {
    delete ui.pick;
    if (swap && g.players.length === 2) extra.target = 1 - g.me;
    act({ ...(jump ? { action: 'jump' } : {}), card: id, ...extra }, { rush: jump });
  }
  render();
}

// ── 動畫：牌從出牌的人飛到桌上、抽的牌飛到手上、喊 UNO ──
let done = null;                                           // 演過的最後一件事
let layer;
const mid = (el) => { const r = el.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; };
const spot = (panel, g, seat) => panel.querySelector(seat === g.me ? '.un-hand' : `.un-seat[data-seat="${seat}"]`);

function pop([x, y], text, cls = '') {
  const el = document.createElement('b');
  el.className = `un-pop ${cls}`;
  el.textContent = text;
  layer.append(el);
  const half = el.offsetWidth / 2 + 6;                     // 靠邊的座位：往內縮，字才不會被切掉
  el.style.left = `${Math.max(half, Math.min(innerWidth - half, x))}px`;
  el.style.top = `${y}px`;
  const rise = calm() ? 0 : -40;
  el.animate([{ opacity: 0, transform: 'translate(-50%, -20%) scale(.6)' }, { opacity: 1, transform: 'translate(-50%, -50%) scale(1)', offset: 0.14 },
    { opacity: 1, offset: 0.75 }, { opacity: 0, transform: `translate(-50%, calc(-50% + ${rise}px))` }], { duration: 1500, easing: 'ease-out' }).onfinish = () => el.remove();
}
function fly(from, to, n) {
  if (calm()) return;
  for (let i = 0; i < Math.min(n, 6); i++) {
    const el = document.createElement('span');
    el.className = 'un-fly';
    el.innerHTML = back();
    layer.append(el);
    el.animate([{ transform: `translate(${from[0]}px, ${from[1]}px) translate(-50%, -50%)` }, { transform: `translate(${to[0]}px, ${to[1]}px) translate(-50%, -50%) scale(.6)`, opacity: 0.5 }],
      { duration: 340, delay: i * 80, easing: 'cubic-bezier(.3, .1, .3, 1)', fill: 'both' }).onfinish = () => el.remove();
  }
}
function effect(panel, g, a) {
  const at = spot(panel, g, a.seat);
  const top = panel.querySelector('.un-top');
  const deck = panel.querySelector('.un-deck');
  if (!at || !top?.offsetWidth) return;                    // 小視窗時面板藏著，量不到位置
  if (a.card) {
    if (a.do === 'jump') pop(mid(at), '搶出！');
    if (a.card[0] !== g.top[0] || calm()) return;
    const [x, y] = mid(at);
    const [tx, ty] = mid(top);
    top.animate([{ transform: `translate(${x - tx}px, ${y - ty}px) rotate(-14deg) scale(.5)` }, { transform: 'rotate(var(--r))' }], { duration: 260, easing: 'cubic-bezier(.2, .7, .3, 1)' });
  } else if (a.do === 'draw' || a.do === 'hit') {
    fly(mid(deck), mid(at), a.n);
    pop(mid(at), `+${a.n} 張`, a.do === 'hit' ? 'is-bad' : '');
  } else if (a.do === 'uno') pop(mid(at), 'UNO!', 'is-uno');
  else if (a.do === 'catch') pop(mid(at), '抓到了！');
  else if (a.do === 'dare') pop(mid(at), a.ok ? '質疑成功！' : '沒抓到', a.ok ? '' : 'is-bad');
  else if (a.do === 'rotate') pop(mid(top), '大家把手牌傳給下一家');
  else if (a.do === 'swap') for (const s of [a.seat, a.to]) { const el = spot(panel, g, s); if (el) pop(mid(el), '換手牌'); }
}

export const uno = {
  opened() { done = null; },      // 換桌：動畫重新算
  sub: (g) => (!g.pending ? '' : g.pending.mine ? '輪到你' : `輪到 ${g.players[g.pending.seats[0]].name}`),

  options(v) {
    const off = v.is_host ? '' : ' disabled';
    const row = (k, name, text) => `<label><input type="checkbox" data-opt="${k}"${v.options[k] ? ' checked' : ''}${off}><span><b>${name}</b><small>${text}</small></span></label>`;
    const seg = [['no', '不能疊'], ['same', '同一種才能疊'], ['any', '+4 也能疊 +2']];
    return `<fieldset class="bd-opts un-opts"><legend>玩法${v.is_host ? '' : '（房主決定）'}</legend>
      <div class="un-opt"><b>疊加罰牌</b><div class="bd-seg" role="radiogroup" aria-label="疊加罰牌">${seg.map(([k, t]) => `<label class="${v.options.stack === k ? 'is-on' : ''}"><input type="radio" name="o-stack" data-opt="stack" value="${k}"${v.options.stack === k ? ' checked' : ''}${off}>${t}</label>`).join('')}</div></div>
      ${row('dare', '可以質疑 +4', '有同色牌還出 +4 會被抓')}${row('until', '抽到能出為止', '沒牌出就一直抽')}
      ${row('jump', '搶出', '一模一樣的牌隨時能插隊出')}${row('seven0', '7 換牌、0 傳牌', '出 7 跟人換手牌，出 0 全部傳一輪')}</fieldset>`;
  },

  table(g, v) {
    const seats = others(g);
    return `<div class="un-wrap" data-c="${g.color || 'w'}" data-n="${seats.length}"${g.me === null ? ' data-watch' : ''}><span class="un-big" aria-hidden="true">${g.color ? shape(g.color) : ''}</span>
      <ol class="un-seats" data-dir="${g.dir}" style="--n:${seats.length};--h:${Math.ceil(seats.length / 2)}">${seats.map((p) => seatHtml(g, v, p)).join('')}</ol>
      ${midHtml(g)}<div class="un-me${g.pending.mine ? ' is-active' : ''}">${timeBar(v)}${barHtml(g)}${handHtml(g)}</div></div>`;
  },

  modal(g) {
    if (ui.pick?.want === 'color') return colorPick(g, '接下來要什麼顏色？', true);
    if (g.pending.mine && g.pending.kind === 'color') return colorPick(g, '第一張是萬用牌，選一個顏色', false);
    if (ui.pick?.want !== 'target') return '';
    return `<h3>要跟誰換手牌？</h3><div class="un-targets">${others(g).map((p) => `<button class="bd-btn" data-act="target" data-seat="${p.seat}" data-k="t${p.seat}"><b>${esc(p.name)}</b><span>${p.n} 張</span></button>`).join('')}</div>
      <div class="bd-row"><button class="bd-btn" data-act="cancel">先不出這張</button></div>`;
  },

  after(panel, g) {
    if (!layer) { layer = document.createElement('div'); layer.className = 'un-fx'; layer.setAttribute('aria-hidden', 'true'); panel.append(layer); }
    const last = g.acts.at(-1)?.id || 0;
    if (done !== null && last > done && last - done < 6) for (const a of g.acts) if (a.id > done) effect(panel, g, a);
    done = last;
  },

  click(d, g) {
    const f = g.hand.find(([id]) => id === Number(d.c ?? ui.pick?.id ?? g.pending?.card));
    delete ui.why;
    switch (d.act) {
      case 'card':
        if (g.can.includes(f[0]) || g.jump.includes(f[0])) { play(g, f); break; }
        ui.why = !g.pending?.mine ? '還沒輪到你' : g.pending.kind === 'drawn' ? '只能出剛抽到的那張，或是留著' : g.pending.kind === 'dare' ? '先決定要不要質疑'
          : g.draw ? '有人疊了罰牌，只能再疊上去或抽牌' : `要${colorName(g.color)}，或跟最上面那張一樣的牌`;
        render();
        break;
      case 'out': play(g, f); break;
      case 'color': if (ui.pick) play(g, f, { color: d.color }); else act({ color: d.color }); break;
      case 'target': play(g, f, { target: Number(d.seat) }); break;
      case 'cancel': delete ui.pick; render(); break;
      case 'draw': act({ draw: true }); break;
      case 'keep': act({ keep: true }); break;
      case 'dare': act({ dare: true }); break;
      case 'accept': act({ accept: true }); break;
      case 'uno': act({ action: 'uno' }, { rush: true }); break;
      case 'catch': act({ action: 'catch' }, { rush: true }); break;
      default:
    }
  },

  result(g, v) {
    const r = g.result;
    const total = (seat) => v.members.find((m) => m.uid === g.players[seat].uid)?.total ?? 0;
    const row = (seat, note, pts, win) => `<li class="${win ? 'is-win' : ''}" data-uid="${esc(g.players[seat].uid)}"><div class="cd-who"><b>${win ? '🏆 ' : ''}${esc(g.players[seat].name)}</b><small>${note}</small></div>
      <div class="bt-cards" style="--k:${g.players[seat].hand.length - 1}">${g.players[seat].hand.map((f) => cardHtml(f)).join('')}</div>
      <div class="cd-pts"><strong>${signed(pts)}</strong><small>累計 ${total(seat)}</small></div></li>`;
    return `<ol class="cd-result" data-n="${g.players.length}">${row(r.seat, r.stuck ? '手牌分數最少' : '出完了', r.gain, true)}
      ${[...r.rows].sort((a, b) => a.points - b.points).map((x) => row(x.seat, `剩 ${x.left} 張，共 ${x.points} 分`, 0)).join('')}</ol>`;
  },
};
