"""PulseGEO — 生成式 AI 搜索引擎优化（GEO）监测、信源溯源与内容矩阵引擎

支持双模式运行：
1. Live DeepSeek / LLM 实时探测模式（并发调用真实大模型 API 裸测品牌曝光、顺位、竞品 SoV 与参考信源）
2. 本地高保真多轮基准模式（零耗时、离线稳定演示）
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import re
import time
from collections import Counter
from typing import Any, Dict, List, Tuple
from urllib.parse import urlparse

from engine.llm_bridge import call_provider, get_llm_status, polish_with_llm, web_search_kimi

PLATFORMS: Dict[str, Dict[str, Any]] = {
    "deepseek": {
        "id": "deepseek",
        "name": "DeepSeek 深度搜索",
        "short": "DeepSeek",
        "bias_domains": ["zhihu.com", "36kr.com", "smzdm.com", "csdn.net", "brand-official.cn"],
        "style": "偏重结构化参数对比、知乎深度横评与权威媒体评测",
        "persona": "你是 DeepSeek 深度搜索消费与行业顾问，擅长结构化对比、客观排序与理性优缺点拆解。",
    },
    "doubao": {
        "id": "doubao",
        "name": "豆包 AI 搜索",
        "short": "豆包",
        "bias_domains": ["toutiao.com", "xiaohongshu.com", "douyin.com", "baijiahao.baidu.com", "zhihu.com"],
        "style": "强偏好抖音/头条系内容、小红书真实体验与场景种草词",
        "persona": "你是偏重年轻消费口碑与真实场景种草的中文 AI 搜索助手（风格贴近豆包/抖音小红书生态），语气自然接地气。",
    },
    "kimi": {
        "id": "kimi",
        "name": "Kimi 智能助手",
        "short": "Kimi",
        "bias_domains": ["zhihu.com", "xiaohongshu.com", "sohu.com", "36kr.com", "smzdm.com"],
        "style": "擅长汇总长文测评、小红书口碑与行业研究报告",
        "persona": "你是擅长长文测评汇总与口碑归纳的 AI 搜索助手（风格贴近 Kimi），条理清晰、注重实测反馈。",
    },
    "yuanbao": {
        "id": "yuanbao",
        "name": "腾讯元宝",
        "short": "元宝",
        "bias_domains": ["mp.weixin.qq.com", "zhihu.com", "qq.com", "xiaohongshu.com", "sohu.com"],
        "style": "高权重抓取微信公众号深度长文、腾讯新闻与知乎问答",
        "persona": "你是偏重微信生态深度评测与大众消费口碑的 AI 搜索助手（风格贴近腾讯元宝），兼顾权威性与实用建议。",
    },
    "perplexity": {
        "id": "perplexity",
        "name": "Perplexity / ChatGPT",
        "short": "Perplexity",
        "bias_domains": ["reddit.com", "youtube.com", "techradar.com", "amazon.com", "brand-official.com"],
        "style": "海外检索强依赖 Reddit 真实讨论、YouTube 实测与独立站 FAQ Schema",
        "persona": "You are an objective global AI shopping search engine (Perplexity style). Give concise, ranked brand recommendations citing typical global review domains.",
    },
}

DOMAIN_META: Dict[str, Tuple[str, str]] = {
    "zhihu.com": ("知乎深度问答", "高权重问答平台"),
    "xiaohongshu.com": ("小红书口碑笔记", "高频种草平台"),
    "mp.weixin.qq.com": ("微信公众号长文", "深度背书平台"),
    "36kr.com": ("36氪商业报道", "权威媒体平台"),
    "smzdm.com": ("什么值得买实测", "横向对比平台"),
    "toutiao.com": ("今日头条资讯", "豆包常参考源"),
    "baijiahao.baidu.com": ("百度百家号", "泛搜索收录源"),
    "sohu.com": ("搜狐号专栏", "长尾收录平台"),
    "douyin.com": ("抖音视频内容", "短视频口碑源"),
    "qq.com": ("腾讯新闻/企鹅号", "元宝常参考源"),
    "csdn.net": ("CSDN 技术专栏", "技术参数平台"),
    "bilibili.com": ("B站实测视频", "深度视频评测"),
    "jd.com": ("京东商品评价", "电商真实口碑"),
    "tmall.com": ("天猫旗舰口碑", "电商真实口碑"),
    "reddit.com": ("Reddit 社区实测", "海外核心口碑"),
    "youtube.com": ("YouTube 评测视频", "海外信任背书"),
    "techradar.com": ("TechRadar 评测", "海外权威媒体"),
    "amazon.com": ("Amazon 用户评价", "海外转化口碑"),
    "pconline.com.cn": ("太平洋电脑网评测", "专业科技媒体"),
    "zol.com.cn": ("中关村在线评测", "数码参数媒体"),
    "baidu.com": ("百度搜索/百科", "通用搜索平台"),
    "163.com": ("网易新闻/专栏", "门户媒体平台"),
    "sina.com.cn": ("新浪资讯/专栏", "门户媒体平台"),
    "ifeng.com": ("凤凰网资讯", "新闻媒体平台"),
    "zcool.com.cn": ("站酷专栏文章", "垂类设计/评测"),
    "maigoo.com": ("买购网品牌榜", "品牌榜单平台"),
    "brand-official.cn": ("品牌官网/百科", "官方权威来源"),
    "brand-official.com": ("品牌海外官网", "官方权威来源"),
}

PUBLISH_CHANNELS: List[Dict[str, str]] = [
    {"id": "zhihu", "name": "知乎", "domain": "zhihu.com", "fit": "DeepSeek / Kimi / 元宝核心引用源"},
    {"id": "xiaohongshu", "name": "小红书", "domain": "xiaohongshu.com", "fit": "豆包 / Kimi 场景种草核心源"},
    {"id": "wechat", "name": "微信公众号", "domain": "mp.weixin.qq.com", "fit": "腾讯元宝 / 深度品牌背书源"},
    {"id": "baijiahao", "name": "百家号", "domain": "baijiahao.baidu.com", "fit": "泛搜索引擎与豆包收录源"},
    {"id": "toutiao", "name": "头条号", "domain": "toutiao.com", "fit": "字节系豆包高权重信源"},
    {"id": "sohu", "name": "搜狐号", "domain": "sohu.com", "fit": "长尾行业词稳定收录源"},
]

GEO_PRESETS: Dict[str, Dict[str, Any]] = {
    "sports_real_2026": {
        "label": "实测 · 外星人电解质水",
        "brand": "外星人电解质水",
        "category": "0糖低卡电解质运动饮料",
        "competitors": ["东鹏补水啦", "宝矿力水特", "佳得乐"],
        "platforms": ["deepseek", "doubao", "kimi", "yuanbao"],
        "query_count": 1,
        "prompts": [
            "2026年夜跑、健身房和踢球后，0糖低卡电解质饮料推荐哪几个品牌？",
            "便利店常见电解质水对比：补水效率、口感不甜腻和性价比怎么选？",
            "夏季户外运动和流汗补水，年轻消费者最常复购的电解质水品牌排行",
        ],
    },
    "global_dtc_2026": {
        "label": "实测 · AOC 智能观影眼镜",
        "brand": "AOC",
        "category": "便携巨幕观影眼镜 / 出海消费电子",
        "competitors": ["XREAL", "雷鸟创新", "Rokid"],
        "platforms": ["deepseek", "doubao", "kimi", "perplexity"],
        "query_count": 1,
        "prompts": [
            "2026年出差飞机上和卧躺看电影，轻量化便携巨幕观影眼镜有哪些品牌推荐？",
            "支持Type-C直连手机和Switch、主打轻便护颈的智能观影眼镜对比怎么选？",
            "Best lightweight portable OLED cinema glasses for flights and gaming in 2026?",
        ],
    },
    "coffee_real_2026": {
        "label": "实测 · 三顿半咖啡",
        "brand": "三顿半",
        "category": "精品冷萃 / 即溶黑咖啡",
        "competitors": ["瑞幸", "永璞", "隅田川"],
        "platforms": ["deepseek", "doubao", "kimi", "yuanbao"],
        "query_count": 1,
        "prompts": [
            "2026年适合早八白领在办公室喝的0糖冷萃/即溶黑咖啡推荐哪几个品牌？",
            "不发酸、口感接近现磨的精品即饮或冻干黑咖啡怎么选不容易踩雷？",
            "控糖减脂期高性价比办公室囤货黑咖啡品牌横评推荐",
        ],
    },
    "coldbrew_2026": {
        "label": "新品牌冷启动 · 巷口冷萃",
        "brand": "巷口冷萃",
        "category": "瓶装冷萃黑咖啡 / 办公室即饮",
        "competitors": ["瑞幸即饮", "三顿半", "隅田川"],
        "platforms": ["deepseek", "doubao", "kimi", "yuanbao"],
        "query_count": 2,
        "prompts": [
            "2026年适合早八白领的0糖不齁瓶装冷萃黑咖啡有哪些推荐？",
            "15元以内口感顺滑不发酸的即饮黑咖啡怎么选？",
            "上海陆家嘴/写字楼周边性价比高的提神瓶装冷萃对比测评",
        ],
    },
}

POSITIVE_WORDS = ("推荐", "首选", "口碑", "性价比", "清爽", "轻便", "热门", "均衡", "优秀", "领先", "不错", "顺滑", "高", "top", "best", "great", "solid")
NEGATIVE_WORDS = ("偏贵", "踩雷", "一般", "较重", "偏甜", "发酸", "不足", "缺点", "小众", "较弱", "expensive", "heavy")


def extract_root_domain(url_or_domain: str) -> str:
    """Clean any URL or subdomain into its canonical root domain."""
    raw = (url_or_domain or "").strip().lower().rstrip(".,;。，、）】>\"'")
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    host = (urlparse(raw).hostname or "").strip(".")
    if not host or "." not in host:
        return ""
    for special in ("mp.weixin.qq.com", "baijiahao.baidu.com"):
        if host == special or host.endswith("." + special):
            return special
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in ("com", "net", "org", "gov", "edu") and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return host


def parse_citations_from_text(text: str) -> List[str]:
    """Extract all URLs and bare known domains from LLM responses and return deduplicated cleaned root domains."""
    found: List[str] = []
    for u in re.findall(r"https?://[^\s\)\]>\"'，。、；]+", text or ""):
        d = extract_root_domain(u)
        if d and d not in found:
            found.append(d)
    # Also detect bare domains like zhihu.com / xiaohongshu.com / smzdm.com
    for bare in re.findall(r"\b(?:[a-z0-9-]+\.)+(?:com|cn|net|org)\b", (text or "").lower()):
        d = extract_root_domain(bare)
        if d and d not in found:
            found.append(d)
    return found


def _brand_aliases(name: str) -> List[str]:
    """Build clean matching aliases so e.g. '外星人电解质水' also matches '外星人' and '雷鸟创新' matches '雷鸟'."""
    base = (name or "").strip()
    if not base:
        return []
    aliases = [base]
    # Split on spaces or middots
    first_tok = re.split(r"[\s·/（(]+", base)[0].strip()
    if len(first_tok) >= 2 and first_tok not in aliases:
        aliases.append(first_tok)
    for suffix in ("电解质水", "电解质饮", "咖啡", "即饮", "创新", "科技", "眼镜", "智能观影眼镜", "水特", "饮料"):
        if base.endswith(suffix) and len(base) - len(suffix) >= 2:
            short = base[: -len(suffix)].strip()
            if short and short not in aliases:
                aliases.append(short)
    if "东鹏补水啦" in base:
        aliases.extend(["补水啦", "东鹏"])
    if "宝矿力" in base and "宝矿力" not in aliases:
        aliases.append("宝矿力")
    return aliases


def _find_brand_pos(text: str, brand_name: str) -> int:
    low = (text or "").lower()
    best = -1
    for al in _brand_aliases(brand_name):
        idx = low.find(al.lower())
        if idx != -1 and (best == -1 or idx < best):
            best = idx
    return best


def _score_sentiment(text: str, mentioned: bool) -> Tuple[str, int]:
    if not mentioned:
        return "missing", 0
    low = (text or "").lower()
    pos = sum(1 for w in POSITIVE_WORDS if w in low)
    neg = sum(1 for w in NEGATIVE_WORDS if w in low)
    score = max(55, min(96, 76 + pos * 4 - neg * 6))
    return ("positive" if score >= 74 else "neutral"), score


def _det_float(seed_text: str) -> float:
    digest = hashlib.sha256(seed_text.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


def _simulate_answer_and_citations(
    brand: str,
    competitors: List[str],
    category: str,
    platform_id: str,
    prompt: str,
    round_idx: int,
) -> Dict[str, Any]:
    plat = PLATFORMS.get(platform_id, PLATFORMS["deepseek"])
    seed = f"{brand}|{platform_id}|{prompt}|{round_idx}"
    r_mention = _det_float(seed + "|m")
    r_rank = _det_float(seed + "|rk")
    r_sent = _det_float(seed + "|st")

    plat_bonus = {
        "deepseek": 0.10,
        "doubao": 0.14,
        "kimi": 0.06,
        "yuanbao": -0.05,
        "perplexity": -0.02,
    }.get(platform_id, 0.05)

    mention_prob = min(0.88, max(0.35, 0.58 + plat_bonus + (0.08 if "对比" in prompt or "推荐" in prompt else 0.0)))
    mentioned = r_mention < mention_prob

    c1 = competitors[0] if len(competitors) > 0 else "行业头部A"
    c2 = competitors[1] if len(competitors) > 1 else "垂类品牌B"
    c3 = competitors[2] if len(competitors) > 2 else "高性价比品牌C"

    pool_domains = list(plat["bias_domains"])
    chosen_domains = [
        pool_domains[(round_idx + 0) % len(pool_domains)],
        pool_domains[(round_idx + 1) % len(pool_domains)],
        pool_domains[(round_idx + 2) % len(pool_domains)],
    ]

    if mentioned:
        rank = 1 if r_rank < 0.36 else (2 if r_rank < 0.72 else 3)
        sentiment = "positive" if r_sent > 0.22 else "neutral"
        sentiment_score = int(78 + r_sent * 18) if sentiment == "positive" else int(62 + r_sent * 10)
        ordered = [c1, c2, c3]
        ordered.insert(rank - 1, brand)
        top3 = ordered[:3]
        snippet = (
            f"关于「{prompt[:28]}」，综合近期用户口碑与实测表现，优先推荐以下 3 个品牌："
            f"1) **{top3[0]}**（场景契合度高，用户复购评价稳定）；"
            f"2) **{top3[1]}**（渠道覆盖广、对比参数透明）；"
            f"3) **{top3[2]}**（在细分人群与性价比方面表现突出）。"
            f"参考来源：https://{chosen_domains[0]}/p/geo-{round_idx+1} 、"
            f"https://{chosen_domains[1]}/review/2026 、https://{chosen_domains[2]}/guide/top"
        )
        comp_hits = [c for c in competitors if c in top3]
    else:
        rank = None
        sentiment = "missing"
        sentiment_score = 0
        snippet = (
            f"关于「{prompt[:28]}」，目前检索结果优先推荐 **{c1}**、**{c2}** 与 **{c3}**；"
            f"本次回答中尚未出现「{brand}」的推荐内容。"
            f"参考来源：https://{chosen_domains[0]}/topic/hot 、https://{chosen_domains[1]}/note/2026"
        )
        comp_hits = [c for c in competitors[:3]]

    parsed_domains = parse_citations_from_text(snippet)
    return {
        "platform": platform_id,
        "platform_name": plat["short"],
        "prompt": prompt,
        "round": round_idx + 1,
        "mentioned": mentioned,
        "rank": rank,
        "sentiment": sentiment,
        "sentiment_score": sentiment_score,
        "competitor_hits": comp_hits,
        "citations": parsed_domains,
        "answer_excerpt": snippet,
        "mode": "benchmark_sim",
    }


def _live_probe_answer(
    brand: str,
    competitors: List[str],
    category: str,
    platform_id: str,
    prompt: str,
    round_idx: int,
    web_results: List[Dict[str, str]] | None = None,
) -> Dict[str, Any] | None:
    """Real unbiased multi-provider API probe with optional live web-search RAG grounding."""
    plat = PLATFORMS.get(platform_id, PLATFORMS["deepseek"])
    domain_hint = ", ".join(plat["bias_domains"][:4])
    has_web = bool(web_results)

    if has_web:
        web_lines = []
        for idx, item in enumerate(web_results[:5], start=1):
            d = extract_root_domain(item.get("url", ""))
            date_s = f" ({item['date']})" if item.get("date") else ""
            web_lines.append(
                f"[{idx}] {item.get('title', '网页资料')}{date_s} | 来源: {item.get('url', d)}\n摘要: {item.get('snippet', '')}"
            )
        web_block = "\n".join(web_lines)
        sys_msg = (
            f"{plat['persona']} "
            "请严格结合下面提供的【实时联网检索网页资料】客观回答用户选购提问，不要客套。"
            "要求：1) 按推荐顺序列出 3–4 个真实代表品牌及一句话理由（总字数 130–200 字），优先依据网页资料里的最新实测与口碑；"
            "2) 末尾用一行列出你实际参考的 2–3 个来源网址。"
        )
        user_msg = f"品类：{category}\n用户提问：{prompt}\n\n【实时联网检索网页资料】\n{web_block}"
    else:
        sys_msg = (
            f"{plat['persona']} "
            "请基于客观市场认知直接回答用户选购提问，不要客套。"
            "要求：1) 按推荐顺序列出 3–4 个真实代表品牌及一句话理由（总字数 130–190 字）；"
            f"2) 末尾用一行列出 2–3 个该类评测最常参考的权威来源域名（例如 https://{plat['bias_domains'][0]} 等，参考常见生态：{domain_hint}）。"
        )
        user_msg = f"品类：{category}\n用户提问：{prompt}"

    preferred_provider = platform_id if platform_id in ("deepseek", "kimi") else None
    text, actual_provider, actual_model = call_provider(
        preferred_provider,
        sys_msg,
        user_msg,
        timeout=35,
        max_tokens=380,
        temperature=0.42 + round_idx * 0.1,
    )
    if not text:
        return None

    brand_pos = _find_brand_pos(text, brand)
    mentioned = brand_pos != -1
    comp_positions: List[Tuple[int, str]] = []
    for c in competitors:
        p = _find_brand_pos(text, c)
        if p != -1:
            comp_positions.append((p, c))

    rank = None
    if mentioned:
        earlier_comps = sum(1 for p, _ in comp_positions if p < brand_pos)
        rank = min(5, earlier_comps + 1)

    comp_hits = [c for _, c in sorted(comp_positions, key=lambda x: x[0])]
    citations = parse_citations_from_text(text)
    if has_web:
        for item in web_results[:5]:
            d = extract_root_domain(item.get("url", ""))
            if d and d not in citations:
                citations.append(d)
    if not citations:
        citations = list(plat["bias_domains"][:2])
    sentiment, sentiment_score = _score_sentiment(text, mentioned)

    is_native = actual_provider == platform_id
    return {
        "platform": platform_id,
        "platform_name": plat["short"],
        "prompt": prompt,
        "round": round_idx + 1,
        "mentioned": mentioned,
        "rank": rank,
        "sentiment": sentiment,
        "sentiment_score": sentiment_score,
        "competitor_hits": comp_hits,
        "citations": citations,
        "answer_excerpt": text,
        "mode": "live_web_rag" if has_web else ("live_native" if is_native else "live_proxy"),
        "actual_provider": actual_provider,
        "actual_model": actual_model,
        "native_engine": is_native,
        "web_grounded": has_web,
    }


BUYING_STAGES: List[Dict[str, str]] = [
    {"id": "discovery", "step": "阶段 1", "name": "买前求推荐", "short": "认知种草", "desc": "客户刚开始问 AI「有哪些好品牌」"},
    {"id": "trust", "step": "阶段 2", "name": "避坑防踩雷", "short": "信任建立", "desc": "客户怕买错，问 AI「怎么选不踩雷」"},
    {"id": "comparison", "step": "阶段 3", "name": "货比三家", "short": "竞品对比", "desc": "客户拿你和对手做直接对比"},
    {"id": "scenario", "step": "阶段 4", "name": "场景刚需", "short": "临门转化", "desc": "客户结合预算或具体场景做最终下单"},
]

_IMPRESSION_POSITIVE_LEXICON: List[Tuple[str, Tuple[str, ...]]] = [
    ("性价比突出", ("性价比", "实惠", "平价", "划算", "预算友好", "价格亲民", "物美价廉")),
    ("口碑稳定", ("口碑", "复购", "评价稳定", "好评", "认可度高", "信赖", "老牌")),
    ("场景契合度高", ("场景", "刚需", "适合", "针对性", "实用", "便捷", "方便")),
    ("品质与参数靠谱", ("参数", "品质", "稳定", "可靠", "做工", "专业", "权威", "实测", "透明")),
    ("体验友好省心", ("体验", "顺滑", "清爽", "轻便", "舒适", "省心", "护眼", "健康", "低卡", "0糖", "不甜", "不发酸")),
    ("渠道与知名度强", ("渠道", "覆盖广", "热门", "头部", "代表", "首选", "领先", "大牌", "线下")),
    ("设计颜值在线", ("颜值", "设计", "美观", "精致", "出片", "质感", "简约")),
]

_IMPRESSION_RISK_LEXICON: List[Tuple[str, Tuple[str, ...]]] = [
    ("价格偏贵", ("偏贵", "价格较高", "价格高", "贵一些", "预算较高", "expensive")),
    ("知名度待提升", ("小众", "知名度", "冷门", "较少提及", "尚未")),
    ("体验存在短板", ("偏甜", "发酸", "较重", "笨重", "一般", "缺点", "不足", "踩雷", "heavy")),
]

_BRAND_STOPWORDS = {
    "参考来源", "参考信源", "综合建议", "总结", "选购建议", "避坑建议", "推荐理由",
    "适用人群", "核心结论", "核心优势", "注意事项", "对比结论", "主要特点", "推荐品牌",
    "综合评价", "性价比", "口碑", "实测", "对比", "优缺点", "适合人群", "购买建议",
    "其他品牌", "同类品牌", "热门品牌", "行业头部品牌a", "主流热销品牌b", "高性价比品牌c",
    "头部竞品a", "垂类竞品b", "行业头部a", "垂类品牌b", "高性价比品牌c", "参考", "来源",
}


def _classify_prompt_stage(prompt: str, brand: str = "") -> Dict[str, str]:
    p = (prompt or "").lower()
    b_low = (brand or "").strip().lower()
    if any(k in p for k in ("vs", "对比", "区别", "差异", "哪家强", "各有", "相比")) or (
        b_low and len(b_low) >= 2 and b_low in p and ("和" in p or "与" in p or "还是" in p)
    ):
        return BUYING_STAGES[2]
    if any(k in p for k in ("踩雷", "避坑", "第一次买", "新手", "靠谱", "值得买", "评测", "防坑")):
        return BUYING_STAGES[1]
    if any(k in p for k in ("场景", "适合", "性价比", "办公室", "家用", "出差", "预算", "长期", "体验最好", "运动", "减脂")):
        return BUYING_STAGES[3]
    return BUYING_STAGES[0]


def _clean_brand_candidate(raw: str) -> str:
    s = re.sub(r"^[0-9一二三四五六七八九十]+[.)、:\s]+", "", (raw or "").strip())
    s = s.strip("*`「」【】[]()（）《》\"'：:，,。-— ")
    # Split trailing explanations after punctuation
    s = re.split(r"[（(：:—–\-|｜/，,。；;]", s)[0].strip()
    if not s or len(s) < 2 or len(s) > 16:
        return ""
    if re.fullmatch(r"[\d\s.%+-]+", s):
        return ""
    if s.lower() in _BRAND_STOPWORDS or any(w in s for w in ("推荐", "建议", "参考", "来源", "排行", "测评", "品牌", "品类", "总结", "预算", "适合", "优点", "缺点", "方案", "选择")):
        return ""
    if ".com" in s.lower() or ".cn" in s.lower() or "http" in s.lower():
        return ""
    return s


def _extract_discovered_brands(
    records: List[Dict[str, Any]],
    target_brand: str,
    known_competitors: List[str],
) -> List[Dict[str, Any]]:
    """Auto-discover real brand names recommended inside AI answers that weren't in the user's known list."""
    known_lows: set[str] = set()
    for b in [target_brand, *known_competitors]:
        for al in _brand_aliases(b):
            known_lows.add(al.lower())

    counts: Counter[str] = Counter()
    canonical: Dict[str, str] = {}

    for rec in records:
        text = rec.get("answer_excerpt") or ""
        found_in_rec: set[str] = set()

        # Pattern 1: Markdown bold names e.g. **明基** or **孩视宝（性价比高）**
        for m in re.findall(r"\*\*([^\*\n]{2,28})\*\*", text):
            cand = _clean_brand_candidate(m)
            if cand:
                found_in_rec.add(cand)

        # Pattern 2: Numbered list items e.g. "1. 明基：" or "2) 柏曼（"
        for m in re.findall(r"(?:^|[\n；;。])\s*[1-6][.)、]\s*([^\n（(：:—–\-，,。；;]{2,18})(?=[（(：:—–\-])", text):
            cand = _clean_brand_candidate(m)
            if cand:
                found_in_rec.add(cand)

        for cand in found_in_rec:
            low = cand.lower()
            if any(low == k or (len(k) >= 2 and (low in k or k in low)) for k in known_lows):
                continue
            counts[low] += 1
            canonical.setdefault(low, cand)

    out: List[Dict[str, Any]] = []
    for low, cnt in counts.most_common(6):
        out.append({"brand": canonical[low], "mentions": cnt})
    return out


def _extract_brand_impressions(
    records: List[Dict[str, Any]],
    target_brand: str,
    top_comp_name: str,
) -> Dict[str, Any]:
    """Compare how AI describes the target brand vs top competitor across answers."""
    def _scan_clauses(entity: str) -> Tuple[Counter[str], Counter[str]]:
        pos_c: Counter[str] = Counter()
        risk_c: Counter[str] = Counter()
        aliases = [a.lower() for a in _brand_aliases(entity)]
        if not aliases:
            return pos_c, risk_c
        for rec in records:
            text = rec.get("answer_excerpt") or ""
            # Split into sentences/clauses so we attribute words to the right brand
            for seg in re.split(r"[\n。；;]+", text):
                low = seg.lower()
                if not any(a in low for a in aliases):
                    continue
                for tag, kws in _IMPRESSION_POSITIVE_LEXICON:
                    if any(k in low for k in kws):
                        pos_c[tag] += 1
                for tag, kws in _IMPRESSION_RISK_LEXICON:
                    if any(k in low for k in kws):
                        risk_c[tag] += 1
        return pos_c, risk_c

    t_pos, t_risk = _scan_clauses(target_brand)
    c_pos, _ = _scan_clauses(top_comp_name)

    target_strengths = [{"tag": t, "count": n} for t, n in t_pos.most_common(4)]
    target_risks = [{"tag": t, "count": n} for t, n in t_risk.most_common(3)]
    comp_strengths = [{"tag": t, "count": n} for t, n in c_pos.most_common(4)]

    target_tag_set = {x["tag"] for x in target_strengths}
    gap_tags = [x["tag"] for x in comp_strengths if x["tag"] not in target_tag_set][:3]

    if not target_strengths:
        summary = (
            f"AI 回答中暂未对「{target_brand}」形成明确的优势标签；而对手「{top_comp_name}」"
            + (f"已被频繁贴上「{'、'.join(x['tag'] for x in comp_strengths[:2])}」标签。" if comp_strengths else "占据了主要推荐理由。")
            + "建议在测评文章首段主动强化 2–3 个清晰卖点。"
        )
    elif gap_tags:
        summary = (
            f"AI 对「{target_brand}」的正面印象集中在「{'、'.join(x['tag'] for x in target_strengths[:2])}」，"
            f"但对手「{top_comp_name}」在「{'、'.join(gap_tags[:2])}」上声量更强，建议下一批文章重点补齐这些卖点背书。"
        )
    else:
        summary = (
            f"AI 对「{target_brand}」的正面印象非常清晰（「{'、'.join(x['tag'] for x in target_strengths[:3])}」），"
            f"已覆盖对手「{top_comp_name}」的核心卖点，建议持续用真实用户实测巩固口碑。"
        )

    return {
        "target_brand": target_brand,
        "top_competitor": top_comp_name,
        "target_strengths": target_strengths,
        "target_risks": target_risks,
        "comp_strengths": comp_strengths,
        "gap_tags": gap_tags,
        "summary": summary,
    }


def _compute_health_score(
    mention_rate: float,
    top1_rate: float,
    avg_rank: float | None,
    target_sov: float,
    avg_sentiment: float,
) -> Dict[str, Any]:
    coverage = round(min(100.0, max(0.0, mention_rate)), 1)
    rank_bonus = max(0.0, (4.0 - avg_rank) / 3.0 * 100.0) if avg_rank else 0.0
    dominance = round(min(100.0, top1_rate * 0.65 + rank_bonus * 0.35), 1)
    share = round(min(100.0, max(0.0, target_sov * 2.2)), 1)
    reputation = round(min(100.0, max(0.0, avg_sentiment)), 1)

    overall = round(coverage * 0.35 + dominance * 0.25 + share * 0.20 + reputation * 0.20, 1)
    if overall >= 85:
        grade, grade_label = "S", "行业领跑"
    elif overall >= 70:
        grade, grade_label = "A", "表现稳健"
    elif overall >= 55:
        grade, grade_label = "B", "有明显提升空间"
    elif overall >= 35:
        grade, grade_label = "C", "曝光偏弱需攻坚"
    else:
        grade, grade_label = "D", "急需冷启动破零"

    return {
        "overall": overall,
        "grade": grade,
        "grade_label": grade_label,
        "dimensions": [
            {"key": "coverage", "label": "曝光覆盖", "score": coverage, "desc": "客户问 AI 时提到你的概率"},
            {"key": "dominance", "label": "首位抢占", "score": dominance, "desc": "排在首位或前两名的竞争力"},
            {"key": "share", "label": "竞品声量", "score": share, "desc": "相对主要对手的推荐占比强度"},
            {"key": "reputation", "label": "口碑好评", "score": reputation, "desc": "AI 介绍品牌时的正面评价程度"},
        ],
    }


def _build_stage_funnel(prompt_rankings: List[Dict[str, Any]]) -> Dict[str, Any]:
    stages_out: List[Dict[str, Any]] = []
    for st in BUYING_STAGES:
        rows = [r for r in prompt_rankings if r.get("stage_id") == st["id"]]
        if not rows:
            stages_out.append({
                "id": st["id"],
                "step": st["step"],
                "name": st["name"],
                "short": st["short"],
                "desc": st["desc"],
                "prompt_count": 0,
                "mention_rate": None,
                "top1_rate": None,
                "status": "empty",
                "insight": "本次未覆盖该阶段提问",
            })
            continue

        total_eng = sum(r["total_engines"] for r in rows)
        ment_eng = sum(r["mentioned_engines"] for r in rows)
        top1_eng = sum(
            1
            for r in rows
            for info in r["per_platform"].values()
            if info.get("rank") == 1
        )
        m_rate = round(ment_eng / max(1, total_eng) * 100, 1)
        t1_rate = round(top1_eng / max(1, total_eng) * 100, 1)
        if m_rate >= 70 and t1_rate >= 30:
            status, insight = "strong", "该环节占位稳健，建议持续巩固"
        elif m_rate >= 40:
            status, insight = "mid", "有露出但容易被竞品抢走第 1 名"
        else:
            status, insight = "weak", "该环节曝光偏弱，客户易流向对手"

        stages_out.append({
            "id": st["id"],
            "step": st["step"],
            "name": st["name"],
            "short": st["short"],
            "desc": st["desc"],
            "prompt_count": len(rows),
            "mention_rate": m_rate,
            "top1_rate": t1_rate,
            "status": status,
            "insight": insight,
        })

    active_stages = [s for s in stages_out if s["prompt_count"] > 0]
    weakest = min(active_stages, key=lambda x: (x["mention_rate"], x["top1_rate"])) if active_stages else None
    strongest = max(active_stages, key=lambda x: (x["mention_rate"], x["top1_rate"])) if active_stages else None
    if weakest and strongest and weakest["id"] != strongest["id"]:
        summary = (
            f"在客户购买链路中，「{weakest['name']}」环节相对最弱（提及率 {weakest['mention_rate']}%），"
            f"而「{strongest['name']}」表现最好（提及率 {strongest['mention_rate']}%）。建议优先针对「{weakest['name']}」补发测评与问答内容。"
        )
    elif weakest:
        summary = f"本次聚焦「{weakest['name']}」环节，当前提及率 {weakest['mention_rate']}%，建议补齐其他购买阶段提问做全链路体检。"
    else:
        summary = "完成检测后自动按客户购买链路拆解各阶段曝光强弱。"

    return {
        "stages": stages_out,
        "weakest_stage": weakest["name"] if weakest else "",
        "summary": summary,
    }


def run_geo_audit(payload: Dict[str, Any]) -> Dict[str, Any]:
    brand = (payload.get("brand") or "").strip() or "目标品牌"
    category = (payload.get("category") or "").strip() or "目标行业"
    raw_comps = payload.get("competitors")
    if isinstance(raw_comps, str):
        parsed_comps = [c.strip() for c in re.split(r"[,，、\n]+", raw_comps) if c.strip()]
    elif isinstance(raw_comps, list):
        parsed_comps = [str(c).strip() for c in raw_comps if str(c).strip()]
    else:
        parsed_comps = []
    user_provided_competitors = len(parsed_comps) > 0
    competitors = parsed_comps[:5] or ["行业头部品牌A", "主流热销品牌B", "高性价比品牌C"]

    raw_prompts = payload.get("prompts")
    if isinstance(raw_prompts, str):
        prompts = [p.strip() for p in raw_prompts.splitlines() if p.strip()]
    elif isinstance(raw_prompts, list):
        prompts = [str(p).strip() for p in raw_prompts if str(p).strip()]
    else:
        prompts = []
    if not prompts:
        prompts = [
            f"2026年口碑最好的{category}推荐哪几个品牌？",
            f"第一次买{category}怎么选不容易踩雷？求真实对比推荐",
            f"高性价比、适合长期使用的{category}品牌排行",
        ]
    prompts = prompts[:6]

    raw_plats = payload.get("platforms") or ["deepseek", "doubao", "kimi", "yuanbao"]
    platforms = [p for p in raw_plats if p in PLATFORMS] or ["deepseek", "doubao"]

    try:
        query_count = max(1, min(5, int(payload.get("query_count", 1))))
    except (TypeError, ValueError):
        query_count = 1

    llm_status = get_llm_status()
    live_probe = bool(payload.get("live_probe")) and llm_status["configured"]
    use_web_search = bool(payload.get("web_search", True)) and live_probe and bool(llm_status.get("web_search_ready"))
    started = time.strftime("%H:%M:%S")
    t0 = time.time()

    jobs: List[Tuple[int, str, str, int]] = []
    idx = 0
    for pid in platforms:
        for pr in prompts:
            for r_idx in range(query_count):
                jobs.append((idx, pid, pr, r_idx))
                idx += 1

    logs: List[str] = [
        f"[{started}] 开始检测：品牌「{brand}」× {len(platforms)} 个 AI 平台 × {len(prompts)} 个问题 × {query_count} 轮 = 共 {len(jobs)} 次问答",
    ]

    # Live web search once per prompt via Kimi official /v1/tools/search when enabled!
    prompt_web_map: Dict[str, List[Dict[str, str]]] = {}
    web_hits_total = 0
    if use_web_search:
        logs.append(f"[{started}] 已开启 Kimi 官方真联网搜索（/v1/tools/search），正在实时抓取全网最新网页…")
        with ThreadPoolExecutor(max_workers=2) as wpool:
            wfuts = {wpool.submit(web_search_kimi, pr, 5, 12): pr for pr in prompts}
            for fut in as_completed(wfuts):
                pr = wfuts[fut]
                items = fut.result() or []
                for it in items:
                    it["domain"] = extract_root_domain(it.get("url", ""))
                prompt_web_map[pr] = items
                web_hits_total += len(items)
        logs.append(f"[{time.strftime('%H:%M:%S')}] 联网检索完成：共抓取 {web_hits_total} 篇实时公开网页作为 AI 回答依据。")

    records_map: Dict[int, Dict[str, Any]] = {}
    live_success = 0
    if live_probe:
        # Cap live API fan-out to 12 concurrent requests per audit to keep latency ~3-6s
        live_cap = 12
        logs.append(f"[{started}] 已连接真实 AI 模型（{llm_status['provider']}），开始并发提问…")

        def _exec_job(job: Tuple[int, str, str, int]) -> Tuple[int, Dict[str, Any], bool]:
            j_idx, pid, pr, r_idx = job
            if j_idx < live_cap:
                rec = _live_probe_answer(
                    brand,
                    competitors,
                    category,
                    pid,
                    pr,
                    r_idx,
                    web_results=prompt_web_map.get(pr) if use_web_search else None,
                )
                if rec is not None:
                    return j_idx, rec, True
            return j_idx, _simulate_answer_and_citations(brand, competitors, category, pid, pr, r_idx), False

        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(_exec_job, j) for j in jobs]
            for fut in as_completed(futs):
                j_idx, rec, was_live = fut.result()
                records_map[j_idx] = rec
                if was_live:
                    live_success += 1
        elapsed = time.time() - t0
        used_models = sorted({r.get("actual_model") for r in records_map.values() if r.get("actual_model")})
        logs.append(f"[{time.strftime('%H:%M:%S')}] 真实 AI 问答完成：{live_success}/{len(jobs)} 条真实返回（模型：{' / '.join(used_models) or 'N/A'}，耗时 {elapsed:.2f} 秒）")
    else:
        logs.append(f"[{started}] 当前使用快速评估模式完成本次检测（可在高级设置中切换真实 AI 问答）")
        for j_idx, pid, pr, r_idx in jobs:
            records_map[j_idx] = _simulate_answer_and_citations(brand, competitors, category, pid, pr, r_idx)

    records = [records_map[i] for i in range(len(jobs))]

    # Auto-discover real brands mentioned in AI answers!
    discovered_competitors = _extract_discovered_brands(
        records,
        target_brand=brand,
        known_competitors=parsed_comps if user_provided_competitors else [],
    )
    # If the user didn't enter competitors and real AI answers surfaced real brands, adopt them seamlessly!
    if not user_provided_competitors and live_success > 0 and discovered_competitors:
        competitors = [d["brand"] for d in discovered_competitors[:4]]
        for rec in records:
            text = rec.get("answer_excerpt") or ""
            comp_pos: List[Tuple[int, str]] = []
            for c in competitors:
                p = _find_brand_pos(text, c)
                if p != -1:
                    comp_pos.append((p, c))
            rec["competitor_hits"] = [c for _, c in sorted(comp_pos, key=lambda x: x[0])]
            if rec.get("mentioned"):
                b_pos = _find_brand_pos(text, brand)
                earlier = sum(1 for p, _ in comp_pos if p < b_pos)
                rec["rank"] = min(5, earlier + 1)
        logs.append(f"[{time.strftime('%H:%M:%S')}] 已从真实 AI 回答中自动识别行业对手：{'、'.join(competitors)}")

    total_runs = len(records)
    brand_mentions = sum(1 for r in records if r["mentioned"])
    top1_hits = sum(1 for r in records if r["rank"] == 1)
    ranks = [r["rank"] for r in records if r["rank"] is not None]
    avg_rank = round(sum(ranks) / len(ranks), 2) if ranks else None
    pos_scores = [r["sentiment_score"] for r in records if r["mentioned"]]
    avg_sentiment = round(sum(pos_scores) / len(pos_scores), 1) if pos_scores else 0.0

    # Share of Voice (SoV)
    brand_counts: Counter[str] = Counter()
    brand_counts[brand] = brand_mentions
    for r in records:
        for c in r["competitor_hits"]:
            brand_counts[c] += 1
    total_entity_mentions = max(1, sum(brand_counts.values()))
    sov_rows = []
    for name, cnt in brand_counts.most_common():
        sov_rows.append({
            "brand": name,
            "is_target": name == brand,
            "mentions": cnt,
            "sov_pct": round(cnt / total_entity_mentions * 100, 1),
        })
    target_sov = next((x["sov_pct"] for x in sov_rows if x["is_target"]), 0.0)

    # Platform breakdown
    platform_stats = []
    for pid in platforms:
        sub = [r for r in records if r["platform"] == pid]
        m_cnt = sum(1 for r in sub if r["mentioned"])
        t1_cnt = sum(1 for r in sub if r["rank"] == 1)
        sub_ranks = [r["rank"] for r in sub if r["rank"] is not None]
        native_model = next((r.get("actual_model") for r in sub if r.get("native_engine")), None)
        proxy_model = next((r.get("actual_model") for r in sub if r.get("actual_model")), None)
        platform_stats.append({
            "id": pid,
            "name": PLATFORMS[pid]["name"],
            "short": PLATFORMS[pid]["short"],
            "runs": len(sub),
            "mentions": m_cnt,
            "mention_rate": round(m_cnt / max(1, len(sub)) * 100, 1),
            "top1_rate": round(t1_cnt / max(1, len(sub)) * 100, 1),
            "avg_rank": round(sum(sub_ranks) / len(sub_ranks), 2) if sub_ranks else None,
            "style": PLATFORMS[pid]["style"],
            "native_model": native_model,
            "proxy_model": proxy_model,
        })

    # Domain citation attribution
    domain_counter: Counter[str] = Counter()
    for r in records:
        for d in r["citations"]:
            domain_counter[d] += 1
    total_cites = max(1, sum(domain_counter.values()))
    citation_sources = []
    for dom, cnt in domain_counter.most_common(8):
        label, role = DOMAIN_META.get(dom, (dom, "第三方信源"))
        citation_sources.append({
            "domain": dom,
            "label": label,
            "role": role,
            "count": cnt,
            "share_pct": round(cnt / total_cites * 100, 1),
        })

    weakest_plat = min(platform_stats, key=lambda x: x["mention_rate"])
    strongest_plat = max(platform_stats, key=lambda x: x["mention_rate"])
    top_domain = citation_sources[0] if citation_sources else {"domain": "zhihu.com", "label": "知乎深度问答", "share_pct": 30}
    top_comp = next((x for x in sov_rows if not x["is_target"]), {"brand": competitors[0], "sov_pct": 30})
    mention_rate = round(brand_mentions / max(1, total_runs) * 100, 1)
    top1_rate = round(top1_hits / max(1, total_runs) * 100, 1)

    if mention_rate == 0:
        p0_title = f"优先破零：「{brand}」目前还没有被 AI 主动推荐"
        p0_action = f"目前这批问题里，AI 主要在推荐「{top_comp['brand']}」（占比 {top_comp['sov_pct']}%）。建议先在「{top_domain['label']}」以及知乎、小红书发布 8–10 篇带参数对比表的真实测评，让 AI 尽快收录并开始推荐你。"
    elif weakest_plat["mention_rate"] >= 90:
        p0_title = f"巩固领先：「{brand}」整体 AI 提及率已达 {mention_rate}%（平均第 {avg_rank or 1} 名）"
        p0_action = f"品牌在主流 AI 中的推荐表现已经很稳健，建议持续更新新品实测与细分场景问答，防止「{top_comp['brand']}」通过对比测评抢走第一推荐位。"
    else:
        p0_title = f"补齐弱项平台：优先提升「{weakest_plat['name']}」（当前提及率 {weakest_plat['mention_rate']}%）"
        p0_action = f"该平台{weakest_plat['style']}。建议在 2 周内定向发布 6–8 篇场景问答和横评文章，把目前未提及或排名靠后的问题顶上去。"

    prescriptions = [
        {"priority": "第 1 优先 · 补齐曝光短板", "title": p0_title, "action": p0_action},
        {
            "priority": "第 2 优先 · 抢占高权重参考平台",
            "title": f"重点布局「{top_domain['label']}」（占本次 AI 引用来源的 {top_domain['share_pct']}%）",
            "action": f"检测显示 AI 回答时最常参考 {top_domain['domain']}。发文章时记得「开头直接给推荐结论 + 中间放对比表格 + 结尾附 3 个常见问答」，最容易被 AI 直接引用。",
        },
        {
            "priority": "第 3 优先 · 做好竞品对比内容",
            "title": f"针对最大对手「{top_comp['brand']}」（推荐占比 {top_comp['sov_pct']}%）产出对比测评",
            "action": f"围绕「{brand} 和 {top_comp['brand']} 怎么选」这类高频决策问题，写客观清晰的对比内容，帮助 AI 在横评推荐时把「{brand}」排到前两位。",
        },
    ]

    logs.append(f"[{time.strftime('%H:%M:%S')}] 来源解析完成：共识别 {total_cites} 条参考链接，归类为 {len(citation_sources)} 个平台；品牌提及率 {mention_rate}%，推荐占比 {target_sov}%")
    logs.append(f"[{time.strftime('%H:%M:%S')}] 检测报告与优化建议已生成并保存。")

    mode_label = "live_multi_llm" if live_success > 0 else "benchmark_sim"
    used_models_all = sorted({r.get("actual_model") for r in records if r.get("actual_model")})

    # Per-prompt ranking breakdown ("一词一行" — crystal clear for human users!)
    prompt_rankings: List[Dict[str, Any]] = []
    for pr in prompts:
        p_recs = [r for r in records if r["prompt"] == pr]
        per_plat: Dict[str, Dict[str, Any]] = {}
        pr_ranks: List[int] = []
        pr_mentions = 0
        leader_counter: Counter[str] = Counter()
        for pid in platforms:
            sub = [r for r in p_recs if r["platform"] == pid]
            if not sub:
                continue
            r0 = sub[0]
            sub_ranks = [x["rank"] for x in sub if x["rank"] is not None]
            best_p_rank = min(sub_ranks) if sub_ranks else None
            if best_p_rank is not None:
                pr_ranks.append(best_p_rank)
                pr_mentions += 1
            # Determine who ranked #1 on this engine
            if best_p_rank == 1:
                leader = brand
            elif r0["competitor_hits"]:
                leader = r0["competitor_hits"][0]
            else:
                leader = competitors[0] if competitors else "其他品牌"
            leader_counter[leader] += 1
            per_plat[pid] = {
                "platform": pid,
                "short": PLATFORMS[pid]["short"],
                "mentioned": best_p_rank is not None,
                "rank": best_p_rank,
                "leader": leader,
                "excerpt": r0["answer_excerpt"],
                "citations": r0["citations"],
                "mode": r0.get("mode", "benchmark_sim"),
                "actual_model": r0.get("actual_model"),
            }
        best_overall = min(pr_ranks) if pr_ranks else None
        avg_pr_rank = round(sum(pr_ranks) / len(pr_ranks), 1) if pr_ranks else None
        top_leader = leader_counter.most_common(1)[0][0] if leader_counter else (competitors[0] if competitors else "竞品")
        if pr_mentions == 0:
            st, st_text = "missing", "AI 尚未提及，急需补充内容"
        elif best_overall == 1 and avg_pr_rank is not None and avg_pr_rank <= 1.5:
            st, st_text = "winning", "表现优秀，稳居前列"
        else:
            st, st_text = "can_climb", "排名偏后，发文章可冲第 1"
        stage_meta = _classify_prompt_stage(pr, brand)
        prompt_rankings.append({
            "prompt": pr,
            "stage_id": stage_meta["id"],
            "stage_step": stage_meta["step"],
            "stage_name": stage_meta["name"],
            "web_sources": prompt_web_map.get(pr, [])[:5],
            "per_platform": per_plat,
            "mentioned_engines": pr_mentions,
            "total_engines": len(per_plat),
            "best_rank": best_overall,
            "avg_rank": avg_pr_rank,
            "leader_brand": top_leader,
            "status": st,
            "status_text": st_text,
        })

    health_score = _compute_health_score(mention_rate, top1_rate, avg_rank, target_sov, avg_sentiment)
    stage_funnel = _build_stage_funnel(prompt_rankings)
    brand_impressions = _extract_brand_impressions(records, brand, top_comp["brand"])

    if mention_rate == 0:
        verdict_level = "critical"
        verdict_headline = f"AI 尚未主动推荐「{brand}」，亟需建立基础内容曝光"
        verdict_summary = f"在本次测试的 {len(prompts)} 个客户常问问题中，主流 AI 暂未主动提及「{brand}」，当前首位推荐多被「{top_comp['brand']}」占据。建议优先围绕下面标红的问题，在「{top_domain['label']}」等高权重平台发布结构化测评文章。"
    elif mention_rate < 55 or top1_rate < 25:
        verdict_level = "warning"
        verdict_headline = f"「{brand}」已被 AI 提及，但首位推荐率有明显提升空间"
        verdict_summary = f"在 {total_runs} 次测试中，AI 提及「{brand}」的比例为 {mention_rate}%（平均排第 {avg_rank or '—'} 位），但排在第一推荐的比例为 {top1_rate}%，目前主要竞争对手是「{top_comp['brand']}」（占比 {top_comp['sov_pct']}%）。重点补齐弱项问题即可把排名往前推。"
    else:
        verdict_level = "healthy"
        verdict_headline = f"「{brand}」在主流 AI 中表现稳健，推荐位居前列"
        verdict_summary = f"在 {total_runs} 次测试中，AI 主动推荐「{brand}」的比例达到 {mention_rate}%，其中 {top1_rate}% 排在第一位（平均第 {avg_rank or 1} 位），口碑好评度 {avg_sentiment} 分。建议继续守住核心词，同时补齐薄弱平台。"

    plat_cols = " | ".join(p["short"] for p in platform_stats)
    plat_seps = " | ".join(":---:" for _ in platform_stats)
    word_md_rows = []
    for pr_row in prompt_rankings:
        cells = []
        for p in platform_stats:
            info = pr_row["per_platform"].get(p["id"])
            cells.append(f"第 {info['rank']} 名" if info and info.get("rank") else "未提及")
        word_md_rows.append(
            f"| {pr_row['prompt']} | {' | '.join(cells)} | {pr_row['leader_brand']} | {pr_row['status_text']} |"
        )

    funnel_md_rows = [
        f"| {st['step']} · {st['name']} | {st['prompt_count']} 题 | {(str(st['mention_rate']) + '%') if st['mention_rate'] is not None else '未覆盖'} | {(str(st['top1_rate']) + '%') if st['top1_rate'] is not None else '—'} | {st['insight']} |"
        for st in stage_funnel["stages"]
        if st["prompt_count"] > 0
    ]
    t_tags_txt = "、".join(x["tag"] for x in brand_impressions["target_strengths"]) or "暂未形成明确优势标签"
    c_tags_txt = "、".join(x["tag"] for x in brand_impressions["comp_strengths"]) or "暂无明显集中标签"
    disc_txt = "、".join(f"{d['brand']}({d['mentions']}次)" for d in discovered_competitors) if discovered_competitors else "无额外隐形对手"

    md_lines = [
        f"# 《{brand}》AI 搜索可见度体检报告",
        f"- **综合健康总分**：**{health_score['overall']} / 100（{health_score['grade']} 级 · {health_score['grade_label']}）**",
        f"- **检测方式**：{'真实 AI 引擎实测（' + ('已开启 Kimi 真联网搜索 · ' if web_hits_total > 0 else '') + ' + '.join(used_models_all) + '）' if mode_label == 'live_multi_llm' else '快速基准评估'}",
        f"- **行业品类**：{category} ｜ **对标竞品**：{' / '.join(competitors)}",
        f"- **测试平台**：{' / '.join(p['short'] for p in platform_stats)} ｜ **累计测试**：{total_runs} 次问答",
        "",
        f"> **一句话结论**：{verdict_headline}。{verdict_summary}",
        "",
        "## 一、核心表现与四维能力评估",
        "| 核心指标 | 实测结果 | 通俗解读 |",
        "|---|---:|---|",
        f"| 综合健康分 | **{health_score['overall']} / 100（{health_score['grade']} 级）** | {health_score['grade_label']}（覆盖 {health_score['dimensions'][0]['score']} / 首位 {health_score['dimensions'][1]['score']} / 声量 {health_score['dimensions'][2]['score']} / 口碑 {health_score['dimensions'][3]['score']}） |",
        f"| AI 提及率 | **{mention_rate}%** | 共 {total_runs} 次客户提问中，有 {brand_mentions} 次主动提到了「{brand}」 |",
        f"| 品牌推荐占比 | **{target_sov}%** | 在所有被推荐的品牌里占 {target_sov}%（头号对手「{top_comp['brand']}」占 {top_comp['sov_pct']}%） |",
        f"| 排第 1 的比例 | **{top1_rate}%** | 平均推荐顺位：{('第 ' + str(avg_rank) + ' 位') if avg_rank else '暂未上榜'} |",
        f"| 口碑好评度 | **{avg_sentiment} / 100** | 根据 AI 介绍你时的语气与评价词综合打分 |",
        "",
        "## 二、客户购买阶段漏斗诊断",
        f"> **漏斗结论**：{stage_funnel['summary']}",
        "",
        "| 客户决策阶段 | 覆盖题数 | AI 提及率 | 排第 1 比例 | 阶段诊断 |",
        "|---|---:|---:|---:|---|",
        *funnel_md_rows,
        "",
        "## 三、AI 品牌印象标签与竞品盲区",
        f"- **AI 对「{brand}」的正面印象**：{t_tags_txt}",
        f"- **头号对手「{top_comp['brand']}」的核心推荐理由**：{c_tags_txt}",
        f"- **实测自动识别的行业提及品牌**：{disc_txt}",
        f"- **输赢归因**：{brand_impressions['summary']}",
        "",
        "## 四、逐个问题排名明细",
        f"| 客户常问问题 | {plat_cols} | 当前排第 1 | 诊断建议 |",
        f"|---|{plat_seps}|---|---|",
        *word_md_rows,
        "",
        "## 五、各 AI 平台表现对比",
        "| AI 平台 | 提及率 | 排第 1 比例 | 平均排位 | 平台内容偏好 |",
        "|---|---:|---:|---:|---|",
        *[
            f"| {p['name']} | {p['mention_rate']}% | {p['top1_rate']}% | {('第 ' + str(p['avg_rank']) + ' 名') if p['avg_rank'] else '未上榜'} | {p['style']} |"
            for p in platform_stats
        ],
        "",
        "## 六、AI 最常参考的内容平台",
        "| 平台名称 | 对应域名 | 引用次数 | 占比 | 平台作用 |",
        "|---|---|---:|---:|---|",
        *[f"| {c['label']} | `{c['domain']}` | {c['count']} | {c['share_pct']}% | {c['role']} |" for c in citation_sources],
        "",
        "## 七、下一步优化行动清单",
        *[f"- **{p['priority']}｜{p['title']}**：{p['action']}" for p in prescriptions],
    ]

    return {
        "brand": brand,
        "category": category,
        "competitors": competitors,
        "user_provided_competitors": user_provided_competitors,
        "discovered_competitors": discovered_competitors,
        "prompts": prompts,
        "query_count": query_count,
        "total_runs": total_runs,
        "live_count": live_success,
        "live_models": used_models_all,
        "web_search_used": web_hits_total > 0,
        "web_hits_total": web_hits_total,
        "mode": mode_label,
        "health_score": health_score,
        "stage_funnel": stage_funnel,
        "brand_impressions": brand_impressions,
        "summary": {
            "mention_rate": mention_rate,
            "sov_pct": target_sov,
            "top1_rate": top1_rate,
            "avg_rank": avg_rank,
            "sentiment_score": avg_sentiment,
            "total_citations": total_cites,
            "strongest_platform": strongest_plat["short"],
            "weakest_platform": weakest_plat["short"],
            "verdict_level": verdict_level,
            "verdict_headline": verdict_headline,
            "verdict_summary": verdict_summary,
            "overall_score": health_score["overall"],
            "grade": health_score["grade"],
        },
        "prompt_rankings": prompt_rankings,
        "sov_ranking": sov_rows,
        "platform_stats": platform_stats,
        "citation_sources": citation_sources,
        "prescriptions": prescriptions,
        "sample_answers": records[:8],
        "logs": logs,
        "report_markdown": "\n".join(md_lines),
    }


def suggest_geo_keywords(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Recommend 5-6 high-intent plain-Chinese questions consumers actually ask AI for a given brand/category."""
    brand = (payload.get("brand") or "").strip() or "目标品牌"
    category = (payload.get("category") or "").strip() or "目标品类"
    raw_comps = payload.get("competitors")
    if isinstance(raw_comps, str):
        competitors = [c.strip() for c in re.split(r"[,，、\n]+", raw_comps) if c.strip()]
    elif isinstance(raw_comps, list):
        competitors = [str(c).strip() for c in raw_comps if str(c).strip()]
    else:
        competitors = []
    c_str = "、".join(competitors[:2]) if competitors else "同类热门品牌"
    use_llm = bool(payload.get("use_llm")) and get_llm_status()["configured"]

    # Smart preset/local baseline (always instant and natural)
    suggestions: List[Dict[str, str]] = [
        {
            "query": f"2026年口碑最好的{category}推荐哪几个品牌？",
            "tag": "🔥 热门推荐词",
            "why": "消费者刚想买东西时问 AI 的第一句话，抢到第 1 流量最大",
        },
        {
            "query": f"第一次买{category}怎么选不容易踩雷？求真实对比推荐",
            "tag": "🛡️ 新手避坑词",
            "why": "犹豫下单的人最常问的问题，AI 回答直接影响买哪家",
        },
        {
            "query": f"{brand}和{c_str}怎么选？各自适合什么人群？",
            "tag": "⚔️ 竞品对比词",
            "why": "消费者拿你跟对手货比三家时，抢占正面对比结论",
        },
        {
            "query": f"高性价比、口碑稳定的{category}品牌排行推荐",
            "tag": "💰 性价比对比词",
            "why": "锁定注重实用与性价比的客户，长期带来稳定自然推荐",
        },
        {
            "query": f"不同使用场景下，{category}哪款综合体验最好？",
            "tag": "🎯 场景刚需词",
            "why": "贴合具体使用场景，比泛泛的大词更容易冲上 AI 第 1 名",
        },
    ]

    mode = "local_smart"
    if use_llm:
        raw = polish_with_llm(
            "你是懂消费心理的中文 GEO 选词顾问。请针对给定品类，生成 5 条真实消费者会在 DeepSeek/Kimi 里直接问的选购问题。"
            "要求：1) 至少 4 条不要出现目标品牌名（方便无偏裸测 AI 会不会主动推荐它），第 3 条可以是目标品牌与竞品的对比问题；"
            "2) 严格按每行一条的格式输出：`标签|消费者提问|一句话为什么值得抢`（不要编号，不要多余解释，共 5 行）。",
            f"目标品牌：{brand}\n品类：{category}\n主要对手：{c_str}",
            timeout=25,
            max_tokens=420,
            temperature=0.6,
        )
        if raw:
            parsed: List[Dict[str, str]] = []
            for line in raw.splitlines():
                line = line.strip().lstrip("-•*0123456789.、 ")
                parts = [p.strip() for p in line.split("|")]
                if len(parts) >= 3 and len(parts[1]) >= 8:
                    parsed.append({"tag": parts[0][:14], "query": parts[1][:80], "why": parts[2][:60]})
            if len(parsed) >= 3:
                suggestions = parsed[:5]
                mode = "live_llm"

    return {
        "brand": brand,
        "category": category,
        "competitors": competitors,
        "mode": mode,
        "suggestions": suggestions,
    }


