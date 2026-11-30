"""从正文里挖菜名（标题只是水词时）。

四条路径，按可信度排序：
  A. 食材段落的标题行      「食材：」「🛒 食材准备」「【主料】」
  B. 正文里 X 的句式        「这道黑椒洋葱鸡腿肉」「做了个番茄牛腩」
  C. 话题标签             #肉末茄子 #沙茶腐竹猪肉煲
  D. 首行短句              「火腿鸡蛋泡面简单又满足」
"""
from __future__ import annotations

import re

COOK = "炒烧蒸炖煮烤拌焖煎炸卤焯涮汆煨烩炝爆熘"
DISH_TAIL = set("肉菜鱼虾鸡鸭蛋豆腐汤面饭粥饼包子饺锅丝片丁块段条羹煲卷糕酥酱汁丸排翅皮")
ING_WORDS = ("肉", "鸡", "鸭", "鱼", "虾", "蛋", "豆腐", "菜", "菇", "藕",
             "茄", "椒", "豆", "瓜", "葱", "蒜", "面", "饭", "粥", "汤",
             "排骨", "牛", "羊", "猪", "海鲜", "蟹", "贝", "笋", "萝卜",
             "南瓜", "土豆", "番茄", "西红柿", "白菜", "生菜", "菠菜", "粉丝",
             "花甲", "蛤", "螺", "鱿鱼", "牛肉", "鸡腿", "鸡翅", "五花")

# 明显不是菜的标签
TAG_BAD = ("美食", "教程", "食谱", "分享", "日记", "日常", "vlog", "记录", "打卡",
           "减脂", "低卡", "一人食", "快手", "家常", "下饭", "新手", "零失败",
           "懒人", "治愈", "生活", "灵感", "吃饭", "早餐", "午餐", "晚餐", "夜宵",
           "早餐吃什么", "今天吃什么", "学做饭", "学做菜", "做饭", "做菜",
           "美食教程", "美食分享", "厨房", "厨艺", "料理", "好物", "推荐",
           "探店", "攻略", "合集", "清单", "整理", "不重样", "吃什么",
           "下饭菜", "家常菜", "快手菜", "减脂餐", "轻食", "便当", "带饭")

SENT_BAD = ("好吃", "太香", "真香", "下饭", "软烂", "酥脆", "入味", "粘锅",
            "不知道", "网友", "方子", "这样", "那个", "这个", "拌饭", "拌着",
            "我妈", "拿手", "特别", "绝了", "教程", "家常做法", "烤得", "慢烤",
            "多吃饭", "就开饭", "教你", "每天做一道", "能吃", "想让孩子",
            "上班带饭", "照着做", "吸满汤汁", "别只煮饭", "为什么", "全都有")


def _clean(s: str) -> str:
    s = re.sub(r"[【\[（(][^】\]）)]{0,20}[】\]）)]", "", s).strip()
    s = re.sub(r"^[‼️🔥✅💡🥬👉🥹🍆🍚🥢😋✨🛒👩‍🍳🍳🥣🍗🌶️]+", "", s)
    s = re.sub(r"[‼️🔥✅💡🥬👉🥹🍆🍚🥢😋✨🛒👩‍🍳🍳🥣🍗🌶️]*$", "", s)
    s = re.sub(r"^(?:超|巨|真|太|分享|推荐|教程|食谱|一人食|懒人|快手|零失败|"
               r"减脂|低卡|家常|简单|新手|减脂期|上班族|自制|下饭|今天|做了|"
               r"来做个|分享一?个?|教你做?)+", "", s)
    return s.strip(" 的了呢啊呀吧哦·-—–~!！。")


# 过于笼统的单一食材，不能当菜名
TOO_PLAIN = {
    "鸡胸肉", "鸡腿肉", "白菜", "豆腐", "牛肉", "猪肉", "鸡肉", "鸡蛋", "土豆",
    "番茄", "西红柿", "茄子", "黄瓜", "萝卜", "排骨", "五花肉", "鱼", "虾",
    "米饭", "面条", "汤", "粥", "蔬菜", "水果", "馒头", "包子", "饼", "饭",
    "养生汤", "下饭菜", "家常菜", "快手菜", "减脂餐", "早餐", "午餐", "晚餐",
}


