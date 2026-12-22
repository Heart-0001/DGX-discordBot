// 霧港議會的牌桌畫面。
import { act, art, esc, render, ui } from './boards.js';

const logOpen = () => ui.keepLog ?? window.innerWidth > 1000;
const roleOf = (g, r) => g.roles.find((x) => x.rank === r);

function cardHtml(c, { sel = false, dim = false, attr = '', small = false } = {}) {
  return `<button class="hb-card hb-${c.color}${small ? ' hb-small' : ''}${sel ? ' is-sel' : ''}${dim ? ' is-dim' : ''}" ${attr} data-k="c${c.id}" title="${esc(c.name)}（${c.cost}）${c.desc ? `：${esc(c.desc)}` : ''}">
    <span class="hb-cost">${c.pay ?? c.cost}</span>${art(`hb_d_${c.key}`, c.emoji)}<span class="hb-cname">${esc(c.name)}</span>${small || !c.desc ? '' : `<span class="hb-cdesc">${esc(c.desc)}</span>`}</button>`;
}

function roleHtml(g, r, attr = '', cls = '') {
  const x = roleOf(g, r);
  return `<button class="hb-role ${cls}" ${attr} data-k="r${r}"><span class="hb-rank">${r}</span>${art(`hb_role_${r}`, x.emoji)}<b>${x.name}</b><small>${esc(x.desc)}</small></button>`;
}

// 角色順序條：這款的核心，叫到誰、誰被盯上都看這條
function trackHtml(g) {
  return `<ol class="hb-track">${g.roles.map((x) => {
    const holder = g.players.find((p) => p.shown.includes(x.rank));
    const mine = g.me !== null && g.players[g.me].roles.includes(x.rank);
    const st = g.face_up.includes(x.rank) ? 'out' : g.stage === 'turns' && x.rank === g.rank ? 'now' : g.stage === 'turns' && x.rank < g.rank ? 'past' : '';
    const mark = g.killed === x.rank ? '🗡️' : g.robbed === x.rank ? '🧤' : '';
    return `<li class="${st ? `is-${st}` : ''}${mine ? ' is-mine' : ''}" title="${esc(x.desc)}">${art(`hb_role_${x.rank}`, x.emoji)}<span class="hb-rank">${x.rank}</span>${mark ? `<span class="hb-mark">${mark}</span>` : ''}
      <b>${x.name}</b><small>${st === 'out' ? '本輪移除' : holder ? esc(holder.name) : mine ? '你' : ''}</small></li>`;
  }).join('')}</ol>`;
}

function playerHtml(g, p) {
  const roles = p.shown.map((r) => roleOf(g, r));
  return `<section class="hb-player${p.active ? ' is-active' : ''}">
    <header><b>${p.crown ? '<span title="議長權杖，下一輪先選">👑</span> ' : ''}${esc(p.name)}</b><span class="hb-res" title="金幣">🪙 ${p.gold}</span><span class="hb-res" title="手牌">🃏 ${p.hand_count}</span></header>
    <p class="hb-prole">${roles.length ? roles.map((r) => `${r.emoji} ${r.name}`).join('、') : p.active ? '選擇中…' : g.stage === 'turns' ? '角色未公開' : '&nbsp;'}<span>${p.city.length}/${g.target} 座，${p.score} 分</span></p>
    <div class="hb-city">${p.city.map((c) => cardHtml(c, { small: true, attr: 'data-act="info"' })).join('') || '<span class="hb-none">還沒有建築</span>'}</div></section>`;
}

function statusText(g) {
  const p = g.pending;
  const who = g.players[p.seats[0]].name;
  if (p.kind === 'draft') return p.mine ? '選一個角色' : `${who} 正在選角色`;
  const r = roleOf(g, g.rank);
  return p.mine ? `你是${r.name}，輪到你了` : `${who}（${r.name}）的回合`;
}

