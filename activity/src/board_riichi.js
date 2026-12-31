// 日本麻將的牌桌。規則全在後端(games/riichi.py)：pending.opts = 現在能做什麼，hints = 聽牌提示。
// 四家的牌河和副露都用同一套排法，外層轉 0 / 90 / 180 / 270 度；自己在下面，下家在右邊。
import { act, esc, render, signed, timeBar, ui } from './boards.js';
import { seg } from './board_duel.js';
import { KINDS, TILE_SPRITE, isRed, tile, tileFace, tileName } from './mahjong_tiles.js';

const PREFS = [['win', '自動和牌', '自動和'], ['nocall', '不鳴牌', '不鳴牌'], ['cut', '摸切', '摸切'], ['north', '自動拔北', '自動 拔北']];
const touch = () => matchMedia('(hover: none)').matches;
const three = (g) => g.players.length === 3;
/** 從 me 看過去 seat 坐哪：0 自己、1 下家(右)、2 對家、3 上家(左)。三人沒有對家 */
const side = (g, seat, me) => { const n = g.players.length, d = (seat - me + n) % n; return n === 3 && d === 2 ? 3 : d; };
const pos = (g, seat) => side(g, seat, g.me ?? 0);
const reds = (g) => g.options.red;
const pts = (n) => (n < 0 ? `−${-n}` : n);
const T = (g, t, cls = '') => tile(t, cls, reds(g));
const K = (k, cls = '') => tile(4 * k + 3, cls);

// ── 牌河、副露 ──
function riverHtml(g, p) {
  // 橫放的是立直宣言牌；被鳴走就換下一張還在的
  const from = p.river.findIndex((x) => x.riichi), turned = from < 0 ? -1 : p.river.findIndex((x, i) => i >= from && !x.called);
  const list = p.river.map((x, i) => ({ ...x, side: i === turned }));
  const rows = [list.slice(0, 6), list.slice(6, 12), list.slice(12)];
  const at = g.last?.seat === p.seat && g.last.tile === p.river.at(-1)?.t ? p.river.length - 1 : -1;     // 加槓的那張不在牌河
  return `<div class="mj-river">${rows.map((r, n) => `<div>${r.map((x, i) => T(g, x.t, `${x.side ? 'is-side ' : ''}${x.called ? 'is-gone ' : ''}${x.cut ? 'is-cut ' : ''}${n * 6 + i === at && !x.called ? 'is-last' : ''}`)).join('')}</div>`).join('')}</div>`;
}
/** 橫放的那張表示跟誰拿的：左 = 上家、中 = 對家、右 = 下家 */
function meldHtml(g, m, seat) {
  if (m.type === 'ankan') return `<span class="mj-meld">${m.tiles.map((t, i) => (i % 3 ? T(g, isRed(m.tiles[0], reds(g)) && i === 1 ? m.tiles[0] : m.tiles[i]) : T(g, null))).join('')}</span>`;
  const rest = m.tiles.filter((t) => t !== m.called && t !== m.added);
  const laid = T(g, m.called, 'is-side');
  const got = m.type === 'kakan' ? `<span class="mj-stack">${T(g, m.added, 'is-side')}${laid}</span>` : laid;
  const list = rest.map((t) => T(g, t));
  list.splice([0, rest.length, 1, 0][side(g, m.from, seat)], 0, got);
  return `<span class="mj-meld">${list.join('')}</span>`;
}
const melds = (g, p) => (p.melds.length || p.north.length ? `<span class="mj-melds">${p.melds.map((m) => meldHtml(g, m, p.seat)).join('')}${p.north.length ? `<span class="mj-meld is-north">${p.north.map((t) => T(g, t)).join('')}</span>` : ''}</span>` : '');

