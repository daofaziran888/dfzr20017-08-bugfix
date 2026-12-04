"""跨模块业务规则引擎：所有模块间的联动校验、工作流约束和聚合逻辑。"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from typing import Any

from app.store import store

# ---- 濒危等级映射 ----
ENDANGER_LEVELS = ["安全", "关注", "濒危", "严重濒危", "已消失"]
ENDANGER_FUNDING_MULTIPLIER = {
    "安全": 1.0,
    "关注": 1.5,
    "濒危": 3.0,
    "严重濒危": 5.0,
    "已消失": 10.0,
}
BASE_FUNDING = 100000  # 基础拨款额度（元）

# ---- 传承人级别 ----
INHERITOR_LEVELS = ["县级", "市级", "省级", "国家级", "世界级"]
LEVEL_TRAINING_QUOTA = {
    "县级": 2,
    "市级": 5,
    "省级": 10,
    "国家级": 15,
    "世界级": 20,
}


def get_heritage_item_names() -> list[str]:
    """获取所有已确认的非遗项目名称列表，供前端下拉框参考。"""
    rows = store.rows("heritage_item")
    return list({r.get("项目名称", "") for r in rows if r.get("status") == "已确认" and r.get("项目名称")})


def get_confirmed_inheritors() -> list[dict[str, Any]]:
    """获取所有已确认传承人。"""
    return [r for r in store.rows("inheritor") if r.get("status") == "已确认"]


def get_inheritor_names() -> list[str]:
    """获取已确认传承人姓名列表。"""
    return [r.get("姓名", "") for r in get_confirmed_inheritors() if r.get("姓名")]


def get_workshop_names() -> list[str]:
    """获取已确认传习所名称列表。"""
    return [r.get("场所名称", "") for r in store.rows("workshop")
            if r.get("status") == "已确认" and r.get("场所名称")]


def get_document_titles() -> list[str]:
    """获取已确认文献标题列表。"""
    return [r.get("文献标题", "") for r in store.rows("documentation")
            if r.get("status") == "已确认" and r.get("文献标题")]


# ---- 跨模块校验规则 ----

def validate_heritage_item_for_inheritor(project_name: str) -> str | None:
    """传承人认定时：必须关联到已确认的非遗项目。"""
    items = get_heritage_item_names()
    if project_name not in items:
        return f"「{project_name}」未在已确认的非遗项目中找到，请先在非遗项目模块录入并确认该项目"
    return None


def validate_inheritor_for_skill_record(inheritor_name: str) -> str | None:
    """技艺实录时：记录人必须是已确认的传承人。"""
    names = get_inheritor_names()
    if inheritor_name not in names:
        return f"「{inheritor_name}」未在传承人名录中找到，请先在传承人名录模块认定该传承人"
    return None


def validate_inheritor_for_training(master_name: str) -> str | None:
    """授徒登记时：师傅必须是已确认的传承人。"""
    inheritors = get_confirmed_inheritors()
    master = next((r for r in inheritors if r.get("姓名") == master_name), None)
    if not master:
        return f"「{master_name}」未在传承人名录中找到，请先在传承人名录模块认定该传承人"
    return None


def get_training_quota(master_name: str) -> int:
    """根据传承人级别获取授徒名额上限。"""
    inheritors = get_confirmed_inheritors()
    master = next((r for r in inheritors if r.get("姓名") == master_name), None)
    if not master:
        return 0
    level = master.get("认定级别", "县级")
    return LEVEL_TRAINING_QUOTA.get(level, 2)


def count_master_trainings(master_name: str) -> int:
    """统计某传承人当前的授徒记录数。"""
    return sum(1 for r in store.rows("training")
               if r.get("师傅姓名") == master_name and r.get("status") != "已撤回")


def validate_training_quota(master_name: str) -> str | None:
    """检查授徒名额是否已满。"""
    quota = get_training_quota(master_name)
    current = count_master_trainings(master_name)
    if current >= quota:
        return f"「{master_name}」当前授徒名额已满（上限{quota}人），无法继续登记"
    return None


def validate_workshop_for_training(workshop_name: str) -> str | None:
    """授徒登记时：可关联到传习所。"""
    names = get_workshop_names()
    if workshop_name and workshop_name not in names:
        return f"「{workshop_name}」未在已确认传习所中找到"
    return None


def validate_survey_for_endangerment(survey_object: str) -> str | None:
    """濒危评估时：评估对象应在田野调查中有记录。"""
    survey_objects = [r.get("调查对象", "") for r in store.rows("survey")
                      if r.get("status") == "已确认" and r.get("调查对象")]
    if survey_object not in survey_objects:
        return f"「{survey_object}」未在已确认的田野调查中找到，建议先进行田野调查"
    return None


def get_endangerment_level(project_name: str) -> str | None:
    """获取项目的濒危等级。"""
    assessments = [r for r in store.rows("endangerment")
                   if r.get("评估项目") == project_name and r.get("status") == "已确认"]
    if not assessments:
        return None
    levels = [a.get("濒危等级", "") for a in assessments]
    # 返回最高等级
    for level in reversed(ENDANGER_LEVELS):
        if level in levels:
            return level
    return levels[0] if levels else None


def calculate_funding_priority(project_name: str) -> dict[str, Any]:
    """根据濒危等级计算拨款优先级和推荐金额。"""
    level = get_endangerment_level(project_name)
    multiplier = ENDANGER_FUNDING_MULTIPLIER.get(level, 1.0) if level else 1.0
    recommended = BASE_FUNDING * multiplier
    return {
        "project": project_name,
        "endanger_level": level or "未评估",
        "priority": "高" if multiplier >= 3.0 else "中" if multiplier >= 1.5 else "低",
        "recommended_funding": recommended,
        "multiplier": multiplier,
    }


def validate_documentation_for_digital_archive(source_file: str) -> str | None:
    """数字档案提交时：源文件应对应已确认的文献档案。"""
    docs = get_document_titles()
    if source_file and source_file not in docs:
        return f"「{source_file}」未在已确认文献档案中找到，请先在文献档案模块编目入库"
    return None


def validate_documentation_for_restoration(restore_target: str) -> str | None:
    """修复保护时：修复对象应对应已确认的文献条目。"""
    docs = get_document_titles()
    if restore_target and restore_target not in docs:
        return f"「{restore_target}」未在已确认文献档案中找到"
    return None


def get_products_for_cooperation(product_name: str) -> list[dict[str, Any]]:
    """合作交流时：确认关联的文创产品。"""
    return [r for r in store.rows("product_dev")
            if r.get("产品名称") == product_name and r.get("status") == "已确认"]


def get_cooperations_for_rights(cooperation_partner: str) -> list[dict[str, Any]]:
    """知识产权登记时：确认关联的合作协议。"""
    return [r for r in store.rows("cooperation")
            if r.get("合作方") == cooperation_partner and r.get("status") == "已确认"]


# ---- 年度归属：按明确的业务日期归集 ----

PENDING_YEAR = "待核"  # 缺少有效业务日期的记录归入待核，不允许混入任何报告年度

# 各模块承载“业务日期”的字段；年度归集只认这些明确日期字段。
MODULE_DATE_FIELDS: dict[str, str] = {
    "skill_record": "记录日期",
    "exhibition": "举办时间",
    "survey": "调查日期",
    "endangerment": "评估日期",
    "funding": "拨付日期",
    "audit": "评审日期",
    "documentation": "入库日期",
    "restoration": "施工日期",
    "product_dev": "试产日期",
    "festival": "时间安排",
    "digital_archive": "归档日期",
    "cooperation": "签署日期",
    "rights": "保护期限",
}

_DATE_PATTERNS = [
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y.%m.%d",
    "%Y年%m月%d日",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y/%m/%d %H:%M:%S",
]
_DATE_PREFIX_RE = re.compile(r"^\s*(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})")
_YEAR_ONLY_RE = re.compile(r"^\s*(\d{4})\s*年?\s*$")


def parse_business_date(value: Any) -> date | None:
    """把业务日期字段解析为 ``date``；空值或无法识别的日期返回 ``None``。

    支持 ``2025-12-31``、``2025/12/31``、``2025年12月31日`` 及带时间的串。
    仅写年份（如 ``2025``）视为年度明确，回落为该年 1 月 1 日参与归属。
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text or text in {"待定", "未知", "无", "null", "None"}:
        return None
    for fmt in _DATE_PATTERNS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    match = _DATE_PREFIX_RE.match(text)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    year_match = _YEAR_ONLY_RE.match(text)
    if year_match:
        return date(int(year_match.group(1)), 1, 1)
    return None


