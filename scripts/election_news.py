#!/usr/bin/env python3
"""開票夜新聞聚合：同時抓好幾家 RSS → 篩選舉相關 → 去重 → 寫成 activity/dist/election.json。
DGX 的 qwen(OpenAI 相容 API)每 90 秒把最新標題整理成局勢摘要。

不依賴 bot：bot 的網頁伺服器本來就把 activity/dist 當靜態檔提供，所以不用重啟 bot。
  python3 scripts/election_news.py                 # 一直跑
  python3 scripts/election_news.py --once --no-ai  # 測試
"""
import argparse
import email.utils
import html
import json
import os
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

TW = timezone(timedelta(hours=8))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

GN = 'https://news.google.com/rss/search?hl=zh-TW&gl=TW&ceid=TW:zh-Hant&q='
FEEDS = [
    ('中央社', 'https://feeds.feedburner.com/rsscna/politics'),
    ('自由', 'https://news.ltn.com.tw/rss/politics.xml'),
    ('公視', 'https://news.pts.org.tw/xml/newsfeed.xml'),
    ('Yahoo', 'https://tw.news.yahoo.com/rss/politics'),
    ('ETtoday', 'https://feeds.feedburner.com/ettoday/news'),
    ('新頭殼', 'https://newtalk.tw/rss/category/2'),
    ('Google', GN + '%E9%96%8B%E7%A5%A8'),            # 開票
    ('Google', GN + '%E7%95%B6%E9%81%B8'),            # 當選
    ('Google', GN + '%E4%B9%9D%E5%90%88%E4%B8%80'),   # 九合一
    ('Google', GN + '%E5%AE%A3%E5%B8%83%E7%95%B6%E9%81%B8'),   # 宣布當選
    ('Google', GN + '%E5%BE%97%E7%A5%A8'),            # 得票
]
KEYWORDS = ('選', '票', '縣長', '市長', '議員', '里長', '鄉長', '鎮長', '九合一', '公投', '凍蒜', '中選會', '藍營', '綠營', '白營')
COUNTIES = ['台北', '新北', '桃園', '台中', '台南', '高雄', '基隆', '新竹', '苗栗', '彰化', '南投', '雲林',
            '嘉義', '屏東', '宜蘭', '花蓮', '台東', '澎湖', '金門', '連江']
UA = 'Mozilla/5.0 (X11; Linux aarch64) election-news/1.0'


ALIAS = [('ETtoday', 'ETtoday'), ('自由', '自由'), ('udn', '聯合'), ('聯合', '聯合'), ('經濟日報', '聯合'),
         ('中央社', '中央社'), ('Yahoo', 'Yahoo'), ('三立', '三立'), ('TVBS', 'TVBS'), ('Storm', '風傳媒'),
         ('風傳媒', '風傳媒'), ('NOWnews', 'NOWnews'), ('中天', '中天'), ('東森', '東森'), ('民視', '民視'),
         ('公視', '公視'), ('鏡', '鏡週刊'), ('中時', '中時'), ('中國時報', '中時'), ('Rti', '央廣'), ('BBC', 'BBC')]
SKIP_SRC = ('Facebook', 'YouTube', 'Instagram')


def alias(src):
    low = src.lower()
    for k, v in ALIAS:
        if k.lower() in low:
            return v
    return src


def fetch(url, timeout=10):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def clean(s):
    s = html.unescape(re.sub(r'<[^>]+>', '', s or ''))
    return re.sub(r'\s+', ' ', s).strip()


def parse_time(s):
    if not s:
        return None
    try:
        return email.utils.parsedate_to_datetime(re.sub(r',(?=\d)', ', ', s.strip())).timestamp()
    except Exception:
        pass
    try:
        return datetime.fromisoformat(s.strip().replace('Z', '+00:00')).timestamp()
    except Exception:
        return None


def parse_loose(name, data):
    """XML 壞掉的 feed(三立)：用正規表示式硬拆 <item>。"""
    txt = data.decode('utf-8', 'replace')
    out = []
    for blk in re.findall(r'<item[\s>].*?</item>', txt, re.S):
        def g(tag):
            m = re.search(rf'<{tag}[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{tag}>', blk, re.S)
            return m.group(1) if m else ''
        t = clean(g('title'))
        if t:
            out.append({'t': t, 'src': name, 'link': clean(g('link')), 'ts': parse_time(g('pubDate'))})
    return out


