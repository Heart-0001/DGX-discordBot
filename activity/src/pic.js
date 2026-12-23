// 圖片載入失敗：先顯示替代文字，過一會兒在背景重抓，抓到了就把圖補回原本的位置(不用等下次重畫)。
// 網路斷一下(手機很常見)不會整場都看不到圖；真的沒有那張圖(404)越等越久，不會一直重抓。
const WAIT = [3, 8, 20, 60, 300];      // 第 n 次失敗之後等幾秒
const bad = new Map();                 // 網址 → { n: 失敗次數, timer, back: 抓到之後要通知的頁面 }

export const isBad = (src) => bad.has(src);

export function picFailed(src, back) {
  const b = bad.get(src) || { n: 0, timer: 0, busy: false, back: new Set() };
  b.back.add(back);
  bad.set(src, b);
  if (!b.timer && !b.busy) wait(src, b);          // 同一張圖常常同時出現在好幾個地方，排一次就好
}
function wait(src, b) { b.timer = setTimeout(() => retry(src, b), WAIT[Math.min(b.n, WAIT.length - 1)] * 1000); b.n += 1; }
function retry(src, b) {
  if (b.busy) return;
  clearTimeout(b.timer); b.timer = 0; b.busy = true;
  const im = new Image();
  im.onload = () => { bad.delete(src); for (const f of b.back) f(src); };
  im.onerror = () => { b.busy = false; wait(src, b); };
  im.src = src;
}
// 恢復連線、從背景切回來：不用等，馬上重抓
const now = () => { for (const [src, b] of bad) { b.n = 0; retry(src, b); } };
addEventListener('online', now);
document.addEventListener('visibilitychange', () => { if (!document.hidden) now(); });

/** 做一個「抓到了」的處理：miss 是沒圖時掛在外框上的 class，外框的 data-pic 是網址，html(src, 外框) 產生那個 <img> */
export const picBack = (miss, html) => (src) => {
  for (const box of document.querySelectorAll(`.${miss}`)) {
    if (box.dataset.pic !== src) continue;
    box.classList.remove(miss);
    box.querySelector('img')?.remove();
    box.insertAdjacentHTML('afterbegin', html(src, box));
  }
};
