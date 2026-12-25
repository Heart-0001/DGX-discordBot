// 拼城記的板塊畫法 + 規則頁。畫法放這裡是因為規則頁的例子也要用，而且這個檔不能反過來引用 board_castle.js(會繞圈)。
// 文字要跟 games/castle.py 一致。
import { RULES_DATA } from './board_rules_data.js';

export const TILES = RULES_DATA.castle_tiles;
export const COLORS = ['#e04b3f', '#2f86e0', '#f2b52b', '#8d5bd0', '#2b2b2b'];
export const WHO = { city: '騎士', road: '旅人', abbey: '修士', field: '農夫' };
export const KIND = { city: '城', road: '路', abbey: '修', field: '草' };

/** 板塊上的一點(0–100)順時針轉 r 次 */
export const turnAt = ([x, y], r) => [[x, y], [100 - y, x], [100 - x, 100 - y], [y, 100 - x]][r & 3];

// ── 城和路的形狀(沒轉過的樣子) ──
const CAP = ['M0 0H100C66 30 34 30 0 0Z', 'M100 0C66 30 34 30 0 0'];
const CITY = {
  0: [CAP[0], [CAP[1]], 0], 1: [CAP[0], [CAP[1]], 90], 3: [CAP[0], [CAP[1]], 270],
  13: ['M0 0C34 28 66 28 100 0V100C66 72 34 72 0 100Z', ['M100 0C66 28 34 28 0 0', 'M0 100C34 72 66 72 100 100'], 0],
  '03': ['M0 0H100C70 32 32 70 0 100Z', ['M100 0C70 32 32 70 0 100'], 0],
  '013': ['M0 0H100V100C66 72 34 72 0 100Z', ['M100 100C66 72 34 72 0 100'], 0],
  '0123': ['M0 0H100V100H0Z', [], 0],
};
const ENDS = ['M50 0V50', 'M100 50H50', 'M50 100V50', 'M0 50H50'];
const ROAD = { '02': 'M50 0V100', 13: 'M0 50H100', 12: 'M100 50C62 50 50 62 50 100', 23: 'M50 100C50 62 38 50 0 50' };

const house = (x, y, a) => `<g transform="translate(${x} ${y}) rotate(${a})"><rect x="-6" y="-5" width="12" height="10" rx="1" fill="#efe3c6" stroke="#4a3522" stroke-width="1.4"/><path d="M-7.2-5.8H7.2V0H-7.2Z" fill="#b4552f" stroke="#4a3522" stroke-width="1.2"/></g>`;

function symbol(letter) {
  const feats = TILES[letter].f;
  const roads = feats.filter((f) => f.k === 'road');
  const paths = roads.map((f) => (f.p.length === 2 ? ROAD[f.p.join('')] : ENDS[f.p[0]]));
  // S、T、A 的路不用畫到中央：一個停在城門，一個停在修道院門口(被教堂蓋住)
  if (letter === 'S' || letter === 'T') paths[0] = 'M50 100V76';
  const road = paths.map((d) => `<path d="${d}" stroke="#6d5433" stroke-width="15"/>`).join('') + paths.map((d) => `<path d="${d}" stroke="#e8d3a0" stroke-width="10.5"/>`).join('');
  const village = roads.length >= 3 ? `<circle cx="50" cy="50" r="10" fill="#e8d3a0" stroke="#6d5433" stroke-width="2"/>${
    house(36, 37, -40)}${house(64, 37, 40)}${letter === 'X' ? house(63, 64, -35) + house(37, 64, 35) : house(50, 50, 0)}` : '';
  let city = '';
  for (const f of feats.filter((x) => x.k === 'city')) {
    const [fill, walls, rot] = CITY[f.p.join('')];
    city += `<g${rot ? ` transform="rotate(${rot} 50 50)"` : ''}><path d="${fill}" fill="url(#cs-pat-city)"/>${walls.map((d) =>
      `<path d="${d}" stroke="#4d3c2a" stroke-width="9"/><path d="${d}" stroke="#ded3b8" stroke-width="5.6"/><path d="${d}" stroke="#8d7c60" stroke-width="5.6" stroke-dasharray="1.3 6.2"/>`).join('')}</g>`;
  }
  const gate = letter === 'S' || letter === 'T' ? '<path d="M43 82V77a7 7 0 0 1 14 0V82Z" fill="#3b2b1b" stroke="#ded3b8" stroke-width="2"/>' : '';
  return `<symbol id="cs-t-${letter}" viewBox="0 0 100 100"><g fill="none">${road}</g>${village}<g fill="none">${city}</g>${gate}</symbol>`;
}

