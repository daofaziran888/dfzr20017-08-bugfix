"""年度报告错年归集与年度资金依据联动修复的场景测试。

覆盖任务描述中的完整业务链：
1. 按明确业务日期归属年度，年末/次年初拨付各归其年，无效日期列待核；
2. 两年聚合不再重复显示同一批已确认记录；
3. 提交年报出具可核对拨付编号/金额的回执，依据固化为快照；
4. 同一提交重放不产生第二份已发布年报（提交编号与年度幂等）；
5. 已发布年报可复核自己的当年依据（快照不被后续改日期改写）；
6. 拨款详情改业务日期后，经费工作台可反查引用它的年报；
7. 已引用更正生成可追查编号的补正单且停留在“补正办理中”，
   原拨付款不会显示成已补正。
"""
from __future__ import annotations

import os
import tempfile

import pytest

os.environ["WORKBENCH_DB"] = ":memory:"


@pytest.fixture(autouse=True)
def reset_store():
    from app.store import store

    tmp = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
    tmp.close()
    os.environ["WORKBENCH_DB"] = tmp.name
    store.path = type(store.path)(tmp.name)
    store.__init__()
    yield
    if os.path.exists(tmp.name):
        os.unlink(tmp.name)


def _confirm_funding(svc, **values):
    entry, missing = svc.create_entry(values)
    assert entry is not None, missing
    result, msg = svc.run_action(entry["id"], "核拨经费")
    assert result is not None, msg
    assert result["status"] == "已确认"
    return result


def _boundary_fundings():
    """构造横跨年界的两笔拨付 + 一笔缺日期拨付。"""
    from app.services.funding import FundingService

    svc = FundingService()
    f_end = _confirm_funding(
        svc,
        拨款项目="年界项目甲",
        拨付金额=50000,
        用途说明="2025年末拨付",
        拨付日期="2025-12-31",
        登记编号="FUND-BOUND-2025",
        负责人="财务甲",
    )
    f_start = _confirm_funding(
        svc,
        拨款项目="年界项目乙",
        拨付金额=70000,
        用途说明="2026年初拨付",
        拨付日期="2026-01-01",
        登记编号="FUND-BOUND-2026",
        负责人="财务乙",
    )
    f_nodate = _confirm_funding(
        svc,
        拨款项目="日期待核项目",
        拨付金额=9000,
        用途说明="日期缺失",
        拨付日期="",
        登记编号="FUND-NODATE-0001",
        负责人="财务丙",
    )
    return svc, f_end, f_start, f_nodate


# ---- 1. 日期归属与错年聚合 ----

def test_boundary_dates_attribute_to_respective_years():
    from app.business import aggregate_annual_data, build_funding_basis, business_year

    assert business_year("2025-12-31") == "2025"
    assert business_year("2026-01-01") == "2026"
    assert business_year("2025/12/31") == "2025"
    assert business_year("2025年12月31日") == "2025"
    assert business_year("") is None
    assert business_year("待定") is None
    assert business_year("2025-13-40") is None

    _, f_end, f_start, f_nodate = _boundary_fundings()

    b2025 = build_funding_basis("2025")
    codes_2025 = {i["拨付编号"] for i in b2025["items"]}
    assert "FUND-BOUND-2025" in codes_2025
    assert "FUND-BOUND-2026" not in codes_2025
    assert b2025["total_amount"] == 50000.0

    b2026 = build_funding_basis("2026")
    codes_2026 = {i["拨付编号"] for i in b2026["items"]}
    assert "FUND-BOUND-2026" in codes_2026
    assert "FUND-BOUND-2025" not in codes_2026
    # 种子里 FUND-0003 为 37.5 元（2026-09-03），加上年初 70000
    assert b2026["total_amount"] == pytest.approx(70037.5)

    # 缺有效日期的已确认拨付进入待核，不属于任何年度
    pending_codes = {i["拨付编号"] for i in b2025["pending_verification"]}
    assert "FUND-NODATE-0001" in pending_codes
    assert b2025["pending_count"] >= 1

    # 聚合返回值本身就是年度口径：两个年度不再重复显示同一笔
    agg2025 = aggregate_annual_data("2025")
    agg2026 = aggregate_annual_data("2026")
    assert agg2025["total_funding"] == 50000.0
    assert agg2026["total_funding"] == pytest.approx(70037.5)
    bucket_2025 = {i["拨付编号"] for i in agg2025["funding_buckets"]["2025"]}
    bucket_2026 = {i["拨付编号"] for i in agg2026["funding_buckets"]["2026"]}
    assert "FUND-BOUND-2025" in bucket_2025 and "FUND-BOUND-2025" not in bucket_2026
    assert "FUND-BOUND-2026" in bucket_2026 and "FUND-BOUND-2026" not in bucket_2025


