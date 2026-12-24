// 同一款遊戲同時好幾桌：現在看哪一桌、自己坐哪一桌、房間列表的畫面。boards.js 和 frontier.js 共用；後端在 games/rooms.py。
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

/** 一款遊戲一個。at = 正在看第幾桌(0 = 房間列表，'auto' = 自己坐的那桌，沒坐就看列表)；view = 畫面上的內容；seat = 自己那一桌最新的狀態 */
export function tracker() {
  const T = { at: 'auto', view: null, seat: null };
  /** 收到一份狀態。mine = 是我剛剛要求的(換桌、加入、離開)，一定換過去；不然只有同一桌才換畫面，別桌的只更新列表 */
  T.take = (v, mine = false) => {
    if (v.room && v.room === v.my_room) T.seat = v;
    else if (T.seat && T.seat.room !== v.my_room) T.seat = null;
    const gone = T.at > 0 && !v.rooms.some((r) => r.no === T.at);
    if (mine || !T.view || T.at === 'auto' || T.at === v.room || gone) { T.at = v.room; T.view = v; } else T.view = { ...T.view, rooms: v.rooms, my_room: v.my_room, now: v.now };
  };
  return T;
}

/** 選單上的一行字 */
export function brief(rooms) {
  const n = rooms.reduce((a, r) => a + r.n, 0);
  return { status: !rooms.length ? 'none' : rooms.every((r) => r.status === 'playing') ? 'playing' : 'lobby', n, rooms: rooms.length };
}
export const briefText = (r) => (!r || r.status === 'none' ? '' : r.rooms > 1 ? `${r.rooms} 桌，${r.n} 人` : `${r.status === 'playing' ? '進行中' : '等人中'}，${r.n} 人`);

export const hostOf = (v) => v.members.find((m) => m.uid === v.host)?.name || '';

/** 房間列表。btn、pri = 這款遊戲按鈕的 class */
export function listHtml(v, btn, pri) {
  const mine = v.rooms.find((r) => r.no === v.my_room), locked = mine?.status === 'playing';
  const row = (r) => {
    const me = r === mine, play = r.status === 'playing', full = r.n >= r.max;
    const join = !me && !play && !locked && (!full || r.bots);
    const who = [r.names.map(esc).join('、'), r.bots ? `電腦 ${r.bots} 個` : ''].filter(Boolean).join('，');
    return `<li class="rm-row${me ? ' is-mine' : ''}"><button class="rm-look" data-room="${r.no}" data-k="room${r.no}"><b><span>${esc(r.host)}</span> 的房間</b><small>${who}</small></button>
      <em class="${play ? 'is-on' : ''}">${play ? '進行中' : full ? '坐滿了' : '等人中'}<i>${r.n}/${r.max}</i></em>
      ${me ? `<button class="${btn} ${pri}" data-room="${r.no}">回去</button>` : join ? `<button class="${btn} ${pri}" data-room-join="${r.no}">加入</button>` : `<button class="${btn}" data-room="${r.no}">${play ? '觀戰' : '看看'}</button>`}</li>`;
  };
  const note = locked ? '你那一桌還在打，打完才能換桌。' : mine ? '加入別間或開新的，就會離開現在這間。' : v.rooms.length ? '' : '還沒有人開房間。你開一間，其他人就能加入。';
  return `<div class="rm-box">${note ? `<p>${note}</p>` : ''}
    <button class="${btn} ${v.rooms.length ? '' : pri} rm-new" data-room-new${locked ? ' disabled' : ''}>＋ 開新房間</button>
    ${v.rooms.length ? `<ul class="rm-list" data-scroll="rooms">${v.rooms.map(row).join('')}</ul>` : ''}</div>`;
}

/** 看著別桌或列表時，標題列上回自己那桌的按鈕 */
export function homeButton(el, T, myTurn) {
  const show = !!T.view?.my_room && T.view.my_room !== T.view.room && (T.view.room > 0 || myTurn);
  el.hidden = !show;
  if (show) el.dataset.room = T.view.my_room;
  el.textContent = myTurn ? '輪到你了' : '回我那桌';
  el.classList.toggle('is-turn', myTurn);
}
