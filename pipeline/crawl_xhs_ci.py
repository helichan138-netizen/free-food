"""CI 版：从 storage_state 起浏览器抓小红书。

和本地 crawl_v3.py 的区别：
  - 不用 persistent profile（CI 里没那东西），改用 storage_state
  - 关键词表更长，翻页更深
  - 只在拿到 web_session 时才跑
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "profile" / "xhs_state.json"
OUT = ROOT / "feed" / "xhs_raw.jsonl"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "Chrome/131.0.0.0 Safari/537.36")
COOK = "炒烧蒸炖煮烤拌焖煎炸卤焯涮汆煨烩炝爆熘"

KEYWORDS = [
    "家常菜做法", "下饭菜", "一人食快手菜", "空气炸锅食谱", "减脂餐做法",
    "早餐简单", "汤的做法", "红烧肉做法", "鸡胸肉做法", "豆腐做法",
    "面条做法", "快手午餐", "上班带饭", "凉拌菜", "蒸菜", "炖菜",
    "糖醋", "水煮", "爆炒", "烤箱菜", "低卡餐", "便当", "早餐饼",
    "卤味", "咖喱", "焖饭", "炒饭", "饺子", "鱼的做法", "虾的做法",
    "排骨做法", "牛肉做法", "猪肉做法", "鸡肉做法", "素菜做法",
    "川菜做法", "粤菜做法", "湘菜做法", "东北菜", "江浙菜",
    "宿舍做饭", "独居做饭", "周末备餐", "减脂餐便当", "一人食晚餐",
]

FETCH_DESC = r"""
async (nid) => {
    try {
        const r = await fetch('/explore/' + nid, {credentials: 'include'});
        const html = await r.text();
        const blocked = html.indexOf('当前笔记暂时无法浏览') >= 0;
        const grab = (re) => {
            const m = html.match(re);
            if (!m) return null;
            let s = m[1];
            try { s = JSON.parse('"' + s + '"'); } catch (e) {}
            return s;
        };
        return {
            status: r.status,
            blocked,
            title: grab(/"title":"((?:[^"\\]|\\.){2,120})"/),
            desc: grab(/"desc":"((?:[^"\\]|\\.){20,4000})"/),
            likes: grab(/"likedCount":"(\d+)"/),
        };
    } catch (e) { return {status: -1, blocked: false, desc: null}; }
}
"""


def parse_count(t) -> int:
    t = str(t or "").strip().replace(",", "")
    m = re.match(r"([\d.]+)\s*(万|w|W|k|K)?", t)
    if not m:
        return 0
    v = float(m.group(1))
    if m.group(2) in ("万", "w", "W"):
        v *= 10000
    elif m.group(2) in ("k", "K"):
        v *= 1000
    return int(v)


def is_recipe(desc: str) -> bool:
    if not desc or len(desc) < 40:
        return False
    steps = len(re.findall(r"(?:^|\n)\s*(?:\d+[.、)]|[①②③④⑤⑥⑦⑧⑨⑩]|[1-9]️⃣)", desc))
    cook = sum(1 for w in COOK if w in desc)
    ing = len(re.findall(r"\d+\s*(?:g|克|勺|ml|毫升|个|根|片|瓣|颗|只|把)", desc))
    return (steps >= 2 and cook >= 1) or (ing >= 3 and cook >= 1)


def load_seen() -> set[str]:
    s = set()
    if OUT.exists():
        for line in OUT.open(encoding="utf-8"):
            try:
                s.add(json.loads(line)["note_id"])
            except Exception:
                pass
    return s


def block(route):
    try:
        if route.request.resource_type in {"image", "media", "font", "stylesheet", "imageset"}:
            route.abort()
        else:
            route.continue_()
    except Exception:
        pass


def main() -> int:
    if not STATE.exists():
        print("[skip] 没有 profile/xhs_state.json")
        return 0
    state = json.loads(STATE.read_text(encoding="utf-8"))
    if not any(c.get("name") == "web_session" for c in state.get("cookies", [])):
        print("[skip] state 里没有 web_session")
        return 0

    seen = load_seen()
    print(f"[i] 已有 {len(seen)} 条，关键词 {len(KEYWORDS)} 个")

    t0 = time.time()
    new = tried = 0

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"])
        ctx = browser.new_context(
            storage_state=str(STATE), user_agent=UA,
            viewport={"width": 1440, "height": 900},
            locale="zh-CN", timezone_id="Asia/Shanghai")
        ctx.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")
        pg = ctx.new_page()
        pg.route("**/*", block)

        OUT.parent.mkdir(parents=True, exist_ok=True)
        with OUT.open("a", encoding="utf-8") as fout:
            for kw in KEYWORDS:
                for pno in (1, 2):
                    try:
                        pg.goto("https://www.xiaohongshu.com/search_result"
                                f"?keyword={kw}&page={pno}",
                                wait_until="domcontentloaded", timeout=35000)
                        pg.wait_for_timeout(1500)
                        if "/login" in pg.url:
                            print("[!] 登录态失效，退出")
                            return 0
                        cards = pg.evaluate("""
                        () => Array.from(document.querySelectorAll('a[href*="/explore/"]'))
                            .map(a => {
                                const box = a.closest('section.note-item, .note-item') || a;
                                const t = (s) => box.querySelector(s)?.innerText?.trim() || '';
                                return {href: a.getAttribute('href'),
                                        title: t('.title') || t('.note-title') || '',
                                        author: t('.name') || '',
                                        like: t('.like-wrapper .count') || ''};
                            })""")
                    except Exception as e:
                        print(f"[{kw} p{pno}] 列表 ERR {type(e).__name__}")
                        continue

                    hit = 0
                    for c in cards:
                        nid = (c.get("href") or "").split("/")[-1].split("?")[0]
                        if len(nid) != 24 or nid in seen:
                            continue
                        tried += 1
                        try:
                            r = pg.evaluate(FETCH_DESC, nid)
                        except Exception:
                            continue
                        desc = r.get("desc") or ""
                        if r.get("blocked") or not is_recipe(desc):
                            continue
                        rec = {
                            "platform": "xhs", "keyword": kw, "note_id": nid,
                            "title": c.get("title") or r.get("title") or "",
                            "author": c.get("author") or "",
                            "desc": desc,
                            "liked": parse_count(c.get("like") or r.get("likes")),
                            "collected": 0, "comment": 0, "is_recipe": True,
                            "url": f"https://www.xiaohongshu.com/explore/{nid}",
                            "crawled_at": int(time.time()),
                        }
                        fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        fout.flush()
                        seen.add(nid)
                        new += 1
                        hit += 1
                        if hit % 10 == 0:
                            time.sleep(random.uniform(0.3, 0.8))
                    if hit:
                        print(f"[{kw} p{pno}] +{hit}  累计 {new}/{tried}")
                    time.sleep(random.uniform(1.2, 2.4))

        browser.close()

    print(f"[+] 新增 {new} 条 / 试 {tried} 条，{(time.time()-t0)/60:.1f} 分钟")
    return 0


if __name__ == "__main__":
    sys.exit(main())
