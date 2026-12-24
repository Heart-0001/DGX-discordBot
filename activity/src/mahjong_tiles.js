// 麻將牌：號碼照後端，0..135，>> 2 是牌種(一萬~九萬 0-8、筒 9-17、索 18-26、東南西北白發中 27-33)；16、52、88 是紅五。
// 圖在 mahjong_art.js(日本的牌面：伍萬、白板全白、索子全綠)。
import { ART, RED_ART } from './mahjong_art.js';

const NUM = '一二三四五六七八九';
export const KINDS = [...'萬筒索'].flatMap((s) => [...NUM].map((n) => n + s)).concat([...'東南西北白發中']);
const RED = new Set([16, 52, 88]);

const put = (id, art) => `<g id="mj-${id}"><g transform="translate(18 24) scale(.88)">${art}</g></g>`;      // 四周留一點邊
/** 整副牌的圖，放一次進頁面就好 */
export const TILE_SPRITE = `<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>${ART.map((x, k) => put(k, x)).join('')}${Object.entries(RED_ART).map(([k, x]) => put(`${k}r`, x)).join('')}</defs></svg>`;

/** 一張牌。t = 牌的號碼；null = 牌背。reds = 有沒有用紅五 */
export const isRed = (t, reds = true) => reds && RED.has(t);
export const tileName = (t, reds = true) => (isRed(t, reds) ? '紅' : '') + KINDS[t >> 2];
export const tileFace = (t, reds = true) => `<svg viewBox="0 0 300 400" aria-hidden="true"><use href="#mj-${t >> 2}${isRed(t, reds) ? 'r' : ''}"/></svg>`;
export const tile = (t, cls = '', reds = true) => (t === null ? `<i class="mj is-back ${cls}"></i>` : `<i class="mj ${cls}" data-kd="${t >> 2}" role="img" aria-label="${tileName(t, reds)}">${tileFace(t, reds)}</i>`);
