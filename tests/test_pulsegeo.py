"""PulseGEO 独立单元测试（覆盖域名清洗、多引擎监测、高引用文章分发与 SQLite 任务管理）"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.geo import GEO_PRESETS, extract_root_domain, generate_geo_article, parse_citations_from_text, run_geo_audit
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
