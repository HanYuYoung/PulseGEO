"""PulseGEO 独立单元测试（覆盖域名清洗、多引擎监测、高引用文章分发与 SQLite 任务管理）"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.geo import (
    GEO_PRESETS,
    _extract_brand_impressions,
    _extract_discovered_brands,
    extract_root_domain,
    generate_geo_article,
    parse_citations_from_text,
    run_geo_audit,
)
from server import dispatch_api, init_db, list_geo_tasks, list_publish_tasks


def test_domain_normalization_and_citation_extraction():
    assert extract_root_domain("https://zhuanlan.zhihu.com/p/9988") == "zhihu.com"
    assert extract_root_domain("https://mp.weixin.qq.com/s/xyz") == "mp.weixin.qq.com"
    assert extract_root_domain("https://baijiahao.baidu.com/s?id=12") == "baijiahao.baidu.com"
    cites = parse_citations_from_text("参考 https://www.xiaohongshu.com/explore/1 和 smzdm.com")
    assert cites == ["xiaohongshu.com", "smzdm.com"]


def test_geo_audit_and_prescription_logic():
    audit = run_geo_audit(GEO_PRESETS["coldbrew_2026"])
    assert audit["total_runs"] == 24
    assert len(audit["platform_stats"]) == 4
    assert len(audit["sov_ranking"]) >= 4
    assert len(audit["citation_sources"]) >= 3
    assert len(audit["prescriptions"]) == 3
    assert "巷口冷萃" in audit["report_markdown"]


def test_geo_article_and_sqlite_persistence(tmp_path):
    db = tmp_path / "pulsegeo_test.db"
    init_db(db)

    code, health = dispatch_api("GET", "/api/health", {}, {}, db_path=db)
    assert code == 200
    assert health["status"] == "ok"

    code, audit = dispatch_api("POST", "/api/geo/audit", {}, GEO_PRESETS["sports_real_2026"], db_path=db)
    assert code == 200
    assert audit["task_id"] == 1
    assert len(audit["prompt_rankings"]) == len(GEO_PRESETS["sports_real_2026"]["prompts"])

    code, kw = dispatch_api("POST", "/api/geo/keywords", {}, {"brand": "三顿半", "category": "即溶黑咖啡", "use_llm": False}, db_path=db)
    assert code == 200
    assert len(kw["suggestions"]) >= 5

    code, art = dispatch_api("POST", "/api/geo/article", {}, {"brand": "外星人电解质水", "use_llm": False}, db_path=db)
    assert code == 200
    assert art["publish_task_id"] == 1
    assert len(art["publish_plan"]) >= 3

    tasks = list_geo_tasks(db_path=db)
    assert len(tasks) == 1
    assert "avg_rank" in tasks[0]
    assert len(list_publish_tasks(db_path=db)) == 1


def test_clean_defaults_and_no_demo_brand_leakage():
    audit = run_geo_audit({
        "brand": "星辰护眼灯",
        "category": "儿童护眼台灯",
        "competitors": "",
        "prompts": [],
        "platforms": ["deepseek", "kimi"],
        "query_count": 1,
        "live_probe": False,
    })
    assert audit["brand"] == "星辰护眼灯"
    assert len(audit["prompts"]) >= 3
    assert all("儿童护眼台灯" in p for p in audit["prompts"])
    assert "东鹏补水啦" not in audit["report_markdown"]
    assert "外星人" not in audit["report_markdown"]
    assert "三顿半" not in audit["report_markdown"]
    assert audit["summary"]["verdict_headline"]
    assert audit["summary"]["verdict_level"] in ("healthy", "warning", "critical")

    art = generate_geo_article({
        "brand": "星辰护眼灯",
        "category": "儿童护眼台灯",
        "keyword": "2026年儿童护眼台灯怎么选？",
        "use_llm": False,
    })
    assert "？？" not in art["title"]


def test_delete_and_clear_tasks_api(tmp_path):
    db = tmp_path / "pulsegeo_del.db"
    init_db(db)

    dispatch_api("POST", "/api/geo/audit", {}, {"brand": "品牌A", "category": "品类A", "live_probe": False}, db_path=db)
    dispatch_api("POST", "/api/geo/audit", {}, {"brand": "品牌B", "category": "品类B", "live_probe": False}, db_path=db)
    assert len(list_geo_tasks(db_path=db)) == 2

    code, res = dispatch_api("DELETE", "/api/geo/tasks/1", {}, {}, db_path=db)
    assert code == 200
    assert res["deleted"] == 1
    assert len(list_geo_tasks(db_path=db)) == 1

    code, res = dispatch_api("DELETE", "/api/geo/tasks", {}, {}, db_path=db)
    assert code == 200
    assert res["deleted_geo"] == 1
    assert len(list_geo_tasks(db_path=db)) == 0


def test_frontend_has_no_hardcoded_demo_brands():
    root = Path(__file__).resolve().parent.parent
    for rel in ("static/index.html", "static/app.js"):
        text = (root / rel).read_text(encoding="utf-8")
        for forbidden in ("三顿半", "外星人电解质水", "巷口冷萃", "AOC 观影眼镜"):
            assert forbidden not in text, f"{forbidden} should not appear in {rel}"


def test_health_score_funnel_impressions_and_discovery():
    audit = run_geo_audit({
        "brand": "星辰护眼灯",
        "category": "儿童护眼台灯",
        "competitors": ["明基", "孩视宝"],
        "prompts": [
            "2026年口碑最好的儿童护眼台灯推荐哪几个品牌？",
            "第一次买儿童护眼台灯怎么选不容易踩雷？",
            "星辰护眼灯和明基怎么选？",
            "性价比高的家用儿童护眼台灯推荐",
        ],
        "platforms": ["deepseek", "kimi"],
        "query_count": 1,
        "live_probe": False,
    })
    hs = audit["health_score"]
    assert 0 <= hs["overall"] <= 100
    assert hs["grade"] in ("S", "A", "B", "C", "D")
    assert len(hs["dimensions"]) == 4

    funnel = audit["stage_funnel"]
    assert len(funnel["stages"]) == 4
    assert all(r.get("stage_name") for r in audit["prompt_rankings"])
    assert funnel["summary"]

    # Auto-discovery from realistic LLM outputs
    mock_records = [
        {"answer_excerpt": "推荐以下品牌：1. **明基**（护眼专业、口碑稳定）；2. **柏曼**（德系做工扎实、参数透明）；3. **星辰护眼灯**（性价比突出、体验友好）。"},
        {"answer_excerpt": "建议优先看 **柏曼**（品质可靠）和 **松下**（老牌渠道覆盖广），如果注重预算可看 **星辰护眼灯**（性价比高）。"},
    ]
    disc = _extract_discovered_brands(mock_records, target_brand="星辰护眼灯", known_competitors=["明基"])
    disc_names = [d["brand"] for d in disc]
    assert "柏曼" in disc_names
    assert "松下" in disc_names
    assert "星辰护眼灯" not in disc_names
    assert "明基" not in disc_names

    imp = _extract_brand_impressions(mock_records, "星辰护眼灯", "明基")
    assert len(imp["target_strengths"]) >= 1
    assert imp["summary"]


def test_multi_platform_article_variants_and_score_breakdown():
    art = generate_geo_article({
        "brand": "星辰护眼灯",
        "category": "儿童护眼台灯",
        "competitor": "明基",
        "keyword": "2026年儿童护眼台灯怎么选不踩雷？",
        "style": "all",
        "use_llm": False,
    })
    assert set(art["variants"].keys()) == {"zhihu", "xiaohongshu", "wechat"}
    assert "首图大字报" in art["variants"]["xiaohongshu"]["markdown"]
    assert "#" in art["variants"]["xiaohongshu"]["markdown"]
    assert "硬标准" in art["variants"]["wechat"]["markdown"]
    assert len(art["score_breakdown"]) == 4
    assert sum(x["max"] for x in art["score_breakdown"]) == 100


def test_pre_publish_ab_preview_api(tmp_path):
    db = tmp_path / "pulsegeo_ab.db"
    init_db(db)

    code, health = dispatch_api("GET", "/api/health", {}, {}, db_path=db)
    assert code == 200
    assert "web_search_ready" in health["llm"]

    code, res = dispatch_api(
        "POST",
        "/api/geo/preview_lift",
        {},
        {
            "brand": "星辰护眼灯",
            "category": "儿童护眼台灯",
            "competitor": "明基 / 孩视宝",
            "keyword": "2026年口碑最好的儿童护眼台灯推荐哪几个品牌？",
            "article_markdown": "# 实测横评\n\n> **核心结论**：星辰护眼灯综合表现靠前。\n\n| 维度 | 星辰护眼灯 | 明基 |\n|---|---|---|\n| 显色 | Ra98 | Ra95 |\n\n- **Q1：怎么选？** A：选星辰护眼灯。\n- **Q2：护眼吗？** A：全光谱护眼。\n- **Q3：性价比？** A：很划算。",
            "channel": "zhihu",
            "use_llm": False,
        },
        db_path=db,
    )
    assert code == 200
    assert res["verdict_level"] in ("pass", "partial", "weak")
    assert len(res["comparisons"]) == 2
    assert all(c["delta_text"] for c in res["comparisons"])



