"""从搜索页点卡片进详情，抓正文 + 首图。

关键：不要自己拼 /explore/{id}，会 302 到 404。
必须**点击卡片**，让页面自己带上 xsec_token 跳转。
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "Chrome/131.0.0.0 Safari/537.36")
ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "profile" / "xhs"
FEED = ROOT / "feed"
XHS = FEED / "xhs_raw.jsonl"
IMG_DIR = ROOT / "repo" / "images"

COOK = "炒烧蒸炖煮烤拌焖煎炸卤焯涮汆煨烩炝爆熘"

KEYWORDS = [
    "家常菜做法", "下饭菜", "一人食快手菜", "空气炸锅食谱", "减脂餐做法",
    "早餐简单", "汤的做法", "红烧肉做法", "鸡胸肉做法", "豆腐做法",
    "面条做法", "快手午餐", "上班带饭", "凉拌菜", "蒸菜", "炖菜",
    "糖醋", "水煮", "爆炒", "烤箱菜", "低卡餐", "便当", "早餐饼",
    "卤味", "咖喱", "焖饭", "炒饭", "饺子", "鱼的做法", "虾的做法",
    "排骨做法", "牛肉做法", "鸡肉做法", "素菜做法", "川菜做法",
]

DETAIL_JS = """
() => {
    const q = (s) => document.querySelector(s)?.innerText?.trim() || '';
    let desc = q('#detail-desc') || q('.desc') || q('.note-text');
    if (!desc) {
        const st = window.__INITIAL_STATE__ || {};
        const map = st.note?.noteDetailMap || {};
        const k = Object.keys(map)[0];
        desc = k ? (map[k]?.note?.noteCard?.desc || '') : '';
    }
    const imgs = Array.from(document.querySelectorAll('img')).map(i => i.src)
                 .filter(s => s.includes('sns-webpic'));
    return {
        title: q('#detail-title') || q('.title') || '',
        desc,
        author: q('.author-wrapper .username') || q('.username') || '',
        like: q('.like-wrapper .count'),
        collect: q('.collect-wrapper .count'),
        comment: q('.chat-wrapper .count'),
        imgs: [...new Set(imgs)],
        is404: location.href.includes('/404'),
    };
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
    if XHS.exists():
        for line in XHS.open(encoding="utf-8"):
            try:
                s.add(json.loads(line)["note_id"])
            except Exception:
                pass
    return s


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keyword", action="append")
    ap.add_argument("--pages", type=int, default=1)
    ap.add_argument("--per-page", type=int, default=15)
    ap.add_argument("--max-img", type=int, default=1)
    args = ap.parse_args()

    kws = args.keyword or KEYWORDS
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    seen = load_seen()
    print(f"[i] 已有 {len(seen)} 条")

    captured: list[str] = []
    new = imgs = 0
    t0 = time.time()

    with sync_playwright() as p:
        # 本地用持久化 profile + 系统 Chrome；CI 用 storage_state + 自带 chromium
        state_file = ROOT / "profile" / "xhs_state.json"
        local = bool(os.environ.get("LOCAL_CHROME")) or (
            PROFILE.exists() and any(PROFILE.iterdir())
            and sys.platform.startswith("win"))
        kw = {"headless": True,
              "args": ["--disable-blink-features=AutomationControlled",
                       "--no-sandbox"]}
        if local:
            kw["channel"] = "chrome"

        if local and PROFILE.exists():
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(PROFILE), viewport={"width": 1440, "height": 900},
                locale="zh-CN", timezone_id="Asia/Shanghai", user_agent=UA, **kw)
        elif state_file.exists():
            browser = p.chromium.launch(**kw)
            ctx = browser.new_context(
                storage_state=str(state_file), user_agent=UA,
                viewport={"width": 1440, "height": 900},
                locale="zh-CN", timezone_id="Asia/Shanghai")
        else:
            print("[skip] 既没有 profile/xhs 也没有 profile/xhs_state.json")
            return
        ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        pg.route("**/*", lambda r: r.abort()
                 if r.request.resource_type in {"media", "font"} else r.continue_())
        pg.on("request", lambda r: captured.append(r.url)
              if "sns-webpic" in r.url and r.url not in captured else None)

        with XHS.open("a", encoding="utf-8") as fout:
            for kw in kws:
                for pno in range(1, args.pages + 1):
                    try:
                        pg.goto("https://www.xiaohongshu.com/search_result"
                                f"?keyword={kw}&page={pno}",
                                wait_until="domcontentloaded", timeout=35000)
                        pg.wait_for_timeout(2000)
                        if "/login" in pg.url:
                            print("[!] 登录失效")
                            return
                        n = pg.locator("section.note-item").count()
                    except Exception as e:
                        print(f"[{kw} p{pno}] 列表 ERR {type(e).__name__}")
                        continue

                    hit = 0
                    for idx in range(min(n, args.per_page)):
                        # 每次回到列表页（点卡片会跳走）
                        if "/search_result" not in pg.url:
                            try:
                                pg.go_back(wait_until="domcontentloaded", timeout=20000)
                                pg.wait_for_timeout(1200)
                            except Exception:
                                break
                        try:
                            cards = pg.locator("section.note-item")
                            if idx >= cards.count():
                                break
                            captured.clear()
                            cards.nth(idx).click()
                            pg.wait_for_timeout(2200)
                        except Exception:
                            continue

                        try:
                            d = pg.evaluate(DETAIL_JS)
                        except Exception:
                            continue
                        if d.get("is404"):
                            continue
                        desc = d.get("desc") or ""
                        if not is_recipe(desc):
                            continue

                        m = re.search(r"/explore/([0-9a-f]{24})", pg.url)
                        if not m:
                            continue
                        nid = m.group(1)
                        if nid in seen:
                            continue

                        rec = {
                            "platform": "xhs", "keyword": kw, "note_id": nid,
                            "title": d.get("title", ""),
                            "author": d.get("author", ""),
                            "desc": desc,
                            "liked": parse_count(d.get("like")),
                            "collected": parse_count(d.get("collect")),
                            "comment": parse_count(d.get("comment")),
                            "is_recipe": True,
                            "url": f"https://www.xiaohongshu.com/explore/{nid}",
                            "crawled_at": int(time.time()),
                        }

                        urls = list(dict.fromkeys((d.get("imgs") or []) + captured))
                        got = 0
                        for u in urls:
                            if got >= args.max_img:
                                break
                            try:
                                resp = ctx.request.get(u, headers={
                                    "Referer": "https://www.xiaohongshu.com/"},
                                    timeout=20000)
                                b = resp.body()
                                isimg = (b[:2] == b"\xff\xd8" or b[:2] == b"\x89P"
                                         or b[:4] == b"RIFF")
                                if resp.status == 200 and isimg and len(b) > 8000:
                                    ext = ".jpg" if b[:2] == b"\xff\xd8" else (
                                          ".png" if b[:2] == b"\x89P" else ".webp")
                                    name = f"{nid}{ext}"
                                    (IMG_DIR / name).write_bytes(b)
                                    rec.setdefault("images", []).append(f"images/{name}")
                                    rec["image"] = f"images/{name}"
                                    got += 1
                                    imgs += 1
                            except Exception:
                                continue

                        fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        fout.flush()
                        seen.add(nid)
                        new += 1
                        hit += 1
                        time.sleep(random.uniform(0.4, 0.9))

                    print(f"[{kw} p{pno}] {n} 卡片 → +{hit}  (累计 {new}, 图 {imgs}, "
                          f"{(time.time()-t0)/60:.1f}min)")
                    time.sleep(random.uniform(1.5, 3.0))

        ctx.close()

    print(f"\n[+] 新增 {new} 条，首图 {imgs} 张，{(time.time()-t0)/60:.1f} 分钟")


if __name__ == "__main__":
    main()