function barHtml(g) {
  const p = g.pending;
  if (!p.mine || p.kind !== 'turn') return `<div class="hb-bar"><p class="hb-status">${esc(statusText(g))}</p></div>`;
  const sel = g.hand.find((c) => c.id === ui.card);
  const b = (a, text, cls = '', dis = false, extra = '') => `<button class="bd-btn ${cls}" data-act="${a}" data-k="b${a}"${dis ? ' disabled' : ''} ${extra}>${text}</button>`;
  const out = [];
  if (!p.took) out.push(b('gold', '🪙 拿 2 金幣', 'bd-pri'), b('cards', '🃏 抽牌', 'bd-pri'));
  if (p.income) out.push(b('income', `收入 +${p.income}`, 'bd-gold'));
  if (p.ability) {
    const label = { 1: '🗡️ 盯上一個角色', 2: '🧤 偷一個角色', 3: '🎩 換手牌', 8: '💣 拆建築' }[p.rank];
    out.push(b('ability', label, 'bd-gold', p.rank === 8 && !p.ability.destroy.length));
  }
  if (p.smithy) out.push(b('smithy', '⚒️ 付 2 抽 3'));
  if (p.pawnshop) out.push(b('pawnshop', '⚖️ 當掉選的牌 +2', '', !sel));
  if (sel) out.push(sel.why ? `<span class="hb-why">${esc(sel.name)}：${esc(sel.why)}</span>` : b('build', `🏗️ 蓋${esc(sel.name)}（${sel.pay} 金幣）`, 'bd-pri'));
  if (p.took) out.push(b('end', '結束回合'));
  const tip = !p.took ? '先拿金幣或抽牌' : !sel && p.build_left > 0 && g.hand.some((c) => !c.why) ? `點手牌可以蓋房子（還能蓋 ${p.build_left} 座）` : '';
  return `<div class="hb-bar is-mine"><p class="hb-status">${esc(statusText(g))}${tip ? `<small>${tip}</small>` : ''}</p><div class="bd-row">${out.join('')}</div></div>`;
}