def business_year(value: Any) -> str | None:
    """返回业务日期所属的四位年度字符串；日期无效时返回 ``None``。"""
    parsed = parse_business_date(value)
    if parsed is not None:
        return str(parsed.year)
    return None


def attribute_report_year(value: Any) -> str:
    """按明确业务日期归属年度；缺少有效日期一律列为 ``待核``。"""
    return business_year(value) or PENDING_YEAR


def normalize_report_year(value: Any) -> str | None:
    """归一化报告年度入参：接受 ``2026``、``2026年度``、``2026-09-01`` 等。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    year = business_year(text)
    if year:
        return year
    match = re.search(r"(\d{4})", text)
    return match.group(1) if match else None


def to_amount(value: Any) -> float:
    """把金额字段安全转成 float；无法转换时按 0 处理。"""
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    if value is None:
        return 0.0
    match = re.search(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))
    return float(match.group(0)) if match else 0.0


def basis_fingerprint(items: list[dict[str, Any]]) -> str:
    """对当次采用的拨付清单生成稳定指纹，供幂等与快照核对。"""
    canonical = json.dumps(
        sorted(
            (
                str(item.get("funding_id") or ""),
                str(item.get("拨付编号") or item.get("登记编号") or ""),
                f"{to_amount(item.get('拨付金额')):.2f}",
                str(item.get("拨付日期") or ""),
            )
            for item in items
        ),
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def dedupe_basis_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同一笔拨付出现在同一归集结果里只保留一条（按 id/编号去重）。"""
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for item in items:
        key = str(item.get("funding_id") or "") or f"no-id:{item.get('拨付编号') or item.get('登记编号') or ''}"
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def funding_basis_item(row: dict[str, Any]) -> dict[str, Any]:
    """把一条经费拨付行转换成年度资金依据中的可核对条目。"""
    reg_no = row.get("登记编号") or f"FUND-ID-{row.get('id')}"
    year = attribute_report_year(row.get("拨付日期"))
    return {
        "funding_id": row.get("id"),
        "拨付编号": reg_no,
        "登记编号": row.get("登记编号") or reg_no,
        "拨款项目": row.get("拨款项目", ""),
        "拨付金额": round(to_amount(row.get("拨付金额")), 2),
        "拨付日期": row.get("拨付日期", ""),
        "业务日期": row.get("拨付日期", ""),
        "归属年度": year,
        "status": row.get("status", ""),
    }