const church = ([x, y]) => `<g transform="translate(${x} ${y})" stroke="#4a3522" stroke-width="1.8" stroke-linejoin="round">
  <ellipse cx="0" cy="3" rx="27" ry="24" fill="#d9c794" stroke="#8d7c60" stroke-dasharray="5 3"/>
  <path d="M-20-6H-6V-19H8V-6H20V9H8V19H-6V9H-20Z" fill="#b4552f"/><path d="M-20 1.5H20M1-19V19" stroke="#7e3418" stroke-width="1.4"/>
  <rect x="-7" y="-7" width="16" height="16" fill="#efe3c6"/><path d="M1-5V7M-3.5-1H5.5" stroke-width="2.6"/></g>`;
const shield = ([x, y]) => `<g transform="translate(${x} ${y})"><path d="M-10-11H10V0C10 7 4 11 0 13C-4 11-10 7-10 0Z" fill="#2c5f9e" stroke="#fff6dd" stroke-width="2.6"/>
  <path d="M0-7V8M-6-2H6" stroke="#f6d264" stroke-width="3.4" fill="none"/></g>`;
const SHIELD = { C: [76, 24], F: [80, 42], M: [56, 15], O: [56, 15], Q: [80, 20], S: [80, 20] };

/** 一張板塊(不含草地底色，地圖上的草地要跨板塊連續，由外面鋪)。0–100 的座標。教堂和盾牌永遠是正的。 */
export function tileArt(letter, r = 0) {
  const abbey = TILES[letter].f.find((f) => f.k === 'abbey');
  return `<use href="#cs-t-${letter}" width="100" height="100"${r ? ` transform="rotate(${90 * r} 50 50)"` : ''}/>${
    abbey ? church(turnAt(abbey.at, r)) : ''}${SHIELD[letter] ? shield(turnAt(SHIELD[letter], r)) : ''}`;
}
export const grass = (x = 0, y = 0) => `<rect x="${x - 0.3}" y="${y - 0.3}" width="100.6" height="100.6" fill="url(#cs-pat-grass)"/>`;

const MAN = 'M0-11C3-11 4.6-9 4.6-6.8 4.6-5.9 4.4-5.2 4-4.6 7.5-3.6 11-2 11 .4 11 2.4 8.4 2.8 6 3 7.6 5.6 10 8 10 9.6 10 10.6 9.2 11 8 11H3.4C2.2 11 1.2 8.6 0 6.8-1.2 8.6-2.2 11-3.4 11H-8C-9.2 11-10 10.6-10 9.6-10 8-7.6 5.6-6 3-8.4 2.8-11 2.4-11 .4-11-2-7.5-3.6-4-4.6-4.4-5.2-4.6-5.9-4.6-6.8-4.6-9-3-11 0-11Z';
/** 小人。中心在原點，高約 22；農夫躺著 */
export const man = (seat, lie = false) => `<g class="cs-man"${lie ? ' transform="rotate(90)"' : ''}><path d="${MAN}" fill="none" stroke="#14100a" stroke-width="5" stroke-linejoin="round"/>
  <path d="${MAN}" fill="${COLORS[seat]}" stroke="#fff" stroke-width="${seat === 4 ? 2.4 : 1.6}" stroke-linejoin="round" paint-order="normal"/></g>`;
export const manIcon = (seat, cls = '') => `<svg class="cs-mi ${cls}" viewBox="-14 -14 28 28" aria-hidden="true">${man(seat)}</svg>`;