export const harbor = {
  sub: (g) => `第 ${g.round} 輪${g.last_round ? '，最後一輪' : ''}，牌庫 ${g.deck} 張`,

  table(g) {
    const n = g.players.length;
    const others = g.me === null ? g.players : Array.from({ length: n - 1 }, (_, i) => g.players[(g.me + 1 + i) % n]);
    const me = g.me === null ? null : g.players[g.me];
    const open = logOpen();
    return `<div class="hb-table">${trackHtml(g)}
      <div class="hb-mid"><div class="hb-others" data-n="${others.length}">${others.map((p) => playerHtml(g, p)).join('')}</div>
        <aside class="bd-log${open ? ' is-open' : ''}"><button class="bd-btn bd-quiet" data-act="log" data-k="log">紀錄</button><ol data-scroll="log">${g.logs.slice().reverse().map((l) => `<li>${esc(l)}</li>`).join('')}</ol></aside></div>
      ${me ? `<div class="hb-me${me.active ? ' is-active' : ''}">${playerHtml(g, me)}${barHtml(g)}
        <div class="hb-hand" data-scroll="hand">${g.hand.map((c) => cardHtml(c, { sel: ui.card === c.id, dim: g.pending?.mine && g.pending.kind === 'turn' && g.pending.took && !!c.why, attr: 'data-act="pick"' + ` data-id="${c.id}"` })).join('') || '<span class="hb-none">沒有手牌</span>'}</div></div>` : barHtml(g)}
    </div>`;
  },

  modal(g) {
    const p = g.pending;
    if (!p?.mine) return '';
    if (p.kind === 'draft') {
      const two = p.mode === 2;
      const mine = g.players[g.me].roles;
      return `<h3>${two ? (ui.role ? '再選一個蓋掉' : '選一個角色留下') : '選一個角色'}</h3>
        <p class="bd-note">${two ? '第一個留著用，第二個移出這一輪。' : '選完會把剩下的傳給下一位。'}${mine.length ? `你已經有${mine.map((r) => roleOf(g, r).name).join('、')}。` : ''}</p>
        <div class="hb-roles">${p.pool.map((r) => roleHtml(g, r, `data-act="role" data-r="${r}"`, ui.role === r ? 'is-sel' : '')).join('')}</div>`;
    }
    if (p.kind === 'keep') return `<h3>留下一張</h3><p class="bd-note">其他的會放回牌庫底。</p><div class="hb-pick">${p.drawn.map((c) => cardHtml(c, { attr: `data-act="keep" data-id="${c.id}"` })).join('')}</div>`;
    if (!ui.ability || !p.ability) return '';
    const cancel = '<div class="bd-row"><button class="bd-btn" data-act="cancel">先不要</button></div>';
    if (p.ability.roles) {
      return `<h3>${p.rank === 1 ? '這一輪跳過誰？' : '要偷誰的金幣？'}</h3><div class="hb-roles">${p.ability.roles.map((r) => roleHtml(g, r, `data-act="target-role" data-r="${r}"`)).join('')}</div>${cancel}`;
    }
    if (p.ability.swap) {
      const n = (ui.cards || []).length;
      return `<h3>換手牌</h3><h4>跟別人整副交換</h4><div class="bd-row">${p.ability.swap.map((i) => `<button class="bd-btn" data-act="swap" data-seat="${i}">${esc(g.players[i].name)}（${g.players[i].hand_count} 張）</button>`).join('')}</div>
        <h4>或挑幾張換成新牌</h4><div class="hb-pick">${g.hand.map((c) => cardHtml(c, { sel: (ui.cards || []).includes(c.id), attr: `data-act="mark" data-id="${c.id}"` })).join('') || '<span class="hb-none">沒有手牌</span>'}</div>
        <div class="bd-row"><button class="bd-btn bd-pri" data-act="redraw"${n ? '' : ' disabled'}>換掉 ${n} 張</button><button class="bd-btn" data-act="cancel">先不要</button></div>`;
    }
    const seats = [...new Set(p.ability.destroy.map((h) => h.seat))];
    return `<h3>要拆哪一座？</h3><p class="bd-note">你有 ${g.players[g.me].gold} 金幣，左上角是拆除費用。</p>${seats.map((s) => `<h4>${esc(g.players[s].name)}</h4><div class="hb-pick">${
      p.ability.destroy.filter((h) => h.seat === s).map((h) => cardHtml({ ...g.players[s].city.find((c) => c.id === h.card), pay: h.cost }, { attr: `data-act="destroy" data-seat="${s}" data-id="${h.card}"` })).join('')}</div>`).join('')}${cancel}`;
  },

  click(d, g) {
    const id = Number(d.id);
    switch (d.act) {
      case 'log': ui.keepLog = !logOpen(); render(); break;
      case 'pick': ui.card = ui.card === id ? null : id; render(); break;
      case 'role': {
        const r = Number(d.r);
        if (g.pending.mode !== 2) act({ role: r });
        else if (!ui.role) { ui.role = r; render(); } else if (ui.role === r) { ui.role = null; render(); } else act({ role: ui.role, discard: r });
        break;
      }
      case 'keep': act({ card: id }); break;
      case 'ability': ui.ability = true; render(); break;
      case 'cancel': ui.ability = false; render(); break;
      case 'target-role': act({ action: 'ability', role: Number(d.r) }); break;
      case 'swap': act({ action: 'ability', target: Number(d.seat) }); break;
      case 'mark': ui.cards = (ui.cards || []).includes(id) ? ui.cards.filter((x) => x !== id) : [...(ui.cards || []), id]; render(); break;
      case 'redraw': act({ action: 'ability', cards: ui.cards }); break;
      case 'destroy': act({ action: 'ability', target: Number(d.seat), card: id }); break;
      case 'build': case 'pawnshop': act({ action: d.act, card: ui.card }); break;
      case 'gold': case 'cards': case 'income': case 'smithy': case 'end': act({ action: d.act }); break;
      default:
    }
  },

  result(g) {
    const rows = g.players.map((p, i) => ({ p, s: g.scores[i] })).sort((a, b) => b.s.total - a.s.total);
    return `<div class="bd-card hb-scores"><table><thead><tr><th>玩家</th><th>建築</th><th>五色</th><th>蓋滿</th><th>奇觀</th><th>總分</th></tr></thead><tbody>${rows.map(({ p, s }) =>
      `<tr class="${g.winners.includes(p.seat) ? 'is-win' : ''}"><td>${g.winners.includes(p.seat) ? '🏆 ' : ''}${esc(p.name)}</td><td>${s.base}</td><td>${s.colors}</td><td>${s.finish}</td><td>${s.wonder}</td><td><b>${s.total}</b></td></tr>`).join('')}</tbody></table></div>
      <div class="hb-others">${rows.map(({ p }) => playerHtml(g, p)).join('')}</div>`;
  },
};
