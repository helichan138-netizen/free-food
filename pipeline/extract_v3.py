"""把 dig_name + 合集拆分 + 步骤提取合成一个入口，给 CI 和本地共用。

产出 [{name, minutes, ingredients, steps, author, url, kind, ...}]
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable

from dig_name import dig_name, _ok_dish, _clean, COLLECTION, WATER  # noqa: E402

COOK = "炒烧蒸炖煮烤拌焖煎炸卤焯涮汆煨烩炝爆熘"
ING_RE = re.compile(r"^.{1,14}?\s*[:：]?\s*[\d一二三四五六七八九十半两]+\s*"
                    r"(?:g|克|勺|ml|毫升|个|根|片|瓣|颗|只|把|条|块|斤|两|杯|碗|适量|少许)")
MIN_RE = re.compile(r"(\d+)\s*(?:分钟|min)")

ROOT = Path(__file__).resolve().parent.parent
XHS = ROOT / "feed" / "xhs_raw.jsonl"

# 复用 dig_name 里的正则
STEP_RE2 = re.compile(r"^\s*(?:\d+[.、)）]|[①②③④⑤⑥⑦⑧⑨⑩]|[1-9]️⃣|第[一二三四五六七八九十]{1,3}步)")


def read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    out = []
    for line in p.open(encoding="utf-8"):
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


ING_HEADER = re.compile(
    r"^\s*(?:[🛒🥣🍳👩‍🍳✅🌟]*\s*)?(?:食材|材料|配料|用料|主料|辅料|原料|所需材料)"
    r"\s*(?:准备|清单|如下)?\s*[:：]?\s*$")
ING_INLINE = re.compile(
    r"^\s*(?:[🛒🥣🍳👩‍🍳✅🌟]*\s*)?(?:食材|材料|配料|用料|主料|辅料|原料)"
    r"\s*(?:准备|清单)?\s*[:：]\s*(.+)$")


def parse_ingredients(desc: str) -> list[str]:
    """三路：
       1) `🛒 食材准备` 下一行是顿号串 → 切开
       2) `食材：A、B、C` 同一行 → 切开
       3) 逐行 `- 茄子 200g` 列表
    """
    lines = [l.rstrip() for l in (desc or "").splitlines()]
    out: list[str] = []

    for i, ln in enumerate(lines):
        m = ING_INLINE.match(ln)
        block: list[str] = []
        if m:
            block = [m.group(1)]
        elif ING_HEADER.match(ln):
            block = lines[i + 1: i + 5]
        if not block:
            continue
        for b in block:
            b = b.strip()
            if not b:
                continue
            if re.search(r"(?:做法|步骤|操作|小技巧|技巧|提示|教程)", b[:10]):
                break
            for part in re.split(r"[、，,;；]\s*", b):
                part = re.sub(r"^[·•\-*\s]+", "", part).strip(" 。.！!😋🥢🍚✨🔥")
                if not (2 <= len(part) <= 24):
                    continue
                if re.search(r"\d", part) or re.search(
                        r"(适量|少许|半个|小半|一把|几个|若干)", part):
                    out.append(part)
                elif 2 <= len(part) <= 8 and not re.search(r"[！？]", part):
                    out.append(part)
        if len(out) >= 3:
            return out[:20]
        out = []

    for ln in lines:
        s = re.sub(r"^[·•\-*\s]+", "", ln).strip()
        if ING_RE.match(s) and 2 <= len(s) <= 40:
            out.append(s)
        if len(out) >= 20:
            break
    return out[:20]


def split_recipe(desc: str):
    lines = [l.strip() for l in re.split(r"[\r\n]+", desc) if l.strip()]
    ings, steps, minutes = [], [], None
    ings = parse_ingredients(desc)
    for ln in lines:
        clean = STEP_RE2.sub("", ln).strip()
        clean = re.sub(r"^[✅📝💡🔥🥬👉·\-*\s]*\d{0,2}[.、)）]?\s*", "", clean).strip()
        if not clean:
            continue
        if (STEP_RE2.match(ln) or (8 <= len(clean) <= 220 and any(w in clean for w in COOK))):
            if len(steps) < 20:
                steps.append(clean)
        if minutes is None:
            m = MIN_RE.search(ln)
            if m:
                minutes = int(m.group(1))
    if minutes is None:
        allm = [int(x) for x in MIN_RE.findall(desc)]
        minutes = max(allm) if allm else 20
    return ings, steps, max(3, min(minutes, 240))


def _usable_ings(ings: list[str]) -> list[str]:
    out = []
    for s in ings:
        if len(s) > 32:
            continue
        if re.search(r"[，。！？；]", s):
            continue
        if any(w in s for w in ("不想", "如果", "所以", "而且", "但是", "已经",
                                "真的", "时候", "开始", "可以", "推荐", "分享")):
            continue
        out.append(s)
    return out


def _usable_steps(steps: list[str]) -> list[str]:
    out = []
    # 散文词：感叹、口味评价、营销词
    PROSE = ("真的", "绝", "天花板", "谁懂", "太香", "好吃", "下饭",
             "不用", "在家就能", "说真的", "尤其是", "一口", "停不下来",
             "满足", "安排", "值得", "必学", "建议", "记得", "收藏")
    for s in steps:
        s = re.sub(r"^\d{1,2}[\s.、)）]+", "", s).strip()
        if not s:
            continue
        if "#" in s[:24]:
            continue
        if len(s) > 200:
            continue
        if len(re.findall(r"[、]", s)) >= 4:
            continue
        if any(w in s for w in ("整理出来", "所以我把", "如果你也", "收藏起来",
                                "真的不想", "评论区", "关注我", "点赞")):
            continue
        # 必须像操作：有动词或数字，且不像纯评价
        has_verb = any(w in s for w in COOK) or re.search(r"(?:放入|加入|倒入|倒入|备用|出锅|腌制|切|洗净|小火|大火|中火)", s)
        if not has_verb:
            continue
        if any(w in s[:12] for w in PROSE) and not re.search(r"(?:放入|加入|倒入|切|炒|煮|煎)", s):
            continue
        out.append(s)
    return out


def split_collection(desc: str) -> list[str]:
    """从「顿号并列 ≥3」的行里取菜名。"""
    names: list[str] = []
    for chunk in re.split(r"[\r\n]+", desc):
        chunk = chunk.strip()
        if not chunk or STEP_RE2.match(chunk) or chunk.endswith(("：", ":")):
            continue
        bare = re.sub(r"^[▫️•·\-\*\s]+", "", chunk)
        parts = [p for p in re.split(r"[、，,▫️•·]\s*", bare) if p.strip()]
        if len(parts) < 3:
            continue
        run: list[str] = []
        for p in parts:
            c = _clean(p)
            if _ok_dish(c):
                run.append(c)
            else:
                if len(run) >= 3:
                    names.extend(run)
                run = []
        if len(run) >= 3:
            names.extend(run)
    seen, out = set(), []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out[:30]


def build_dishes(rows: Iterable[dict]) -> list[dict]:
    best: dict[str, dict] = {}
    for r in rows:
        desc = r.get("desc") or ""
        if len(desc) < 40:
            continue
        title = r.get("title") or ""
        ings, steps, minutes = split_recipe(desc)
        name, src = dig_name(title, desc)

        liked = int(r.get("liked") or 0)
        coll = int(r.get("collected") or 0)
        heat = liked + coll * 2

        # 合集优先拆
        if COLLECTION.search(title) or re.search(r"\d+\s*[道款种]", title):
            parts = split_collection(desc)
            if len(parts) >= 3:
                good_ings = _usable_ings(ings)
                good_steps = _usable_steps(steps)
                for p in parts:
                    item = {
                        "name": p, "minutes": minutes,
                        "ingredients": good_ings or [p],
                        "steps": good_steps[:8] or [f"按合集通用做法烹饪{p}"],
                        "author": r.get("author") or "",
                        "url": r.get("url") or "",
                        "liked": liked, "collected": coll, "heat": heat,
                        "difficulty": 2, "source": "小红书·合集",
                        "kind": "collection",
                    }
                    if p not in best or heat > best[p]["heat"]:
                        best[p] = item
                continue

        if not name:
            continue
        if len(steps) < 1 and len(ings) < 1:
            continue

        _img = r.get("image") or ""
        item = {
            "name": name, "minutes": minutes,
            "ingredients": _usable_ings(ings) or ["见原帖"],
            "steps": _usable_steps(steps) or ["见原帖"],
            "author": r.get("author") or "", "url": r.get("url") or "",
            "liked": liked, "collected": coll, "heat": heat,
            "difficulty": 3 if len(steps) >= 6 else (2 if len(steps) >= 3 else 1),
            "source": "小红书", "kind": "recipe", "name_from": src,
            "image": _img if _img.startswith("images/") else "",
        }
        if name not in best or heat > best[name]["heat"]:
            best[name] = item
    return sorted(best.values(), key=lambda x: -x["heat"])


if __name__ == "__main__":
    ds = build_dishes(read_jsonl(XHS))
    from collections import Counter
    print(f"菜谱 {len(ds)} 道", Counter(d["source"] for d in ds),
          Counter(d.get("name_from") for d in ds if d.get("name_from")))
    for d in ds[:12]:
        print(f"  {d['name']:<16} {len(d['ingredients'])}食材 {len(d['steps'])}步 [{d['kind']}]")
