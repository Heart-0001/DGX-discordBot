// 拉密的規則頁，順便放牌的樣子和「一組牌合不合法」(牌桌也用這份；這個檔不引用別的檔，才不會繞成圈)。
// 規則以 games/rummy.py 為準。

export const JOKER = 156;
export const COLOR_NAME = ['黑', '紅', '藍', '橘'];
export const color = (t) => (t >= JOKER ? 4 : Math.floor(t / 13) % 4);
export const num = (t) => (t >= JOKER ? 0 : (t % 13) + 1);
export const tileName = (t) => (t >= JOKER ? '鬼牌' : `${COLOR_NAME[color(t)]} ${num(t)}`);

/** games/rummy.py 的 read() 照搬：{tiles: 排好的順序, points}；不合法是 null。改一邊要改另一邊 */
export function read(tiles) {
  const n = tiles.length;
  const real = tiles.filter((t) => t < JOKER);
  if (n < 3 || n > 13) return null;
  if (!real.length) return { tiles, points: 13 * n };
  const nums = new Set(real.map(num));
  const cols = new Set(real.map(color));
  const sum = (first) => (n * (2 * first + n - 1)) / 2;
  const group = nums.size === 1 && cols.size === real.length && n <= 4 ? n * [...nums][0] : 0;
  if (cols.size === 1 && nums.size === real.length) {
    const at = tiles.findIndex((t) => t < JOKER);
    const first = num(tiles[at]) - at;
    if (first >= 1 && first + n - 1 <= 13 && tiles.every((t, i) => t >= JOKER || num(t) === first + i)) return { tiles, points: Math.max(group, sum(first)) };      // 一張牌配兩張鬼牌兩種都算，取高的
  }
  if (group) return { tiles, points: group };
  const lo = Math.min(...nums);
  if (cols.size === 1 && nums.size === real.length && Math.max(...nums) - lo < n) {
    const by = new Map(real.map((t) => [num(t), t]));
    const jokers = tiles.filter((t) => t >= JOKER);
    const first = Math.min(lo, 14 - n);
    return { tiles: Array.from({ length: n }, (_, i) => by.get(first + i) ?? jokers.pop()), points: sum(first) };
  }
  return null;
}

// 鬼牌：戴三角帽、眨一隻眼的笑臉
const JOKER_SVG = '<svg viewBox="0 0 40 46" aria-hidden="true"><path d="M7 19 3 6l10 7 7-11 7 11 10-7-4 13z" fill="#7a3fb5"/><circle cx="3.5" cy="5.5" r="3" fill="#e07b12"/><circle cx="20" cy="3" r="3" fill="#d3352b"/><circle cx="36.5" cy="5.5" r="3" fill="#1f6fd1"/><circle cx="20" cy="30" r="14" fill="#ffd45c" stroke="#222" stroke-width="2"/><circle cx="14.5" cy="27" r="2.4" fill="#222"/><path d="M22.5 27.5q3-3.5 6 0" fill="none" stroke="#222" stroke-width="2.2" stroke-linecap="round"/><path d="M12 33q8 11 16 0z" fill="#222"/></svg>';

/** 一張牌。tag = 要用哪種元素，attr = 額外屬性，cls = 狀態 */
export function tileHtml(t, { tag = 'i', cls = '', attr = '' } = {}) {
  const face = t >= JOKER ? JOKER_SVG : `<b>${num(t)}</b><u></u>`;
  return `<${tag} class="rk-t rk-c${color(t)}${cls ? ` ${cls}` : ''}" ${attr || `aria-label="${tileName(t)}"`}>${face}</${tag}>`;
}