function sideHtml(g, p) {
  const at = pos(g, p.seat);
  const hand = p.hand ? p.hand.map((t) => T(g, t)).join('') : tile(null).repeat(p.n);
  return `<div class="mj-side" data-pos="${at}">${riverHtml(g, p)}
    <b class="mj-wind${p.active ? ' is-active' : ''}${p.wind === '東' ? ' is-dealer' : ''}">${p.wind}</b>${p.riichi ? '<i class="mj-rod" title="立直"></i>' : ''}
    ${at || g.me === null ? `<div class="mj-strip"><span class="mj-backs">${hand}</span>${melds(g, p)}</div>` : ''}</div>`;
}
function plateHtml(g, p) {
  return `<div class="mj-plate${p.active ? ' is-active' : ''}" data-pos="${pos(g, p.seat)}" data-uid="${esc(p.uid)}"><b>${p.bot ? '<span class="mj-bot">🤖 </span>' : ''}${esc(p.name)}</b>
    <span><i>${p.wind}</i><strong>${pts(p.score)}</strong>${p.north.length ? `<small>北 ${p.north.length}</small>` : ''}${p.riichi ? '<em>立直</em>' : ''}</span></div>`;
}
const midHtml = (g) => `<div class="mj-mid"><b>${g.title.split(' ')[0]}</b>${g.honba ? `<span>${g.honba} 本場</span>` : ''}<span>剩 <strong>${g.left}</strong> 張</span>${g.sticks ? `<span class="mj-sticks"><i class="mj-rod"></i>× ${g.sticks}</span>` : ''}</div>`;

/** 喊牌的泡泡：每次重畫都接著播，不會重來 */
let said = { id: '', at: 0 };
function sayHtml(g) {
  const s = g.say, id = s && `${g.deals}:${s.seq}`;
  if (!s) return '';
  if (said.id !== id) said = { id, at: said.id ? performance.now() : -9999 };
  const ago = performance.now() - said.at;
  return ago > 1500 ? '' : `<b class="mj-say" data-pos="${pos(g, s.seat)}" data-w="${s.text}" style="animation-delay:${-Math.round(ago)}ms">${s.text}</b>`;
}

// ── 自己 ──
const waitsHtml = (g, w, furiten) => `${w.map((x) => `<span class="mj-w${x.left ? '' : ' is-none'}">${K(x.k)}<small>${x.left} 張${x.ok ? '' : '<i>無役</i>'}</small></span>`).join('')}${furiten ? '<em title="自己打過要聽的牌，只能自摸">振聽</em>' : ''}`;
function tipHtml(g) {
  const h = g.hints;
  if (!h) return '';
  const k = ui.sel !== undefined ? ui.sel >> 2 : ui.over;
  const cut = h.cuts[k];
  if (cut) return `<p class="mj-tip${cut.waits.length > 6 ? ' is-many' : ''}"><b>打${KINDS[k]}，聽</b>${waitsHtml(g, cut.waits, cut.furiten)}</p>`;
  if (h.waits.length) return `<p class="mj-tip${h.waits.length > 6 ? ' is-many' : ''}"><b>聽</b>${waitsHtml(g, h.waits, h.furiten)}</p>`;
  return ui.sel !== undefined ? '<p class="mj-tip"><b>再點一次打出去</b></p>' : '';
}
function buttons(g) {
  const o = g.pending?.opts;
  if (!o || g.pending.kind === 'end') return '';
  const b = (cls, data, text, list = []) => `<button class="mj-do ${cls}" data-act="do" ${data} data-k="${data.replace(/"/g, '')}">${text}${list.length ? `<span>${list.map((t) => T(g, t)).join('')}</span>` : ''}</button>`;
  const out = [];
  if (g.pending.kind === 'call') {
    if (o.ron) out.push(b('is-win', 'data-do="ron"', '榮和'));
    for (const x of o.chi || []) out.push(b('', `data-do="chi" data-tiles="${x}"`, '吃', x));
    for (const x of o.pon || []) out.push(b('', `data-do="pon" data-tiles="${x}"`, '碰', x));
    if (o.kan) out.push(b('', 'data-do="kan"', '槓'));
    out.push(b('is-pass', 'data-do="pass"', '不要'));
  } else {
    if (o.tsumo) out.push(b('is-win', 'data-do="tsumo"', '自摸'));
    if (o.north) out.push(b('is-north', 'data-do="north"', '拔北', [4 * 30 + 3]));
    if (o.riichi.length) out.push(ui.riichi ? '<button class="mj-do is-pass" data-act="riichi" data-k="riichi">取消立直</button>' : '<button class="mj-do is-riichi" data-act="riichi" data-k="riichi">立直</button>');
    for (const x of o.kans) out.push(b('', `data-do="kan" data-kan="${x.k}"`, '槓', [4 * x.k + 3]));
    if (o.nine) out.push(b('', 'data-do="nine"', '九種九牌流局'));
  }
  return out.join('');
}
const riichiMode = (g) => ui.riichi && g.pending?.opts?.riichi?.length;
const canCut = (g) => new Set(g.pending?.mine && g.pending.kind === 'turn' ? (riichiMode(g) ? g.pending.opts.riichi : g.pending.opts.discards) : []);

