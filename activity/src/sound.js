// 共用 WebAudio：輪到你提示音(turn_alert.js)與丟表情音效(emote.js)共用同一個 AudioContext。
// 瀏覽器規定互動過才能出聲，因此第一次點畫面就先喚醒；沒在播的時候自動 suspend，手機才不會一直佔著喇叭。
let ac = null;
let comp = null;
let rest = 0;
let until = 0;

/** 喚醒 AudioContext（不管 🔔 開不開都要喚醒，丟表情不受靜音影響） */
export function wake() {
  const C = window.AudioContext || window.webkitAudioContext;
  if (!C || (ac && ac.state !== 'interrupted')) return;      // interrupted：iPhone 接電話、切 App 之後
  try {
    if (navigator.audioSession) navigator.audioSession.type = 'ambient';      // iPhone：跟語音、音樂一起播，不要搶
    ac ||= new C();
    ac.resume().then(() => hold(1200), () => {});
  } catch { ac = null; comp = null; }
}

/** 保持喚醒至少 ms 毫秒，之後 suspend 省電 */
export function hold(ms = 1200) {
  const target = performance.now() + ms;
  if (target > until) until = target;
  clearTimeout(rest);
  rest = setTimeout(() => {
    if (performance.now() >= until - 20) ac?.suspend().catch(() => {});
  }, Math.max(50, until - performance.now()));
}

/** 總輸出壓縮器：很多人同時丟表情也不會破音 */
function output(ctx) {
  if (comp && comp.context === ctx) return comp;
  if (typeof ctx.createDynamicsCompressor === 'function') {
    comp = ctx.createDynamicsCompressor();
    comp.threshold.value = -16;
    comp.knee.value = 18;
    comp.ratio.value = 8;
    comp.attack.value = 0.003;
    comp.release.value = 0.15;
    comp.connect(ctx.destination);
    return comp;
  }
  return ctx.destination;
}

/** 在喚醒後的 AudioContext 上播放：fn(ctx, dest) */
export function withAudio(fn, keepMs = 1200) {
  if (!ac) return;
  clearTimeout(rest);
  ac.resume().then(() => {
    fn(ac, output(ac));
    hold(keepMs);
  }).catch(() => {});
}

for (const e of ['pointerup', 'click', 'keydown']) window.addEventListener(e, wake, true);
