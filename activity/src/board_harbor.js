// 霧港議會的牌桌畫面。上：角色順序；中：其他人的城市；下：紀錄 | 自己的城市和手牌 | 現在可以做的事。
// 任何一張牌、角色點了都會放大(ui.look)；手牌放大後直接按「蓋」。
import { act, art, esc, render, ui } from './boards.js';

const roleOf = (g, r) => g.roles.find((x) => x.rank === r);

// 城市裡的建築
const tileHtml = (c) => `<button class="hb-tile hb-${c.color}" data-act="look" data-id="${c.id}" data-k="t${c.id}" title="${esc(c.name)}">${art(`hb_d_${c.key}`, c.emoji)}<span class="hb-cost">${c.cost}</span><b>${esc(c.name)}</b></button>`;

function cardHtml(c, { sel = false, dim = false, attr = '' } = {}) {
  return `<button class="hb-card hb-${c.color}${sel ? ' is-sel' : ''}${dim ? ' is-dim' : ''}" ${attr} data-id="${c.id}" data-k="c${c.id}">
    ${art(`hb_d_${c.key}`, c.emoji)}<span class="hb-cost">${c.pay ?? c.cost}</span><b>${esc(c.name)}</b>${c.desc ? `<small>${esc(c.desc)}</small>` : `<small>${c.color_name}</small>`}</button>`;
}

function roleHtml(g, r, attr = '', cls = '') {
  const x = roleOf(g, r);
  return `<button class="hb-role ${cls}" ${attr} data-r="${r}" data-k="r${r}">${art(`hb_role_${r}`, x.emoji)}<span class="hb-rank">${r}</span><b>${x.name}</b><small>${esc(x.desc)}</small></button>`;
}
const rolesHtml = (g, list, attr, sel) => `<div class="hb-roles" data-n="${list.length}">${list.map((r) => roleHtml(g, r, attr, sel === r ? 'is-sel' : '')).join('')}</div>`;

// 角色順序條：這款的核心，叫到誰、誰被盯上都看這條
function trackHtml(g) {
  return `<ol class="hb-track">${g.roles.map((x) => {
    const holder = g.players.find((p) => p.shown.includes(x.rank));
    const mine = g.me !== null && g.players[g.me].roles.includes(x.rank);
    const st = g.face_up.includes(x.rank) ? 'out' : g.stage === 'turns' && x.rank === g.rank ? 'now' : g.stage === 'turns' && x.rank < g.rank ? 'past' : '';
    const mark = g.killed === x.rank ? '🗡️' : g.robbed === x.rank ? '🧤' : '';
    return `<li class="${st ? `is-${st}` : ''}${mine ? ' is-mine' : ''}"><button data-act="look" data-r="${x.rank}" data-k="k${x.rank}">${art(`hb_role_${x.rank}`, x.emoji)}<span class="hb-rank">${x.rank}</span>
      <b>${x.name}</b><small>${st === 'out' ? '本輪移除' : holder ? esc(holder.name) : mine ? '你' : ''}</small>${mark ? `<span class="hb-mark">${mark}</span>` : ''}</button></li>`;
  }).join('')}</ol>`;
}

const cityHtml = (g, p, cols, slots = g.target) => `<div class="hb-city" style="--cols:${cols}">${p.city.map(tileHtml).join('')}${'<span class="hb-plot"></span>'.repeat(Math.max(0, slots - p.city.length))}</div>`;

function playerHtml(g, p, cols, slots, narrow) {
  const shown = p.shown.map((r) => roleOf(g, r));
  const role = `<span class="hb-prole">${shown.length ? shown.map((r) => (narrow ? r.name : `${r.emoji} ${r.name}`)).join('、') : p.active ? '選擇中…' : g.stage === 'turns' && !narrow ? '角色未公開' : ''}</span>`;
  const res = `<span class="hb-res" title="金幣">🪙 ${p.gold}</span><span class="hb-res" title="手牌">🃏 ${p.hand_count}</span>`;
  const name = `<b>${p.crown ? '<i title="議長權杖，下一輪先選">👑</i> ' : ''}${esc(p.name)}</b>`;
  const got = `<span class="hb-got">${p.city.length}/${g.target} 座${narrow ? '' : `，${p.score} 分`}</span>`;
  return `<section class="hb-player${p.active ? ' is-active' : ''}" data-uid="${esc(p.uid)}">${narrow
    ? `<header>${name}${role}</header><header class="hb-line2">${res}${got}</header>`
    : `<header>${name}${res}</header><header class="hb-line2">${role}${got}</header>`}${cityHtml(g, p, cols, slots)}</section>`;
}