function handHtml(g, p) {
  const ok = canCut(g), mine = ok.size > 0;
  const list = p.hand.filter((t) => t !== g.drawn);
  if (g.drawn !== null) list.push(g.drawn);
  const one = (t) => {
    const cls = `${mine && !ok.has(t) ? 'is-off ' : ''}${ui.sel === t ? 'is-sel ' : ''}${t === g.drawn ? 'is-new ' : ''}${mine && g.hints?.cuts[t >> 2] ? 'is-ten ' : ''}`;
    return `<button class="mj ${cls}" data-act="tile" data-t="${t}" data-kd="${t >> 2}" data-k="t${t}" aria-label="${tileName(t, reds(g))}"${ok.has(t) ? '' : ' aria-disabled="true"'}>${tileFace(t, reds(g))}</button>`;
  };
  return `<div class="mj-hand" data-n="${list.length}"><span class="mj-mine">${list.map(one).join('')}</span>${melds(g, p)}</div>`;
}
function mineHtml(g, v) {
  if (g.me === null) return '';
  const p = g.players[g.me];
  return `<div class="mj-me${g.pending?.mine ? ' is-active' : ''}">${timeBar(v)}${handHtml(g, p)}</div>`;
}
const prefsHtml = (g) => (g.prefs ? `<div class="mj-prefs" role="group" aria-label="自動">${PREFS.filter(([k]) => k !== 'north' || three(g)).map(([k, name, short]) => `<button data-act="pref" data-any data-p="${k}" data-k="p${k}" aria-pressed="${g.prefs[k]}" title="${name}">${short}</button>`).join('')}</div>` : '');
const doraHtml = (g) => `<div class="mj-dora" title="寶牌指示牌：寶牌是它的下一張"><small>寶牌指示</small><span>${[0, 1, 2, 3, 4].map((i) => T(g, g.dora[i] ?? null)).join('')}</span></div>`;

// ── 一局的結果 ──
function winHtml(g, w) {
  const p = g.players[w.seat], r = g.result;
  const how = r.from === null ? '自摸' : `榮和，${esc(g.players[r.from].name)} 放銃`;
  const size = w.yakuman ? '' : `<span>${w.han} 翻${w.fu ? ` ${w.fu} 符` : ''}</span>`;
  return `<section class="mj-win"><h3>${esc(p.name)} <small>${how}</small></h3>
    <div class="mj-shown"><span class="mj-mine">${w.hand.map((t) => T(g, t)).join('')}${T(g, w.tile, 'is-new is-hit')}</span>${melds(g, { ...p, melds: w.melds, north: w.north })}</div>
    <ul class="mj-yaku">${w.yaku.map(([t, n]) => `<li><b>${t}</b><span>${w.yakuman ? (n > 1 ? `${n} 倍役滿` : '役滿') : `${n} 翻`}</span></li>`).join('')}</ul>
    <p class="mj-sum">${size}${w.limit ? `<em>${w.limit}</em>` : ''}<strong>${w.gain}</strong> 點${w.pao.length ? `<small>${w.pao.map((s) => esc(g.players[s].name)).join('、')} 包牌</small>` : ''}</p></section>`;
}
function endHtml(g) {
  const r = g.result, p = g.pending;
  const head = r.type === 'win' ? r.wins.map((w) => winHtml(g, w)).join('')
    : `<h3>${r.name}</h3>${r.tenpai.length ? `<div class="mj-tens">${r.tenpai.map((s) => `<div><b>${esc(g.players[s].name)} ${r.type === 'draw' ? '聽牌' : ''}</b><div class="mj-shown"><span class="mj-mine">${g.players[s].hand.map((t) => T(g, t)).join('')}</span>${melds(g, g.players[s])}</div></div>`).join('')}</div>` : r.type === 'draw' ? '<p>沒有人聽牌。</p>' : ''}`;
  const all = r.nagashi?.length ? `<p class="mj-nag"><b>${r.nagashi.map((s) => esc(g.players[s].name)).join('、')}</b> 打的牌全是一、九、字牌</p>` : '';
  const dora = r.type === 'win' ? `<div class="mj-doras"><span>寶牌指示 ${r.dora.map((t) => T(g, t)).join('')}</span>${r.ura.length ? `<span>裡寶牌指示 ${r.ura.map((t) => T(g, t)).join('')}</span>` : ''}</div>` : '';
  const wait = p.seats.map((s) => esc(g.players[s].name)).join('、');
  return `<div class="mj-end"><p class="mj-ttl">${r.title}</p>${head}${all}${dora}
    <ol class="mj-pts" data-n="${g.players.length}">${g.players.map((x, i) => `<li${r.delta[i] > 0 ? ' class="is-up"' : r.delta[i] < 0 ? ' class="is-down"' : ''}><b>${esc(x.name)}</b><span>${pts(x.score)}</span><strong>${r.delta[i] ? signed(r.delta[i]) : ''}</strong></li>`).join('')}</ol>
    ${p.mine ? `<button class="bd-btn bd-pri" data-act="ready" data-k="ready">${r.last ? '看總結' : '下一局'}</button>` : `<p class="bd-note">等 ${wait}</p>`}</div>`;
}