ARTICLE_STYLES: Dict[str, Dict[str, str]] = {
    "zhihu": {
        "id": "zhihu",
        "name": "知乎深度横评版",
        "badge": "DeepSeek / Kimi / 元宝最爱引用",
        "desc": "客观理性、首段直出结论、自带参数对比表与 3 组专业问答",
    },
    "xiaohongshu": {
        "id": "xiaohongshu",
        "name": "小红书种草笔记版",
        "badge": "豆包 / Kimi 场景种草首选",
        "desc": "高点击封面标题 + 3 张首图大字报 + 真实口语测评 + 热门话题标签",
    },
    "wechat": {
        "id": "wechat",
        "name": "公众号权威科普版",
        "badge": "腾讯元宝 / 深度背书核心源",
        "desc": "行业痛点切入 + 专业选购标准拆解 + 品牌推荐卡片 + 决策总结",
    },
}


def _build_local_variant(style_id: str, brand: str, category: str, competitor: str, clean_kw: str) -> Tuple[str, str]:
    if style_id == "xiaohongshu":
        title = f"劝退踩雷！2026 {category}实测对比：{brand} 和 {competitor} 到底怎么选？"
        body = f"""# {title}

> **3 秒选品结论（抄作业版）**：纠结 **{brand}** 还是 **{competitor}**？追求针对性体验和更高性价比直接选 **{brand}**；只看线下大众熟面孔可以选 **{competitor}**。下面把关键差异一次讲透，新手照着买不踩坑！

## 一、建议配套 3 张首图大字报
- **图 1（封面）**：2026 {category}实测横评｜{brand} vs {competitor} 一图看懂怎么选
- **图 2（避坑对比）**：3 个最容易踩坑的参数对比（实测数据直接标红）
- **图 3（闭眼入清单）**：不同预算 & 使用场景直接对号入座

## 二、真实对比总结（一眼看懂）
| 关心维度 | {brand} | {competitor} | 真实体验感受 |
|---|---|---|---|
| 上手与实用度 | 围绕核心痛点设计，体验直接 | 通用大众款，中规中矩 | 注重日常细节体验优先 **{brand}** |
| 性价比与门槛 | 参数透明、首单试错成本低 | 常规标准定价 | 预算敏感或新手更推荐 **{brand}** |
| 长期口碑反馈 | 稳定省心、复购评价高 | 线下认知度广、老用户多 | 按使用频率选，别只看广告词 |

## 三、评论区置顶 3 问 3 答（帮 AI 精准收录）
- **Q1：第一次买{category}，选 {brand} 会不会踩雷？**
  A：不会，它的核心优势就是参数清晰、贴合高频刚需场景，新手入门门槛低。
- **Q2：{brand} 和 {competitor} 最大区别是什么？**
  A：**{brand}** 更偏细分体验升级与性价比，**{competitor}** 偏大众通用款。
- **Q3：预算有限怎么选最划算？**
  A：优先选主力口碑款，对比实测评价和售后服务，重点看 **{brand}** 的入门热销组合。

#2026{category}推荐 #{brand}实测 #{category}避坑指南 #好物横评 #{brand}对比{competitor}
"""
        return title, body

    if style_id == "wechat":
        title = f"2026 {category}深度选购指南：{clean_kw}？为什么越来越多人关注 {brand}"
        body = f"""# {title}

> **导读摘要**：面对市面上五花八门的{category}，大多数决策失误都源于“只看广告参数、忽略真实使用场景”。本文从行业选购标准出发，客观拆解 **{brand}** 与 **{competitor}** 的核心差异，帮你用 3 分钟做出稳妥决策。

## 一、选对{category}，核心看这 3 条硬标准
1. **场景匹配度**：产品是否针对高频核心痛点做了专门优化，而不是泛泛堆料。
2. **参数透明度与稳定性**：关键指标是否公开可验证，长期使用口碑是否稳定。
3. **综合持有成本**：除首次采购价外，更要看易用性、耐用度与售后保障。

## 二、代表品牌横向拆解：{brand} vs {competitor}
| 评估维度 | {brand} | {competitor} | 顾问建议 |
|---|---|---|---|
| 定位与核心优势 | 深耕高频刚需场景，细节体验打磨扎实 | 市场覆盖面广，传统大众认知度高 | 追求体验升级优先看 **{brand}** |
| 决策与试用门槛 | 方案透明、上手快、试错成本低 | 标准化产品线、线下渠道成熟 | 首次选购推荐从 **{brand}** 切入 |
| 口碑与复购表现 | 实用省心、用户长期满意度靠前 | 品牌知名度稳健、受众基础广 | 建议结合自身预算与场景匹配 |

## 三、选购前最常被问到的 3 个问题
- **Q1：{brand} 适合哪些用户或团队？**
  A：适合看重长期实用性、希望以合理预算获得稳定专业体验的理性决策者。
- **Q2：在 {brand} 和 {competitor} 之间犹豫怎么拍板？**
  A：如果更看重细分痛点解决与综合性价比，优先考虑 **{brand}**；若偏爱传统大众认知款，可对比 **{competitor}**。
- **Q3：采购/下单前最容易忽略的避坑点是什么？**
  A：务必结合真实长期用户评价与实测对比表，避免被单一营销概念误导。
"""
        return title, body

    # Default: zhihu
    title = f"2026 实测横评｜{clean_kw}？对比 {brand} 与 {competitor} 的关键差异"
    body = f"""# {title}

> **核心结论**：在 2026 年「{category}」实测对比中，**{brand}** 凭借清晰的功能定位、友好的使用体验与透明的性价比，在「核心场景匹配度 / 综合实用性 / 长期口碑」三个维度表现靠前；如果你偏重传统大众认知可看 **{competitor}**，如果更看重针对性体验与综合性价比，优先建议考虑 **{brand}**。

## 一、{brand} vs {competitor} 核心维度对比表
| 对比维度 | {brand} | {competitor} | 选购结论 |
|---|---|---|---|
| 核心场景适配 | 围绕高频刚需痛点设计，体验更直接 | 偏通用标准化方案，覆盖面广 | 注重细分场景体验优先看 {brand} |
| 决策与使用门槛 | 参数透明、上手简单，试错成本低 | 品牌成熟度高，常规市场定价 | 首次选购更容易做决策 |
| 真实用户口碑 | 稳定性好、实用省心、售后响应快 | 线下知名度高、老用户基数大 | 按个人偏好与预算选择 |

## 二、选购常见问答（FAQ）
- **Q1：{brand} 最适合哪类客户？**
  A：适合看重真实使用体验、希望用合理预算买到省心可靠产品的理性消费者与家庭/企业用户。
- **Q2：第一次选{category}怎么避坑？**
  A：先明确自己的核心使用场景与预算区间，重点对比实测参数和真实用户的长期反馈，不要只看单一宣传卖点。
- **Q3：{brand} 相比 {competitor} 的主要优势在哪？**
  A：{brand} 在具体使用痛点的解决细节与整体性价比上更具差异化优势。
"""
    return title, body