def test_basis_items_are_deduped_within_one_report():
    from app.business import dedupe_basis_items

    items = [
        {"funding_id": 1, "拨付编号": "F1", "拨付金额": 100, "拨付日期": "2025-12-31"},
        {"funding_id": 1, "拨付编号": "F1", "拨付金额": 100, "拨付日期": "2025-12-31"},
        {"funding_id": 2, "拨付编号": "F2", "拨付金额": 200, "拨付日期": "2026-01-01"},
    ]
    deduped = dedupe_basis_items(items)
    assert len(deduped) == 2


# ---- 2. 提交回执、快照与幂等 ----

def test_submit_report_receipt_lists_adopted_codes_and_amounts():
    from app.services.annual_report import AnnualReportService

    _boundary_fundings()
    svc = AnnualReportService()
    result = svc.submit_annual_report({"year": "2025"})
    assert result["ok"] is True, result["message"]
    assert result["replayed"] is False
    receipt = result["receipt"]

    assert receipt["回执编号"].startswith("AR-RCPT-2025-")
    adopted = receipt["adopted_fundings"]
    by_code = {item["拨付编号"]: item for item in adopted}
    assert "FUND-BOUND-2025" in by_code
    assert by_code["FUND-BOUND-2025"]["拨付金额"] == 50000
    assert by_code["FUND-BOUND-2025"]["拨付日期"] == "2025-12-31"
    assert "FUND-BOUND-2026" not in by_code
    assert receipt["采用拨付合计金额"] == 50000.0
    assert receipt["待核笔数"] >= 1

    entry = result["entry"]
    assert entry["status"] == "已确认"
    # 快照固化在年报档案上
    snapshot = entry["资金依据"]
    assert snapshot["report_year"] == "2025"
    assert {i["拨付编号"] for i in snapshot["items"]} >= {"FUND-BOUND-2025"}


def test_replay_same_submission_key_returns_same_receipt_no_duplicate():
    from app.store import store
    from app.services.annual_report import AnnualReportService

    _boundary_fundings()
    svc = AnnualReportService()
    first = svc.submit_annual_report({"year": "2026", "submission_key": "SUB-2026-KEY-1"})
    assert first["ok"]
    receipt_no = first["receipt"]["回执编号"]
    report_id = first["entry"]["id"]

    second = svc.submit_annual_report({"year": "2026", "submission_key": "SUB-2026-KEY-1"})
    assert second["ok"]
    assert second["replayed"] is True
    assert second["receipt"]["回执编号"] == receipt_no
    assert second["entry"]["id"] == report_id

    published_2026 = [
        r for r in store.rows("annual_report")
        if str(r.get("报告年度")) == "2026" and r.get("status") == "已确认"
    ]
    assert len(published_2026) == 1

    # 不带幂等键重放同年度提交，同样返回原已发布年报回执
    third = svc.submit_annual_report({"year": "2026"})
    assert third["replayed"] is True
    assert third["receipt"]["回执编号"] == receipt_no
    assert len([
        r for r in store.rows("annual_report")
        if str(r.get("报告年度")) == "2026" and r.get("status") == "已确认"
    ]) == 1


def test_action_submit_on_draft_attaches_receipt_and_is_idempotent():
    from app.services.annual_report import AnnualReportService

    _boundary_fundings()
    svc = AnnualReportService()
    entry, missing = svc.create_entry({
        "报告年度": "2025",
        "完成事项": "全年保护工作",
        "资金使用": "专款专用",
    })
    assert entry is not None
    eid = entry["id"]

    published, msg = svc.run_action(eid, "提交年报")
    assert published is not None, msg
    assert published["status"] == "已确认"
    assert published["提交回执"]["回执编号"].startswith("AR-RCPT-2025-")
    codes = {i["拨付编号"] for i in published["提交回执"]["adopted_fundings"]}
    assert "FUND-BOUND-2025" in codes

    # 再次提交同一档案：返回原回执，不新增
    again, msg2 = svc.run_action(eid, "提交年报")
    assert again is not None
    assert again["提交回执"]["回执编号"] == published["提交回执"]["回执编号"]
    assert "重放" in msg2


