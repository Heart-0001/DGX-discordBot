// 🗳️ 開票夜：election_votes.json(scripts/election_votes.py，聯合 API 的多家來源票數)
// 各縣市長候選人票數卡片，來源(東森/華視/中選會…)每 8 秒輪播，點來源可固定；最上面一行是 qwen 局勢摘要(election.json)
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const hm = (ts) => new Date(ts * 1000).toLocaleTimeString('zh-TW', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false, timeZone: 'Asia/Taipei' });
const fmt = (n) => (n || 0).toLocaleString('en-US');
const PARTY = { DPP: '#1fa64a', KMT: '#2f62d8', TPP: '#25b7c0', NPP: '#f5c400' };
const partyColor = (k) => PARTY[k.pc] || ({ 民進黨: PARTY.DPP, 國民黨: PARTY.KMT, 民眾黨: PARTY.TPP, 台灣民眾黨: PARTY.TPP }[k.party]) || '#8a8f9c';
const ROTATE_MS = 8000;

let panel, votes, ai, pinned = '', rotIdx = 0, rotTimer, pollTimer;
let openLink = (url) => window.open(url, '_blank', 'noopener');
export function setElectionLinkOpener(fn) { openLink = fn; }

function build() {
  const fab = document.createElement('button');
  fab.id = 'elec-fab';
  fab.title = '開票夜：各縣市長即時票數';
  fab.innerHTML = '🗳️ 開票';
  document.body.appendChild(fab);
  panel = document.createElement('aside');
  panel.id = 'elec';
  panel.hidden = true;
  panel.innerHTML = `
    <header><b>🗳️ 2026 縣市長開票</b><div id="elec-srcs"></div><span id="elec-upd"></span><button id="elec-close" title="關閉">✕</button></header>
    <div id="elec-ai"></div>
    <div id="elec-grid"></div>
    <footer class="elec-dim">票數來自各電視台 / 中選會(經聯合新聞網彙整)，自動輪播；點上面的來源可固定。正式結果以中選會公告為準。</footer>`;
  document.body.appendChild(panel);
  fab.onclick = () => (panel.hidden ? open() : close());
  $('elec-close').onclick = close;
  $('elec-srcs').onclick = (e) => {
    const b = e.target.closest('button[data-s]');
    if (!b) return;
    pinned = pinned === b.dataset.s ? '' : b.dataset.s;
    render();
  };
}

function open() {
  panel.hidden = false;
  document.documentElement.classList.add('elec-open');
  load();
}
function close() {
  panel.hidden = true;
  document.documentElement.classList.remove('elec-open');
}

// 有票數的來源才輪播；全部都是 0(還沒開票)就照原順序
function activeSources() {
  if (!votes) return [];
  const has = (s) => votes.cities.some((c) => c.cands.some((k) => (k.src[s]?.v || 0) > 0));
  const live = votes.sources.filter(has);
  return live.length ? live : votes.sources;
}
function currentSource() {
  const srcs = activeSources();
  if (pinned && votes?.sources.includes(pinned)) return pinned;
  return srcs[rotIdx % Math.max(1, srcs.length)];
}

async function load() {
  try {
    const r = await fetch(`election_votes.json?t=${Date.now()}`, { cache: 'no-store' });
    if (r.ok) votes = await r.json();
  } catch { /* 下次再試 */ }
  try {
    const r = await fetch(`election.json?t=${Date.now()}`, { cache: 'no-store' });
    if (r.ok) ai = (await r.json()).ai;
  } catch { /* AI 摘要可有可無 */ }
  if (!panel.hidden) render();
}

function render() {
  if (!votes) { $('elec-grid').innerHTML = '<p class="elec-dim">還沒有票數資料…</p>'; return; }
  const src = currentSource();
  $('elec-srcs').innerHTML = votes.sources.map((s) => `<button data-s="${esc(s)}" class="${s === src ? 'on' : ''}${s === pinned ? ' pin' : ''}">${esc(s)}${s === pinned ? ' 📌' : ''}</button>`).join('');
  $('elec-upd').textContent = `更新 ${hm(votes.updated)}`;
  $('elec-ai').innerHTML = ai?.headline ? `🤖 ${esc(ai.headline)}` : '';
  $('elec-grid').innerHTML = votes.cities.map((c) => {
    const cs = c.cands.map((k) => ({ ...k, v: k.src[src]?.v || 0, r: k.src[src]?.r || 0 }));
    const total = cs.reduce((a, k) => a + k.v, 0);
    cs.sort((a, b) => b.v - a.v || a.no - b.no);
    const st = c.station || {};
    const prog = st.total ? `${fmt(st.active)}/${fmt(st.total)} 所` : '';
    return `<div class="elec-city${cs.some((k) => k.won) ? ' done' : ''}">
      <div class="ec-h"><b>${esc(c.city)}</b><small>${prog}</small></div>
      ${cs.map((k, i) => {
        const pct = k.r || (total ? (k.v / total) * 100 : 0);
        return `<div class="ec-c${i === 0 && k.v ? ' lead' : ''}" style="--pc:${partyColor(k)}">
          <div class="ec-n"><span>${esc(k.name)}${k.won ? ' <em>當選</em>' : ''}</span><small>${esc(k.party)}</small></div>
          <div class="ec-v"><b>${fmt(k.v)}</b><small>${pct.toFixed(1)}%</small></div>
          <div class="ec-bar"><i style="width:${Math.min(100, pct)}%"></i></div></div>`;
      }).join('')}</div>`;
  }).join('');
}

export function initElection(autoOpen = false) {
  build();
  load();
  clearInterval(pollTimer);
  pollTimer = setInterval(load, 10000);
  clearInterval(rotTimer);
  rotTimer = setInterval(() => { rotIdx += 1; if (!panel.hidden && !pinned) render(); }, ROTATE_MS);
  if (autoOpen) open();
}