// 對手排成一排；人越多每個人越窄，城市就用直的格子(圖比扁的清楚)。大家都還沒蓋幾座時少留一列，格子大一點
function othersHtml(g, others) {
  const k = others.length;
  const most = Math.max(...others.map((p) => p.city.length));
  const wide = g.me === null && k > 6;                    // 觀戰沒有手牌區，高度夠排兩排
  const [cols, few] = k === 1 ? [Math.max(g.target, most), 0] : k < 5 || wide ? [4, 0] : k < 7 ? [3, 6] : [2, 4];
  return `<div class="hb-others" data-n="${k}" style="--n:${wide ? 4 : k}">${others.map((p) => playerHtml(g, p, cols, most <= few ? few : g.target, k > 6)).join('')}</div>`;
}

function statusText(g) {
  const p = g.pending;
  const who = esc(g.players[p.seats[0]].name);
  if (p.kind === 'draft') return p.mine ? ['選一個角色', ''] : [`${who} 正在選角色`, `第 ${g.round} 輪`];
  const r = roleOf(g, g.rank);
  return p.mine ? ['輪到你了', `你是${r.name}`] : [who, `${r.name}的回合`];
}

function barHtml(g) {
  const p = g.pending;
  const [big, small] = statusText(g);
  const face = g.stage === 'turns' ? art(`hb_role_${g.rank}`, roleOf(g, g.rank).emoji) : '';
  const head = `<div class="hb-now">${face}<p><b>${big}</b><span>${small}</span></p></div>`;
  if (!p.mine || p.kind !== 'turn') {
    const mine = g.me === null ? [] : g.players[g.me].roles;
    return `<div class="hb-bar">${head}${mine.map((r) => `<button class="hb-myrole" data-act="look" data-r="${r}" data-k="my${r}">${art(`hb_role_${r}`, roleOf(g, r).emoji)}<span><small>你這輪是</small><b>${roleOf(g, r).name}</b></span></button>`).join('')}</div>`;
  }
  const b = (a, text, cls = '', dis = false) => `<button class="bd-btn ${cls}" data-act="${a}" data-k="b${a}"${dis ? ' disabled' : ''}>${text}</button>`;
  const out = [];
  if (!p.took) out.push(b('gold', '🪙 拿 2 金幣', 'bd-pri'), b('cards', '🃏 抽牌', 'bd-pri'));
  if (p.income) out.push(b('income', `收入 +${p.income}`, 'bd-gold'));
  if (p.ability) {
    const label = { 1: '🗡️ 盯上角色', 2: '🧤 偷角色', 3: '🎩 換手牌', 8: '💣 拆建築' }[p.rank];
    out.push(b('ability', label, 'bd-gold', p.rank === 8 && !p.ability.destroy.length));
  }
  if (p.smithy) out.push(b('smithy', '⚒️ 付 2 抽 3'));
  if (p.took) out.push(b('end', '結束回合', out.length ? '' : 'bd-pri'));
  const can = p.took && p.build_left > 0 && g.hand.some((c) => !c.why);
  const tip = !p.took ? '先拿金幣或抽牌' : can ? `點手牌蓋房子，還能蓋 ${p.build_left} 座` : '';
  return `<div class="hb-bar is-mine">${head}${tip ? `<p class="hb-tip">${tip}</p>` : ''}<div class="hb-acts">${out.join('')}</div></div>`;
}

