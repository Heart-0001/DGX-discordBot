// 桌遊「輪到你」的提示：短音效，Android 再加震動(iPhone 的網頁不能震動)。每款共用，boards.js 和 frontier.js 每次收到狀態就呼叫 turn()。
// 什麼時候響：剛輪到我，而且我不在那款的畫面上、或已經 4 秒沒碰畫面(自己剛出完牌馬上又輪回來就不吵)；剩 10 秒又沒在碰畫面再提醒一次。
const KEY = 'turn-alert';
const LOOKING = 4000, HURRY = 10_000;
let on = true;
try { on = localStorage.getItem(KEY) !== '0'; } catch { /* 被擋就只記到關掉 Activity */ }

let ac = null;
let touched = 0;                // 上次碰畫面的時間
let rest = 0;
const games = new Map();        // 遊戲 → { end: 什麼時候超時, warned: 催過了 }；不是輪到我就是 null

// 瀏覽器規定點過畫面才能出聲：第一次點的時候先開好。沒在響就 suspend，手機才不會一直佔著喇叭
function wake() {
  const C = window.AudioContext || window.webkitAudioContext;
  if (!on || !C || (ac && ac.state !== 'interrupted')) return;      // interrupted：iPhone 接電話、切 App 之後
  try {
    if (navigator.audioSession) navigator.audioSession.type = 'ambient';      // iPhone：跟語音、音樂一起播，不要搶
    ac ||= new C();
    ac.resume().then(sleep, () => {});
  } catch { ac = null; }
}
function sleep() {
  clearTimeout(rest);
  rest = setTimeout(() => ac?.suspend().catch(() => {}), 1200);
}

/** 一個音：[頻率, 幾秒後, 多長] */
function play(notes, vol) {
  if (!ac) return;
  clearTimeout(rest);
  ac.resume().then(() => {
    const t0 = ac.currentTime + 0.02;
    for (const [freq, after, len] of notes) {
      for (const [k, v] of [[1, vol], [2, vol / 5]]) {      // 基音加一點泛音，像木琴
        const o = ac.createOscillator(), g = ac.createGain(), t = t0 + after;
        o.frequency.value = freq * k;
        g.gain.setValueAtTime(0.0001, t);
        g.gain.exponentialRampToValueAtTime(v, t + 0.01);
        g.gain.exponentialRampToValueAtTime(0.0001, t + len);
        o.connect(g).connect(ac.destination);
        o.start(t);
        o.stop(t + len + 0.02);
      }
    }
    sleep();
  }).catch(() => {});
}
function ring(hurry = false) {
  if (!on) return;
  if (hurry) play([[988, 0, 0.13], [988, 0.17, 0.13], [988, 0.34, 0.2]], 0.16);
  else play([[784, 0, 0.35], [1046.5, 0.15, 0.55]], 0.16);
  try { navigator.vibrate?.(hurry ? [70, 60, 70, 60, 70] : [90, 70, 90]); } catch { /* 沒有震動就算了 */ }
}

/** 收到新狀態。mine = 正在等我；left = 剩幾秒；shown = 我正看著這款 */
export function turn(game, { mine, left = Infinity, shown }) {
  const first = !games.has(game), was = games.get(game), now = performance.now();
  if (!mine) { games.set(game, null); return; }
  if (was) { was.end = now + left * 1000; return; }
  games.set(game, { end: now + left * 1000, warned: left < 20 });      // 時間本來就短的不用催
  if (!first && (!shown || document.hidden || now - touched > LOOKING)) ring();
}
setInterval(() => {
  const now = performance.now();
  for (const g of games.values()) {
    if (!g || g.warned || g.end - now > HURRY) continue;
    g.warned = true;
    if (now - touched > LOOKING) ring(true);
  }
}, 1000);

const text = () => `輪到我時${on ? '提醒' : '不提醒'}`;
/** 開關按鈕；long = 旁邊寫字(選單用) */
export const bellHtml = (cls = '', long = false) => `<button class="turn-bell ${cls}" type="button" aria-pressed="${on}" title="${text()}" aria-label="輪到我時提醒"><i aria-hidden="true">${on ? '🔔' : '🔕'}</i>${long ? `<span>${text()}</span>` : ''}</button>`;
document.addEventListener('click', (ev) => {
  if (!ev.target.closest?.('.turn-bell')) return;
  ev.stopPropagation();
  on = !on;
  try { localStorage.setItem(KEY, on ? '1' : '0'); } catch { /* 同上 */ }
  for (const b of document.querySelectorAll('.turn-bell')) {
    b.setAttribute('aria-pressed', on);
    b.title = text();
    b.querySelector('i').textContent = on ? '🔔' : '🔕';
    if (b.querySelector('span')) b.querySelector('span').textContent = text();
  }
  wake();
  ring();      // 打開時響一次讓人知道是什麼聲音；關掉時 on 是 false，不會響
}, true);
for (const e of ['pointerdown', 'pointermove', 'wheel', 'keydown']) window.addEventListener(e, () => { touched = performance.now(); }, { capture: true, passive: true });
for (const e of ['pointerup', 'click', 'keydown']) window.addEventListener(e, wake, true);