def test_published_report_keeps_its_own_basis_after_date_correction():
    from app.services.annual_report import AnnualReportService
    from app.services.funding import FundingService

    _, f_end, _, _ = _boundary_fundings()
    ar = AnnualReportService()
    submitted = ar.submit_annual_report({"year": "2025"})
    report_id = submitted["entry"]["id"]
    original_snapshot_date = next(
        i["拨付日期"] for i in submitted["receipt"]["adopted_fundings"]
        if i["拨付编号"] == "FUND-BOUND-2025"
    )
    assert original_snapshot_date == "2025-12-31"

    # 财务把这笔横跨年界的拨付业务日期改为次年年初
    fs = FundingService()
    changed = fs.change_business_date(
        f_end["id"], "2026-01-01", reason="财务更正横跨年界拨付", operator="财务"
    )
    assert changed["ok"], changed["message"]

    # 已发布年报仍复核到自己提交时的当年依据：日期仍是旧值
    basis_view = ar.get_funding_basis(report_id)
    snap_item = next(
        i for i in basis_view["snapshot_basis"]["items"]
        if i["拨付编号"] == "FUND-BOUND-2025"
    )
    assert snap_item["拨付日期"] == "2025-12-31"
    assert snap_item["归属年度"] == "2025"
    assert basis_view["published"] is True


# ---- 3. 改日期 -> 工作台反查年报 + 补正留痕 ----

def test_date_change_links_reports_and_creates_traceable_correction():
    from app.services.annual_report import AnnualReportService
    from app.services.funding import FundingService
    from app.services.funding_correction import funding_correction_service
    from app.store import store

    fs, f_end, f_start, _ = _boundary_fundings()
    ar = AnnualReportService()
    sub2025 = ar.submit_annual_report({"year": "2025"})
    sub2026 = ar.submit_annual_report({"year": "2026"})
    assert sub2025["ok"] and sub2026["ok"]

    # 改 2025 年末那笔的业务日期到 2026 年初（跨年度更正）
    result = fs.change_business_date(
        f_end["id"], "2026-01-01", reason="跨年年界拨付归属更正"
    )
    assert result["ok"], result["message"]
    linked = result["linked_annual_reports"]
    linked_report_ids = {r["report_id"] for r in linked}
    assert sub2025["entry"]["id"] in linked_report_ids
    # 2026 年报的依据里原本是 FUND-BOUND-2026 与种子，不含这笔 2025 拨付快照
    assert sub2026["entry"]["id"] not in linked_report_ids

    correction = result["correction"]
    assert correction is not None
    assert correction["补正编号"].startswith("BZ-2026-")
    assert correction["status"] == "补正办理中"
    assert correction["跨年度"] is True
    assert correction["原业务日期"] == "2025-12-31"
    assert correction["新业务日期"] == "2026-01-01"
    assert correction["原归属年度"] == "2025"
    assert correction["新归属年度"] == "2026"
    assert correction["funding_id"] == f_end["id"]
    assert any(r["report_id"] == sub2025["entry"]["id"] for r in correction["关联年报"])

    # 补正台账可按编号/拨款追查
    rows = funding_correction_service.list_corrections(funding_id=f_end["id"])
    assert len(rows) == 1
    assert rows[0]["补正编号"] == correction["补正编号"]

    # 原拨付款仍是“已确认”，且没有被标记成已补正
    original = store.find("funding", f_end["id"])
    assert original["status"] == "已确认"
    assert "已补正" not in str(original.get("status"))
    assert original.get("correction_state") is None  # 原行不写入补正状态字段
    detail = fs.get_entry(f_end["id"])
    assert detail["correction_state"] == "补正办理中"
    assert detail["pending_correction_numbers"] == [correction["补正编号"]]
    assert detail["linked_report_count"] >= 1

    # 补正办结后原拨款状态依旧
    done, msg = funding_correction_service.resolve_correction(
        correction["id"], "办结补正", remark="归属已调整"
    )
    assert done["status"] == "已办结"
    assert store.find("funding", f_end["id"])["status"] == "已确认"


def test_date_change_on_unreferenced_funding_creates_no_correction():
    from app.services.funding import FundingService

    fs, f_end, _, _ = _boundary_fundings()
    # 没有任何年报引用 f_end
    result = fs.change_business_date(f_end["id"], "2025-12-30", reason="普通日期修正")
    assert result["ok"]
    assert result["correction"] is None
    assert result["linked_annual_reports"] == []


def test_invalid_date_update_rejected():
    from app.services.funding import FundingService

    fs, f_end, _, _ = _boundary_fundings()
    entry, message = fs.update_entry(f_end["id"], {"拨付日期": "不是日期"})
    assert entry is None
    assert "无效" in message
    # 原日期未被破坏
    assert fs.get_entry(f_end["id"])["拨付日期"] == "2025-12-31"


# ---- 4. HTTP 接口契约 ----

