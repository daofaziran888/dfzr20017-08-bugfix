"""经费补正领域服务：已被年报引用的拨付发生跨年度日期/金额更正时，
生成具有可追查编号的补正单，状态停留在“补正办理中”。

补正单是独立留痕集合（store 模块 ``funding_correction``），
绝不把原始经费拨付行改成“已补正”——原拨付款始终保持自身业务状态。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

CORRECTION_MODULE = "funding_correction"
CORRECTION_STATUS_PROCESSING = "补正办理中"
CORRECTION_STATUS_DONE = "已办结"
CORRECTION_STATUS_REJECTED = "已驳回"
CORRECTION_STATUSES = [
    CORRECTION_STATUS_PROCESSING,
    CORRECTION_STATUS_DONE,
    CORRECTION_STATUS_REJECTED,
]


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class FundingCorrectionService:
    """经费补正单的登记、查询与办理。"""

    MODULE = CORRECTION_MODULE
    ENTITY = "经费补正单"
    LIST_FIELDS = [
        "补正编号", "原拨付编号", "拨款项目", "更正类型",
        "原业务日期", "新业务日期", "原归属年度", "新归属年度",
        "更正原因", "关联年报", "经办人", "状态", "备注说明",
    ]

    def list_corrections(
        self,
        *,
        funding_id: int | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        rows = list(store.rows(CORRECTION_MODULE))
        if funding_id is not None:
            rows = [r for r in rows if r.get("funding_id") == funding_id]
        if status:
            rows = [
                r for r in rows
                if r.get("status") == status or r.get("状态") == status
            ]
        rows.sort(key=lambda r: int(r.get("id", 0)))
        return rows

    def get_correction(self, correction_id: int) -> dict[str, Any] | None:
        return next(
            (r for r in store.rows(CORRECTION_MODULE) if r.get("id") == correction_id),
            None,
        )

    def next_correction_no(self, rows: list[dict[str, Any]], year: str) -> str:
        prefix = f"BZ-{year}-"
        seq = 0
        for row in rows:
            no = str(row.get("补正编号") or "")
            if no.startswith(prefix):
                tail = no[len(prefix):]
                if tail.isdigit():
                    seq = max(seq, int(tail))
        return f"{prefix}{seq + 1:04d}"

    def create_correction(self, data: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        """登记一张补正单。``data`` 至少包含 funding_id 与更正前后信息。"""
        funding_id = data.get("funding_id")
        if funding_id is None:
            return None, "缺少原经费拨付 id，无法登记补正单"
        with store.edit(CORRECTION_MODULE):
            rows = store.rows(CORRECTION_MODULE)
            correction_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            new_year = str(data.get("new_year") or data.get("新归属年度") or "") or datetime.now().strftime("%Y")
            correction_no = data.get("补正编号") or self.next_correction_no(rows, new_year)
            correction_type = (
                data.get("correction_type")
                or data.get("更正类型")
                or "业务日期更正"
            )
            record: dict[str, Any] = {
                "id": correction_id,
                "补正编号": correction_no,
                "funding_id": int(funding_id),
                "原拨付编号": data.get("原拨付编号", ""),
                "拨款项目": data.get("拨款项目", ""),
                "更正类型": correction_type,
                "原业务日期": data.get("old_date") or data.get("原业务日期", ""),
                "新业务日期": data.get("new_date") or data.get("新业务日期", ""),
                "原归属年度": data.get("old_year") or data.get("原归属年度", ""),
                "新归属年度": data.get("new_year") or data.get("新归属年度", ""),
                "金额更正": bool(data.get("amount_change") or data.get("金额更正", False)),
                "原拨付金额": data.get("old_amount", data.get("原拨付金额")),
                "新拨付金额": data.get("new_amount", data.get("新拨付金额")),
                "跨年度": bool(data.get("cross_year") or data.get("跨年度", False)),
                "更正原因": data.get("reason") or data.get("更正原因") or "财务更正跨年度拨付归属",
                "关联年报": data.get("linked_reports") or data.get("关联年报") or [],
                "经办人": data.get("operator") or data.get("经办人") or "经费经办人",
                "status": CORRECTION_STATUS_PROCESSING,
                "状态": CORRECTION_STATUS_PROCESSING,
                "pending": True,
                "abnormal": False,
                "创建时间": _now(),
                "办理时间": None,
                "备注说明": data.get("remark") or data.get("备注说明", ""),
            }
            rows.append(record)
            return record, None

    def resolve_correction(
        self,
        correction_id: int,
        action: str,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """办理补正单：办结或驳回。补正单本身保留可追查编号与全部前后值。"""
        target = {
            "办结补正": CORRECTION_STATUS_DONE,
            "驳回补正": CORRECTION_STATUS_REJECTED,
        }.get(action)
        if target is None:
            return None, f"补正单不支持动作「{action}」"
        with store.edit(CORRECTION_MODULE):
            record = next(
                (r for r in store.rows(CORRECTION_MODULE) if r.get("id") == correction_id),
                None,
            )
            if record is None:
                return None, f"经费补正单 {correction_id} 不存在"
            current = record.get("status") or record.get("状态")
            if current != CORRECTION_STATUS_PROCESSING:
                return record, f"补正单 {record.get('补正编号')} 已处于「{current}」，不可重复办理"
            record["status"] = target
            record["状态"] = target
            record["pending"] = target == CORRECTION_STATUS_PROCESSING
            record["办理时间"] = _now()
            if remark:
                record["备注说明"] = f"{record.get('备注说明', '')}；办理意见：{remark}".strip("；")
            return record, f"补正单 {record.get('补正编号')} 已{action}"


funding_correction_service = FundingCorrectionService()
