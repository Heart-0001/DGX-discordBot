// 手機版 Discord。安全區(瀏海、Discord 上方的按鈕、底部橫條)由 phone.css 處理；這裡管鎖直向和切回前景時的重連。
import { Common } from '@discord/embedded-app-sdk';

export const isMobile = new URLSearchParams(location.search).get('platform') === 'mobile';
const small = () => Math.min(screen.width, screen.height) < 600;      // 平板橫著也玩得下，不鎖
const holders = new Set();
let sdk = null;

/** 開著桌遊時手機固定直向(版面是照直向排的)；全部關掉就放開。who = 哪個畫面要求的 */
export function lockPortrait(who, on) {
  const was = holders.size > 0;
  if (on) holders.add(who); else holders.delete(who);
  if (was !== holders.size > 0) apply();
}
export function setSdk(s) { sdk = s; if (holders.size) apply(); }
function apply() {
  if (!sdk || !isMobile || !small()) return;
  const { PORTRAIT, UNLOCKED } = Common.OrientationLockStateTypeObject;
  sdk.commands.setOrientationLockState({ lock_state: holders.size ? PORTRAIT : UNLOCKED, picture_in_picture_lock_state: UNLOCKED, grid_lock_state: UNLOCKED })
    .catch((e) => console.warn('不能鎖定方向', e));
}

/**
 * 手機把 App 切到背景再回來，連線常常已經斷了卻收不到 close。切回前景 3 秒內沒收到任何訊息就重連。
 * now() = 目前的 WebSocket；connect() = 重連；ping() = 送一個一定會有回應的東西(伺服器本來就一直推的不用)。
 */
export function keepAlive(now, connect, ping = () => {}) {
  document.addEventListener('visibilitychange', () => {
    const sock = now();
    if (document.hidden || sock?.readyState !== WebSocket.OPEN) return;
    let alive = false;
    sock.addEventListener('message', () => { alive = true; }, { once: true });
    ping();
    setTimeout(() => {
      if (alive || document.hidden || now() !== sock) return;
      sock.onclose = null;
      sock.close();
      connect();
    }, 3000);
  });
}

/** 手機回報的畫面大小和安全區(上,右,下,左；d = Discord 給的、e = 瀏覽器給的)，跟著第一次詢問送出，記在 bot.log，排版不對時才查得到原因 */
export function screenInfo() {
  if (!isMobile) return '';
  const sides = ['top', 'right', 'bottom', 'left'], css = getComputedStyle(document.documentElement);
  const probe = document.body.appendChild(document.createElement('i'));
  probe.style.cssText = `position:fixed;visibility:hidden;padding:${sides.map((s) => `env(safe-area-inset-${s},0px)`).join(' ')}`;
  const p = getComputedStyle(probe);
  const e = [p.paddingTop, p.paddingRight, p.paddingBottom, p.paddingLeft].map(parseFloat).join(',');
  probe.remove();
  const d = sides.map((s) => css.getPropertyValue(`--discord-safe-area-inset-${s}`).trim() || '-').join(',');
  return '&ui=' + encodeURIComponent(`${innerWidth}x${innerHeight} screen ${screen.width}x${screen.height} d ${d} e ${e}`);
}

if (isMobile) document.documentElement.classList.add('is-mobile');
