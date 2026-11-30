"""CI 版大众点评抓取：不依赖本地 profile，直接从 cookie 起。

cookie 用 secret DP_COOKIE（分号分隔的 key=value，浏览器 F12 复制）。
拿不到就直接跳过，不阻塞其他步骤。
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
OUT = ROOT / "feed" / "dp_raw.jsonl"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "Chrome/131.0.0.0 Safari/537.36")

CITY = {"1": "上海", "2": "北京", "4": "广州", "7": "深圳",
        "9": "成都", "8": "杭州", "16": "南京", "18": "西安"}

TARGETS = [
    ("1", "美食"), ("1", "小吃"), ("1", "火锅"), ("1", "本帮菜"),
    ("2", "美食"), ("2", "小吃"), ("4", "美食"), ("4", "粤菜"),
    ("7", "美食"), ("9", "美食"), ("9", "火锅"),
]


def extract(page) -> list[dict]:
    return page.evaluate("""
    () => {
        const out = [];
        for (const li of document.querySelectorAll('#shop-all-list li')) {
            const a = li.querySelector('a[href*="/shop/"]');
            if (!a) continue;
            const m = (a.getAttribute('href') || '').match(/\\/shop\\/([A-Za-z0-9]+)/);
            if (!m) continue;
            const txt = (li.innerText || '').replace(/\\r/g, '');
            const grab = (re) => { const x = txt.match(re); return x ? x[1].trim() : ''; };
            const star = li.querySelector('.comment .star, .nebula_star .star');
            const sm = star ? (star.className || '').match(/star_(\\d{2})/) : null;
            out.push({
                shop_id: m[1],
                name: (li.querySelector('.tit h4, .tit a, h4')?.innerText || '').trim()
                      || (txt.split('\\n')[0] || '').trim(),
                review: grab(/([\\d,]+)\\s*条评价/),
                price: grab(/人均\\s*[￥¥]\\s*(\\d+)/),
                score: sm ? sm[1] : '',
                category: grab(/人均[^\\n]*\\n([^\\n]+)/),
                region: grab(/商圈\\n([^\\n]+)/) || grab(/\\n([^\\n]*商圈)\\n/),
                dish: grab(/推荐菜[：:]\\s*([^\\n]+)/),
            });
        }
        return out;
    }""")


def main() -> int:
    raw = os.environ.get("DP_COOKIE", "").strip()
    if not raw:
        print("[skip] 没有 DP_COOKIE secret")
        return 0

    cookies = []
    for part in raw.split(";"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        for domain in (".dianping.com", ".meituan.com"):
            cookies.append({"name": k.strip(), "value": v.strip(),
                            "domain": domain, "path": "/"})

    t0 = time.time()
    rows = 0

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True,
                                    args=["--disable-blink-features=AutomationControlled",
                                          "--no-sandbox"])
        ctx = browser.new_context(user_agent=UA,
                                  viewport={"width": 1440, "height": 900},
                                  locale="zh-CN", timezone_id="Asia/Shanghai")
        ctx.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")
        ctx.add_cookies(cookies)
        page = ctx.new_page()

        OUT.parent.mkdir(parents=True, exist_ok=True)
        with OUT.open("a", encoding="utf-8") as fout:
            for city, kw in TARGETS:
                for pno in (1, 2):
                    try:
                        page.goto(f"https://www.dianping.com/search/keyword/"
                                  f"{city}/0_{kw}/p{pno}",
                                  wait_until="domcontentloaded", timeout=40000)
                        page.wait_for_timeout(2500)
                        if "verify" in page.url:
                            print(f"[{city}/{kw} p{pno}] 命中验证，跳过")
                            break
                        shops = extract(page)
                    except Exception as e:
                        print(f"[{city}/{kw} p{pno}] ERR {type(e).__name__}")
                        continue

                    for s in shops:
                        if not s.get("shop_id"):
                            continue
                        rec = {
                            "platform": "dp", "keyword": kw,
                            "city": CITY.get(city, city),
                            "shop_id": s["shop_id"], "name": s["name"],
                            "category": s.get("category", ""),
                            "region": s.get("region", ""),
                            "price": s.get("price", ""),
                            "score": s.get("score", ""),
                            "review_count": s.get("review", ""),
                            "signature_dish": s.get("dish", ""),
                            "url": f"https://www.dianping.com/shop/{s['shop_id']}",
                            "crawled_at": int(time.time()),
                        }
                        fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        rows += 1
                    fout.flush()
                    print(f"[{city}/{kw} p{pno}] {len(shops)} 家 累计 {rows}")
                    time.sleep(random.uniform(2.0, 3.6))

        browser.close()

    print(f"[+] 点评 {rows} 条，{(time.time()-t0)/60:.1f} 分钟")
    return 0


if __name__ == "__main__":
    sys.exit(main())