// ── 規則頁 ──
const id = (s) => (s === 'J' ? JOKER : 'krbo'.indexOf(s[0]) * 13 + Number(s.slice(1)) - 1);      // 'r5' → 紅 5
const set = (text, cls = '') => `<span class="rk-ex-set ${cls}">${text.split(' ').map((s) => tileHtml(id(s))).join('')}</span>`;
const ex = (...items) => `<div class="rk-ex">${items.map(([pic, text, bad]) => `<div${bad ? ' class="is-bad"' : ''}><div>${pic}</div><p>${text}</p></div>`).join('')}</div>`;
const ul = (...li) => `<ul>${li.map((x) => `<li>${x}</li>`).join('')}</ul>`;
const ol = (...li) => `<ol>${li.map((x) => `<li>${x}</li>`).join('')}</ol>`;
const table = (head, rows) => `<div class="rl-table"><table><thead><tr>${head.map((h) => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
const step = (label, ...sets) => `<div class="rk-step"><b>${label}</b><div>${sets.join('')}</div></div>`;

export const rummyRules = {
  rummy: {
    name: '拉密', icon: '🔢', theme: 'rummy',
    sections: [
      ['怎麼贏', `<p class="rl-lead">把手上的牌全部放到桌上，第一個放完的人贏。</p>
        ${ul('<b>2–6 人</b>，每人先發 14 張。', '<b>2–4 人</b>：106 張牌，1 到 13、四種顏色各兩張，加 2 張鬼牌。', '<b>5–6 人</b>：160 張牌，每種三張，加 4 張鬼牌。')}
        <div class="rk-ex-row">${set('k1 r1 b1 o1 J')}</div><p>顏色下面的小圖形不看顏色也分得出來：黑是圓、紅是菱形、藍是方、橘是三角。最後那張是鬼牌。</p>`],
      ['兩種組合', `<p>桌上的每一組都要是下面其中一種，<b>至少 3 張</b>。</p>
        ${ex(
          [set('r4 r5 r6 r7'), '<b>順子</b>：同一個顏色的連號，可以很長。'],
          [set('k9 r9 b9'), '<b>同號組</b>：同一個數字、顏色都不同，3 或 4 張。'],
          [set('b11 b12 b13'), '11、12、13 可以。'],
          [set('b12 b13 b1'), '<b>不行</b>：1 只能放最前面，不能接在 13 後面。', true],
          [set('r8 r8 b8'), '<b>不行</b>：同號組裡顏色不能重複。', true],
          [set('k3 k4 r5'), '<b>不行</b>：順子要同一個顏色。', true],
        )}`],
      ['破冰', `<p class="rl-lead">第一次出牌，放下去的牌要加起來至少 30 分。</p>
        ${ul('只能用自己手上的牌組成新的組，<b>不能接、也不能動桌上原本的牌</b>。', '可以一次放好幾組，分數全部加起來。', '分數就是牌上的數字。鬼牌算它代替的那個數字；一張牌配兩張鬼牌、順子和同號兩種都說得通時，取分數高的。')}
        ${ex([set('r9 r10 r11'), '9 + 10 + 11 = <b>30 分</b>，剛好可以破冰。'], [set('k7 r7 b7') + set('o2 o3 o4'), '7 × 3 + 2 + 3 + 4 = <b>30 分</b>，兩組合起來也行。'])}
        <p>破冰之後，下一回合起就能隨意接牌和重排，也沒有分數限制了。</p>`],
      ['輪到你', `<p>二選一：</p>${ol('<b>出牌</b>：至少從手上放一張到桌上，排好按「出好了」。想放幾張、重排幾組都行，結束時桌上每一組都要成立。', '<b>抽一張</b>：不想出或出不了就抽牌，換下一個人。抽到的牌下一回合才能用。')}
        <p>一回合預設 90 秒(房主可改 60 / 120 / 180 秒)。<b>時間到還沒按「出好了」，就算抽一張</b>；排到一半的桌面會還原，不會罰抽 3 張。</p>`],
      ['重排桌面', `<p>破冰之後，桌上的牌可以拆開重組，接到別組、拼成新組都可以。只有兩件事要守住：回合結束時每一組都成立，而且桌上原本的牌不能收回手上。</p>
        <h4>例一：拆順子</h4><p>桌上有紅 3 到紅 7，你手上有一張紅 5。</p>
        ${step('原本', set('r3 r4 r5 r6 r7'))}${step('排成', set('r3 r4 r5'), set('r5 r6 r7'))}
        <h4>例二：從別組借牌</h4><p>你手上有藍 3、橘 3，可是只有兩張還不成組。桌上的紅順子有 4 張，紅 3 借得走。</p>
        ${step('原本', set('r3 r4 r5 r6'))}${step('排成', set('r4 r5 r6'), set('r3 b3 o3'))}
        <h4>例三：接在別人的組上</h4>
        ${step('原本', set('k8 r8 b8'), set('o10 o11 o12'))}${step('排成', set('k8 r8 b8 o8'), set('o9 o10 o11 o12'))}`],
      ['鬼牌', `<p>鬼牌可以代替任何一張牌。</p>
        ${ex([set('k4 J k6'), '這裡的鬼牌是黑 5。'], [set('r12 b12 J'), '這裡的鬼牌是黑 12 或橘 12。'])}
        <p>手上有它代替的那張牌時，可以把鬼牌換下來。換下來的鬼牌<b>不能收回手上</b>，要在同一回合用在桌上的另一組。</p>
        ${step('原本', set('k4 J k6'))}${step('換下來再用', set('k4 k5 k6'), set('r10 r11 J'))}
        <p>鬼牌留到最後還在手上，要扣 30 分。</p>`],
      ['牌抽完了', '<p>牌堆沒有牌之後，「抽一張」變成「不出」。<b>一圈所有人都不出</b>，這局就結束，手牌分數最少的人贏。</p>'],
      ['計分', `${table(['剩在手上的牌', '分數'], [['數字牌', '上面的數字'], ['鬼牌', '30 分']])}
        <p>有人出完時，其他人各扣掉自己手上的分數，出完的人拿走全部。</p>
        <p>例如三個人，你出完了，另外兩人剩 12 分和 35 分：他們 −12、−35，你 +47。</p>
        <p>沒人出完(牌抽完)時，手牌最少的人贏，其他人扣掉跟他的差距。分數一局一局累計，房主可以在大廳歸零。</p>`],
      ['操作', `${ul('<b>拖曳</b>：把牌拖到某一組就接上去(會自動排到對的位置)，拖到空白處就開新的一組。', '<b>點選</b>：點手牌選起來(可以多張)，再點桌上某一組，或按「放成新的一組」。點桌上的牌也能選起來搬走。', '選了好幾張，按住其中一張就能一起拖。', '這回合從手上放上桌的牌，下面有一條綠線，可以拖回手上。', '從順子中間拿走牌，剩下的會自動分成兩組。', '湊不成的組會框起來。', '<b>還原</b>：排出能出的樣子時會自動記住，之後再試別的排法失敗，按「還原」就回到最後一次能出的樣子。已經在那個樣子時，按鈕變成「全部收回」，回到回合剛開始。', '<b>備忘區</b>：桌面和手牌中間那一格。想到可以出的牌先放過去，不是你的回合也能放，別人看不到，換人出牌也不會不見。輪到你時按「上桌」整組放出去，或拖到桌上。', '手牌旁邊有自己剩幾張、手上幾分(沒出完要扣的)和這一桌的累計分數。', '「照顏色 / 照數字」切換手牌排序，不是你的回合也能按。', '桌上牌上方的小金點是上一個人剛放的；手牌上標「新」的是剛抽到的。')}
        <p>拖鬼牌時，放在一組的左半邊或右半邊，可以決定它接在前面還是後面。</p>`],
    ],
  },
};
