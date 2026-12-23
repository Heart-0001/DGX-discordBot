// Valorant 模式：選角(我方 5 人) / 對局中(雙方 10 人) / 賽後計分板 / 閒置。
// 資料來源：valo/ws 推 {type:'state', phase, match, recents, modes, comp, eog, gep}；圖示走同源 valo/img/*。
// gep = PC 上 Overwolf 的即時數據(cogs/valo_gep.py)；有資料且比賽開始了就換成進階 TAB 版面。
// 畫在跟 LoL 同一個 #lol 容器裡，加 class "valo" 換成 Valorant 配色。
import { isMobile, keepAlive } from './phone.js';
import { isBad, picBack, picFailed } from './pic.js';

let root = null;
let ws = null;
let running = false;
let reconnectT = 0;
let state = null;
let lastKey = '';
const phImg = (src, fb) => `<img src="${esc(src)}" alt="" data-fb="${esc(fb)}" loading="lazy">`;
const phBack = picBack('noimg', (src, box) => { const fb = box.textContent; box.textContent = ''; return phImg(src, fb); });

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const num = (n) => (Number(n) || 0).toLocaleString('zh-TW');
const mmss = (s) => { s = Math.max(0, Math.floor(s || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
const ago = (ms) => {
  const m = Math.max(0, (Date.now() - ms) / 60000);
  if (m < 60) return `${Math.round(m)}分前`;
  if (m < 60 * 24) return `${Math.round(m / 60)}小時前`;
  return `${Math.round(m / 1440)}天前`;
};

function img(src, cls = '', title = '', fallback = '') {
  const t = title ? ` title="${esc(title)}"` : '';
  if (!src) return `<span class="ph ${cls}"${t}>${esc(fallback)}</span>`;
  if (isBad(src)) return `<span class="ph ${cls} noimg" data-pic="${esc(src)}"${t}>${esc(fallback)}</span>`;
  return `<span class="ph ${cls}"${t}>${phImg(src, fallback)}</span>`;
}
const agentImg = (p, cls = 'champ big') => img(p.agentId ? `valo/img/agent/${p.agentId}.png` : '', cls, p.agent || '', (p.agent || '?').slice(0, 1));
const tierImg = (tier) => (tier ? img(`valo/img/tier/${tier}.png`, 'crest', '', '') : '');

const TIER_CLS = (t) => (t >= 27 ? 't-challenger' : t >= 24 ? 't-master' : t >= 21 ? 't-diamond' : t >= 18 ? 't-emerald'
  : t >= 15 ? 't-platinum' : t >= 12 ? 't-gold' : t >= 9 ? 't-silver' : t >= 6 ? 't-bronze' : 't-iron');

function nameHtml(p) {
  if (p.hidden) return '<span class="hid">隱藏名字</span>';
  if (!p.name) return '<span class="hid">—</span>';
  return `${esc(p.name)}${p.tag ? `<small>#${esc(p.tag)}</small>` : ''}`;
}

function rankHtml(r) {
  if (!r || !r.tier) return '<span class="rank unranked">未定級</span>';
  return `<span class="rank ${TIER_CLS(r.tier)}">${tierImg(r.tier)}<b>${esc(r.name)}</b><small>${r.rr} RR</small></span>`;
}

// 本季勝率 + 歷史最高
function seasonHtml(r, compact = false) {
  if (!r) return '';
  const parts = [];
  if (r.games) {
    const cls = r.wr >= 55 ? 'good' : r.wr <= 45 ? 'bad' : '';
    parts.push(compact ? `<span class="wr ${cls}"><b>${r.wr}%</b></span>`
      : `<span class="wr ${cls}">本季 ${r.wins}勝${r.games - r.wins}敗 <b>${r.wr}%</b></span>`);
  }
  if (!compact && r.peak && r.peak > r.tier) parts.push(`<span class="dim">峰 ${esc(r.peakName)}</span>`);
  return parts.join(' ');
}

// 最近 5 場：選角(5 張卡)列成清單；對局中(10 張卡)塞不下，改成一排小籤
function gamesHtml(puuid, chips = false) {
  const gs = (state.recents || {})[puuid];
  if (gs === undefined) return '<div class="pc-games"><span class="skel wide"></span></div>';
  if (!gs.length) return '';
  if (chips) {
    const k = gs.reduce((s, g) => s + g.k + g.a, 0), d = gs.reduce((s, g) => s + g.d, 0);
    const c = gs.map((g) => `<span class="chip ${g.w === null ? 'rm' : g.w ? 'w' : 'l'}" title="${esc(`${g.agent} · ${g.queue} · ${g.k}/${g.d}/${g.a}`)}">${g.w === null ? '—' : g.w ? '勝' : '敗'}</span>`).join('');
    return `<div class="pc-chips">${c}<span class="dim">KDA ${(k / Math.max(1, d)).toFixed(1)}</span></div>`;
  }
  const rows = gs.map((g) => {
    const res = g.w === null ? 'rm' : g.w ? 'w' : 'l';
    const kd = ((g.k + g.a) / Math.max(1, g.d)).toFixed(1);
    return `<li class="g ${res}" title="${esc(`${g.queue} · KDA ${kd}`)}">
      ${agentImg({ agentId: g.agentId, agent: g.agent }, 'champ xs')}
      <span class="g-r">${g.w === null ? '—' : g.w ? '勝' : '敗'}</span>
      <span class="g-kda">${g.k}/<b>${g.d}</b>/${g.a}</span>
      <span class="g-q">${esc(g.agent)} · ${esc(g.queue)}</span><span class="g-t">${ago(g.t)}</span></li>`;
  }).join('');
  const w = gs.filter((g) => g.w === true).length, l = gs.filter((g) => g.w === false).length;
  return `<div class="pc-games"><div class="pg-h">近 ${gs.length} 場 <b class="gw">${w}勝</b> <b class="gl">${l}敗</b></div><ul>${rows}</ul></div>`;
}

function playerCard(p, chips = false) {
  const r = p.rank;
  const lvl = p.level ? `Lv ${p.level}` : '';
  return `<div data-pu="${esc(p.puuid)}" class="pcard clk${p.me ? ' me' : ''}">
    ${agentImg(p)}
    <div class="pc-info">
      <div class="pc-name">${nameHtml(p)}</div>
      <div class="pc-sub"><span class="pc-champ">${esc(p.agent)}${p.locked === false ? '…' : ''}</span><span class="pc-lvl">${esc(lvl)}</span></div>
      <div class="pc-rank">${rankHtml(r)}</div>
      <div class="pc-wr"><span class="full">${seasonHtml(r)}</span><span class="compact">${seasonHtml(r, true)}</span></div>
      ${gamesHtml(p.puuid, chips)}
    </div>
  </div>`;
}

const badge = (text, cls = '') => (text ? `<span class="badge ${cls}">${esc(text)}</span>` : '');
function header(center = '', right = '') {
  const m = state.match || state.eog;
  const q = m ? `${esc(m.queue)} · ${esc(m.map)}` : 'VALORANT';
  return `<header class="lol-top"><div class="lt-left"><span class="lt-q">${q}</span></div>
    <div class="lt-mid">${center}</div><div class="lt-right">${right}${badge(state.sub)}</div></header>`;
}

function viewIdle() {
  const off = state.phase === 'offline';
  return `<div class="lol-idle">
    <div class="lol-logo">${off ? '⏻' : '◆'}</div>
    <div class="lol-idle-text">${esc(state.sub || (off ? 'PC 離線' : '閒置中'))}</div>
    <div class="lol-idle-hint">${off ? '等玩家的電腦和 Riot Client 上線後會自動顯示' : '開始配對後，這裡會顯示隊友與對手的牌位'}</div>
  </div>`;
}

// 近 N 場的總結：KDA、ACS、ADR、HS%、首殺(回合制才算 ACS/ADR；團隊死鬥 rounds=1 沒意義)
function aggregate(gs) {
  const s = { n: gs.length, w: 0, l: 0, k: 0, d: 0, a: 0, score: 0, rounds: 0, dmg: 0, hs: 0, shots: 0, fb: 0 };
  for (const g of gs) {
    if (g.w === true) s.w++; else if (g.w === false) s.l++;
    s.k += g.k; s.d += g.d; s.a += g.a; if (s.fb !== null) s.fb = g.fb == null ? null : s.fb + g.fb;   // HenrikDev 來的競技沒有首殺 → —
    s.hs += g.hs || 0; s.shots += (g.hs || 0) + (g.bs || 0) + (g.ls || 0);
    if (g.queue !== '團隊死鬥' && g.queue !== '死鬥' && g.rounds > 1) { s.score += g.score || 0; s.rounds += g.rounds; s.dmg += g.dmg || 0; }
  }
  s.kda = ((s.k + s.a) / Math.max(1, s.d)).toFixed(1);
  s.acs = s.rounds ? Math.round(s.score / s.rounds) : null;
  s.adr = s.rounds ? Math.round(s.dmg / s.rounds) : null;
  s.hsp = s.shots ? Math.round(s.hs * 100 / s.shots) : null;
  return s;
}

const cls3 = (v, hi, lo) => (v == null ? '' : v >= hi ? 'good' : v <= lo ? 'bad' : '');
const stat = (v, suffix = '') => (v == null ? '<span class="dim">—</span>' : `<b>${v}</b>${suffix}`);

// 數據格子：一組 KDA/ACS/ADR/HS%/首殺(競技那組與近 5 場那組共用)
function statCells(s, pre) {
  if (s === undefined) return ['kda', 'acs', 'adr', 'hs', 'fb'].map((k) => `<span class="c-${k} ${pre}"><span class="skel"></span></span>`).join('');
  if (!s) return ['kda', 'acs', 'adr', 'hs', 'fb'].map((k) => `<span class="c-${k} ${pre}"><span class="dim">—</span></span>`).join('');
  return `<span class="c-kda ${pre} ${cls3(+s.kda, 1.3, 0.8)}">${stat(s.kda)}</span>
    <span class="c-acs ${pre} ${cls3(s.acs, 230, 150)}">${stat(s.acs)}</span>
    <span class="c-adr ${pre} ${cls3(s.adr, 150, 100)}">${stat(s.adr)}</span>
    <span class="c-hs ${pre} ${cls3(s.hsp, 25, 12)}">${stat(s.hsp, '%')}</span>
    <span class="c-fb ${pre}">${stat(s.fb)}</span>`;
}

// 對局中：一人一列(像遊戲內 TAB，但多了牌位、本季、競技與近 5 場兩組數據)，最右貼出近 5 場
function liveRow(p) {
  const r = p.rank || {};
  const gs = (state.recents || {})[p.puuid];
  const s = gs ? aggregate(gs) : null;
  const cg = (state.comp || {})[p.puuid];
  const cs = cg === undefined ? undefined : cg.length ? aggregate(cg) : null;
  const games = gs === undefined ? '<span class="skel wide"></span>' : (gs.length ? gs.map((g) => {
    const res = g.w === null ? 'rm' : g.w ? 'w' : 'l';
    return `<span class="hg ${res}" title="${esc(`${g.queue} · ${ago(g.t)}`)}">${agentImg({ agentId: g.agentId, agent: g.agent }, 'champ xs')}
      <span class="g-r">${g.w === null ? '—' : g.w ? '勝' : '敗'}</span><span class="g-kda">${g.k}/<b>${g.d}</b>/${g.a}</span><small>${esc(g.queue)}</small></span>`;
  }).join('') : '<span class="dim">沒有近期對戰</span>');
  // 競技那組的勝敗用 mmr 的本季(整個 act)；KDA 等用本 act 最近 20 場競技算
  const season = r.games ? `<span class="wr ${cls3(r.wr, 55, 45)}">${r.wins}勝${r.games - r.wins}敗 <b>${r.wr}%</b></span>` : '<span class="dim">—</span>';
  const compN = cg === undefined ? '<span class="skel"></span>' : cg.length ? `<small class="dim">近${cg.length}場</small>` : '<small class="dim">本act沒打</small>';
  // 當前模式：最近 10 場(mmr 裡非競技模式的本季資料是壞的，所以用對戰紀錄算)
  const md = (state.modes || {})[p.puuid];
  const mode = md === undefined ? '<span class="skel"></span>' : !md.n ? `<span class="dim"><small>${esc(state.match.queue)}</small> 沒紀錄</span>`
    : md.w + md.l ? `<span class="wr ${cls3(Math.round(md.w * 100 / (md.w + md.l)), 55, 45)}"><small>${esc(md.q)}</small> 近${md.n} ${md.w}勝${md.l}敗 <b>${Math.round(md.w * 100 / (md.w + md.l))}%</b></span>`
    : `<span class="wr"><small>${esc(md.q)}</small> 近${md.n} KDA <b>${md.kda}</b></span>`;
  const peak = r.peak && r.peak > r.tier ? `<small>峰 ${esc(r.peakName)}</small>` : '';
  return `<div data-pu="${esc(p.puuid)}" class="lrow clk${p.me ? ' me' : ''}">
    <span class="c-champ">${agentImg(p, 'champ')}</span>
    <span class="c-name"><span class="nm">${nameHtml(p)}</span><small class="cn">${esc(p.agent)}${p.locked === false ? '…' : ''}${p.level ? ` · Lv ${p.level}` : ''}</small></span>
    <span class="c-rank">${rankHtml(r)}${peak}</span>
    <span class="c-season grp-c" title="本 act 競技勝敗(mmr) / 數據取本 act 最近 20 場競技">${season}<br>${compN}</span>
    ${statCells(cs, 'grp-c')}
    <span class="c-mode" title="當前模式最近 10 場">${mode}</span>
    <span class="c-rec grp-r" title="近 5 場勝敗">${s ? `<span class="chip w">${s.w}</span><span class="chip l">${s.l}</span>` : '<span class="skel"></span>'}</span>
    ${statCells(s === null ? undefined : s, 'grp-r')}
    <span class="c-hist">${games}</span>
  </div>`;
}

function teamTable(t, title) {
  const head = `<div class="lrow lhead"><span></span><span>玩家</span><span>牌位</span>
    <span class="grp-c">競技 本act</span><span class="grp-c">KDA</span><span class="grp-c" title="競技平均每回合分數">ACS</span><span class="grp-c" title="競技平均每回合傷害">ADR</span><span class="grp-c" title="競技爆頭率">HS%</span><span class="grp-c" title="競技首殺">首殺</span>
    <span>目前模式</span>
    <span class="grp-r">近5</span><span class="grp-r">KDA</span><span class="grp-r" title="近 5 場平均每回合分數">ACS</span><span class="grp-r" title="近 5 場平均每回合傷害">ADR</span><span class="grp-r" title="近 5 場爆頭率">HS%</span><span class="grp-r" title="近 5 場首殺">首殺</span><span>近 5 場</span></div>`;
  return `<div class="team ${t.mine ? 'ally' : 'enemy'}"><div class="team-h"><span>${title}</span><small>競技 = 本 act 最近 20 場競技 · 近 5 場不分模式 · ACS/ADR 只算回合制</small></div>${head}${t.players.map(liveRow).join('')}</div>`;
}

function viewMatch() {
  const m = state.match;
  const title = state.phase === 'pregame' ? '選角階段' : '對局中';
  const blocks = m.teams.map((t) => teamTable(t, t.mine ? '我方' : '敵方')).join('');
  const enemy = state.phase === 'pregame' ? '<div class="enemy-ph">敵方 5 人 · 進讀取畫面後才看得到</div>' : '';
  const sc = state.score;
  const score = sc && sc.ally != null ? `<span class="score" title="回合比數(我方 : 敵方)"><b class="sa">${sc.ally}</b> : <b class="se">${sc.enemy}</b></span>` : '';
  return `${header(`<span class="lt-title">${title}</span>`, score)}
    <div class="lol-body live-body v-teams"><div class="teams">${blocks}</div>${enemy}</div>`;
}

// ── 比賽開始後(Overwolf GEP 有資料)：上面進階 TAB + 我的命中，下面牌位 / 競技 / 目前模式(不放近 5 場) ──
const SIDE = { attack: '攻', defense: '守' };

// 進階 TAB 一列：K/D/A、爆頭擊殺(kill_feed 算的)、錢、手上的槍、大招；死掉的變暗
function advRow(p, b) {
  const kd = (b.k / Math.max(1, b.d)).toFixed(2);
  const ult = b.ultMax ? (b.ult >= b.ultMax ? '<b class="ult-ok">大招</b>'
    : `<span class="ultbar"><i style="width:${Math.round(b.ult * 100 / b.ultMax)}%"></i></span><small>${b.ult}/${b.ultMax}</small>`) : '';
  return `<div data-pu="${esc(p.puuid)}" class="arow clk${p.me ? ' me' : ''}${b.alive ? '' : ' dead'}">
    <span class="c-champ">${agentImg(p, 'champ')}</span>
    <span class="c-name"><span class="nm">${nameHtml(p)}</span>${b.spike ? '<span class="spike" title="帶包">💣</span>' : ''}</span>
    <span class="c-kda"><b>${b.k}</b>/<b class="d">${b.d}</b>/<b>${b.a}</b></span>
    <span class="c-kd ${cls3(+kd, 1.2, 0.8)}">${stat(kd)}</span>
    <span class="c-hsk" title="爆頭擊殺(擊殺紀錄裡標爆頭的)">${b.hsk ? `<b>${b.hsk}</b><small>${b.k ? ` ${Math.round(b.hsk * 100 / b.k)}%` : ''}</small>` : '<span class="dim">0</span>'}</span>
    <span class="c-money">${b.money ? `$${num(b.money)}` : '<span class="dim">$0</span>'}</span>
    <span class="c-wpn">${esc(b.weapon)}</span>
    <span class="c-ult">${ult}</span>
  </div>`;
}

function advTeam(t) {
  const board = state.gep.board || {};
  const rows = t.players.filter((p) => board[p.puuid]).sort((x, y) => board[y.puuid].k - board[x.puuid].k
    || board[x.puuid].d - board[y.puuid].d);
  const missing = t.players.length - rows.length;
  const kills = rows.reduce((s, p) => s + board[p.puuid].k, 0);
  const head = `<div class="arow lhead"><span></span><span>玩家</span><span>K/D/A</span><span>K/D</span><span>爆頭殺</span><span${t.mine ? '' : ' title="敵方的錢只在開局更新，跟遊戲內 TAB 一樣"'}>錢</span><span>${t.mine ? '武器' : ''}</span><span>大招</span></div>`;
  return `<div class="team ${t.mine ? 'ally' : 'enemy'}"><div class="team-h"><span>${t.mine ? '我方' : '敵方'}</span><small>擊殺 ${kills}${missing ? ` · ${missing} 人還沒資料` : ''}</small></div>
    ${head}${rows.map((p) => advRow(p, board[p.puuid])).join('')}</div>`;
}

// 每回合擊殺的人頭圖示
const SKULL = '<svg class="sk" viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 1C4.1 1 1.5 3.6 1.5 7c0 2 .9 3.4 2.3 4.2V13a1 1 0 0 0 1 1h1v-1.6h1.2V14h2v-1.6h1.2V14h1a1 1 0 0 0 1-1v-1.8c1.4-.8 2.3-2.2 2.3-4.2C14.5 3.6 11.9 1 8 1Zm-2.6 8.6a1.6 1.6 0 1 1 0-3.2 1.6 1.6 0 0 1 0 3.2Zm5.2 0a1.6 1.6 0 1 1 0-3.2 1.6 1.6 0 0 1 0 3.2Z"/></svg>';

// 頭 / 身 / 腿：小人圖，顏色越深命中比例越高
function bodySvg(t) {
  const c = (v) => `rgba(255, 70, 85, ${(0.12 + 0.88 * (v || 0) / 100).toFixed(2)})`;
  return `<svg class="fig" viewBox="0 0 60 120" aria-hidden="true">
    <circle cx="30" cy="13" r="10" fill="${c(t.hsp)}"/>
    <rect x="17" y="26" width="26" height="42" rx="6" fill="${c(t.bsp)}"/>
    <rect x="6" y="28" width="9" height="36" rx="4" fill="${c(t.bsp)}"/><rect x="45" y="28" width="9" height="36" rx="4" fill="${c(t.bsp)}"/>
    <rect x="18" y="70" width="11" height="46" rx="5" fill="${c(t.lsp)}"/><rect x="31" y="70" width="11" height="46" rx="5" fill="${c(t.lsp)}"/>
  </svg>`;
}

function advMine() {
  const g = state.gep;
  const t = g.tot;
  if (!t) return '<div class="adv-me empty"><span class="dim">第一回合打完後顯示你的命中數據</span></div>';
  const pct = (v) => (v == null ? '—' : `${v}%`);
  const tile = (label, val, sub = '', cls = '') => `<div class="tile ${cls}"><small>${label}</small><b>${val}</b>${sub ? `<small>${sub}</small>` : ''}</div>`;
  const max = Math.max(1, ...g.rounds.map((r) => r.dmg));
  // 像 tracker：柱子上面標傷害，下面一殺一顆人頭(3 殺以上亮金色)
  const bars = g.rounds.map((r) => `<span class="rb" title="${esc(`R${r.n}　${r.k || 0} 殺　傷害 ${r.dmg}　命中 ${r.hit}（頭 ${r.hs}・身 ${r.bs}・腿 ${r.ls}）　受到 ${r.recv}${r.abil ? `　技能 ${r.abil}` : ''}`)}">
      <span class="rbc"><em>${r.dmg || ''}</em><i style="height:${Math.round(r.dmg * 85 / max)}%"></i></span>
      <span class="rk${r.k >= 3 ? ' hot' : ''}">${SKULL.repeat(r.k || 0)}</span><small>${r.n}</small></span>`).join('');
  return `<div class="adv-me">
    <div class="am-fig">${bodySvg(t)}<div class="am-parts">
      <span><b>頭</b> ${pct(t.hsp)}<small>${t.hs}</small></span><span><b>身</b> ${pct(t.bsp)}<small>${t.bs}</small></span><span><b>腿</b> ${pct(t.lsp)}<small>${t.ls}</small></span></div></div>
    <div class="am-tiles">
      ${tile('ADR', t.adr, `總傷害 ${num(t.dmg)}`, cls3(t.adr, 150, 100))}
      ${tile('命中', t.hit, `每回合 ${(t.hit / t.rounds).toFixed(1)}`)}
      ${tile('爆頭率', pct(t.hsp), `${t.hs} / ${t.hit} 發`, cls3(t.hsp, 25, 12))}
      ${tile('受到傷害', num(t.recv), `每回合 ${Math.round(t.recv / t.rounds)}`)}
      ${t.abil ? tile('技能傷害', num(t.abil)) : ''}
    </div>
    <div class="am-rounds"><div class="am-h">每回合 <small>上：傷害　💀 = 擊殺${isMobile ? '' : '　滑過看命中'}</small></div><div class="rbars">${bars}</div></div>
  </div>`;
}

function advFeed() {
  const fs = (state.gep.feed || []).slice().reverse();
  if (!fs.length) return '<div class="adv-feed"><div class="am-h">擊殺紀錄</div><span class="dim">還沒有擊殺</span></div>';
  const rows = fs.map((f) => `<div class="kf"><small>R${f.n}</small><span class="${f.at ? 'al' : 'en'}">${esc(f.a) || '—'}</span>
    <span class="kw">${esc(f.w)}${f.hs ? ' <b class="hs" title="爆頭">◎</b>' : ''}</span><span class="${f.vt ? 'al' : 'en'}">${esc(f.v)}</span></div>`).join('');
  return `<div class="adv-feed"><div class="am-h">擊殺紀錄</div>${rows}</div>`;
}

// 下半：牌位、競技本 act、目前模式(跟讀取畫面同一份資料，拿掉近 5 場)
function rankRow(p) {
  const r = p.rank || {};
  const cg = (state.comp || {})[p.puuid];
  const cs = cg === undefined ? undefined : cg.length ? aggregate(cg) : null;
  const season = r.games ? `<span class="wr ${cls3(r.wr, 55, 45)}">${r.wins}勝${r.games - r.wins}敗 <b>${r.wr}%</b></span>` : '<span class="dim">—</span>';
  const compN = cg === undefined ? '<span class="skel"></span>' : cg.length ? `<small class="dim">近${cg.length}場</small>` : '<small class="dim">本act沒打</small>';
  const md = (state.modes || {})[p.puuid];
  const mode = md === undefined ? '<span class="skel"></span>' : !md.n ? `<span class="dim"><small>${esc(state.match.queue)}</small> 沒紀錄</span>`
    : md.w + md.l ? `<span class="wr ${cls3(Math.round(md.w * 100 / (md.w + md.l)), 55, 45)}"><small>${esc(md.q)}</small> 近${md.n} ${md.w}勝${md.l}敗 <b>${Math.round(md.w * 100 / (md.w + md.l))}%</b></span>`
    : `<span class="wr"><small>${esc(md.q)}</small> 近${md.n} KDA <b>${md.kda}</b></span>`;
  const peak = r.peak && r.peak > r.tier ? `<small>峰 ${esc(r.peakName)}</small>` : '';
  return `<div data-pu="${esc(p.puuid)}" class="rrow clk${p.me ? ' me' : ''}">
    <span class="c-champ">${agentImg(p, 'champ xs')}</span>
    <span class="c-name"><span class="nm">${nameHtml(p)}</span>${p.level ? `<small class="cn">Lv ${p.level}</small>` : ''}</span>
    <span class="c-rank">${rankHtml(r)}${peak}</span>
    <span class="c-season">${season} ${compN}</span>
    ${statCells(cs, 'grp-c')}
    <span class="c-mode">${mode}</span>
  </div>`;
}

function rankTeam(t) {
  const head = `<div class="rrow lhead"><span></span><span>${t.mine ? '我方' : '敵方'}</span><span>牌位</span><span>競技 本act</span>
    <span>KDA</span><span title="競技平均每回合分數">ACS</span><span title="競技平均每回合傷害">ADR</span><span title="競技爆頭率">HS%</span><span title="競技首殺">首殺</span><span>目前模式</span></div>`;
  return `<div class="team rk ${t.mine ? 'ally' : 'enemy'}">${head}${t.players.map(rankRow).join('')}</div>`;
}

function viewAdv() {
  const m = state.match, g = state.gep;
  const sc = state.score;
  const score = sc && sc.ally != null ? `<span class="score" title="回合比數(我方 : 敵方)"><b class="sa">${sc.ally}</b> : <b class="se">${sc.enemy}</b></span>` : '';
  const title = `<span class="lt-title">第 ${g.round} 回合</span>${SIDE[g.side] ? ` ${badge(SIDE[g.side] + '方', g.side === 'attack' ? 'bad' : 'party')}` : ''}`;
  return `${header(title, score)}
    <div class="lol-body live-body v-adv">
      <div class="adv-tab">${m.teams.map(advTeam).join('')}</div>
      <div class="adv-mid">${advMine()}${advFeed()}</div>
      <div class="adv-rank"><div class="team-h"><span>牌位與戰績</span><small>競技 = 本 act 最近 20 場競技 · 目前模式 = 最近 10 場</small></div><div class="rk-cols">${m.teams.map(rankTeam).join('')}</div></div>
    </div>`;
}

function viewEog() {
  const e = state.eog;
  const mine = e.teams.find((t) => t.mine);
  const res = mine && mine.won != null ? (mine.won ? '勝利' : '落敗') : '結束';
  const two = e.teams.length === 2;
  // 回合制跟遊戲內 TAB 一樣顯示 ACS / ADR(每回合平均)；團隊死鬥只有 1 回合 → 顯示整場總分，比數也用總分
  const rb = e.teams.some((t) => t.players.some((p) => p.rounds > 1));
  const score = !two ? '' : rb ? `${e.teams[0].rounds} : ${e.teams[1].rounds}`
    : e.teams[0].points != null ? `${e.teams[0].points} : ${e.teams[1].points}` : '';
  const byId = {};
  e.teams.forEach((t) => t.players.forEach((p) => { byId[p.puuid] = p; }));
  const tierName = (p) => (p.rr && p.rr.after ? '' : '');
  const rankCell = (p) => {
    const rr = p.rr;
    const tier = rr && rr.after ? rr.after : p.tier;
    if (!tier && !rr) return '<span class="rank unranked"><small>未定級</small></span>';
    const delta = rr && rr.earned != null ? `<small class="${rr.earned >= 0 ? 'good' : 'bad'}">${rr.earned >= 0 ? '+' : ''}${rr.earned} RR</small>` : '';
    const name = tier ? `<b>${esc(p.tierName || '')}</b>` : '<small>未定級</small>';
    return `<span class="rank ${TIER_CLS(tier)}" title="${rr && rr.rrAfter != null ? `${rr.rrAfter} RR` : ''}">${tierImg(tier)}${name}${delta}</span>`;
  };
  const mk = (p) => (p.mk ? [3, 4, 5].map((n, i) => (p.mk[i] ? `<span class="chip mk${n}" title="${n === 5 ? 'ACE' : n + 'K'} ×${p.mk[i]}">${n === 5 ? 'ACE' : n + 'K'}${p.mk[i] > 1 ? `×${p.mk[i]}` : ''}</span>` : '')).join('') : '');
  const clutch = (p) => (p.clutch && p.clutch.length ? p.clutch.map((c) => `<span class="chip cl">${c}</span>`).join('') : '');
  const tags = (p) => `${p.party ? badge(`組隊${p.party}`, 'party') : ''}${p.mvp ? badge('MVP', 'gold') : ''}${p.platform && p.platform !== 'pc' ? badge('主機', '') : ''}${p.afk ? badge(`AFK ${p.afk}`, 'bad') : ''}`;
  const rows = (t) => t.players.map((p) => `<div data-pu="${esc(p.puuid)}" class="erow clk${p.me ? ' me' : ''}">
      <span class="c-champ">${agentImg(p, 'champ')}</span>
      <span class="c-name">${nameHtml(p)}${tags(p)}<small class="cn">${esc(p.agent)}${p.level ? ` · Lv${p.level}` : ''}</small></span>
      <span class="c-rank">${rankCell(p)}</span>
      <span class="c-kda"><span class="kda"><b>${p.k}</b>/<b class="d">${p.d}</b>/<b>${p.a}</b></span></span>
      <span class="c-score" title="${rb ? 'ACS：平均每回合戰鬥分數' : '整場戰鬥分數'}">${num(rb ? Math.round(p.score / p.rounds) : p.score)}</span>
      <span class="c-dmg" title="${rb ? 'ADR：平均每回合傷害' : '整場傷害'}">${num(rb ? Math.round(p.dmg / p.rounds) : p.dmg)}</span>
      <span class="c-hs ${cls3(p.hs, 25, 10)}" title="爆頭率">${p.hs}%</span>
      <span class="c-kast ${cls3(p.kast, 75, 55)}" title="KAST：有擊殺／助攻／存活／被隊友換掉的回合比例">${p.kast == null ? '<span class="dim">—</span>' : `${p.kast}%`}</span>
      <span class="c-fb" title="首殺 / 被首殺">${p.mk ? `<b>${p.fb}</b><span class="dim">/</span><span class="d">${p.fd}</span>` : '<span class="dim">—</span>'}</span>
      <span class="c-mk" title="多殺與 Clutch">${mk(p)}${clutch(p)}</span>
      <span class="c-econ" title="平均每回合裝備值・最常用武器">${p.econ ? `${(p.econ / 1000).toFixed(1)}k` : ''}${p.weapon ? `<small>${esc(p.weapon)}</small>` : ''}</span>
      <span class="c-ab" title="技能施放 C / Q / E / X">${p.casts && p.casts.some((c) => c) ? p.casts.join('<span class="dim">/</span>') : ''}</span>
    </div>`).join('');
  const head = `<div class="erow lhead"><span></span><span>玩家</span><span>牌位</span><span>K/D/A</span><span>${rb ? 'ACS' : '分數'}</span><span>${rb ? 'ADR' : '傷害'}</span><span>HS%</span><span>KAST</span><span>首殺</span><span>多殺</span><span>經濟</span><span>技能</span></div>`;
  const blocks = e.teams.map((t) => `<div class="team ${t.mine ? 'ally' : 'enemy'}${t.won ? ' won' : ''}">
      <div class="team-h"><span>${!two ? '全部玩家' : t.mine ? '我方' : '敵方'}</span><span>${t.won == null ? '' : t.won ? '勝' : '敗'}</span></div>${head}${rows(t)}</div>`).join('');
  // 回合條：藍 = 我方贏；圖示 = 回合怎麼結束；下面列出 Riot 標的 Ceremony(Clutch / Ace / …)
  const glyph = { Detonate: '💥', Defuse: '✂️', Surrendered: '🏳️' };
  const rounds = (e.rounds || []);
  let strip = '';
  if (rounds.length > 1 && e.myTeam) {
    const chips = rounds.map((r) => {
      const win = r.win === e.myTeam;
      const bits = [];
      if (r.ceremony) bits.push(r.ceremony);
      if (r.site) bits.push(`${r.site} 包${byId[r.planter] ? `（${byId[r.planter].agent}）` : ''}`);
      if (byId[r.defuser]) bits.push(`拆包 ${byId[r.defuser].agent}`);
      if (byId[r.fb]) bits.push(`首殺 ${byId[r.fb].agent}`);
      return `<span class="rchip ${win ? 'w' : 'l'}${r.ceremony ? ' cer' : ''}" title="R${r.n + 1}　${bits.join('・')}">${glyph[r.code] || ''}<small>${r.n + 1}</small></span>`;
    }).join('');
    const notes = rounds.filter((r) => r.ceremony).map((r) => `<span class="rnote">R${r.n + 1} ${esc(r.ceremony)}${r.site ? ` ${esc(r.site)}包` : ''}</span>`).join('');
    strip = `<div class="rounds"><div class="rstrip">${chips}</div>${notes ? `<div class="rnotes">${notes}</div>` : ''}</div>`;
  }
  const meta = [mmss(e.length), e.start ? ago(e.start * 1000) : '', e.server ? `伺服器 ${esc(e.server)}` : '', e.version ? `v${esc(e.version)}` : '',
    e.ranked ? '積分' : '', e.early ? '提前結束' : '', byId[e.matchMvp] ? `全場 MVP ${esc(byId[e.matchMvp].agent)}` : ''].filter(Boolean);
  return `${header(`<span class="lt-title eb-title">${res}</span>`, `${score ? `<span class="score">${score}</span>` : ''}<button class="fun-go" type="button">🎟️ 去玩活動</button>`)}
    <div class="lol-body eog-body"><div class="eb-meta">${meta.map((m) => `<span>${m}</span>`).join('')}</div>${strip}<div class="teams">${blocks}</div></div>`;
}

// ── 點玩家看詳細：只影響自己的畫面，資料都是 state 裡已經有的 ──
let detail = '';   // 打開的玩家 puuid

function findPlayer(pu) {
  for (const src of [state.match, state.eog]) {
    for (const t of (src && src.teams) || []) {
      const p = t.players.find((x) => x.puuid === pu);
      if (p) return { p, mine: t.mine, eog: src === state.eog };
    }
  }
  return null;
}

function detailModal() {
  const f = detail && findPlayer(detail);
  if (!f) return '';
  const { p } = f;
  const r = p.rank || {};
  const tier = r.tier || p.tier;
  const gs = (state.recents || {})[p.puuid];
  const cg = (state.comp || {})[p.puuid];
  const md = (state.modes || {})[p.puuid];
  const b = state.gep && (state.gep.board || {})[p.puuid];
  const sec = (title, body) => `<section><h4>${title}</h4>${body}</section>`;
  const cells = (s) => (s ? `<div class="vd-stats">
      <span><small>KDA</small><b class="${cls3(+s.kda, 1.3, 0.8)}">${s.kda}</b></span><span><small>ACS</small><b>${s.acs ?? '—'}</b></span>
      <span><small>ADR</small><b>${s.adr ?? '—'}</b></span><span><small>HS%</small><b>${s.hsp == null ? '—' : `${s.hsp}%`}</b></span>
      <span><small>首殺</small><b>${s.fb ?? '—'}</b></span><span><small>勝敗</small><b>${s.w}-${s.l}</b></span></div>` : '<span class="dim">沒有資料</span>');
  const parts = [];
  if (b) {
    parts.push(sec('這場(即時)', `<div class="vd-stats"><span><small>K/D/A</small><b>${b.k}/${b.d}/${b.a}</b></span>
      <span><small>爆頭殺</small><b>${b.hsk}</b></span><span><small>錢</small><b>$${num(b.money)}</b></span>
      ${b.weapon ? `<span><small>武器</small><b>${esc(b.weapon)}</b></span>` : ''}${b.ultMax ? `<span><small>大招</small><b>${b.ult}/${b.ultMax}</b></span>` : ''}</div>`));
  }
  if (f.eog) {
    const rb = p.rounds > 1;
    parts.push(sec('這場(賽後)', `<div class="vd-stats"><span><small>K/D/A</small><b>${p.k}/${p.d}/${p.a}</b></span>
      <span><small>${rb ? 'ACS' : '分數'}</small><b>${num(rb ? Math.round(p.score / p.rounds) : p.score)}</b></span>
      <span><small>${rb ? 'ADR' : '傷害'}</small><b>${num(rb ? Math.round(p.dmg / p.rounds) : p.dmg)}</b></span>
      <span><small>HS%</small><b>${p.hs}%</b></span>${p.kast != null ? `<span><small>KAST</small><b>${p.kast}%</b></span>` : ''}
      ${p.weapon ? `<span><small>最常用</small><b>${esc(p.weapon)}</b></span>` : ''}</div>`));
  }
  if (cg !== undefined) parts.push(sec(`競技 本 act <small>${cg && cg.length ? `近 ${cg.length} 場` : ''}</small>`, cells(cg && cg.length ? aggregate(cg) : null)));
  if (md && md.n) {
    parts.push(sec(`目前模式 <small>${esc(md.q)} 近 ${md.n} 場</small>`, md.w + md.l
      ? `<span class="wr">${md.w}勝${md.l}敗 <b>${Math.round(md.w * 100 / (md.w + md.l))}%</b></span>` : `<span class="wr">KDA <b>${md.kda}</b></span>`));
  }
  if (gs && gs.length) {
    const rows = gs.map((g) => {
      const rb = g.rounds > 1 && g.queue !== '團隊死鬥' && g.queue !== '死鬥';
      const shots = (g.hs || 0) + (g.bs || 0) + (g.ls || 0);
      return `<li class="g ${g.w === null ? 'rm' : g.w ? 'w' : 'l'}">${agentImg({ agentId: g.agentId, agent: g.agent }, 'champ xs')}
        <span class="g-r">${g.w === null ? '—' : g.w ? '勝' : '敗'}</span><span class="g-kda">${g.k}/<b>${g.d}</b>/${g.a}</span>
        <span>${rb ? `ACS ${Math.round((g.score || 0) / g.rounds)}` : ''}</span><span>${shots ? `HS ${Math.round(g.hs * 100 / shots)}%` : ''}</span>
        <span class="g-q">${esc(g.agent)} · ${esc(g.queue)}</span><span class="dim">${ago(g.t)}</span></li>`;
    }).join('');
    parts.push(sec(`近 ${gs.length} 場`, `<ul class="vd-games">${rows}</ul>`));
  } else if (gs === undefined) parts.push(sec('近 5 場', '<span class="skel wide"></span>'));
  return `<div class="vd-back"><div class="vd" role="dialog">
    <button class="vd-close" title="關閉">✕</button>
    <div class="vd-head">${agentImg(p)}<div><div class="vd-name">${nameHtml(p)}</div>
      <div class="dim">${esc(p.agent)}${p.level ? ` · Lv ${p.level}` : ''} · ${f.mine ? '我方' : '敵方'}</div>
      <div>${r.tier ? rankHtml(r) : tier ? `<span class="rank ${TIER_CLS(tier)}">${tierImg(tier)}<b>${esc(p.tierName || '')}</b></span>` : '<span class="rank unranked">未定級</span>'} ${seasonHtml(r)}</div></div></div>
    ${parts.join('')}
  </div></div>`;
}

function onRootClick(ev) {
  if (ev.target.closest('.vd-close') || ev.target.classList.contains('vd-back')) { detail = ''; render(); return; }
  if (ev.target.closest('.vd')) return;
  const row = ev.target.closest('[data-pu]');
  if (row && row.dataset.pu) { detail = row.dataset.pu; render(); }
}
function onKey(ev) { if (ev.key === 'Escape' && detail) { detail = ''; render(); } }

function render() {
  if (!root || !state) return;
  let view = 'idle', html;
  const ph = state.phase;
  if (ph === 'coregame' && state.match && state.gep && state.gep.started) { view = 'adv'; html = viewAdv(); }
  else if ((ph === 'pregame' || ph === 'coregame') && state.match) { view = 'cs'; html = viewMatch(); }
  else if (ph === 'eog' && state.eog) { view = 'eog'; html = viewEog(); }
  else html = viewIdle();
  if (view !== 'idle') html += detailModal();
  else detail = '';
  if (html === lastKey) return;
  lastKey = html;
  if (root.className !== `valo v-${view}`) root.scrollTop = 0;      // 手機是整個 #lol 一起捲，換畫面才回到最上面
  root.className = `valo v-${view}`;
  root.innerHTML = html;
}

function connect() {
  if (!running) return;
  const url = new URL('valo/ws', location.href);
  url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const sock = new WebSocket(url);
  ws = sock;
  sock.onmessage = (ev) => {
    let m;
    try { m = JSON.parse(ev.data); } catch { return; }
    if (m.type === 'state') { delete m.type; state = m; render(); }
  };
  sock.onclose = () => {
    if (ws !== sock || !running) return;
    if (!state) showMsg('連線中斷，重新連線中…');
    reconnectT = setTimeout(connect, 2000);
  };
}
keepAlive(() => (running ? ws : null), connect);

function showMsg(text) {
  if (!root) return;
  lastKey = '';
  root.className = 'valo v-idle';
  root.innerHTML = `<div class="lol-idle"><div class="lol-logo">◆</div><div class="lol-idle-text">${esc(text)}</div></div>`;
}

function onImgError(e) {
  const t = e.target;
  if (t.tagName !== 'IMG') return;
  const ph = t.parentElement, src = t.getAttribute('src');
  t.remove();
  if (ph) { ph.textContent = t.dataset.fb || ''; ph.classList.add('noimg'); ph.dataset.pic = src; }
  picFailed(src, phBack);      // 可能只是 bot 第一次抓圖逾時
}

export function startValo(el) {
  if (running) return;
  running = true;
  root = el;
  root.hidden = false;
  root.addEventListener('error', onImgError, true);
  root.addEventListener('click', onRootClick);
  document.addEventListener('keydown', onKey);
  if (!state) showMsg('連線中…');
  else { lastKey = ''; render(); }
  connect();
}

export function stopValo() {
  if (!running) return;
  running = false;
  clearTimeout(reconnectT);
  const sock = ws; ws = null;
  if (sock) sock.close();
  if (root) {
    root.removeEventListener('error', onImgError, true);
    root.removeEventListener('click', onRootClick);
    document.removeEventListener('keydown', onKey);
    detail = '';
    root.classList.remove('valo');
    root.hidden = true;
  }
}
