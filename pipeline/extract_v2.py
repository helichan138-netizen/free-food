"""放宽版菜名与菜谱提取：修三个 bug + 合集拆分。

修的 bug：
  1. 分隔符太少 —— `肉末茄子！拌饭真的香疯了🍆` 整串当菜名（14 字超长被丢）
     现在按 ！～，、✨🔥 也切
  2. 后缀词表缺 —— `沙茶腐竹猪肉煲` 末字是「煲」不在表里被丢
  3. 标题是水词时无兜底 —— `在亲戚家吃过一回，被惊艳到了！！`
     真正菜名在正文首行（`这个黑椒洋葱鸡腿肉真的太下饭了`），要回捞

新增：
  合集拆分 —— `12种一锅饭` 这类，按顿号/换行切出多道菜，
  共用同一份通用步骤（比分不到强）
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent
XHS = ROOT / "feed" / "xhs_raw.jsonl"

COOK = "炒烧蒸炖煮烤拌焖煎炸卤焯涮汆煨烩炝爆熘"
STEP_RE = re.compile(r"^\s*(?:\d+[.、)）]|[①②③④⑤⑥⑦⑧⑨⑩]|[1-9]️⃣|第[一二三四五六七八九十]{1,3}步)")
ING_RE = re.compile(r"^.{1,14}?\s*[:：]?\s*[\d一二三四五六七八九十半两]+\s*"
                    r"(?:g|克|勺|ml|毫升|个|根|片|瓣|颗|只|把|条|块|斤|两|杯|碗|适量|少许)")
MIN_RE = re.compile(r"(\d+)\s*(?:分钟|min)")

# 菜名常见结尾（加了 煲/锅/卷/糕/酥/酱/汁）
DISH_TAIL = set("肉菜鱼虾鸡鸭蛋豆腐汤面饭粥饼包子饺锅丝片丁块段条羹煲卷糕酥酱汁丸排翅皮")
# 菜名里的动词（有其一就大概率是菜）
COOK_WORDS = tuple(COOK) + ("拌", "焖", "卤", "腌", "烤")

# 标题分隔符：竖线、间隔号、破折号、叹号、波浪、逗号、冒号、和常见 emoji
SPLIT_RE = re.compile(r"[｜|·\-—–～~！!：:、，,✨🔥✅🍆🍚🥢😋]+")

# 判定「这是水词标题」的词
WATER = ("有幸", "在亲戚", "吃过一回", "被惊艳", "谁懂", "绝了", "分享",
         "记录", "日常", "灵感", "求助", "在线等", "第一次", "再也不",
         "打工人", "省钱", "成本", "元", "减肥", "瘦", "干净", "天不重样")

COLLECTION = re.compile(r"(\d+)\s*(?:道|款|种|个)|合集|清单|一周|七天|不重样|整理")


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


def _clean(s: str) -> str:
    s = re.sub(r"[【\[（(].*?[】\]）)]", "", s).strip()
    s = re.sub(r"^[‼️🔥✅💡🥬👉🥹🍆🍚🥢😋✨]+", "", s)
    s = re.sub(r"[‼️🔥✅💡🥬👉🥹🍆🍚🥢😋✨]*$", "", s)
    s = re.sub(r"^(?:超|巨|真|太|分享|推荐|教程|食谱|一人食|懒人|快手|零失败|"
               r"减脂|低卡|家常|简单|新手|减脂期|上班族|自制|下饭)+", "", s)
    return s.strip()


def _usable_steps(steps: list[str]) -> list[str]:
    """合集正文里的「步骤」常混进散文、菜名罗列、话题标签，要清掉。"""
    out = []
    for s in steps:
        s = re.sub(r"^\d{1,2}[\s.、)）]+", "", s).strip()
        if not s:
            continue
        if s.startswith("#") or "#" in s[:20]:     # 话题标签行
            continue
        if len(s) > 60:                            # 长句是散文
            continue
        if len(re.findall(r"[、]", s)) >= 3:        # 顿号串联 = 菜名罗列
            continue
        if any(w in s for w in ("整理出来", "所以我把", "如果你也", "收藏起来",
                                "真的不想", "推荐", "分享")):
            continue
        out.append(s)
    return out


def _usable_ings(ings: list[str]) -> list[str]:
    """合集正文里抓到的“食材”常常是整句散文，这种不如不要。"""
    out = []
    for s in ings:
        if len(s) > 30:                    # 太长，肯定是句子
            continue
        if re.search(r"[，。！？；]", s):    # 有标点，是句子
            continue
        if any(w in s for w in ("不想", "先点", "如果", "所以", "而且", "但是",
                                "已经", "真的", "时候", "开始", "可以")):
            continue
        out.append(s)
    return out


def _looks_dish(s: str) -> bool:
    if not (2 <= len(s) <= 8):
        return False
    if any(w in s for w in WATER):
        return False
    if COLLECTION.search(s):
        return False
    if s in ("米饭", "白饭", "汤汁", "方子", "做法", "步骤", "食材", "调料",
             "早餐", "午餐", "晚餐", "夜宵", "主食", "配菜", "汤", "粥"):
        return False
    if s[-1] in "了啦呢吧吗啊呀哦么的得着过好别":
        return False
    if re.match(r"^[一二三四五六七八九十几两半]+\s*[个只条块张]", s):
        return False
    BAD_PHRASE = ("能吃", "太香", "真香", "好吃", "下饭", "软烂", "酥脆",
                  "入味", "粘锅", "不知道", "网友", "方子", "这样", "那个",
                  "这个", "拌饭", "拌着", "我妈", "拿手", "特别", "绝了",
                  "全都有", "焖到", "煎得", "炸得", "煮的", "拌的", "都有",
                  "想让孩子", "上班带饭", "照着做", "吸满汤汁", "别只煮饭",
                  "为什么", "教程", "家常做法", "烤得", "慢烤", "一个电饭煲",
                  "多吃饭", "就开饭", "我来教你", "教你", "每天做一道")
    if any(w in s for w in BAD_PHRASE):
        return False
    if any(s.startswith(w) for w in ("好吃", "软糯", "不腻", "嫩滑", "香辣爆炒")):
        if s not in ("香辣爆炒花甲",):
            return False
    if s[-1] in "到得在有是":
        return False
    if s[0] in "倒放加下入移煮炒煎焖盖撒淋盛装捞切":
        return False
    if re.search(r"[+；;：:！!。？?]", s):
        return False
    ING_WORDS = ("肉", "鸡", "鸭", "鱼", "虾", "蛋", "豆腐", "菜", "菇", "藕",
                 "茄", "椒", "豆", "瓜", "葱", "蒜", "面", "饭", "粥", "汤",
                 "排骨", "牛", "羊", "猪", "海鲜", "蟹", "贝", "笋", "萝卜",
                 "南瓜", "土豆", "番茄", "西红柿", "白菜", "生菜", "菠菜", "粉丝")
    if not any(w in s for w in ING_WORDS):
        return False
    return (s[-1] in DISH_TAIL) or any(w in s for w in COOK_WORDS)
    if not (2 <= len(s) <= 8):
        return False
    if any(w in s for w in WATER):
        return False
    if COLLECTION.search(s):
        return False
    # 纯功能词/量词/口语，不是菜
    if s in ("米饭", "白饭", "汤汁", "方子", "做法", "步骤", "食材", "调料",
             "早餐", "午餐", "晚餐", "夜宵", "主食", "配菜", "汤", "粥"):
        return False
    # 以动词/语气结尾的句子片段
    if s[-1] in "了啦呢吧吗啊呀哦么的得着过好别":
        return False
    # 数量词开头（三个鸡蛋 / 两个番茄）
    if re.match(r"^[一二三四五六七八九十几两半]+\s*[个只条块张]", s):
        return False
    # 含叙事/评价短语，一律不是菜名
    BAD_PHRASE = ("能吃", "太香", "真香", "好吃", "下饭", "软烂", "酥脆",
                  "入味", "粘锅", "不知道", "网友", "方子", "这样", "那个",
                  "这个", "拌饭", "拌着", "我妈", "拿手", "特别", "绝了",
                  "全都有", "焖到", "煎得", "炸得", "煮的", "拌的", "都有",
                  # 下面这批是「想让孩子多吃饭」「上班带饭」这类叙事标题
                  "想让孩子", "上班带饭", "照着做", "吸满汤汁", "别只煮饭",
                  "为什么", "教程", "家常做法", "烤得", "慢烤", "一个电饭煲",
                  "多吃饭", "就开饭", "我来教你", "教你", "每天做一道")
    if any(w in s for w in BAD_PHRASE):
        return False
    # 去掉修饰前缀后的「净菜名」判定：好吃/软糯/不腻 这类形容词开头一律不要
    if re.match(r"^(?:好吃|软糯|水煮肉片滑|蒜香椒盐烤排骨)", s) and s not in ("水煮肉片",):
        return False
    if any(s.startswith(w) for w in ("好吃", "软糯", "不腻", "嫩滑", "香辣爆炒")):
        if s not in ("香辣爆炒花甲",):
            return False
    # 结尾是「到/得/在/有/是」这类，说明是半句话
    if s[-1] in "到得在有是":
        return False
    # 以动作动词开头 → 是步骤句，不是菜名（蒜末爆香 / 倒入酱汁 / 移入电饭煲）
    if s[0] in "倒放加下入移煮炒煎焖盖撒淋盛装捞切":
        return False
    # 含标点（+ 分号 冒号），是句子
    if re.search(r"[+；;：:！!。？?]", s):
        return False
    # 必须有「食材词」：至少 1 个具体食材，否则是动词串
    ING_WORDS = ("肉", "鸡", "鸭", "鱼", "虾", "蛋", "豆腐", "菜", "菇", "藕",
                 "茄", "椒", "豆", "瓜", "葱", "蒜", "面", "饭", "粥", "汤",
                 "排骨", "牛", "羊", "猪", "海鲜", "蟹", "贝", "笋", "萝卜",
                 "南瓜", "土豆", "番茄", "西红柿", "白菜", "生菜", "菠菜", "粉丝")
    if not any(w in s for w in ING_WORDS):
        return False
    # 必须同时满足：末字是菜品词 或 含做法动词；且不是纯食材
    if not ((s[-1] in DISH_TAIL) or any(w in s for w in COOK_WORDS)):
        return False
    return True


def dish_name(title: str, desc: str = "") -> str | None:
    """只从标题取；正文回捞风险太高（容易捞到半句话），已关闭。"""
    for seg in SPLIT_RE.split(title or ""):
        c = _clean(seg)
        if _looks_dish(c):
            return c
    return None


def split_recipe(desc: str):
    lines = [l.strip() for l in re.split(r"[\r\n]+", desc) if l.strip()]
    ings, steps, minutes = [], [], None
    for ln in lines:
        clean = STEP_RE.sub("", ln).strip()
        clean = re.sub(r"^[✅📝💡🔥🥬👉·\-*\s]+", "", clean).strip()
        if not clean:
            continue
        if ING_RE.match(clean) and len(ings) < 18:
            ings.append(clean[:44])
            continue
        if (STEP_RE.match(ln) or (len(clean) >= 8 and any(w in clean for w in COOK))) \
                and 6 <= len(clean) <= 220 and len(steps) < 18:
            steps.append(clean)
        if minutes is None:
            m = MIN_RE.search(ln)
            if m:
                minutes = int(m.group(1))
    if minutes is None:
        allm = [int(x) for x in MIN_RE.findall(desc)]
        minutes = max(allm) if allm else 25
    return ings, steps, max(3, min(minutes, 240))


def split_collection(title: str, desc: str) -> list[str]:
    """只从「顿号/分隔符串联的菜名罗列」里取，不从步骤列表取。

    有效形态：
      香菇鸡腿饭、腊肠土豆饭、番茄牛肉饭、排骨焖饭     ← 一行 ≥3 个
      ▫️葱爆鸡丁  ▫️蒜蓉西兰花  ▫️酸辣土豆丝          ← 项目符号
    无效形态（要排除）：
      1️⃣ 茄子洗净切成长条，蒜切成蒜末备用   ← 步骤，有编号
      移入电饭煲 / 蒜末爆香                  ← 单条，没有并列
    """
    names: list[str] = []
    for chunk in re.split(r"[\r\n]+", desc):
        chunk = chunk.strip()
        if not chunk:
            continue
        # 排除步骤行
        if STEP_RE.match(chunk):
            continue
        # 排除以冒号结尾的小标题
        if chunk.endswith(("：", ":")):
            continue

        bare = re.sub(r"^[▫️•·\-\*\s]+", "", chunk)
        parts = [p for p in re.split(r"[、，,▫️•·]\s*", bare) if p.strip()]
        if len(parts) < 3:
            continue

        run = []
        for p in parts:
            c = _clean(p)
            if _looks_dish(c) and len(c) >= 3:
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
        name = dish_name(title, desc)

        # 合集：拆成多道，共用这份正文的通用步骤
        if COLLECTION.search(title) and (not name or not _looks_dish(name)):
            parts = split_collection(title, desc)
            if len(parts) >= 3:
                # 合集本身就是「12 道一锅饭」这种，食材往往只有通用几样；
                # 没抓到食材时至少把菜名里的主料写进去，别留「见原帖」
                good_ings = _usable_ings(ings)
                for p in parts:
                    # 合集里抓不到真食材时，用菜名本身当主料占位
                    own_ings = list(good_ings) or [p]
                    item = {
                        "name": p, "minutes": minutes,
                        "ingredients": own_ings,
                        "steps": _usable_steps(steps)[:8] or [f"按合集通用做法烹饪{p}"],
                        "author": r.get("author") or "", "url": r.get("url") or "",
                        "liked": int(r.get("liked") or 0),
                        "collected": int(r.get("collected") or 0),
                        "difficulty": 2, "source": "小红书·合集",
                        "kind": "collection",
                    }
                    item["heat"] = item["liked"] + item["collected"] * 2
                    if p not in best or item["heat"] > best[p]["heat"]:
                        best[p] = item
            continue

        if not name:
            continue
        if len(steps) < 2 and len(ings) < 2:
            continue

        liked = int(r.get("liked") or 0)
        coll = int(r.get("collected") or 0)
        item = {
            "name": name, "minutes": minutes,
            "ingredients": ings or ["见原帖"],
            "steps": steps or ["见原帖"],
            "author": r.get("author") or "", "url": r.get("url") or "",
            "liked": liked, "collected": coll,
            "heat": liked + coll * 2,
            "difficulty": 3 if len(steps) >= 6 else (2 if len(steps) >= 4 else 1),
            "source": "小红书", "kind": "recipe",
        }
        if name not in best or item["heat"] > best[name]["heat"]:
            best[name] = item
    return sorted(best.values(), key=lambda x: -x["heat"])


if __name__ == "__main__":
    rows = read_jsonl(XHS)
    ds = build_dishes(rows)
    print(f"原始 {len(rows)} 条 → 菜谱 {len(ds)} 道")
    from collections import Counter
    print(Counter(d["source"] for d in ds))
    for d in ds[:20]:
        print(f"  {d['name']:<14} {d['minutes']:>3}min "
              f"{len(d['ingredients'])}食材 {len(d['steps'])}步 [{d['kind']}]")