// 放大看一張牌 / 一個角色
function lookHtml(g) {
  const L = ui.look;
  if (!L) return '';
  const box = (cls, pic, body) => `<div class="bd-look"><div class="bd-look-in ${cls}">${pic}<div>${body}</div><button class="bd-x" data-act="unlook" aria-label="關閉">✕</button></div></div>`;
  if (L.r) {
    const x = roleOf(g, L.r);
    return box('', art(`hb_role_${L.r}`, x.emoji), `<small>${x.rank} 號角色</small><h3>${x.name}</h3><p>${esc(x.desc)}</p>`);
  }
  const mine = g.hand.find((c) => c.id === L.id);
  const c = mine || g.players.flatMap((p) => p.city).find((x) => x.id === L.id);
  if (!c) return '';
  const p = g.pending;
  let foot = '';
  if (mine && p?.mine && p.kind === 'turn') {
    foot = `${mine.why ? `<p class="hb-why">${esc(mine.why)}</p>` : ''}<div class="bd-row">${mine.why ? '' : `<button class="bd-btn bd-pri" data-act="build" data-id="${c.id}" data-k="build">🏗️ 蓋這座（${mine.pay} 金幣）</button>`}
      ${p.pawnshop ? `<button class="bd-btn" data-act="pawnshop" data-id="${c.id}" data-k="pawn">⚖️ 當掉換 2 金幣</button>` : ''}</div>`;
  }
  return box(`hb-${c.color}`, art(`hb_d_${c.key}`, c.emoji), `<small class="hb-kind">${c.color_name}</small><h3>${esc(c.name)}</h3><p>造價 <b>${mine?.pay ?? c.cost}</b> 金幣</p>${c.desc ? `<p>${esc(c.desc)}</p>` : ''}${foot}`);
}

const logHtml = (g) => `<ol data-scroll="log">${g.logs.slice().reverse().map((l) => `<li${l.startsWith('──') ? ' class="is-round"' : ''}>${esc(l)}</li>`).join('')}</ol>`;

