"""年度资金依据与经费补正接口：提交回执、依据复核、拨款-年报关联、补正留痕。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.business import (
    annual_reports_referencing_funding,
    build_funding_basis,
)
from app.services import service_for
from app.services.annual_report import AnnualReportService
from app.services.funding import FundingService
from app.services.funding_correction import funding_correction_service

router = APIRouter(prefix="/api", tags=["年度资金依据"])

annual_report_service: AnnualReportService = service_for("annual_report")  # type: ignore[assignment]
funding_service: FundingService = service_for("funding")  # type: ignore[assignment]


class AnnualSubmitBody(BaseModel):
    year: str | None = None
    报告年度: str | None = None
    submission_key: str | None = None
    提交编号: str | None = None
    idempotency_key: str | None = None
    request_id: str | None = None
    values: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = None


class BusinessDateBody(BaseModel):
    date: str | None = None
    拨付日期: str | None = None
    reason: str | None = None
    更正原因: str | None = None
    operator: str | None = None
    经办人: str | None = None


class CorrectionBody(BaseModel):
    new_date: str | None = None
    新业务日期: str | None = None
    new_amount: float | None = None
    新拨付金额: float | None = None
    reason: str | None = None
    更正原因: str | None = None
    operator: str | None = None
    经办人: str | None = None
    correction_type: str | None = None


class CorrectionActionBody(BaseModel):
    action: str = "办结补正"
    remark: str | None = None


@router.post("/annual_report/submit")
@router.post("/annual-reports/submit")
@router.post("/business/annual-report/submit")
def submit_annual_report(body: dict[str, Any]) -> dict[str, Any]:
    """提交年度报告：按业务日期归集年度资金依据，返回可核对回执；重放幂等。

    兼容三种常见路径命名；请求体支持 ``year``/``报告年度``、
    ``submission_key``/``提交编号`` 与 ``values``。
    """
    result = annual_report_service.submit_annual_report(body)
    if not result.get("ok"):
        # 业务校验失败仍返回 200 + ok=False，与统一动作接口契约一致。
        return result
    return result


@router.get("/annual_report/{report_id}/funding-basis")
@router.get("/annual_report/{report_id}/basis")
def get_annual_report_funding_basis(report_id: int) -> dict[str, Any]:
    """已发布年报复核自己提交时固化的当年资金依据。"""
    basis = annual_report_service.get_funding_basis(report_id)
    if basis is None:
        raise HTTPException(status_code=404, detail=f"年报档案 {report_id} 不存在或已归档")
    return basis


@router.get("/annual_report/{report_id}/receipt")
def get_annual_report_receipt(report_id: int) -> dict[str, Any]:
    """读取提交回执：可核对当次采用的拨付编号及金额。"""
    entry = annual_report_service.get_entry(report_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"年报档案 {report_id} 不存在或已归档")
    receipt = entry.get("提交回执") or entry.get("回执")
    if not receipt:
        raise HTTPException(status_code=404, detail=f"年报 {report_id} 尚未提交，无提交回执")
    return {"report_id": report_id, "报告年度": entry.get("报告年度"), "receipt": receipt}


@router.get("/business/annual-funding/{year}")
def get_annual_funding_basis(year: str) -> dict[str, Any]:
    """预览指定年度按业务日期归集的资金依据（含待核清单）。"""
    return build_funding_basis(year)


@router.get("/business/annual-funding")
def get_annual_funding_basis_query(year: str) -> dict[str, Any]:
    """``?year=2025`` 形式的年度资金依据预览。"""
    return build_funding_basis(year)


@router.get("/funding/{funding_id}/annual-reports")
def get_funding_annual_reports(funding_id: int) -> dict[str, Any]:
    """专项经费工作台：通过年度资金依据关联已引用本笔拨款的年报。"""
    funding = funding_service.get_entry(funding_id)
    if funding is None:
        raise HTTPException(status_code=404, detail=f"经费拨付 {funding_id} 不存在或已归档")
    refs = annual_reports_referencing_funding(
        funding_id=funding_id, reg_no=funding.get("登记编号")
    )
    return {
        "funding_id": funding_id,
        "拨付编号": funding.get("登记编号"),
        "拨付日期": funding.get("拨付日期"),
        "linked_annual_reports": refs,
        "total": len(refs),
    }


@router.get("/business/funding/{funding_id}/annual-reports")
def get_business_funding_annual_reports(funding_id: int) -> dict[str, Any]:
    """跨模块口径的拨款-年报关联查询（与上一路由等价）。"""
    return get_funding_annual_reports(funding_id)


@router.post("/funding/{funding_id}/business-date")
@router.post("/funding/{funding_id}/update-date")
@router.post("/funding/{funding_id}/correct-date")
def change_funding_business_date(funding_id: int, body: dict[str, Any]) -> dict[str, Any]:
    """在拨款详情修改业务日期；被年报引用时自动留痕补正单并返回关联年报。

    接受 ``{"date": "2026-01-01"}``、``{"拨付日期": "..."}`` 或
    统一封装 ``{"values": {"拨付日期": "..."}}``。
    """
    values = body.get("values") if isinstance(body.get("values"), dict) else body
    new_date = values.get("date") or values.get("拨付日期") or ""
    if not str(new_date).strip():
        return {"ok": False, "message": "缺少新的业务日期（date 或 拨付日期）",
                "funding": None, "linked_annual_reports": [], "correction": None}
    reason = values.get("reason") or values.get("更正原因") or body.get("reason") or ""
    operator = values.get("operator") or values.get("经办人") or body.get("operator") or ""
    return funding_service.change_business_date(
        funding_id,
        str(new_date).strip(),
        reason=str(reason),
        operator=str(operator),
    )


@router.post("/funding/{funding_id}/corrections")
def create_funding_correction(funding_id: int, body: CorrectionBody) -> dict[str, Any]:
    """对一笔拨款发起补正（财务更正横跨年界拨付），生成可追查补正编号。"""
    correction, message = funding_service.create_correction(
        funding_id, body.model_dump(exclude_none=True)
    )
    if correction is None:
        return {"ok": False, "message": message, "correction": None}
    return {"ok": True, "message": message, "correction": correction}


@router.get("/funding/{funding_id}/corrections")
def list_funding_corrections(funding_id: int) -> dict[str, Any]:
    """查询某笔拨款的全部补正单（含补正办理中）。"""
    funding = funding_service.get_entry(funding_id)
    if funding is None:
        raise HTTPException(status_code=404, detail=f"经费拨付 {funding_id} 不存在或已归档")
    rows = funding_correction_service.list_corrections(funding_id=funding_id)
    return {"funding_id": funding_id, "corrections": rows, "total": len(rows)}


@router.get("/funding-corrections")
def list_all_funding_corrections(
    funding_id: int | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """补正办理台账：可按原拨款 id 或状态筛选，编号可追查。"""
    rows = funding_correction_service.list_corrections(funding_id=funding_id, status=status)
    return {"items": rows, "total": len(rows)}


@router.post("/funding-corrections/{correction_id}/actions")
def act_funding_correction(correction_id: int, body: CorrectionActionBody) -> dict[str, Any]:
    """办理补正单（办结补正/驳回补正）；原拨付款状态不受影响。"""
    record, message = funding_correction_service.resolve_correction(
        correction_id, body.action.strip(), body.remark
    )
    if record is None:
        return {"ok": False, "message": message, "correction": None}
    return {"ok": True, "message": message, "correction": record}


# ---- 下划线命名与跨模块口径别名，便于不同调用方对接 ----

@router.get("/business/funding-corrections")
def list_business_funding_corrections(
    funding_id: int | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """跨模块口径的补正台账查询。"""
    return list_all_funding_corrections(funding_id=funding_id, status=status)


@router.get("/funding_correction")
def list_funding_correction_snake(
    funding_id: int | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """``/api/funding_correction`` 下划线集合别名。"""
    rows = funding_correction_service.list_corrections(funding_id=funding_id, status=status)
    return {"items": rows, "corrections": rows, "total": len(rows)}


@router.get("/funding_correction/{correction_id}")
def get_funding_correction_snake(correction_id: int) -> dict[str, Any]:
    record = funding_correction_service.get_correction(correction_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"经费补正单 {correction_id} 不存在")
    return record


@router.post("/funding_correction")
def create_funding_correction_snake(body: dict[str, Any]) -> dict[str, Any]:
    """以补正集合名义登记一张补正单，请求体需含 ``funding_id``。"""
    funding_id = body.get("funding_id") or body.get("fundingId")
    if funding_id is None:
        return {"ok": False, "message": "缺少原经费拨付 id（funding_id）", "correction": None}
    correction, message = funding_service.create_correction(int(funding_id), body)
    if correction is None:
        return {"ok": False, "message": message, "correction": None}
    return {"ok": True, "message": message, "correction": correction}


@router.post("/funding_correction/{correction_id}/actions")
def act_funding_correction_snake(correction_id: int, body: dict[str, Any]) -> dict[str, Any]:
    action = str(body.get("action") or "办结补正").strip()
    remark = body.get("remark")
    record, message = funding_correction_service.resolve_correction(
        correction_id, action, str(remark) if remark else None
    )
    if record is None:
        return {"ok": False, "message": message, "correction": None}
    return {"ok": True, "message": message, "correction": record}