def bucket_confirmed_funding_by_year() -> dict[str, list[dict[str, Any]]]:
    """把全部已确认拨付按业务日期年度分桶；无有效日期进入 ``待核`` 桶。"""
    buckets: dict[str, list[dict[str, Any]]] = {}
    for row in store.rows("funding"):
        if row.get("status") != "已确认":
            continue
        if row.get("record_kind") == "funding_correction":
            continue
        item = funding_basis_item(row)
        buckets.setdefault(item["归属年度"], []).append(item)
    for bucket_items in buckets.values():
        bucket_items.sort(key=lambda it: (str(it.get("拨付日期") or ""), int(it.get("funding_id") or 0)))
    return buckets


def build_funding_basis(year: str | int | None) -> dict[str, Any]:
    """构建指定报告年度采用的“年度资金依据”。

    返回当年度按业务日期归集且去重后的拨付条目、合计金额，以及缺少有效
    日期的待核条目。年末（如 2025-12-31）与次年年初（2026-01-01）的拨付
    只会进入各自年度，不会跨年前置或重复显示。
    """
    report_year = normalize_report_year(year) or str(year or "").strip()
    buckets = bucket_confirmed_funding_by_year()
    items = dedupe_basis_items(buckets.get(report_year, []))
    pending = dedupe_basis_items(buckets.get(PENDING_YEAR, []))
    total_amount = round(sum(item["拨付金额"] for item in items), 2)
    return {
        "basis_name": "年度资金依据",
        "report_year": report_year,
        "items": items,
        "adopted_fundings": [
            {
                "拨付编号": item["拨付编号"],
                "登记编号": item["登记编号"],
                "拨款项目": item["拨款项目"],
                "拨付金额": item["拨付金额"],
                "拨付日期": item["拨付日期"],
                "归属年度": item["归属年度"],
            }
            for item in items
        ],
        "pending_verification": pending,
        "pending_items": [
            {
                "拨付编号": item["拨付编号"],
                "登记编号": item["登记编号"],
                "拨款项目": item["拨款项目"],
                "拨付金额": item["拨付金额"],
                "拨付日期": item["拨付日期"],
                "问题": "缺少有效业务日期，列为待核",
            }
            for item in pending
        ],
        "item_count": len(items),
        "pending_count": len(pending),
        "total_amount": total_amount,
        "fingerprint": basis_fingerprint(items),
    }