// 草地、城裡的底紋。圖缺的時候露出底下的顏色
const roofs = [[8, 10, 0], [34, 6, 1], [58, 16, 0], [14, 38, 1], [42, 34, 0], [70, 44, 1], [6, 66, 0], [30, 62, 1], [56, 68, 0]]
  .map(([x, y, c]) => `<rect x="${x}" y="${y}" width="17" height="13" rx="1.5" fill="${c ? '#a8522f' : '#c0713f'}" stroke="#6b3d22" stroke-width="1.5"/><path d="M${x} ${y + 6.5}h17" stroke="#6b3d22" stroke-width="1"/>`).join('');
document.body.insertAdjacentHTML('beforeend', `<svg class="cs-sprite" width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
  <pattern id="cs-pat-grass" patternUnits="userSpaceOnUse" width="300" height="300"><rect width="300" height="300" fill="#7fa04a"/><image href="board_art/cs_grass.webp" width="300" height="300" preserveAspectRatio="xMidYMid slice"/></pattern>
  <pattern id="cs-pat-city" patternUnits="userSpaceOnUse" width="100" height="100"><rect width="100" height="100" fill="#d3ad75"/>${roofs}<image href="board_art/cs_city.webp" width="100" height="100" preserveAspectRatio="xMidYMid slice"/></pattern>
  ${Object.keys(TILES).map(symbol).join('')}</defs></svg>`);

