// 西洋棋盤上的標記：右鍵點一下標格子、右鍵拖曳畫箭頭，按鍵和顏色照 chess.com。只存在自己的畫面，盤面換一步就清掉。
// 出處：support.chess.com「Draw arrows and highlight squares」，查證過程在 tools/chess_marks/AGY_RESEARCH.md。
const INK = { red: '#f0503c', yellow: '#ffaa00', green: '#7fbf2e', blue: '#35a8ee' };
// 什麼都不按時，格子是紅的、箭頭是黃的；Ctrl 剛好對調
const colorOf = (ev, arrow) => (ev.ctrlKey ? (arrow ? 'red' : 'yellow') : ev.shiftKey ? 'green' : ev.altKey ? 'blue' : arrow ? 'yellow' : 'red');

const squares = new Map();                               // 格子 → 顏色
const arrows = new Map();                                // '起點-終點' → 顏色
let ply = null;                                          // 這些標記是畫在第幾步的盤面上
let pen = null;                                          // 正在畫：{ from, to, ev }

const hasMarks = () => squares.size + arrows.size > 0;
export function clearMarks() {
  squares.clear();
  arrows.clear();
  pen = null;                                            // 畫到一半的也不算
}
/** 畫棋盤前叫一次：換了盤面就清掉 */
export function syncMarks(n) {
  if (n !== ply) clearMarks();
  ply = n;
}
export const markClass = (i) => (squares.has(i) ? ` is-hl is-hl-${squares.get(i)}` : '');

const toggle = (map, key, color) => { if (map.get(key) === color) map.delete(key); else map.set(key, color); };

const TAIL = 0.36;                                       // 箭尾離起點格中心多遠
const HEAD = 0.38;                                       // 箭頭長
const WING = 0.27;                                       // 箭頭半寬
const BODY = 0.105;                                      // 箭身半寬
function arrowPath(from, to, flip) {
  const at = (i) => (flip ? [7.5 - (i % 8), 7.5 - (i >> 3)] : [(i % 8) + 0.5, (i >> 3) + 0.5]);
  const [x, y] = at(from);
  const [dx, dy] = [at(to)[0] - x, at(to)[1] - y];
  const [ax, ay] = [Math.abs(dx), Math.abs(dy)];
  let u;                                                 // 前進方向、轉彎方向
  let v;
  let pts;
  if (ax * ay === 2) {                                   // 馬步：先走兩格再轉一格
    u = ax === 2 ? [dx / 2, 0] : [0, dy / 2];
    v = ax === 2 ? [0, dy] : [dx, 0];
    pts = [[TAIL, -BODY], [2 + BODY, -BODY], [2 + BODY, 1 - HEAD], [2 + WING, 1 - HEAD], [2, 1], [2 - WING, 1 - HEAD], [2 - BODY, 1 - HEAD], [2 - BODY, BODY], [TAIL, BODY]];
  } else {
    const len = Math.hypot(dx, dy);
    u = [dx / len, dy / len];
    v = [-u[1], u[0]];
    pts = [[TAIL, -BODY], [len - HEAD, -BODY], [len - HEAD, -WING], [len, 0], [len - HEAD, WING], [len - HEAD, BODY], [TAIL, BODY]];
  }
  return `M${pts.map(([p, q]) => `${(x + p * u[0] + q * v[0]).toFixed(3)} ${(y + p * u[1] + q * v[1]).toFixed(3)}`).join('L')}Z`;
}
function arrowsInner(flip) {
  const list = [...arrows].map(([k, color]) => [...k.split('-').map(Number), color]);
  if (pen && pen.to != null && pen.to !== pen.from) list.push([pen.from, pen.to, colorOf(pen.ev, true)]);
  return [...extra, ...list].map(([f, t, color]) => `<path d="${arrowPath(f, t, flip)}" fill="${INK[color] || color}"/>`).join('');
}
let extra = [];                                          // 教練畫的箭頭，左鍵清不掉
export const arrowsHtml = (flip, more = []) => `<svg class="du-arrows" viewBox="0 0 8 8" aria-hidden="true">${arrowsInner(flip, extra = more)}</svg>`;

/** isFlipped() = 現在棋盤有沒有翻過來 */
export function initMarks(panel, isFlipped) {
  const cellAt = (ev) => {
    const el = document.elementFromPoint(ev.clientX, ev.clientY)?.closest('.du-chess .du-cell');
    return el ? Number(el.dataset.sq) : null;
  };
  const paint = () => {                                  // 只改標記，不重畫整盤
    for (const el of panel.querySelectorAll('.du-chess .du-cell')) {
      const color = squares.get(Number(el.dataset.sq));
      el.classList.toggle('is-hl', !!color);
      for (const c of Object.keys(INK)) el.classList.toggle(`is-hl-${c}`, c === color);
    }
    const svg = panel.querySelector('.du-arrows');
    if (svg) svg.innerHTML = arrowsInner(isFlipped());
  };
  // 用 mouse 事件：一個鍵還按著時再按另一個鍵，不會有新的 pointerdown
  panel.addEventListener('mousedown', (ev) => {
    if (ev.button === 0) {                               // 左鍵點棋盤：全部清掉
      wiped = (hasMarks() || !!pen) && !!ev.target.closest('.du-chess .du-grid');
      if (wiped) { clearMarks(); paint(); }
    }
    if (ev.button !== 2) return;
    const from = ev.target.closest('.du-chess .du-cell');
    if (!from) return;
    ev.preventDefault();                                 // 不要把焦點框留在格子上
    pen = { from: Number(from.dataset.sq), to: null, ev };
  });
  window.addEventListener('mousemove', (ev) => {
    if (!pen) return;
    const to = ev.buttons & 2 ? cellAt(ev) : null;
    if (!(ev.buttons & 2)) pen = null;                   // 在視窗外放開了
    else if (to === pen.to) return;
    else pen.to = to;
    paint();
  });
  window.addEventListener('mouseup', (ev) => {
    if (!pen || ev.button !== 2) return;
    const { from, ev: down } = pen;
    drewAt = ev.timeStamp;
    const to = cellAt(ev);
    pen = null;
    if (to === from) toggle(squares, from, colorOf(down, false));
    else if (to != null) toggle(arrows, `${from}-${to}`, colorOf(down, true));
    paint();
  });
  // 選單在放開右鍵時才跳：拖到棋盤外放開的那一次也要擋
  window.addEventListener('contextmenu', (ev) => { if (pen || ev.timeStamp - drewAt < 300 || ev.target.closest?.('.du-chess')) ev.preventDefault(); });
  // 放開 Alt 時 Windows 會把焦點跳到視窗選單
  window.addEventListener('keyup', (ev) => { if (ev.key === 'Alt' && panel.querySelector('.du-chess')) ev.preventDefault(); });
}
let wiped = false;                                       // 最近一次按下左鍵有沒有清掉標記
let drewAt = -1e9;                                       // 上次畫完的時間
/** 這一下左鍵剛剛是不是拿來清標記的(回看舊盤面時，清標記不要順便跳回現在) */
export function justWiped() {
  const yes = wiped;
  wiped = false;
  return yes;
}