// 滑過一張牌：桌上一樣的牌都亮起來，順便看打了會聽什麼
function hover(panel, g, k) {
  if (ui.over === k) return;
  ui.over = k;
  for (const el of panel.querySelectorAll('.mj-wrap .mj.is-same')) el.classList.remove('is-same');
  if (k !== undefined) for (const el of panel.querySelectorAll(`.mj-wrap [data-kd="${k}"]`)) el.classList.add('is-same');
  const box = panel.querySelector('.mj-tips');
  if (box) box.innerHTML = tipHtml(g);
}

// ── 役滿的特效：蓋滿整個畫面，點一下跳過 ──
let ended;                                                 // 上次看到的結果；undefined = 剛打開，不補播
function yakumanFx(panel, g) {
  const r = g.pending?.kind === 'end' && g.result, id = r ? `${g.deals}:${r.title}` : '';
  const fresh = ended === '' && id;
  ended = id;
  if (!id) panel.querySelector('.mj-fx')?.remove();
  const w = fresh && r.type === 'win' && r.wins.filter((x) => x.yakuman || x.limit === '累計役滿').sort((a, b) => b.gain - a.gain)[0];
  if (!w) return;
  const lines = w.yakuman ? w.yaku.map(([t]) => t) : ['累計役滿'], tiles = [...w.hand, ...w.melds.flatMap((m) => m.tiles), w.tile];
  const box = document.createElement('div');
  box.className = 'mj-fx';
  box.dataset.lines = Math.min(lines.length, 4);
  box.innerHTML = `<i class="mj-rays"></i><div class="mj-fx-in"><b class="mj-fx-who">${esc(g.players[w.seat].name)}</b>
    <div class="mj-fx-tiles">${tiles.map((t, i) => T(g, t, i === tiles.length - 1 ? 'is-hit' : '').replace('<i ', `<i style="animation-delay:${i * 45}ms" `)).join('')}</div>
    <div class="mj-fx-name">${lines.map((t, i) => `<strong style="--n:${t.length};animation-delay:${900 + i * 420}ms">${t}</strong>`).join('')}</div>
    <p style="animation-delay:${1300 + lines.length * 420}ms">${w.yakuman ? w.limit : '13 翻以上'}<em>${w.gain}</em>點</p></div>`;
  const bye = () => box.remove();
  box.addEventListener('click', (ev) => { ev.stopPropagation(); bye(); });
  box.addEventListener('animationend', (ev) => { if (ev.target === box) bye(); });
  box.style.animationDelay = `${3300 + lines.length * 420}ms`;
  panel.querySelector('.mj-fx')?.remove();
  panel.append(box);
}

