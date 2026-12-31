// 暮影王庭的牌桌畫面。左：紀錄；中：任務和圓桌；右：自己的身分。
import { act, art, esc, render, ui } from './boards.js';

// 圓桌中間的字放不下太長的名字(中文算 2 格)，縮到 14 格
function nm(g, i) {
  const { name } = g.players[i];
  let w = 0;
  let k = 0;
  for (const c of name) { w += c > '\u02ff' ? 2 : 1; if (w > 14) return `${esc([...name].slice(0, k).join(''))}…`; k += 1; }
  return esc(name);
}

function questsHtml(g) {
  return `<ol class="dk-quests">${g.quests.map((q, i) => {
    const st = q.ok === true ? 'ok' : q.ok === false ? 'bad' : i === g.quest ? 'now' : '';
    return `<li class="${st ? `is-${st}` : ''}"${q.team ? ` title="${q.team.map((x) => nm(g, x)).join('、')}"` : ''}><span>${q.ok === null ? q.size : q.ok ? '☀️' : '🌑'}</span>
      <small>${q.ok === null ? (q.need === 2 ? '2 張失敗才算' : `${q.size} 人`) : `${q.fails} 張失敗`}</small></li>`;
  }).join('')}</ol>
  <div class="dk-rejects" title="連續 5 次否決，暗影獲勝"><span>連續否決</span>${[0, 1, 2, 3, 4].map((i) => `<i class="${i < g.rejects ? 'is-on' : ''}"></i>`).join('')}<b>${g.rejects}/5</b></div>`;
}

const TAG = { evil: ['暗影', 'evil'], good: ['晨曦', 'good'], 'seer?': ['先知？', 'seer'] };

function selectable(g) {
  const p = g.pending;
  if (!p?.mine) return () => false;
  if (p.kind === 'propose') return () => true;
  if (p.targets) return (i) => p.targets.includes(i);
  return () => false;
}

function seatHtml(g, p, i, n) {
  const hide = ui.keepHide;
  const picked = (ui.team || []).includes(p.seat) || ui.target === p.seat;
  const can = selectable(g)(p.seat);
  const last = g.history[g.history.length - 1];
  const vote = last && g.pending?.kind !== 'vote' ? last.votes[p.seat] : null;
  const wait = p.waiting && ['reveal', 'vote', 'quest'].includes(g.pending?.kind);
  const done = !p.waiting && (['reveal', 'vote'].includes(g.pending?.kind) || (g.pending?.kind === 'quest' && p.on_team));
  const face = p.role && !(hide && p.seat === g.me);
  const tag = !hide && p.tag ? TAG[p.tag] : null;
  // 自己在正下方，其他人順時針排在橢圓上
  const a = ((90 + (i * 360) / n) * Math.PI) / 180;
  const pos = `--x:${(50 + 42 * Math.cos(a)).toFixed(2)}%;--y:${(50 + 37.5 * Math.sin(a)).toFixed(2)}%`;
  return `<button class="dk-seat${p.on_team ? ' is-team' : ''}${picked ? ' is-picked' : ''}${can ? ' is-can' : ''}${face && p.evil ? ' is-evil' : ''}" style="${pos}" data-act="seat" data-seat="${p.seat}" data-uid="${esc(p.uid)}" data-k="s${p.seat}"${can ? '' : ' aria-disabled="true"'}>
    <span class="dk-face">${face ? art(`dk_${p.role}`, p.emoji) : art('dk_back', '🎴')}${p.leader ? '<span class="dk-crown" title="隊長">👑</span>' : ''}${p.mirror ? '<span class="dk-mir" title="拿著真言鏡">🪞</span>' : ''}
      ${vote === null ? '' : `<span class="dk-vote ${vote ? 'yes' : 'no'}" title="上次投票">${vote ? '贊' : '反'}</span>`}${wait ? '<span class="dk-st">…</span>' : done ? '<span class="dk-st ok">✓</span>' : ''}${tag ? `<em class="dk-tag ${tag[1]}">${tag[0]}</em>` : ''}</span>
    <b>${esc(p.name)}</b></button>`;
}