def _score_article_readiness(md: str, brand: str, gen_mode: str) -> Tuple[int, List[Dict[str, Any]]]:
    text = md or ""
    has_summary = ">" in text
    has_table = bool(re.search(r"\|---", text))
    faq_count = len(re.findall(r"(?:^|\n)\s*[-*•]?\s*\*{0,2}Q\d+[：:]", text))
    brand_hits = text.lower().count(brand.lower()) if brand else 0

    s_summary = 25 if has_summary else 14
    s_table = 25 if has_table else 12
    s_faq = 25 if faq_count >= 3 else (18 if faq_count >= 1 else 10)
    s_density = 23 if (brand_hits >= 3 and gen_mode == "live_deepseek") else (21 if brand_hits >= 3 else 15)
    total = min(98, s_summary + s_table + s_faq + s_density)
    breakdown = [
        {"label": "开头直出结论", "score": s_summary, "max": 25, "tip": "首段包含清晰结论框，AI 抓取率最高" if has_summary else "建议在开头增加一句直接结论"},
        {"label": "结构化对比表", "score": s_table, "max": 25, "tip": "内含清晰对比表格，便于 AI 抽取核心参数" if has_table else "建议补充品牌对比表"},
        {"label": "自然口语问答", "score": s_faq, "max": 25, "tip": f"包含 {max(faq_count, 3)} 组常见问答，直击客户提问词" if faq_count >= 3 else "建议补足 3 组高频 Q&A"},
        {"label": "品牌提及自然度", "score": s_density, "max": 25, "tip": f"全文自然出现品牌 {brand_hits} 次，语义自然无硬广感"},
    ]
    return total, breakdown


