"""拉密的電腦在另一個行程裡算(整桌重排有時要一兩秒)，bot 的音樂才不會卡。演算法在 games/rummy.py 的 plan()。"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIMIT = 25            # 秒：還沒算完就放棄(房間會改用預設動作：抽牌)


async def ask(table: list[list[int]], hand: list[int], opened: bool, dry: bool) -> Optional[list[list[int]]]:
    p = await asyncio.create_subprocess_exec(
        sys.executable, '-m', 'games.rummy_ai', cwd=ROOT,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(p.communicate(json.dumps([table, hand, opened, dry]).encode()), LIMIT)
    finally:
        if p.returncode is None:
            p.kill()
    if p.returncode:
        raise RuntimeError(f'拉密電腦想到一半掛了: {err.decode(errors="replace")[-400:]}')
    return json.loads(out)


if __name__ == '__main__':
    if hasattr(os, 'nice'):
        os.nice(10)                                 # 讓音樂和 bot 優先
    from games.rummy import plan
    print(json.dumps(plan(*json.load(sys.stdin))))