function centerHtml(g) {
  const p = g.pending;
  const lead = g.players.find((x) => x.leader);
  const names = g.team.map((i) => nm(g, i)).join('、');
  const btn = (a, text, cls, dis = false, extra = '') => `<button class="bd-btn ${cls}" data-act="${a}" data-k="${a}${extra}"${dis ? ' disabled' : ''} ${extra}>${text}</button>`;
  if (p.kind === 'reveal') return `<h3>確認身分</h3><p>等大家看完自己的角色，還差 ${p.seats.length} 人</p>`;
  if (p.kind === 'propose') {
    if (!p.mine) return `<h3>${esc(lead.name)} 正在選隊伍</h3><p>這次要 ${p.size} 個人，現在可以討論。</p>`;
    const team = ui.team || [];
    const n = team.length;
    return `<h3>你是隊長</h3><p>點頭像選 ${p.size} 個人，可以選自己。</p><div class="dk-slots">${Array.from({ length: p.size }, (_, i) => (i < n ? `<span class="is-on">${nm(g, team[i])}</span>` : `<span>${i + 1}</span>`)).join('')}</div>${btn('propose', `提名這隊（${n}/${p.size}）`, 'bd-pri', n !== p.size)}`;
  }
  if (p.kind === 'vote') {
    const left = `還差 ${p.seats.length} 人`;
    if (!p.mine) return `<h3>投票中</h3><p>${names}</p><p>${p.my_vote === undefined || p.my_vote === null ? '' : `你投了${p.my_vote ? '贊成' : '反對'}，`}${left}</p>`;
    return `<h3>同意這隊出發嗎？</h3><p>${names}</p><div class="dk-choice"><button data-act="vote" data-v="1" data-k="v1">${art('dk_approve', '🔥')}<b>贊成</b></button><button data-act="vote" data-v="" data-k="v0">${art('dk_reject', '💨')}<b>反對</b></button></div>`;
  }
  if (p.kind === 'quest') {
    if (!p.mine) return `<h3>任務進行中</h3><p>${names}</p><p>還差 ${p.seats.length} 人出牌</p>`;
    return `<h3>偷偷出一張牌</h3><div class="dk-choice"><button data-act="quest" data-v="1" data-k="q1">${art('dk_success', '☀️')}<b>成功</b></button>
      <button data-act="quest" data-v="" data-k="q0"${p.can_fail ? '' : ' disabled title="晨曦陣營只能出成功"'}>${art('dk_fail', '🌑')}<b>失敗</b></button></div>`;
  }
  const t = ui.target === undefined ? null : nm(g, ui.target);
  if (p.kind === 'mirror') return p.mine ? `<h3>用真言鏡看誰？</h3><p>點一個人，看他是晨曦還是暗影。</p>${btn('target', t ? `看 ${t}` : '先選一個人', 'bd-pri', !t)}` : `<h3>${nm(g, p.seats[0])} 正在用真言鏡</h3>`;
  return p.mine ? `<h3>誰是先知？</h3><p>猜中就逆轉獲勝，可以先跟同伴討論。</p>${btn('target', t ? `指認 ${t}` : '先選一個人', 'bd-danger', !t)}` : `<h3>刺客正在找先知</h3><p>暗影已經公開，刺客是 ${nm(g, p.seats[0])}。</p>`;
}

function historyHtml(g) {
  if (!g.history.length) return '<p class="bd-note">還沒有投票。</p>';
  return `<div class="dk-hist" data-scroll="hist"><table><thead><tr><th>任務</th>${g.players.map((p) => `<th>${esc(p.name)}</th>`).join('')}<th>結果</th></tr></thead><tbody>${g.history.map((h) => {
    const r = h.ok ? g.quests[h.quest] : null;
    return `<tr><td>${h.quest + 1}</td>${h.votes.map((v, i) => `<td class="${h.team.includes(i) ? 'on' : ''}"><span class="dk-v ${v ? 'yes' : 'no'}">${v ? '贊' : '反'}</span>${h.leader === i ? '👑' : ''}</td>`).join('')}
      <td>${!h.ok ? '否決' : r.ok === null ? '出發' : r.ok ? '☀️ 成功' : `🌑 ${r.fails} 張失敗`}</td></tr>`;
  }).join('')}</tbody></table></div><p class="bd-note">框起來的是那次的隊員，👑 是隊長。</p>`;
}

function roleCard(g) {
  const r = g.my_role;
  if (!r) return '';
  if (ui.keepHide) return '<div class="dk-role"><p>身分已遮住</p><button class="bd-btn" data-act="hide" data-k="hide">顯示身分</button></div>';
  const known = g.players.filter((p) => p.tag);
  return `<div class="dk-role ${r.evil ? 'is-evil' : 'is-good'}">${art(`dk_${r.key}`, r.emoji)}<div><b>${r.name}</b><span>${r.evil ? '暗影陣營' : '晨曦陣營'}</span><p>${esc(r.desc)}</p>
    ${known.length ? `<p class="dk-known">${known.map((p) => `${esc(p.name)}：${TAG[p.tag][0]}`).join('，')}</p>` : ''}</div>
    <button class="bd-btn bd-quiet" data-act="hide" data-k="hide">遮住身分</button></div>`;
}

