"""答题骨架库：把「这类问题怎么答」变成报告里能拿走的东西。

为什么是静态库而不是让模型现写：
1. 骨架的价值在**稳定**——同一类问题每次给的结构必须一样，否则用户学不到模式；
   模型每次给的「三步」措辞不同，看起来丰富，实际不可复现。
2. 骨架是教学内容，要能被审阅、被改写、被测试。写死在代码里的常量可以 diff，
   模型输出不行。
3. 成本：报告已经调了一次模型出分与点评，再加一次生成骨架是纯浪费。

分类用关键词规则，不调模型。分类错了的代价是「给了另一个类型的骨架」，
比「没有骨架」略差但不会教错语法；而模型分类错了会连带编出一个不存在的问题类型。

只覆盖 Part 1 与 Part 3（快练）。模考报告不显示：一场模考里 P1 和 P3 各有各的类型，
给一个骨架等于暗示「整场都用这个结构」。
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------- Part 1
# 六类。B4 原估「五类」，实测题库里「Has it changed?」出现频率很高，
# 单列一类比硬塞进「经历类」更准（变化类要的是前后对比，不是时间线）。

_P1_FRAMES = [
    {
        "key": "habit",
        "name_cn": "频率与习惯类",
        "name_en": "Frequency & habit",
        "patterns": [
            r"\bhow often\b",
            r"\bhow many times\b",
            r"\bdo you usually\b",
            r"\bdo you normally\b",
            r"\bwhen do you\b",
        ],
        "steps": [
            {"cn": "频率副词打头，先回答问题", "en": "Pretty much every day / Fairly often / Hardly ever, to be honest."},
            {"cn": "说清是什么场合、什么时候", "en": "It's usually on weekday evenings, after I've finished work."},
            {"cn": "补一句评价：多了、少了、想改", "en": "I'd like to do it more often, but ___."},
        ],
        "example": (
            "Pretty much every day, usually in the evening after work. I go for a walk along the river "
            "near my flat, and it's more about clearing my head than exercise. I'd like to do it in the "
            "morning instead, but I'm not a morning person."
        ),
        "trap": "只答「Sometimes」就停住，是最常见的失分点——考官要的是一个场景，不是一个频率。",
    },
    {
        "key": "experience",
        "name_cn": "经历类",
        "name_en": "Past experience",
        "patterns": [
            r"\bhave you ever\b",
            r"\bdid you\b",
            r"\bwhen did you\b",
            r"\bwas your (first|last)\b",
        ],
        "steps": [
            {"cn": "先给时间点，有就是有", "en": "Yes, once, about two years ago."},
            {"cn": "一句话把场景说清：在哪、和谁、做什么", "en": "I was ___ , and I ___."},
            {"cn": "一句结果或感受，落到现在", "en": "It's still the first thing I think of when ___."},
        ],
        "example": (
            "Yes, once, about two years ago. I was on a trip to Yunnan with two friends, and we got "
            "completely lost on a mountain road after dark. A farmer drove us back to the village in his "
            "truck, and it's still the first thing I think of when someone mentions Yunnan."
        ),
        "trap": "别用三句话交代背景才说到「发生了什么」——时间和地点一句带过就够。",
    },
    {
        "key": "change",
        "name_cn": "变化类",
        "name_en": "Change over time",
        "patterns": [
            r"\bhas .{0,30} changed\b",
            r"\bhas .{0,30} change\b",
            r"\bchanged (much|a lot)\b",
            r"\bcompared (to|with)\b",
            r"\bdifferent (from|now)\b",
        ],
        "steps": [
            {"cn": "一句话给变化的程度和方向", "en": "It's changed a lot, and mostly for the better."},
            {"cn": "给一个具体对比：以前什么样，现在什么样", "en": "Ten years ago ___ , but now ___."},
            {"cn": "一句你的感受或代价", "en": "I miss ___ , though ___."},
        ],
        "example": (
            "It's changed a lot, and mostly for the better. Ten years ago there were small shops along "
            "the main road, but now it's all chain stores and coffee places. I miss the old market, "
            "though the transport is much better than it used to be."
        ),
        "trap": "只答「Yes, it has changed」不算回答——变化题必须给出一个前后对比。",
    },
    {
        "key": "opinion",
        "name_cn": "观点类",
        "name_en": "Opinion",
        "patterns": [
            r"\bdo you think\b",
            r"\bwhat do you think\b",
            r"\bwhy (do|does|is|are)\b",
            r"\bis it (important|good|necessary|common)\b",
            r"\bshould\b",
        ],
        "steps": [
            {"cn": "先亮立场，一句话，别两边都站", "en": "On the whole, yes / I'd say it's ___."},
            {"cn": "给一个原因，说到机制而不是形容词", "en": "The main reason is that ___."},
            {"cn": "一个具体例子或对比，20 词以内", "en": "For example, ___."},
        ],
        "example": (
            "On the whole, yes. I think it matters more than people admit, because the way you speak "
            "changes how others judge your competence before they know anything about you. For example, "
            "in my last interview I was far more confident in English than in Chinese, and it showed."
        ),
        "trap": "别写「一方面…另一方面…」——Part 1 只有 20 秒，两边都说等于没有观点。",
    },
    {
        "key": "preference",
        "name_cn": "喜好类",
        "name_en": "Preference",
        "patterns": [
            r"\bdo you like\b",
            r"\bdo you enjoy\b",
            r"\bfavou?rite\b",
            r"\bwhat kind of\b",
            r"\bprefer\b",
            r"\bhow do you feel about\b",
        ],
        "steps": [
            {"cn": "一句话给态度，别先铺垫背景", "en": "I'm really into ___ / I'm not that keen on ___."},
            {"cn": "补一个具体细节：多久一次、和谁、做什么", "en": "I usually ___ , maybe once or twice a week."},
            {"cn": "一句原因或感受收尾，不要再举第二个例子", "en": "What I like most about it is ___."},
        ],
        "example": (
            "I'm really into cooking. I usually make something simple at the weekend, like pasta or a "
            "stir-fry, and I do it with my flatmate. What I like most about it is that it's the one hour "
            "a week when I'm not staring at a screen."
        ),
        "trap": "不要用「It is very interesting」收尾——考官听不出你和这件事到底什么关系。",
    },
    {
        "key": "description",
        "name_cn": "描述类",
        "name_en": "Description",
        "patterns": [
            r"\bwhere\b",
            r"\bwhat is\b",
            r"\bwhat are\b",
            r"\bhow long\b",
            r"\bhow far\b",
            r"\bwho\b",
            r"\bwhat do you\b",
        ],
        "steps": [
            {"cn": "直接给答案，第一个词就是信息", "en": "It's ___ , just ___."},
            {"cn": "补一个看得见的细节（大小、远近、多久）", "en": "It's about ___ , and it takes ___ to get there."},
            {"cn": "一句评价或和你的关系", "en": "What I like about it is ___."},
        ],
        "example": (
            "It's a small flat on the fifth floor, just outside the city centre. It's about sixty square "
            "metres, and it takes me twenty minutes to get to work. I moved in two years ago, mainly "
            "because the rent was reasonable and there's a park across the road."
        ),
        "trap": "不能用「It's nice / It's good」当答案——描述题必须给具体信息（数量、位置、时间）。",
    },
]

# ---------------------------------------------------------------- Part 3
# 四类。顺序即分类优先级：比较 → 预测 → 评价/解决 → 观点+理由。
# 「Do you think X will ...?」必须落到预测类，所以 predict 排在 opinion 前面。

_P3_FRAMES = [
    {
        "key": "evaluate_view",
        "name_cn": "评价他人观点类",
        "name_en": "Responding to a view",
        "patterns": [
            r"\bsome people (say|think|believe|argue)\b",
            r"\b(to what extent )?do you agree\b",
            r"\bwhat do you think (of|about) (the|this) (view|opinion|idea)\b",
        ],
        "steps": [
            {"cn": "先回应给出的观点，说明同意到什么程度", "en": "I agree up to a point that ___."},
            {"cn": "解释合理之处，再指出适用条件", "en": "That makes sense when ___, but it overlooks ___."},
            {"cn": "用具体例子支持你的判断", "en": "For instance, ___, so I'd say ___."},
        ],
        "example": (
            "I agree up to a point that online courses make education more accessible. "
            "That makes sense when students live far from a college, but it overlooks the need "
            "for practical feedback. For instance, a nursing student can learn theory online "
            "but still needs supervised practice, so I'd say a combination works better."
        ),
        "trap": "不要只重复题目里的观点；说明同意的范围，并给出支持或限制它的例子。",
    },
    {
        "key": "change",
        "name_cn": "变化类",
        "name_en": "Change over time",
        "patterns": [
            r"\bhow (has|have|did) .{0,100}\bchanged?\b",
            r"\bchanges? .{0,60}\b(over|past|recent|years|decades)\b",
            r"\bchanged .{0,40}\b(over|since|recently)\b",
        ],
        "steps": [
            {"cn": "概括从过去到现在的主要变化", "en": "The main change has been from ___ to ___."},
            {"cn": "给一组过去与现在的具体对照，再解释原因", "en": "People used to ___, whereas now ___, largely because ___."},
            {"cn": "说明变化带来的影响或代价", "en": "As a result, ___, although ___."},
        ],
        "example": (
            "The main change has been from shopping locally to ordering online. People used to "
            "visit several small shops, whereas now they can compare prices on a phone, largely "
            "because delivery has become more reliable. As a result, shopping takes less time, "
            "although local shopkeepers may find it harder to keep their businesses open."
        ),
        "trap": "变化题要有过去和现在的对照，还要解释原因；只描述现在不算回答变化。",
    },
    {
        "key": "compare",
        "name_cn": "比较类",
        "name_en": "Comparison",
        "patterns": [
            r"\bdifference\b",
            r"\bdifferences\b",
            r"\bdiffer\b",
            r"\bcompare\b",
            r"\bcompared\b",
            r"\bmore .{0,20} than\b",
            r"\bwhereas\b",
            r"\bversus\b",
            # 「Which is better, A or B?」是模考题里最常见的比较问法，不带 difference/compare 字样
            r"\bwhich (is|are) (better|more)\b",
        ],
        "steps": [
            {"cn": "先点出最关键的一条差异，不要罗列", "en": "The biggest difference, I'd say, is ___."},
            {"cn": "两边各给一句具体表现", "en": "___ tend to ___ , whereas ___ ."},
            {"cn": "一句为什么这条差异重要", "en": "That matters because ___."},
        ],
        "example": (
            "The biggest difference, I'd say, is in how much choice people have. My parents' generation "
            "usually stayed in one job for decades, whereas people my age expect to change careers every "
            "few years, so they plan for flexibility rather than security. That matters because it "
            "changes what people are willing to invest in a company."
        ),
        "trap": "不要只说「年轻人更开放」这种标签——必须给两边各自的具体行为。",
    },
    {
        "key": "predict",
        "name_cn": "预测类",
        "name_en": "Prediction",
        "patterns": [
            r"\bwill\b",
            r"\blikely\b",
            r"\bin the (near )?future\b",
            r"\bnext (few|couple of|ten|twenty)\b",
            r"\btrend\b",
        ],
        "steps": [
            {"cn": "给方向 + 程度，不要绝对", "en": "I think it's quite likely that ___ , though not in the next few years."},
            {"cn": "给依据：现在已经能看到的迹象", "en": "You can already see ___."},
            {"cn": "补一个条件，说明什么情况下会不同", "en": "If ___ , then ___."},
        ],
        "example": (
            "I think it's quite likely that most people will study part of their degree online, though "
            "not in the next few years. You can already see it in professional courses, where nobody "
            "expects to sit in a classroom. If employers start treating online qualifications the same "
            "way, then the shift will be much faster."
        ),
        "trap": "不要用「It will definitely happen」——预测题考的是你能否说出条件，不是占卜。",
    },
    {
        "key": "evaluate",
        "name_cn": "评价与对策类",
        "name_en": "Evaluation & solution",
        "patterns": [
            r"\bhow important\b",
            r"\bis it a good idea\b",
            r"\bwhat should\b",
            r"\bhow can\b",
            r"\bwhat can be done\b",
            r"\bhow (do|can) (we|governments|schools|parents)\b",
            r"\bproblem\b",
            r"\bsolution\b",
            r"\badvantages?\b",
            r"\bdisadvantages?\b",
        ],
        "steps": [
            {"cn": "分层回答：对谁、在哪个层面", "en": "It depends on who we're talking about — for ___ it matters a lot, for ___ less so."},
            {"cn": "给具体做法或代价", "en": "In practice, that means ___ , which costs ___."},
            {"cn": "一句权衡，收在让步上", "en": "It's worth it, as long as ___."},
        ],
        "example": (
            "It depends on who we're talking about. For a student choosing a first job, salary matters a "
            "lot, but for someone ten years in, autonomy seems to matter more. In practice that means "
            "companies have to offer flexible hours rather than just higher pay. It's worth it, as long "
            "as the work itself stays interesting."
        ),
        "trap": "不要停在「很重要」——评价题必须给出「对谁重要」和「要付出什么」。",
    },
    {
        "key": "opinion_reason",
        "name_cn": "观点与理由类",
        "name_en": "Opinion & reason",
        "patterns": [
            r"\bdo you think\b",
            r"\bwhy\b",
            r"\bagree\b",
            r"\bwhat's your view\b",
            r"\bwhat is your view\b",
            r"\bin your opinion\b",
        ],
        "steps": [
            {"cn": "明确立场，一句话", "en": "I'd argue that ___ , and I don't think the opposite holds."},
            {"cn": "解释原因，说到机制：因为 A 所以 B", "en": "The reason is that ___ , which means ___."},
            {"cn": "举个例子或反证", "en": "Take ___ , for instance."},
        ],
        "example": (
            "I'd argue that schools spend too little time teaching people how to disagree well. The "
            "reason is that most debate happens online, where the fastest answer wins, which means "
            "students rarely practise building an argument over several minutes. Take my own class, for "
            "instance — we could write essays, but nobody ever had to defend one out loud."
        ),
        "trap": "不要把理由说成第二个观点——一个理由讲透，比三个理由各一句更有说服力。",
    },
]

FRAMES = {"drill_p1": _P1_FRAMES, "drill_p3": _P3_FRAMES}
DEFAULT_KEY = {"drill_p1": "description", "drill_p3": "opinion_reason"}

# 骨架只在这两个模式出现。模考一场里 P1/P3 类型混杂，给一个会误导。
SUPPORTED_MODES = tuple(FRAMES)

# 范例的长度闸。Part 1 的示范答案本身是 40–70 词，骨架范例必须同一量级；
# 超过 140 词会变成「又一个 sample_answer」，用户分不清该背哪个。
EXAMPLE_WORDS = {"drill_p1": (25, 90), "drill_p3": (45, 140)}


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").lower()).strip()


def classify(part: str, question: str) -> str:
    """按关键词判类型。判不出来回落到该部分最常见的那一类。"""
    frames = FRAMES.get(part) or []
    q = _normalize(question)
    if not q:
        return DEFAULT_KEY.get(part, "description")
    for frame in frames:
        for pattern in frame["patterns"]:
            if re.search(pattern, q):
                return frame["key"]
    return DEFAULT_KEY.get(part, "description")


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in str(text or ""))


def _tidy_en(text: str) -> str:
    """英文里「空格 + 标点」一律去掉：模板写成 `It's ___ , just ___` 排版很难看。"""
    return re.sub(r"\s+([,.;:!?])", r"\1", str(text or "")).strip()


def _count_words(text: str) -> int:
    return len([w for w in re.split(r"[^A-Za-z']+", str(text or "")) if w])


def clean_frame(frame: dict | None, mode: str) -> dict | None:
    """骨架的三道闸，任一不过整块不渲染（前端拿到 null 就不画这一节）。

    1. 结构闸：三步齐全，每步都有中文说明和英文句式；
    2. 语言闸：英文部分不许出现汉字（混进中文就没法当模板跟读）；
    3. 长度闸：范例按 mode 定长，太短没示范、太长变成第二篇 sample_answer。
    """
    if not isinstance(frame, dict):
        return None
    # 模式闸：模考 / Part 2 一律没有骨架。放在这里而不是只靠调用方判断，
    # 是因为 build_report 是公开函数，谁都能传一个 frame 进来。
    if mode not in SUPPORTED_MODES:
        return None
    steps = frame.get("steps") or []
    if len(steps) != 3:
        return None
    clean_steps = []
    for step in steps:
        cn = str((step or {}).get("cn") or "").strip()
        en = str((step or {}).get("en") or "").strip()
        if not cn or not en or _has_cjk(en):
            return None
        clean_steps.append({"cn": cn, "en": _tidy_en(en)})

    example = _tidy_en(frame.get("example"))
    if not example or _has_cjk(example):
        return None
    low, high = EXAMPLE_WORDS.get(mode, (25, 140))
    if not (low <= _count_words(example) <= high):
        return None

    name_cn = str(frame.get("name_cn") or "").strip()
    if not name_cn:
        return None
    return {
        "key": str(frame.get("key") or ""),
        "name_cn": name_cn,
        "name_en": str(frame.get("name_en") or "").strip(),
        "question": str(frame.get("question") or "").strip(),
        "steps": clean_steps,
        "example": example,
        "trap": str(frame.get("trap") or "").strip(),
    }


def build_frame(mode: str, questions: list[str] | None) -> dict | None:
    """按第一部分里第一道题的类型选骨架。

    为什么用第一题：Part 1 的四道题是同一话题的递进，第一题决定整组的「答题姿态」；
    四道题各给一个骨架会变成四个模板，用户一个都记不住。
    """
    if mode not in SUPPORTED_MODES:
        return None
    items = [str(q).strip() for q in (questions or []) if str(q).strip()]
    if not items:
        return None
    part = mode
    key = classify(part, items[0])
    frame = next((f for f in FRAMES[part] if f["key"] == key), None)
    if not frame:
        return None
    return clean_frame({**frame, "question": items[0]}, mode)