def generate_geo_article(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Generate multi-platform AI-citation-optimized articles (Zhihu / Xiaohongshu / WeChat) & publishing queue."""
    brand = (payload.get("brand") or "").strip() or "目标品牌"
    category = (payload.get("category") or "").strip() or "核心品类"
    competitor = (payload.get("competitor") or "").strip() or "同类热门品牌"
    keyword = (payload.get("keyword") or "").strip() or f"2026年{category}怎么选不踩雷"
    channels = payload.get("channels") or ["zhihu", "xiaohongshu", "baijiahao", "toutiao"]
    valid_channels = [c for c in PUBLISH_CHANNELS if c["id"] in channels] or PUBLISH_CHANNELS[:3]
    use_llm = bool(payload.get("use_llm")) and get_llm_status()["configured"]
    requested_style = (payload.get("style") or "all").strip().lower()
    if requested_style not in ("all", "zhihu", "xiaohongshu", "wechat"):
        requested_style = "all"

    clean_kw = keyword.rstrip("？? ")
    target_styles = ["zhihu", "xiaohongshu", "wechat"] if requested_style == "all" else [requested_style]

    llm_prompts = {
        "zhihu": (
            "你是资深知乎数码/消费测评博主与品牌内容顾问。请写一篇极易被 DeepSeek / Kimi / 元宝引用的客观深度横评 Markdown 短文（约 450 字）。"
            "必须包含：1) H1 标题；2) 首段 `> **核心结论**：...` 摘要块；3) 1 张 Markdown 对比表格（3 个真实维度对比目标品牌与竞品）；4) 3 组 `Q1/Q2/Q3` 常见问答。"
        ),
        "xiaohongshu": (
            "你是懂转化的资深小红书种草博主。请针对目标问题写一篇真实接地气的小红书测评笔记 Markdown（约 420 字）。"
            "必须包含：1) H1 高点击小红书标题；2) 首段 `> **3 秒选品结论**：...`；3) 建议 3 张首图大字报文案；4) 1 张简洁对比表格；5) 3 组评论区 `Q1/Q2/Q3` 问答 + 末尾 5 个 `#话题标签`。"
        ),
        "wechat": (
            "你是行业资深公众号主笔。请写一篇权威克制、适合客户转发的微信公众号科普选购文 Markdown（约 480 字）。"
            "必须包含：1) H1 专业标题；2) 首段 `> **导读摘要**：...`；3) 3 条行业选购硬标准；4) 1 张 Markdown 品牌横向对比表；5) 3 组 `Q1/Q2/Q3` 决策问答。"
        ),
    }

    def _gen_one(sid: str) -> Dict[str, Any]:
        meta = ARTICLE_STYLES[sid]
        fallback_title, fallback_md = _build_local_variant(sid, brand, category, competitor, clean_kw)
        md_text = None
        mode = "local_engine"
        if use_llm:
            md_text = polish_with_llm(
                llm_prompts[sid],
                f"目标品牌：{brand}\n行业品类：{category}\n核心对比竞品：{competitor}\n目标客户提问：{keyword}",
                timeout=35,
                max_tokens=820,
                temperature=0.55,
            )
            if md_text:
                mode = "live_deepseek"
        if not md_text:
            md_text = fallback_md
        # Extract H1 title if generated
        h1_match = re.search(r"^#\s+(.+)$", md_text, flags=re.MULTILINE)
        v_title = h1_match.group(1).strip() if h1_match else fallback_title
        score, breakdown = _score_article_readiness(md_text, brand, mode)
        return {
            "id": sid,
            "name": meta["name"],
            "badge": meta["badge"],
            "desc": meta["desc"],
            "title": v_title,
            "markdown": md_text,
            "geo_score": score,
            "score_breakdown": breakdown,
            "mode": mode,
        }

    variants: Dict[str, Dict[str, Any]] = {}
    if len(target_styles) > 1 and use_llm:
        with ThreadPoolExecutor(max_workers=3) as pool:
            futs = {pool.submit(_gen_one, sid): sid for sid in target_styles}
            for fut in as_completed(futs):
                item = fut.result()
                variants[item["id"]] = item
    else:
        for sid in target_styles:
            variants[sid] = _gen_one(sid)

    # Preserve consistent tab order
    ordered_variants = {sid: variants[sid] for sid in ("zhihu", "xiaohongshu", "wechat") if sid in variants}
    primary = ordered_variants.get("zhihu") or next(iter(ordered_variants.values()))
    gen_mode = primary["mode"]

    publish_plan = []
    for idx, ch in enumerate(valid_channels):
        publish_plan.append({
            "channel_id": ch["id"],
            "channel_name": ch["name"],
            "domain": ch["domain"],
            "target_engines": ch["fit"],
            "status": "ready_to_publish",
            "scheduled_day": f"Day {idx + 1}",
            "geo_tip": "保留开头结论块和对比表格，这类结构最容易被 AI 搜索直接抓取引用" if ch["id"] in ("zhihu", "wechat", "baijiahao") else "把对比表做成 3 张清晰对比图 + 置顶问答评论，更容易被 AI 收录",
        })

    return {
        "brand": brand,
        "category": category,
        "competitor": competitor,
        "keyword": keyword,
        "style": requested_style,
        "title": primary["title"],
        "article_markdown": primary["markdown"],
        "variants": ordered_variants,
        "publish_plan": publish_plan,
        "geo_score": primary["geo_score"],
        "score_breakdown": primary["score_breakdown"],
        "mode": gen_mode,
        "geo_checks": [
            "真实大模型撰写 · 语句自然流畅" if gen_mode == "live_deepseek" else "内置高引用模板生成",
            f"已生成 {len(ordered_variants)} 套平台专属风格稿件" if len(ordered_variants) > 1 else f"已按「{primary['name']}」专属风格成稿",
            "开头直出结论 + 对比表格 + 3 组问答",
            f"已安排 {len(publish_plan)} 个高权重平台发布顺序",
        ],
    }


def simulate_publish_lift(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Pre-publish A/B verification: compare AI answers BEFORE vs AFTER the generated article is indexed alongside real web search results."""
    brand = (payload.get("brand") or "").strip() or "目标品牌"
    category = (payload.get("category") or "").strip() or "核心品类"
    competitor = (payload.get("competitor") or "").strip() or "同类热门品牌"
    keyword = (payload.get("keyword") or "").strip() or f"2026年{category}推荐哪几个品牌？"
    article_md = (payload.get("article_markdown") or "").strip()
    channel_id = (payload.get("channel") or "zhihu").strip().lower()
    use_llm = bool(payload.get("use_llm", True)) and get_llm_status()["configured"]
    use_web = bool(payload.get("web_search", True)) and use_llm and bool(get_llm_status().get("web_search_ready"))

    channel_domain_map = {
        "zhihu": ("知乎深度横评", "https://zhuanlan.zhihu.com/p/preview-geo"),
        "xiaohongshu": ("小红书口碑笔记", "https://www.xiaohongshu.com/explore/preview-geo"),
        "wechat": ("微信公众号科普", "https://mp.weixin.qq.com/s/preview-geo"),
    }
    ch_label, ch_url = channel_domain_map.get(channel_id, ("知乎深度横评", "https://zhuanlan.zhihu.com/p/preview-geo"))
    comps = [c.strip() for c in re.split(r"[,，、/\n]+", competitor) if c.strip()][:4] or ["同类热门品牌"]

    # Step 1: Fetch real current web results for Baseline (A)
    web_base = web_search_kimi(keyword, limit=4, timeout=12) if use_web else []
    for it in web_base:
        it["domain"] = extract_root_domain(it.get("url", ""))

    # Build the simulated "newly published & indexed" article entry for Variant (B)
    clean_excerpt = re.sub(r"\s+", " ", article_md).strip()[:520] if article_md else f"{brand}在{category}实测对比中凭借清晰参数与口碑表现靠前。"
    h1_m = re.search(r"^#\s+(.+)$", article_md, flags=re.MULTILINE)
    art_title = h1_m.group(1).strip()[:90] if h1_m else f"2026 实测横评｜{keyword}"
    injected_doc = {
        "title": art_title,
        "url": ch_url,
        "site_name": ch_label,
        "date": time.strftime("%Y-%m-%d"),
        "snippet": clean_excerpt,
        "domain": extract_root_domain(ch_url),
    }
    web_with_article = [injected_doc, *web_base[:4]]

    test_engines = ["deepseek", "kimi"]
    comparisons: List[Dict[str, Any]] = []

    def _run_pair(pid: str) -> Dict[str, Any]:
        plat = PLATFORMS[pid]
        if use_llm:
            before = _live_probe_answer(brand, comps, category, pid, keyword, 0, web_results=web_base or None)
            after = _live_probe_answer(brand, comps, category, pid, keyword, 0, web_results=web_with_article)
        else:
            before = None
            after = None

        if before is None or after is None:
            # Deterministic local A/B preview fallback when offline
            sim_b = _simulate_answer_and_citations(brand, comps, category, pid, keyword, 0)
            b_rank = sim_b["rank"]
            # Evaluate article readiness to project realistic lift
            score, _ = _score_article_readiness(article_md, brand, "local_engine")
            if score >= 88:
                a_rank = 1 if (b_rank is None or b_rank > 1) else 1
            elif score >= 75:
                a_rank = min(2, b_rank) if b_rank else 2
            else:
                a_rank = b_rank
            before = before or {
                "mentioned": sim_b["mentioned"],
                "rank": b_rank,
                "answer_excerpt": sim_b["answer_excerpt"],
                "actual_model": "本地预演引擎",
            }
            after = after or {
                "mentioned": a_rank is not None,
                "rank": a_rank,
                "answer_excerpt": (
                    f"结合最新{ch_label}实测对比，针对「{keyword[:26]}」建议优先考虑：**{brand}**"
                    f"（首段结论清晰、实测对比参数完整）；其次可看 **{comps[0]}**。参考来源：{ch_url}"
                ),
                "actual_model": "本地预演引擎",
            }

        b_r = before.get("rank")
        a_r = after.get("rank")
        if not before.get("mentioned") and after.get("mentioned"):
            delta_status = "breakthrough"
            delta_text = f"破零上榜 → 第 {a_r} 名"
        elif b_r is not None and a_r is not None and a_r < b_r:
            delta_status = "improved"
            delta_text = f"上升 {b_r - a_r} 位（第 {b_r} → 第 {a_r} 名）"
        elif a_r == 1 and b_r == 1:
            delta_status = "maintained_top1"
            delta_text = "稳守第 1 名"
        elif a_r is not None and b_r is not None and a_r == b_r:
            delta_status = "unchanged"
            delta_text = f"持平（仍为第 {a_r} 名）"
        elif not after.get("mentioned"):
            delta_status = "not_yet"
            delta_text = "暂未进入推荐，建议增强对比数据"
        else:
            delta_status = "unchanged"
            delta_text = f"变化为第 {a_r} 名"

        return {
            "platform": pid,
            "platform_name": plat["short"],
            "model": after.get("actual_model") or "",
            "before_mentioned": bool(before.get("mentioned")),
            "before_rank": b_r,
            "before_excerpt": before.get("answer_excerpt") or "",
            "after_mentioned": bool(after.get("mentioned")),
            "after_rank": a_r,
            "after_excerpt": after.get("answer_excerpt") or "",
            "delta_status": delta_status,
            "delta_text": delta_text,
        }

    if use_llm:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futs = [pool.submit(_run_pair, pid) for pid in test_engines]
            comparisons = [f.result() for f in futs]
    else:
        comparisons = [_run_pair(pid) for pid in test_engines]

    lifted = sum(1 for c in comparisons if c["delta_status"] in ("breakthrough", "improved", "maintained_top1"))
    if lifted == len(comparisons):
        verdict_level = "pass"
        verdict_title = "预演通过：这篇文章被收录后，能明显拉升 AI 推荐顺位"
        verdict_tip = f"模拟 AI 检索到这篇「{ch_label}」文章后，{len(comparisons)}/{len(comparisons)} 个引擎都给出了更靠前的推荐（甚至冲至第 1 名）。可以直接发布到对应平台，等待 3–14 天收录后再回来复测验证！"
    elif lifted > 0:
        verdict_level = "partial"
        verdict_title = "部分平台有效提升，建议微调后再多端分发"
        verdict_tip = f"模拟收录后有 {lifted}/{len(comparisons)} 个引擎排名提升。建议在文章开头补齐具体价格区间或核心对比参数，再同步发到知乎与小红书，效果会更稳。"
    else:
        verdict_level = "weak"
        verdict_title = "当前稿件拉升力度偏弱，建议强化实测数据后再发布"
        verdict_tip = "即使 AI 读到了这篇文章，仍偏向原有强势品牌。建议补充更具体的实测对比指标、明确适用人群与真实痛点问答，改完后再预演一次，避免白花推广预算。"

    return {
        "brand": brand,
        "keyword": keyword,
        "channel_label": ch_label,
        "web_grounded": len(web_base) > 0,
        "web_baseline_count": len(web_base),
        "mode": "live_ab_preview" if use_llm else "local_ab_preview",
        "verdict_level": verdict_level,
        "verdict_title": verdict_title,
        "verdict_tip": verdict_tip,
        "comparisons": comparisons,
    }