def test_http_submit_receipt_basis_linkage_and_correction(client):
    from app.services.funding import FundingService

    fs = FundingService()
    f = _confirm_funding(
        fs,
        拨款项目="接口年界项目",
        拨付金额=12345.0,
        用途说明="HTTP场景",
        拨付日期="2025-12-31",
        登记编号="FUND-HTTP-2025",
    )

    # 提交 2025 年报
    resp = client.post("/api/annual_report/submit", json={"year": "2025"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    rid = data["entry"]["id"]
    receipt_no = data["receipt"]["回执编号"]
    codes = {i["拨付编号"] for i in data["receipt"]["adopted_fundings"]}
    assert "FUND-HTTP-2025" in codes

    # 重放
    replay = client.post("/api/annual_report/submit", json={"year": "2025"})
    assert replay.json()["replayed"] is True
    assert replay.json()["receipt"]["回执编号"] == receipt_no

    # 回执查询
    r = client.get(f"/api/annual_report/{rid}/receipt")
    assert r.status_code == 200
    assert r.json()["receipt"]["回执编号"] == receipt_no

    # 依据复核
    r = client.get(f"/api/annual_report/{rid}/funding-basis")
    assert r.status_code == 200
    assert r.json()["published"] is True
    assert any(i["拨付编号"] == "FUND-HTTP-2025" for i in r.json()["snapshot_basis"]["items"])

    # 年度资金依据预览
    r = client.get("/api/business/annual-funding/2025")
    assert r.status_code == 200
    assert r.json()["total_amount"] >= 12345.0

    # 改业务日期（PUT 通用更新）
    r = client.put(f"/api/funding/{f['id']}", json={"values": {"拨付日期": "2026-01-02"}})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert "BZ-" in body["message"]

    # 工作台反查关联年报
    r = client.get(f"/api/funding/{f['id']}/annual-reports")
    assert r.status_code == 200
    ids = {x["report_id"] for x in r.json()["linked_annual_reports"]}
    assert rid in ids

    # 补正台账
    r = client.get(f"/api/funding/{f['id']}/corrections")
    assert r.status_code == 200
    corrections = r.json()["corrections"]
    assert len(corrections) == 1
    assert corrections[0]["status"] == "补正办理中"
    assert corrections[0]["补正编号"].startswith("BZ-")

    r = client.get("/api/funding-corrections?status=补正办理中")
    assert r.status_code == 200
    assert r.json()["total"] >= 1

    # 原拨款详情状态仍为已确认
    r = client.get(f"/api/funding/{f['id']}")
    assert r.status_code == 200
    detail = r.json()
    assert detail["status"] == "已确认"
    assert detail["correction_state"] == "补正办理中"


@pytest.fixture
def client(reset_store):
    from app.main import app as fastapi_app
    from fastapi.testclient import TestClient

    return TestClient(fastapi_app)


# ---- 5. 兼容入口与别名 ----

def test_service_accepts_bare_year_and_alias_names():
    from app.business import collect_annual_funding_basis, aggregate_funding_by_year
    from app.services.annual_report import AnnualReportService

    _boundary_fundings()
    svc = AnnualReportService()
    result = svc.submit_report("2025")  # 裸年度字符串 + 短名别名
    assert result["ok"]
    assert result["receipt"]["回执编号"].startswith("AR-RCPT-2025-")
    assert collect_annual_funding_basis("2025")["total_amount"] == 50000.0
    buckets = aggregate_funding_by_year()
    assert "2025" in buckets and "2026" in buckets and "待核" in buckets


def test_alias_routes_and_action_bridge(client):
    from app.services.funding import FundingService

    fs = FundingService()
    f = _confirm_funding(
        fs,
        拨款项目="别名项目",
        拨付金额=8888.0,
        用途说明="别名路由",
        拨付日期="2025-12-31",
        登记编号="FUND-ALIAS-1",
    )

    # 别名提交路径
    r = client.post("/api/annual-reports/submit", json={"year": "2025"})
    assert r.status_code == 200 and r.json()["ok"] is True
    rid = r.json()["entry"]["id"]

    # 动作桥接：actions + values 改业务日期，应触发补正联动
    r = client.post(f"/api/funding/{f['id']}/actions", json={
        "action": "修改业务日期",
        "remark": "桥接测试更正",
        "values": {"拨付日期": "2026-01-01"},
    })
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert "BZ-" in body["message"]

    # 别名日期路径也可用
    r = client.post(f"/api/funding/{f['id']}/update-date", json={"date": "2026-01-05"})
    assert r.status_code == 200
    assert r.json()["ok"] is True

    # 关联仍可查到年报
    r = client.get(f"/api/business/funding/{f['id']}/annual-reports")
    assert r.status_code == 200
    assert any(x["report_id"] == rid for x in r.json()["linked_annual_reports"])
