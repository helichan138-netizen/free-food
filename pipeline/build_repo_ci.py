"""CI 版构建 v2：用放宽后的菜名规则 + 合集拆分。

从 extract_v2.py 抽规则，避免两份代码漂移。
产物写到仓库根：README.md / dishes/*.md / feed.json
"""
from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))

from extract_v3 import build_dishes, read_jsonl   # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FEED = ROOT / "feed"

SAFE = re.compile(r"[^\w\u4e00-\u9fa5]+")


def build_shops() -> list[dict]:
    out: dict[str, dict] = {}
    for r in read_jsonl(FEED / "dp_raw.jsonl"):
        sid = str(r.get("shop_id") or "")
        if not sid or sid in out:
            continue

        def num(v, div=1.0):
            try:
                f = float(v) if v not in (None, "", "-") else None
                return f / div if f is not None else None
            except (TypeError, ValueError):
                return None

        price = num(r.get("price"))
        sc = num(r.get("score"))
        rating = sc / 10.0 if sc and sc > 5 else sc
        try:
            rev = int(float(re.sub(r"[^\d.]", "", str(r.get("review_count") or "")))) \
                if r.get("review_count") else 0
        except (TypeError, ValueError):
            rev = 0
        cat = (r.get("category") or "").strip()
        region = (r.get("region") or "").strip()
        if "|" in cat:
            c, _, rest = cat.partition("|")
            cat, region = c.strip(), region or rest.strip()
        out[sid] = {
            "id": sid, "name": (r.get("name") or "").strip(),
            "city": r.get("city") or "", "region": region, "category": cat,
            "price": price, "rating": rating, "review_count": rev,
            "dish": (r.get("signature_dish") or "").strip(),
            "url": r.get("url") or f"https://www.dianping.com/shop/{sid}",
            "score": round((rating or 4.0) * 100 + math.log1p(rev) * 10, 2),
        }
    return sorted(out.values(), key=lambda x: -x["score"])


def md_for(d: dict) -> str:
    stars = "★" * max(1, min(5, d["difficulty"]))
    ing = "\n".join(f"- {x}" for x in d["ingredients"])
    steps = "\n".join(f"{i}. {s}" for i, s in enumerate(d["steps"], 1))
    src = f"\n> 来源：{d['author']}　{d['url']}\n" if d.get("url") else ""
    note = "\n> 来自合集笔记，步骤为通用做法。\n" if d.get("kind") == "collection" else ""
    # 首图：GitHub Pages 上按相对路径引用
    img = f"\n![{d['name']}](../{d['image']})\n" if d.get("image") else ""
    return "\n".join([
        f"# {d['name']}的做法", "",
        f"{d['name']}，约 {d['minutes']} 分钟。{src}{note}",
        img,
        f"预估烹饪难度：{stars}", "",
        "## 必备原料和工具", "", ing, "",
        "## 计算", "", "以下为一份的用量。", "", ing, "",
        "## 操作", "", steps, "",
    ])


def main() -> None:
    dishes = build_dishes(read_jsonl(FEED / "xhs_raw.jsonl"))
    shops = build_shops()

    ddir = ROOT / "dishes"
    ddir.mkdir(exist_ok=True)
    # 清掉上一轮的产物，避免旧菜名残留在仓库里
    for old in ddir.glob("*.md"):
        old.unlink()

    links, seen = [], set()
    used_imgs = set()
    for d in dishes:
        sl = SAFE.sub("", d["name"]) or "dish"
        base, n = sl, 1
        while sl in seen:
            n += 1
            sl = f"{base}{n}"
        seen.add(sl)
        (ddir / f"{sl}.md").write_text(md_for(d), encoding="utf-8")
        links.append(f"- [{d['name']}](dishes/{sl}.md)")
        if d.get("image"):
            used_imgs.add(d["image"].split("/", 1)[-1])

    (ROOT / "README.md").write_text(
        "# 美食雷达 · 菜谱与店铺数据\n\n"
        f"更新于 {time.strftime('%Y-%m-%d %H:%M')}\n\n"
        f"## 菜谱（小红书，{len(dishes)} 道）\n\n" + "\n".join(links) + "\n",
        encoding="utf-8")

    payload = {"generated_at": time.strftime("%Y-%m-%d %H:%M"),
               "dishes": dishes, "shops": shops}
    (ROOT / "feed.json").write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8")

    from collections import Counter
    kinds = Counter(d["source"] for d in dishes)
    # 删掉没被任何 md 引用的图，避免仓库膨胀
    idir = ROOT / "images"
    pruned = 0
    if idir.exists():
        for f in idir.iterdir():
            if f.is_file() and f.name not in used_imgs:
                f.unlink()
                pruned += 1
    print(f"[+] 菜谱 {len(dishes)} 道 {dict(kinds)} / 店铺 {len(shops)} 家 "
          f"/ 图 {len(used_imgs)} 张（清理 {pruned}）")


if __name__ == "__main__":
    main()