def funding_identity_matches(item: dict[str, Any], funding_id: Any = None, reg_no: str | None = None) -> bool:
    """判断资金依据条目是否指向某笔原始拨付（按稳定 id 或登记编号）。"""
    if funding_id is not None and item.get("funding_id") == funding_id:
        return True
    if reg_no:
        code = str(reg_no).strip()
        if code and code in {str(item.get("拨付编号") or ""), str(item.get("登记编号") or "")}:
            return True
    return False


def annual_reports_referencing_funding(
    funding_id: int | None = None,
    reg_no: str | None = None,
) -> list[dict[str, Any]]:
    """查找已通过年度资金依据快照引用某笔拨付的年报（已发布年报也可复核）。"""
    refs: list[dict[str, Any]] = []
    for report in store.rows("annual_report"):
        basis = report.get("资金依据") or {}
        items = basis.get("items") or basis.get("adopted_fundings") or []
        matched = [
            item for item in items
            if funding_identity_matches(item, funding_id=funding_id, reg_no=reg_no)
        ]
        if not matched:
            receipt = report.get("提交回执") or {}
            for item in receipt.get("adopted_fundings", []) or []:
                if funding_identity_matches(item, funding_id=funding_id, reg_no=reg_no):
                    matched.append(item)
        if matched:
            receipt = report.get("提交回执") or {}
            refs.append({
                "report_id": report.get("id"),
                "报告登记编号": report.get("登记编号"),
                "报告年度": report.get("报告年度"),
                "status": report.get("status"),
                "回执编号": receipt.get("回执编号") or report.get("回执编号"),
                "引用依据指纹": basis.get("fingerprint"),
                "依据生成时间": basis.get("generated_at"),
                "matched_fundings": matched,
            })
    refs.sort(key=lambda r: int(r.get("report_id") or 0))
    return refs


# ---- 年度报告聚合（按业务日期错年归集） ----