// ── 規則頁 ──
const ul = (...li) => `<ul>${li.map((x) => `<li>${x}</li>`).join('')}</ul>`;
const ol = (...li) => `<ol>${li.map((x) => `<li>${x}</li>`).join('')}</ol>`;
const table = (head, rows) => `<div class="rl-table"><table><thead><tr>${head.map((h) => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;

/** 例子：cells = [[x, y, 字母, 轉幾次]]，men = [[第幾張, 特徵, 座位]] */
function demo(cells, men, text) {
  const w = (Math.max(...cells.map((c) => c[0])) + 1) * 100;
  const h = (Math.max(...cells.map((c) => c[1])) + 1) * 100;
  const tiles = cells.map(([x, y, t, r]) => `<g transform="translate(${x * 100} ${y * 100})">${grass()}${tileArt(t, r)}<rect width="100" height="100" fill="none" stroke="#0005" stroke-width="1"/></g>`).join('');
  const who = men.map(([i, f, seat]) => {
    const [x, y, t, r] = cells[i];
    const [ax, ay] = turnAt(TILES[t].f[f].at, r);
    return `<g transform="translate(${x * 100 + ax} ${y * 100 + ay}) scale(1.5)">${man(seat, TILES[t].f[f].k === 'field')}</g>`;
  }).join('');
  return `<figure class="cs-demo"><svg viewBox="0 0 ${w} ${h}" style="--w:${w / 100}" role="img" aria-label="${text}">${tiles}${who}</svg><figcaption>${text}</figcaption></figure>`;
}

// 修道院的例子：中間一間，外圈的城全朝外
const RING = [[0, 0, 3], [1, 0, 0], [2, 0, 1], [0, 1, 3], [2, 1, 1], [0, 2, 3], [1, 2, 2], [2, 2, 1]].map(([x, y, r]) => [x, y, 'E', r]);

export const castleRules = {
  castle: {
    name: '拼城記', icon: '🏰', theme: 'castle',
    sections: [
      ['怎麼贏', `<p class="rl-lead">大家輪流放板塊，一起把地圖拼出來，再派自己的小人佔住城、路、修道院和草地。最後分數最高的人獲勝。</p>
        ${ul('<b>2–5 人</b>，大約 30–45 分鐘。', '一共 72 張板塊，開局地圖上先放好 1 張。', '每人 <b>7 個小人</b>。', '板塊放完就結束，再結算沒蓋完的地方和草地。', '最高分一樣就<b>並列獲勝</b>。')}`],
      ['輪到你', `${ol(
        '系統幫你抽 1 張板塊，<b>所有人都看得到</b>。',
        '<b>放板塊（一定要做）。</b>要貼著地圖上的板塊（上下左右至少一邊），貼到的每一邊都要接得起來：城接城、路接路、草地接草地。板塊可以轉方向。',
        '<b>派人（可以不派）。</b>只能放在<b>剛放下的那一張</b>上，選一座城、一條路、一間修道院或一塊草地。',
        '這張板塊讓某座城、某條路或某間修道院完成了，<b>馬上算分</b>，上面的小人收回來。')}
        <p>要放的地方如果接到的城、路或草地<b>已經有人</b>（自己的也算），就不能再派人上去。想搶別人的地盤，要先在旁邊另外佔一塊，之後再用板塊把兩塊接起來。</p>
        <p>抽到的板塊整張地圖都放不下時，會自動移出遊戲換一張。超過時間沒動作，電腦會幫你走這一步。</p>`],
      ['四種地方', table(['地方', '怎樣算完成', '完成得分', '結束時沒完成'], [
        ['城<br>騎士', '城牆整圈圍起來，沒有缺口', '每張 2 分，每面盾牌再 2 分', '每張 1 分，每面盾牌再 1 分'],
        ['路<br>旅人', '兩頭都到盡頭（村子、城、修道院），或繞成一圈', '每張 1 分', '每張 1 分'],
        ['修道院<br>修士', '周圍 8 格都放滿（含斜角）', '9 分', '自己 1 分，周圍每放 1 張再 1 分'],
        ['草地<br>農夫', '不會完成', '遊戲中不算分', '旁邊每座完成的城 3 分'],
      ])],
      ['城', demo([[0, 0, 'E', 1], [1, 0, 'F', 0], [2, 0, 'E', 3]], [[0, 0, 0]], '3 張板塊、1 面盾牌，圍起來了：(3 + 1) × 2 = 8 分，紅色的騎士收回來。')
        + '<p>兩座城只在角落碰到不算連在一起。到結束還沒圍起來的城，張數和盾牌都只算 1 分。</p>'],
      ['路', demo([[0, 0, 'A', 3], [1, 0, 'U', 1], [2, 0, 'W', 0]], [[1, 0, 1]], '左邊到修道院、右邊到村子，一共 3 張：3 分，藍色的旅人收回來。')
        + '<p>路口的村子會把路切開，村子每一邊出去的路是不同的路。沒走完的路到結束一樣每張 1 分。</p>'],
      ['修道院', demo([[1, 1, 'B', 0], ...RING], [[0, 0, 3]], '周圍 8 格都放滿：修道院 9 分，紫色的修士收回來。')
        + '<p>周圍放什麼板塊都可以，只要有放就算。</p>'],
      ['草地和農夫', demo([[0, 0, 'E', 1], [1, 0, 'E', 3], [0, 1, 'E', 1], [1, 1, 'E', 3]], [[2, 1, 2]], '這塊草地旁邊有 2 座完成的城：黃色的農夫拿 2 × 3 = 6 分。')
        + ul('農夫要<b>躺著</b>放在草地上，放下去就<b>收不回來</b>，到遊戲結束才算分。', '路和城牆會把草地隔開，隔開的是不同塊。', '只算<b>完成的城</b>。同一座城碰到同一塊草地好幾次也只算一次；碰到兩塊草地，兩塊都各算一次。', '房主可以在大廳把農夫關掉，關掉後草地不能派人。')],
      ['平手', '<p>一座城、一條路、一塊草地接起來之後，上面可能同時有好幾個人的小人。<b>人最多的拿全部分數</b>；一樣多就<b>每個人都拿全部</b>，不平分。</p>'],
      ['結束計分', ol('最後一張板塊放完。', '還沒完成的城、路、修道院，照「沒完成」的分數算給上面的人。', '每塊有農夫的草地，數旁邊完成的城，每座 3 分。', '分數最高的人獲勝，一樣高就並列。') + '<p>沒有人佔的地方不算分。</p>'],
      ['操作', ul('輪到你時，能放的格子會亮起來。點一格把板塊放上去，<b>再點一次板塊</b>或按「轉一下」換方向。', '板塊上的圓鈕是可以派人的地方（城、路、修、草），點一下派人，再點一下取消。右邊的大圖上也可以點。', '決定好按「放好了」。還沒按之前，隨時可以改點別格。', '地圖可以拖著移動，滾輪或兩指放大縮小，按「看全部」回到完整地圖。', '有顏色外框的是大家剛放的板塊，框得最粗的是最新那張。')],
    ],
  },
};