export const dusk = {
  sub: (g) => `${g.players.length} 人，${g.n_evil} 個暗影`,

  options(v) {
    const row = (k, name, text) => `<label><input type="checkbox" data-opt="${k}"${v.options[k] ? ' checked' : ''}${v.is_host ? '' : ' disabled'}><span><b>${name}</b><small>${text}</small></span></label>`;
    return `<fieldset class="bd-opts"><legend>特殊角色${v.is_host ? '' : '（房主決定）'}</legend>
      ${row('phantom', '🛡️ 守誓者 + 🎭 魅影', '好人多一個情報，壞人假扮先知')}${row('overlord', '👑 暗主', '先知看不到他，7 人以上再開')}
      ${row('lonewolf', '🐺 孤狼', '跟同伴互不相識，7 人以上再開')}${row('mirror', '🪞 真言鏡', '任務後查驗一個人的陣營，7 人以上')}</fieldset>`;
  },

  table(g) {
    const n = g.players.length;
    const start = g.me ?? 0;
    const order = Array.from({ length: n }, (_, i) => g.players[(start + i) % n]);
    return `<div class="dk-wrap">
      <aside class="dk-left"><button class="bd-btn" data-act="history" data-k="history">🗳️ 投票紀錄</button>
        <section class="bd-log"><h4>紀錄</h4><ol data-scroll="log">${g.logs.slice().reverse().map((l) => `<li>${esc(l)}</li>`).join('')}</ol></section></aside>
      <div class="dk-mid"><div class="dk-top">${questsHtml(g)}</div>
        <div class="dk-table" data-n="${n}"><div class="dk-oval"></div>${order.map((p, i) => seatHtml(g, p, i, n)).join('')}<div class="dk-center">${centerHtml(g)}</div></div></div>
      <aside class="dk-side">${roleCard(g)}
        <section class="dk-inplay"><h4>場上角色</h4><ul>${g.deck_roles.map((r) => `<li class="${r.evil ? 'is-evil' : ''}" title="${esc(r.desc)}">${r.emoji} ${r.name}${r.n > 1 ? ` ×${r.n}` : ''}</li>`).join('')}</ul></section></aside></div>`;
  },

  modal(g) {
    if (ui.keepHistory) return `<h3>投票紀錄</h3>${historyHtml(g)}<div class="bd-row"><button class="bd-btn bd-pri" data-act="history">關閉</button></div>`;
    if (g.pending?.kind !== 'reveal' || !g.pending.mine) return '';
    const r = g.my_role;
    if (!ui.show) return `<div class="dk-id"><h3>你的身分</h3><div class="dk-big">${art('dk_back', '🎴')}</div><p>確定旁邊沒有人在看，也沒有在分享畫面。</p><div class="bd-row"><button class="bd-btn bd-pri" data-act="show">翻開</button></div></div>`;
    const known = g.players.filter((p) => p.tag);
    return `<div class="dk-id"><h3>你是${r.name}</h3><div class="dk-big ${r.evil ? 'is-evil' : ''}">${art(`dk_${r.key}`, r.emoji)}</div><p><b>${r.evil ? '🌑 暗影陣營' : '☀️ 晨曦陣營'}</b></p><p>${esc(r.desc)}</p>
      ${known.length ? `<p class="dk-known">${known.map((p) => `${esc(p.name)}：${TAG[p.tag][0]}`).join('，')}</p>` : ''}<div class="bd-row"><button class="bd-btn bd-pri" data-act="ready">記住了</button></div></div>`;
  },

  click(d, g) {
    const p = g.pending;
    switch (d.act) {
      case 'hide': ui.keepHide = !ui.keepHide; render(); break;
      case 'history': ui.keepHistory = !ui.keepHistory; render(); break;
      case 'show': ui.show = true; render(); break;
      case 'ready': act({}); break;
      case 'seat': {
        const i = Number(d.seat);
        if (!selectable(g)(i)) break;
        if (p.kind === 'propose') {
          const t = ui.team || [];
          if (t.includes(i)) ui.team = t.filter((x) => x !== i);
          else if (t.length < p.size) ui.team = [...t, i];
          else ui.team = [...t.slice(1), i];
        } else ui.target = ui.target === i ? undefined : i;
        render();
        break;
      }
      case 'propose': act({ team: ui.team }); break;
      case 'vote': act({ approve: !!d.v }); break;
      case 'quest': act({ success: !!d.v }); break;
      case 'target': act({ target: ui.target }); break;
      default:
    }
  },

  result(g) {
    return `<div class="dk-reveal" style="--n:${g.players.length}">${g.players.map((p) => `<div class="${p.evil ? 'is-evil' : ''}${g.winners.includes(p.seat) ? ' is-win' : ''}" data-uid="${esc(p.uid)}">${art(`dk_${p.role}`, p.emoji)}<b>${esc(p.name)}</b><span>${p.role_name}</span>${g.shot === p.seat ? '<em>🗡️ 被指認</em>' : ''}</div>`).join('')}</div>
      <div class="bd-card dk-log"><h3>投票紀錄</h3>${historyHtml(g)}</div>`;
  },
};