def _ok_dish(s: str, allow_short: bool = False) -> bool:
    lo = 2 if allow_short else 3
    if not (lo <= len(s) <= 9):
        return False
    if s in TOO_PLAIN:
        return False
    if any(w in s for w in SENT_BAD):
        return False
    if s[-1] in "了啦呢吧吗啊呀哦么的得着过好别到在是有":
        return False
    if s[0] in "倒放加下入移煮炒煎焖盖撒淋盛装捞切":
        return False
    if re.search(r"[+；;：:！!。？?、，,]", s):
        return False
    if re.match(r"^[一二三四五六七八九十几两半]+\s*[个只条块张]", s):
        return False
    if not any(w in s for w in ING_WORDS):
        return False
    # 纯「食材+容器」或「形容词」，不像菜名
    if s.startswith(("一人一碗", "一人食", "一碗")):
        return False
    # 合集标题不是菜名（要单独走拆分逻辑）
    if re.search(r"\d+\s*[道款种个]", s) or "合集" in s or "清单" in s:
        return False
    # 以数量/时间/价格开头
    if re.match(r"^[\d一二三四五六七八九十百千]+\s*(?:元|块|分钟|小时|天|人份|款|道|种)", s):
        return False
    # 语义上不是菜的东西
    NOT_DISH = ("热量", "肝衰竭", "费用", "省钱", "备菜", "汇总", "电饭煲", "电饭锅",
                "价格", "多少", "怎么", "如何", "推荐", "好吃吗", "费米饭", "年夜饭",
                "一锅饭", "砂锅", "烤蔬菜", "暖身汤", "糖醋菜", "拌面做法", "凉拌菜",
                "开花", "营养", "减肥", "吃货", "口味", "热量", "菜单", "泡面",
                "家常菜", "晚饭", "午饭", "早饭", "夜宵", "开胃菜", "食疗", "顿顿",
                "就要吃", "就要", "三伏天", "无脑", "烤箱菜", "不想炒", "锅气",
                "中国饭", "打卡", "记录", "肉肉", "老嘢", "嘢饭")
    if any(w in s for w in NOT_DISH):
        return False
    # 纯品类，不是具体菜
    if s in ("空心菜", "荞麦面", "梅花肉", "牛肋排", "豆腐煲", "鸡蛋饼"):
        return False
    # 带「的」的叙事短语
    if "的" in s and not s.endswith("的"):
        return False
    # 标题里含「一份/一碗/这道」这类指示词
    if any(w in s for w in ("这份", "这道", "一份", "一碗", "这个")):
        return False
    return (s[-1] in DISH_TAIL) or any(w in s for w in COOK)


# ---- 合集
COLLECTION = re.compile(r"\\d+\\s*(?:道|款|种|个)|合集|清单")
WATER = ("有幸", "在亲戚", "吃过一回", "被惊艳", "谁懂", "绝了", "天不重样")

# ---- A. 食材段落标题行
ING_HEAD = re.compile(
    r"^\s*(?:[🛒🥣🍳👩‍🍳]*\s*)?(?:食材|材料|配料|用料|主料|辅料|原料|所需材料)"
    r"\s*(?:准备|清单)?\s*[:：]?\s*$", re.M)
ING_HEAD_INLINE = re.compile(
    r"^\s*(?:[🛒🥣🍳👩‍🍳]*\s*)?(?:食材|材料|配料|用料|主料|辅料|原料)"
    r"\s*(?:准备|清单)?\s*[:：]\s*(.+)$", re.M)

# ---- B. X 的句式
SENT_PAT = [
    re.compile(r"这道([\u4e00-\u9fa5]{2,9}?)(?:真|太|超|很|巨|也|就|简|是|不|可)"),
    re.compile(r"做了(?:个|一道|一个|份)?([\u4e00-\u9fa5]{2,9}?)(?:，|。|！|!|真|太|超|很)"),
    re.compile(r"今天做([\u4e00-\u9fa5]{2,9}?)(?:，|。|！|!|真|太)"),
    re.compile(r"教(?:你|大家)做([\u4e00-\u9fa5]{2,9}?)(?:，|。|！|!|真|太|的)"),
    re.compile(r"^([\u4e00-\u9fa5]{2,9}?)(?:简单|超简单|零失败|好吃|绝了|太香)"),
]

# ---- C. 标签
TAG_RE = re.compile(r"#([\u4e00-\u9fa5A-Za-z0-9]{2,14})")


def from_tags(desc: str) -> str | None:
    for tag in TAG_RE.findall(desc or ""):
        if any(b in tag for b in TAG_BAD):
            continue
        if re.search(r"[A-Za-z]", tag):        # 中英混排的多半是活动标签
            continue
        c = _clean(tag)
        if _ok_dish(c):
            return c
    return None


def from_sentence(desc: str) -> str | None:
    head = "\n".join((desc or "").splitlines()[:6])
    for pat in SENT_PAT:
        for m in pat.finditer(head):
            c = _clean(m.group(1))
            if _ok_dish(c):
                return c
    return None


def from_ing_head(desc: str) -> str | None:
    """『食材：肉末茄子』这类，标题行后面直接跟菜名。"""
    for m in ING_HEAD_INLINE.finditer(desc or ""):
        first = re.split(r"[，,、;；]", m.group(1))[0]
        c = _clean(first)
        if _ok_dish(c, allow_short=True):
            return c
    return None


def dig_name(title: str, desc: str) -> tuple[str | None, str]:
    """返回 (菜名, 来源)。"""
    desc = desc or ""

    # 标题优先
    for seg in re.split(r"[｜|·\-—–～~！!：:、，,✨🔥✅🍆🍚🥢😋🛒👩‍🍳]+", title or ""):
        c = _clean(seg)
        if _ok_dish(c):
            return c, "title"

    # A → B → C
    for fn, label in ((from_ing_head, "ing_head"),
                      (from_sentence, "sentence"),
                      (from_tags, "tag")):
        c = fn(desc)
        if c:
            return c, label
    return None, "none"