def parse_feed(name, data):
    data = re.sub(rb'^[^<]+', b'', data)
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return parse_loose(name, data)
    out = []
    for it in root.iter():
        if it.tag.split('}')[-1] not in ('item', 'entry'):
            continue
        f = {c.tag.split('}')[-1]: c for c in it}
        title = clean(f['title'].text if 'title' in f else '')
        link = ''
        if 'link' in f:
            link = (f['link'].text or f['link'].get('href') or '').strip()
        # Element 沒有子節點時是 falsy，不能用 or 串
        ts = next((parse_time(f[k].text) for k in ('pubDate', 'published', 'updated', 'date') if k in f), None)
        src = name
        if name == 'Google':
            if 'source' in f and f['source'].text:
                src = clean(f['source'].text)
            title = re.sub(r'\s+-\s+[^-]{1,20}$', '', title)
        if title and not any(k in src for k in SKIP_SRC):
            out.append({'t': title, 'src': alias(src), 'link': link, 'ts': ts})
    return out


def ai_auth():
    """qwen(sglang)要 API key：環境變數 QWEN_API_KEY，沒有就讀 Hermes 設定裡 model 區塊的 api_key。"""
    key = os.environ.get('QWEN_API_KEY')
    if not key:
        try:
            with open(os.path.expanduser('~/.hermes/config.yaml'), encoding='utf-8') as f:
                m = re.search(r'^model:\n(?:[ \t].*\n)*?[ \t]+api_key:\s*["\']?([^"\'\s]+)', f.read(), re.M)
            key = m.group(1) if m else None
        except OSError:
            key = None
    return {'Authorization': f'Bearer {key}'} if key else {}


def norm(t):
    t = t.replace('臺', '台')
    return re.sub(r'[\W_]+', '', t)


def counties_of(t):
    t = t.replace('臺', '台')
    return [c for c in COUNTIES if c in t]


def is_election(t):
    return any(k in t for k in KEYWORDS)


def similar(a, b):
    """兩個標題去標點後，短的那個 80% 的雙字組出現在長的裡面 → 視為同一則。"""
    if a == b:
        return True
    if len(a) > len(b):
        a, b = b, a
    if len(a) < 6:
        return False
    grams = {a[i:i + 2] for i in range(len(a) - 1)}
    hit = sum(1 for g in grams if g in b)
    return hit / len(grams) >= 0.8