def aggregate_annual_data(year: str) -> dict[str, Any]:
    """聚合所有模块数据生成年度报告概览。

    年度口径以各模块明确的业务日期字段为准：只统计业务日期落在该年度的
    已确认记录；经费资金按 ``拨付日期`` 归集，年末/次年初各自归属；缺少
    有效日期的经费进入 ``funding_basis.pending_verification``（待核）。
    """
    report_year = normalize_report_year(year) or str(year or "").strip()
    modules = [
        "heritage_item", "inheritor", "skill_record", "workshop",
        "training", "exhibition", "survey", "endangerment", "funding",
        "audit", "documentation", "restoration", "product_dev",
        "festival", "digital_archive", "cooperation", "rights",
    ]
    summary = {}
    total_confirmed = 0
    endangered_count = 0

    for mod in modules:
        rows = store.rows(mod)
        confirmed = [r for r in rows if r.get("status") == "已确认"]
        date_field = MODULE_DATE_FIELDS.get(mod)
        if date_field:
            year_rows = [
                r for r in confirmed
                if business_year(r.get(date_field)) == report_year
            ]
            undated_rows = [
                r for r in confirmed
                if business_year(r.get(date_field)) is None
            ]
        else:
            # 该模块档案本身没有业务日期字段，无法错年，按全量已确认提供参考。
            year_rows = list(confirmed)
            undated_rows = []
        total_confirmed += len(year_rows)
        summary[mod] = {
            "total": len(rows),
            "confirmed": len(confirmed),
            "year_confirmed": len(year_rows),
            "pending_year": len(undated_rows),
            "date_field": date_field,
            "pending": sum(1 for r in rows if r.get("pending")),
        }

    # 资金统计：严格按拨付日期归属报告年度
    funding_basis = build_funding_basis(report_year)
    total_funding = funding_basis["total_amount"]

    # 濒危统计：按评估日期归属年度
    endanger_rows = store.rows("endangerment")
    for r in endanger_rows:
        if (
            r.get("status") == "已确认"
            and r.get("濒危等级") in ("濒危", "严重濒危", "已消失")
            and business_year(r.get("评估日期")) == report_year
        ):
            endangered_count += 1

    return {
        "report_year": report_year,
        "requested_year": str(year),
        "year_basis": "按业务日期归属年度",
        "total_modules": len(modules),
        "total_confirmed_records": total_confirmed,
        "total_funding": total_funding,
        "endangered_items": endangered_count,
        "module_summary": summary,
        "funding_basis": funding_basis,
        "funding_buckets": {
            bucket_year: [
                {
                    "拨付编号": item["拨付编号"],
                    "拨付金额": item["拨付金额"],
                    "拨付日期": item["拨付日期"],
                }
                for item in items
            ]
            for bucket_year, items in bucket_confirmed_funding_by_year().items()
        },
    }


# ---- 修复触发规则 ----

def check_survey_triggers_restoration(survey_findings: str) -> bool:
    """田野调查发现病害相关内容时，触发修复建议。"""
    triggers = ["病害", "破损", "虫蛀", "霉变", "风化", "褪色", "开裂", "脱落", "腐朽"]
    return any(t in survey_findings for t in triggers)


def get_restoration_recommendations() -> list[dict[str, Any]]:
    """从田野调查中提取需要修复的建议列表。"""
    surveys = [r for r in store.rows("survey")
               if r.get("status") == "已确认"]
    recommendations = []
    for s in surveys:
        findings = s.get("发现内容", "")
        if check_survey_triggers_restoration(findings):
            # 检查是否已有修复记录
            existing = any(
                r.get("修复对象") == s.get("调查对象") and r.get("status") == "已确认"
                for r in store.rows("restoration")
            )
            if not existing:
                recommendations.append({
                    "survey_id": s.get("id"),
                    "target": s.get("调查对象"),
                    "location": s.get("调查地点"),
                    "findings": findings,
                    "suggested_action": "建议启动修复保护",
                })
    return recommendations

# ---- 兼容别名：年度资金依据归集的常用命名 ----

def collect_annual_funding_basis(year: str | int | None) -> dict[str, Any]:
    """``build_funding_basis`` 的语义别名：归集某年度采用的资金依据。"""
    return build_funding_basis(year)


def get_annual_funding_basis(year: str | int | None) -> dict[str, Any]:
    return build_funding_basis(year)


def aggregate_funding_by_year() -> dict[str, list[dict[str, Any]]]:
    """返回全部已确认拨付按业务日期年度（含“待核”）的分桶结果。"""
    return bucket_confirmed_funding_by_year()


def classify_funding_year(date_value: Any) -> str:
    """按业务日期返回归属年度；无效日期返回 ``待核``。"""
    return attribute_report_year(date_value)