let drop = '';                                             // 動畫演過的那張
export const riichi = {
  opened() { ended = undefined; said = { id: '', at: 0 }; drop = ''; },      // 換桌：動畫重新算
  sub: (g) => (g.phase === 'gameover' ? '' : `${g.title}　${g.pending?.kind === 'end' ? '看結果' : g.pending?.mine ? (g.pending.kind === 'turn' ? '輪到你打牌' : '要不要這張？') : g.players.find((p) => p.active) ? `輪到 ${g.players.find((p) => p.active).name}` : '等大家決定'}`),

  options(v) {
    const n = v.members.length;
    return `<p class="mj-mode"><b>${n === 3 ? '現在開始是三人麻將' : n === 4 ? '現在開始是四人麻將' : '三個人或四個人都能開'}</b><small>${n === 3 ? '沒有二萬到八萬，不能吃，北可以拔。再加一個人就是四人' : n === 4 ? '少一個人就是三人' : '人不夠就加電腦'}</small></p><div class="bd-opts du-opts"><div><b>長度</b>${seg(v, 'length', [['east', '東風（短）'], ['south', '半莊（長）']])}</div>
      <div><b>時間</b>${seg(v, 'clock', [['fast', '5+10 秒'], ['normal', '8+20 秒'], ['slow', '60 秒']])}</div>
      <label><input type="checkbox" data-opt="red"${v.options.red ? ' checked' : ''}${v.is_host ? '' : ' disabled'}><span><b>紅五</b><small>紅色的五，每張多一翻</small></span></label></div>`;
  },

  init(panel, now) {
    document.body.insertAdjacentHTML('beforeend', TILE_SPRITE);
    const over = (ev) => {
      const g = now();
      if (g?.key !== 'riichi' || ev.pointerType !== 'mouse') return;
      const k = ev.target.closest('.mj-wrap [data-kd]')?.dataset.kd;
      hover(panel, g, k === undefined ? undefined : Number(k));
    };
    panel.addEventListener('pointerover', over);
    panel.addEventListener('pointerleave', over);
  },

  table(g, v) {
    const say = sayHtml(g);
    return `<div class="mj-wrap" data-n="${g.players.length}"${g.me === null ? ' data-watch' : ''}><div class="mj-table">${g.players.map((p) => sideHtml(g, p)).join('')}${midHtml(g)}${say}</div>
      ${g.players.map((p) => plateHtml(g, p)).join('')}${doraHtml(g)}<div class="mj-tips">${tipHtml(g)}</div>${prefsHtml(g)}
      <div class="mj-go">${buttons(g)}</div>${mineHtml(g, v)}</div>`;
  },

  modal: (g) => (g.pending?.kind === 'end' ? endHtml(g) : ''),

  after(panel, g) {
    yakumanFx(panel, g);
    if (ui.over !== undefined) { const k = ui.over; ui.over = undefined; hover(panel, g, k); }
    const el = panel.querySelector('.mj-river .is-last');
    const id = el ? `${g.deals}:${g.last.seat}:${g.last.tile}` : '';
    if (el && id !== drop && drop && el.offsetWidth && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      el.animate([{ transform: 'translateY(60%) scale(1.25)', opacity: 0.2 }, { transform: 'none', opacity: 1 }], { duration: 160, easing: 'ease-out' });
    }
    if (id) drop = id;
  },

  click(d, g) {
    switch (d.act) {
      case 'tile': {
        const t = Number(d.t);
        if (!canCut(g).has(t)) { if (touch()) { ui.sel = ui.sel === t ? undefined : t; render(); } break; }
        if (touch() && ui.sel !== t) { ui.sel = t; render(); break; }       // 手機：第一下選起來，再點一次才打
        act({ do: riichiMode(g) ? 'riichi' : 'discard', tile: t });
        break;
      }
      case 'riichi': ui.riichi = !ui.riichi; delete ui.sel; render(); break;
      case 'do': act({ do: d.do, ...(d.tiles ? { tiles: d.tiles.split(',').map(Number) } : {}), ...(d.kan ? { k: Number(d.kan) } : {}) }); break;
      case 'ready': act({ do: 'ready' }); break;
      case 'pref': act({ action: 'pref', name: d.p, on: !g.prefs[d.p] }, { rush: true }); break;
      default:
    }
  },

  result(g, v) {
    const total = (seat) => v.members.find((m) => m.uid === g.players[seat].uid)?.total;
    return `<ol class="cd-result mj-final">${g.final.map((x, i) => `<li class="${i ? '' : 'is-win'}" data-uid="${esc(g.players[x.seat].uid)}"><b class="mj-place">${i + 1}</b><div class="cd-who"><b>${esc(g.players[x.seat].name)}</b><small>${pts(x.score)} 點</small></div>
      <div class="cd-pts"><strong>${signed(x.points)}</strong><small>累計 ${signed(total(x.seat) ?? 0)}</small></div></li>`).join('')}</ol>`;
  },
};
