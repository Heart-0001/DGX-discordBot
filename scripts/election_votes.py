#!/usr/bin/env python3
"""開票夜票數：聯合新聞網的開票 API 一次給各縣市長候選人在多家來源(東森/華視/中選會…)的票數。
每 10 秒抓一次 → activity/dist/election_votes.json(bot 靜態提供，不用重啟)。
"""
import json
import os
import time
import urllib.request
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'activity', 'dist', 'election_votes.json')
UDN = 'https://udn.com/vote2026/api/votecounting_first'
ORDER = ['tpc', 'ntpc', 'tyh', 'tcc', 'tnh', 'khc', 'klc', 'hct', 'hch', 'mlh', 'chh', 'ntc', 'ylh',
         'cic', 'cih', 'pth', 'ilh', 'hlh', 'tth', 'phc', 'kmc', 'lcc']


def fetch():
    req = urllib.request.Request(UDN, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://udn.com/news/story/124652/9874224'})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def transform(raw):
    cities, sources = [], []
    for code in ORDER + [c for c in raw if c not in ORDER]:
        c = raw.get(code)
        if not c:
            continue
        cands = []
        for k in c.get('candidate', []):
            src = {}
            for s in k.get('list', []):
                src[s['source']] = {'v': s.get('votes') or 0, 'r': s.get('ratio') or 0}
                if s['source'] not in sources:
                    sources.append(s['source'])
            f = k.get('faction') or {}
            cands.append({'no': k.get('number'), 'name': k.get('name'), 'party': f.get('name', ''), 'pc': f.get('code', ''),
                          'won': bool(k.get('stamp_elected')), 'src': src})
        cities.append({'code': code, 'city': c.get('city', code), 'station': c.get('station') or {}, 'cands': cands})
    return {'updated': time.time(), 'via': '聯合新聞網', 'sources': sources, 'cities': cities}


def main():
    while True:
        t0 = time.time()
        try:
            data = transform(fetch())
            tmp = OUT + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
            os.replace(tmp, OUT)
            tot = sum(v['v'] for c in data['cities'] for k in c['cands'] for v in k['src'].values())
            print(f'{datetime.now():%H:%M:%S} {len(data["cities"])} 縣市 來源 {data["sources"]} 總票數(各來源相加) {tot}', flush=True)
        except Exception as e:
            print(f'{datetime.now():%H:%M:%S} 失敗 {type(e).__name__}: {e}', flush=True)
        time.sleep(max(3, 10 - (time.time() - t0)))


if __name__ == '__main__':
    main()
