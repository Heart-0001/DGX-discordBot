// 桌遊的規則頁(📖 規則)。大老二、UNO 在 board_rules_cards.js，日本麻將在 board_rules_riichi.js，象棋、西洋棋在 board_rules_duel.js。
// 牌表 / 角色表來自 board_rules_data.js(scripts/gen_board_rules.py 從 Python 產生，不要手改)。
import { cardRules } from './board_rules_cards.js';
import { castleRules } from './board_rules_castle.js';
import { islandRules } from './board_rules_island.js';
import { rummyRules } from './board_rules_rummy.js';
import { duelRules } from './board_rules_duel.js';
import { riichiRules } from './board_rules_riichi.js';
import { RULES_DATA as D } from './board_rules_data.js';

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const table = (head, rows) => `<div class="rl-table"><table><thead><tr>${head.map((h) => `<th>${h}</th>`).join('')}</tr></thead><tbody>${
  rows.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
const ul = (...li) => `<ul>${li.map((x) => `<li>${x}</li>`).join('')}</ul>`;
const ol = (...li) => `<ol>${li.map((x) => `<li>${x}</li>`).join('')}</ol>`;

const dist = (color) => D.districts.filter((d) => d.color === color);

export const RULES = {
  harbor: {
    name: '霧港議會', icon: '🏛️', theme: 'harbor',
    sections: [
      ['怎麼贏', `<p class="rl-lead">每一輪偷偷選一個角色，用他的能力賺錢、蓋房子，順便猜別人選了誰。城市最值錢的人獲勝。</p>
        ${ul('<b>2–8 人</b>，大約 30–60 分鐘。',
    '有人蓋滿 <b>7 座</b>建築（2–3 人局是 8 座），打完那一輪就結束。',
    '開局每人有 2 金幣和 4 張建築牌。')}`],
      ['一輪怎麼進行', ol(
        '<b>選角色。</b>從拿議長權杖的人開始，輪流從剩下的角色裡挑一個，再把剩下的傳給下一位。你選了誰，別人看不到。',
        '<b>叫角色。</b>從 1 號開始依序叫。叫到你的角色，就翻開並進行你的回合。',
        '<b>全部叫完</b>，收回角色，開始下一輪。') + `<p>有些角色會先被移掉。公開移掉的大家都看得到，蓋著移掉的沒有人知道。</p>
        ${table(['人數', '公開移除', '蓋著移除', '每人角色'], [['2 人', '0', '1（之後每次選角再蓋掉 1）', '2'], ['3 人', '0', '1', '2'], ['4 人', '2', '1', '1'], ['5 人', '1', '1', '1'], ['6 人', '0', '1', '1'], ['7–8 人', '0', '1（最後一位可以連這張一起挑）', '1']])}
        <p>2–3 人局每人有兩個角色，所以一輪有兩個回合，金幣、手牌和城市共用。</p>`],
      ['你的回合', ol(
        '<b>拿資源（一定要做）</b>，二選一：拿 2 金幣，或看 2 張牌留 1 張。',
        '<b>蓋房子（可以不蓋）</b>：付造價，把手牌放進城市，一回合 1 座。城裡不能有兩座一樣的建築。',
        '<b>結束回合。</b>') + '<p>角色能力和角色收入在回合中隨時可以用，各一次。例如可以先收錢再蓋。</p>'],
      ['角色', table(['順序', '角色', '能力'], D.harbor_roles.map((r) => [r.rank, `${r.emoji} ${r.name}`, r.desc]))
        + ul('被夜刃盯上的人不會被點名，整輪結束才公開。如果是總督，權杖還是會交給他。',
          '砲手長不能拆蓋滿的城市，也不能拆祭司的城市（祭司被夜刃盯上就沒有保護）。',
          '書記官只在 8 人局出現。')],
      ['一般建築', `<p>同一種顏色對應同一個角色的收入：黃色總督、藍色祭司、綠色船商、紅色砲手長。</p>${
        table(['顏色', '建築', '造價', '張數'], ['noble', 'faith', 'trade', 'war'].flatMap((c) => dist(c).map((d) => [d.color_name, `${d.emoji} ${d.name}`, d.cost, d.n])))}`],
      ['奇觀', `<p>紫色建築，每種只有 1 張，各有特殊效果。</p>${table(['奇觀', '造價', '效果'], dist('wonder').map((d) => [`${d.emoji} ${d.name}`, d.cost, d.desc]))}`],
      ['計分', ul('每座建築算它的造價。', '五種顏色都有：<b>+3</b>。', '第一個蓋滿：<b>+4</b>；其他蓋滿的人：<b>+2</b>。', '加上奇觀的分數。', '同分比金幣，還是一樣就並列獲勝。')],
      ['小提醒', ul('金幣很多時，小心扒手，他會猜你選了船商或工匠。', '別每輪都選同一個角色，會被夜刃盯上。', '快蓋滿時選祭司，可以擋砲手長。')],
    ],
  },
  dusk: {
    name: '暮影王庭', icon: '🌆', theme: 'dusk',
    sections: [
      ['怎麼贏', `<p class="rl-lead">王庭裡混進了內鬼。大家靠討論和投票決定誰去出任務，找出誰在說謊。</p>
        ${ul('<b>5–10 人</b>，大約 20–40 分鐘，開著語音玩。',
    '<b>晨曦陣營（好人）</b>：完成 3 次任務，而且刺客沒猜中先知。',
    '<b>暗影陣營（壞人）</b>：讓 3 次任務失敗、連續 5 次提名被否決，或最後由刺客猜中先知。')}`],
      ['一次任務怎麼進行', ol(
        '<b>提名。</b>隊長選出規定人數的隊伍，可以選自己。先在語音裡討論。',
        '<b>投票。</b>所有人同時投贊成或反對，投完一起公開。贊成要<b>超過一半</b>，平手算否決。',
        '<b>沒過</b>就換下一位隊長重新提名。連續 5 次沒過，暗影直接獲勝。',
        '<b>出任務。</b>隊員各自偷偷出「成功」或「失敗」。好人只能出成功，壞人可以選。',
        '<b>公開結果。</b>只會知道有幾張失敗，不會知道是誰出的。只要有 1 張失敗，任務就失敗。')
        + '<p>7 人以上的<b>第 4 次任務</b>比較寬鬆，要 2 張失敗才算失敗。</p>'],
      ['人數表', table(['人數', '晨曦', '暗影', '五次任務的隊伍人數'], [5, 6, 7, 8, 9, 10].map((n) => [`${n} 人`, n - D.dusk_evil[n], D.dusk_evil[n], D.dusk_sizes[n].map((x, i) => (i === 3 && n >= 7 ? `${x}*` : x)).join('、')])) + '<p>* 要 2 張失敗才算失敗。</p>'],
      ['角色', ['good', 'evil'].map((side) => `<h4>${side === 'good' ? '☀️ 晨曦陣營' : '🌑 暗影陣營'}</h4>${
        table(['角色', '能力'], D.dusk_roles.filter((r) => r.evil === (side === 'evil')).map((r) => [`${r.emoji} ${r.name}`, r.desc]))}`).join('')
        + ul('先知和刺客一定在場。', '守誓者和魅影一起加入，房主可以在大廳開關。', '暗主、孤狼也由房主決定，特殊角色不能超過暗影人數。')],
      ['誰看得到誰', table(['你是', '開場看得到'], [['先知', '所有暗影（暗主除外）'], ['守誓者', '先知和魅影，但分不出誰是誰'], ['刺客、魅影、暗主、爪牙', '彼此（孤狼除外）'], ['孤狼、晨曦騎士', '什麼都看不到']])],
      ['刺殺先知', '<p>晨曦完成 3 次任務後，暗影公開身分並討論，由刺客指認一個人。指到先知，暗影逆轉獲勝；猜錯，晨曦獲勝。</p><p>所以先知要給提示，又不能太明顯。其他好人可以假裝自己是先知，幫忙擋刀。</p>'],
      ['真言鏡（選用）', '<p>7 人以上可以開。第 2、3、4 次任務結束後，拿鏡子的人選一位玩家，看他是晨曦還是暗影，只有自己看得到。看完鏡子交給對方，拿過鏡子的人不能再被看。</p><p>看到的結果可以照實說，也可以說謊。</p>'],
      ['小提醒', ul('按「遮住身分」可以把自己的角色藏起來，開直播或旁邊有人時用。', '「投票紀錄」可以查每次提名誰投了什麼，抓人很好用。', '好人不在隊伍裡，隊伍又很大時，隊上多半有內鬼，可以投反對。')],
    ],
  },
  frontier: {
    name: '荒野槍聲', icon: '🤠', theme: 'frontier',
    sections: [
      ['怎麼贏', `<p class="rl-lead">每個人有隱藏身分，用手牌互相開火，把該打的人打倒。</p>
        ${ul('<b>4–7 人</b>；開「邊城擴充」可以 3–8 人。',
    '<b>警長</b>：身分公開，血量 +1。打倒所有歹徒和叛徒就贏。',
    '<b>副警長</b>：幫警長，跟警長一起贏。',
    '<b>歹徒</b>：打倒警長就贏。',
    '<b>叛徒</b>：警長最後死，而且場上只剩你，才算贏。')}
        ${table(['人數', '警長', '副警長', '歹徒', '叛徒'], [['4', 1, 0, 2, 1], ['5', 1, 1, 2, 1], ['6', 1, 1, 3, 1], ['7', 1, 2, 3, 1], ['8（擴充）', 1, 2, 3, 2]])}`],
      ['你的回合', ol('<b>判定</b>：面前有火藥桶或牢房就先判定。', '<b>抽 2 張牌。</b>', '<b>出牌</b>，張數不限，但「開火」一回合只能 1 張。同名裝備不能有兩張，武器只能一把。', '<b>棄牌</b>：手牌不能比目前血量多。')],
      ['距離', ul('距離是沿著座位圈數過去的較短步數，只算活人。', '「開火」只能打射程內的人，預設射程 1，裝武器會變遠。', '快馬讓別人看你 +1，望遠鏡讓你看別人 −1，最少是 1。')],
      ['受傷和死亡', ul('被開火時，出「閃身」可以擋掉。', '血量歸零時，可以馬上用威士忌自救，但只剩 2 人時威士忌無效。', '打倒歹徒的人抽 3 張牌。', '警長打倒副警長，要棄掉所有手牌和裝備。')],
      ['基本牌', table(['牌', '效果'], D.frontier_cards.filter((c) => !c.exp).map((c) => [`${c.emoji} ${c.name}`, c.desc]))],
      ['角色', table(['角色', '血', '能力'], D.frontier_chars.map((c) => [`${c.emoji} ${c.name}`, c.hp, c.desc]))],
      ['邊城擴充', ul('<b>💰 成本牌</b>要多棄 1 張手牌才能打出。', '<b>綠色裝備</b>放下後，從你的下一回合開始才能棄掉發動。', '<b>3 人局</b>身分全部公開：副警長打叛徒、歹徒打副警長、叛徒打歹徒，親手打倒目標就贏。目標被別人打倒，就改成最後活著的人贏。', '<b>8 人局</b>有兩個叛徒，他們也是敵人。')
        + table(['牌', '效果'], D.frontier_cards.filter((c) => c.exp).map((c) => [`${c.emoji} ${c.name}`, c.desc]))],
      ['事件牌堆', '<p>開啟後，從第 2 輪起每輪翻一張事件，影響所有人。最後一張固定是「最後的黃昏」：每人回合開始時扣 1 血。</p>'
        + table(['事件', '效果'], D.frontier_events.map((e) => [`${e.emoji} ${e.name}`, e.desc]))],
    ],
  },
  ...castleRules,
  ...islandRules,
  ...rummyRules,
  ...cardRules,
  ...riichiRules,
  ...duelRules,
};

let box = null;
export function openRules(key = 'harbor') {
  if (!box) {
    box = document.createElement('section');
    box.className = 'rl-page';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-label', '遊戲規則');
    document.body.appendChild(box);
    box.addEventListener('click', (ev) => {
      const g = ev.target.closest('[data-rules]');
      if (g) { show(g.dataset.rules); return; }
      const j = ev.target.closest('[data-jump]');
      if (j) { box.querySelector(`#rl-s${j.dataset.jump}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' }); return; }
      if (ev.target.closest('.rl-close')) closeRules();
    });
  }
  show(RULES[key] ? key : 'harbor');
}
export function closeRules() {
  if (!box || box.hidden) return false;
  box.hidden = true;
  return true;
}
function show(key) {
  const r = RULES[key];
  box.hidden = false;
  box.dataset.theme = r.theme;
  box.innerHTML = `
    <header class="rl-head">
      <nav class="rl-games">${Object.entries(RULES).map(([k, x]) => `<button data-rules="${k}"${k === key ? ' aria-current="page"' : ''}>${x.icon}<span>${x.name}</span></button>`).join('')}</nav>
      <button class="rl-close" aria-label="關閉規則">✕</button>
    </header>
    <div class="rl-cols">
      <nav class="rl-toc">${r.sections.map(([t], i) => `<button data-jump="${i}">${t}</button>`).join('')}</nav>
      <article class="rl-body" tabindex="-1"><h2>${r.name}</h2>${r.sections.map(([t, h], i) => `<section id="rl-s${i}"><h3>${t}</h3>${h}</section>`).join('')}</article>
    </div>`;
  box.querySelector('[aria-current]').scrollIntoView({ inline: 'center', block: 'nearest' });      // 手機上分頁要橫捲
  box.querySelector('.rl-body').focus({ preventScroll: true });
}