class Aggregator:
    def __init__(self, out, ai_url, ai_model, use_ai):
        self.out = out
        self.ai_url = ai_url
        self.ai_model = ai_model
        self.use_ai = use_ai
        self.items = {}      # norm title -> item
        self.status = {}
        self.ai = None
        self.ai_at = 0
        self.ai_seen = 0
        self.started = time.time()
        self._load()

    def _load(self):
        try:
            with open(self.out, encoding='utf-8') as f:
                old = json.load(f)
            for it in old.get('items', []):
                self.items[norm(it['t'])] = it
            self.ai = old.get('ai')
        except Exception:
            pass

    def poll(self):
        def one(feed):
            name, url = feed
            try:
                return name, url, parse_feed(name, fetch(url)), None
            except Exception as e:
                return name, url, [], f'{type(e).__name__}: {e}'[:120]

        with ThreadPoolExecutor(len(FEEDS)) as ex:
            results = list(ex.map(one, FEEDS))
        now = time.time()
        added = 0
        status = {}
        for name, url, items, err in results:
            st = status.setdefault(name, {'ok': False, 'err': None})
            if err:
                st['err'] = err
            else:
                st['ok'] = True
            for it in items:
                it['via'] = name
                if not is_election(it['t']):
                    continue
                ts = it['ts'] or now
                if ts < now - 36 * 3600 or ts > now + 600:   # 太舊的(或時間怪的)不要
                    continue
                key = norm(it['t'])
                if key in self.items:
                    continue
                if any(similar(key, k) for k in list(self.items)[-400:]):
                    continue
                it['ts'] = ts
                it['c'] = counties_of(it['t'])
                it['seen'] = now
                self.items[key] = it
                added += 1
        for name, st in status.items():
            st['n'] = sum(1 for i in self.items.values() if i.get('via', i['src']) == name)
        self.status = status
        # 只留最新 400 則
        if len(self.items) > 400:
            keep = sorted(self.items.items(), key=lambda kv: kv[1]['ts'], reverse=True)[:400]
            self.items = dict(keep)
        return added

    def latest(self, n):
        return sorted(self.items.values(), key=lambda i: i['ts'], reverse=True)[:n]

    def run_ai(self):
        heads = self.latest(90)
        if not heads:
            return
        lines = '\n'.join(
            f"{datetime.fromtimestamp(i['ts'], TW):%H:%M} [{i['src']}] {i['t']}" for i in heads)
        prompt = (
            '今天是 2026-11-28 台灣九合一地方選舉開票夜。以下是各家媒體最新的新聞標題(新的在上面)。\n'
            '請只根據這些標題整理目前開票局勢，不要自己編數字或結果；標題沒講的就寫「未明」。\n'
            '只輸出一個 JSON 物件，格式：\n'
            '{"headline":"一句話講現在最重要的進展","points":["3~6 條重點"],'
            '"races":[{"area":"縣市名","who":"領先或當選者(含黨籍,不知道就空字串)","status":"當選|宣布當選|領先|拉鋸|未明","note":"一句話,可含票數差距(只能抄標題裡的)"}]}\n'
            'races 只列標題裡有提到的縣市長選舉，最多 22 個，依重要性排序。用繁體中文(台灣用語)。\n\n'
            + lines)
        body = json.dumps({
            'model': self.ai_model,
            'messages': [{'role': 'user', 'content': prompt}],
            'temperature': 0.2,
            'max_tokens': 2000,
            'chat_template_kwargs': {'enable_thinking': False},
        }).encode()
        req = urllib.request.Request(self.ai_url.rstrip('/') + '/chat/completions', data=body,
                                     headers={'Content-Type': 'application/json', **ai_auth()})
        with urllib.request.urlopen(req, timeout=120) as r:
            txt = json.load(r)['choices'][0]['message']['content']
        txt = re.sub(r'<think>.*?</think>', '', txt, flags=re.S)
        m = re.search(r'\{.*\}', txt, re.S)
        if not m:
            raise ValueError('AI 沒回 JSON: ' + txt[:200])
        ai = json.loads(m.group(0))
        ai['updated'] = time.time()
        ai['model'] = self.ai_model
        self.ai = ai

    def write(self):
        data = {
            'updated': time.time(),
            'sources': self.status,
            'items': self.latest(250),
            'ai': self.ai,
        }
        os.makedirs(os.path.dirname(self.out), exist_ok=True)
        tmp = self.out + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
        os.replace(tmp, self.out)

    def loop(self, interval, ai_every, once=False):
        while True:
            t0 = time.time()
            try:
                added = self.poll()
                print(f'{datetime.now(TW):%H:%M:%S} +{added} 則(共 {len(self.items)})', flush=True)
            except Exception as e:
                print('poll 失敗', e, flush=True)
            self.write()
            if self.use_ai and len(self.items) != self.ai_seen and time.time() - self.ai_at >= ai_every:
                self.ai_at = time.time()
                try:
                    self.run_ai()
                    self.ai_seen = len(self.items)
                    print(f'  AI 摘要更新：{self.ai.get("headline", "")[:60]}', flush=True)
                    self.write()
                except Exception as e:
                    print('  AI 失敗', type(e).__name__, str(e)[:200], flush=True)
            if once:
                return
            time.sleep(max(5, interval - (time.time() - t0)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(ROOT, 'activity', 'dist', 'election.json'))
    ap.add_argument('--interval', type=int, default=30)
    ap.add_argument('--ai-every', type=int, default=90)
    ap.add_argument('--ai-url', default='http://localhost:30001/v1')
    ap.add_argument('--ai-model', default='qwen3.8-flash-next')
    ap.add_argument('--no-ai', action='store_true')
    ap.add_argument('--once', action='store_true')
    a = ap.parse_args()
    Aggregator(a.out, a.ai_url, a.ai_model, not a.no_ai).loop(a.interval, a.ai_every, a.once)


if __name__ == '__main__':
    main()