export const harbor = {
  sub: (g) => `第 ${g.round} 輪${g.last_round ? '，最後一輪' : ''}，牌庫 ${g.deck} 張`,

  table(g) {
    const n = g.players.length;
    const others = g.me === null ? g.players : Array.from({ length: n - 1 }, (_, i) => g.players[(g.me + 1 + i) % n]);
    const me = g.me === null ? null : g.players[g.me];
    return `<div class="hb-table${me ? '' : ' is-watch'}">${trackHtml(g)}
      ${othersHtml(g, others)}
      <div class="hb-bottom">
        <aside class="bd-log"><h4>紀錄</h4>${logHtml(g)}</aside>
        ${me ? `<div class="hb-mine${me.active ? ' is-active' : ''}">${playerHtml(g, me, Math.max(g.target, me.city.length))}
          <div class="hb-hand" style="--n:${g.hand.length}">${g.hand.map((c) => cardHtml(c, { sel: ui.look?.id === c.id, dim: g.pending?.mine && g.pending.kind === 'turn' && g.pending.took && !!c.why, attr: 'data-act="look"' })).join('') || '<span class="hb-none">沒有手牌</span>'}</div></div>` : ''}
        ${barHtml(g)}
      </div>${lookHtml(g)}</div>`;
  },

  after(panel) {                    // 手機上角色條要捲：跟著目前叫到的角色
    const now = panel.querySelector('.hb-track .is-now');
    if (now) now.parentElement.scrollLeft = now.offsetLeft - now.parentElement.offsetLeft - 60;
  },

  modal(g) {
    const p = g.pending;
    if (!p?.mine) return '';
    if (p.kind === 'draft') {
      const two = p.mode === 2;
      const mine = g.players[g.me].roles;
      return `<h3>${two ? (ui.role ? '再選一個蓋掉' : '選一個角色留下') : '選一個角色'}</h3>
        <p class="bd-note">${two ? '第一個留著用，第二個移出這一輪。' : '選完會把剩下的傳給下一位。'}${mine.length ? `你已經有${mine.map((r) => roleOf(g, r).name).join('、')}。` : ''}</p>
        ${rolesHtml(g, p.pool, 'data-act="role"', ui.role)}`;
    }
    if (p.kind === 'keep') return `<h3>留下一張</h3><p class="bd-note">其他的會放回牌庫底。</p><div class="hb-pick is-big">${p.drawn.map((c) => cardHtml(c, { attr: 'data-act="keep"' })).join('')}</div>`;
    if (!ui.ability || !p.ability) return '';
    const cancel = '<div class="bd-row"><button class="bd-btn" data-act="cancel">先不要</button></div>';
    if (p.ability.roles) return `<h3>${p.rank === 1 ? '這一輪跳過誰？' : '要偷誰的金幣？'}</h3>${rolesHtml(g, p.ability.roles, 'data-act="target-role"')}${cancel}`;
    if (p.ability.swap) {
      const n = (ui.cards || []).length;
      return `<h3>換手牌</h3><h4>跟別人整副交換</h4><div class="bd-row">${p.ability.swap.map((i) => `<button class="bd-btn bd-gold" data-act="swap" data-seat="${i}">${esc(g.players[i].name)}（${g.players[i].hand_count} 張）</button>`).join('')}</div>
        <h4>或挑幾張換成新牌</h4><div class="hb-pick">${g.hand.map((c) => cardHtml(c, { sel: (ui.cards || []).includes(c.id), attr: 'data-act="mark"' })).join('') || '<span class="hb-none">沒有手牌</span>'}</div>
        <div class="bd-row"><button class="bd-btn bd-pri" data-act="redraw"${n ? '' : ' disabled'}>換掉 ${n} 張</button><button class="bd-btn" data-act="cancel">先不要</button></div>`;
    }
    const seats = [...new Set(p.ability.destroy.map((h) => h.seat))];
    return `<h3>要拆哪一座？</h3><p class="bd-note">你有 ${g.players[g.me].gold} 金幣，左上角是拆除費用。</p>${seats.map((s) => `<h4>${esc(g.players[s].name)}</h4><div class="hb-pick">${
      p.ability.destroy.filter((h) => h.seat === s).map((h) => cardHtml({ ...g.players[s].city.find((c) => c.id === h.card), pay: h.cost }, { attr: `data-act="destroy" data-seat="${s}"` })).join('')}</div>`).join('')}${cancel}`;
  },

  click(d, g) {
    const id = Number(d.id);
    const r = Number(d.r);
    switch (d.act) {
      case 'look': {
        const same = d.r ? ui.look?.r === r : ui.look?.id === id;
        if (same) delete ui.look; else ui.look = d.r ? { r } : { id };
        render();
        break;
      }
      case 'unlook': delete ui.look; render(); break;
      case 'role':
        if (g.pending.mode !== 2) act({ role: r });
        else if (!ui.role) { ui.role = r; render(); } else if (ui.role === r) { ui.role = null; render(); } else act({ role: ui.role, discard: r });
        break;
      case 'keep': act({ card: id }); break;
      case 'ability': ui.ability = true; delete ui.look; render(); break;
      case 'cancel': ui.ability = false; render(); break;
      case 'target-role': act({ action: 'ability', role: r }); break;
      case 'swap': act({ action: 'ability', target: Number(d.seat) }); break;
      case 'mark': ui.cards = (ui.cards || []).includes(id) ? ui.cards.filter((x) => x !== id) : [...(ui.cards || []), id]; render(); break;
      case 'redraw': act({ action: 'ability', cards: ui.cards }); break;
      case 'destroy': act({ action: 'ability', target: Number(d.seat), card: id }); break;
      case 'build': case 'pawnshop': act({ action: d.act, card: id }); break;
      case 'gold': case 'cards': case 'income': case 'smithy': case 'end': act({ action: d.act }); break;
      default:
    }
  },

  result(g) {
    const rows = g.players.map((p, i) => ({ p, s: g.scores[i] })).sort((a, b) => b.s.total - a.s.total);
    const cols = Math.max(g.target, ...g.players.map((p) => p.city.length));
    return `<div class="hb-final" style="--n:${rows.length}"><div class="hb-fhead"><span>玩家</span><span>建築</span><span>五色</span><span>蓋滿</span><span>奇觀</span><span>總分</span></div>${rows.map(({ p, s }) => {
      const won = g.winners.includes(p.seat);
      return `<section class="${won ? 'is-win' : ''}" data-uid="${esc(p.uid)}"><b class="hb-fname">${won ? '🏆 ' : ''}${esc(p.name)}</b><span>${s.base}</span><span>${s.colors}</span><span>${s.finish}</span><span>${s.wonder}</span><strong>${s.total}</strong>${cityHtml(g, p, cols)}</section>`;
    }).join('')}</div>${lookHtml(g)}`;
  },
};
