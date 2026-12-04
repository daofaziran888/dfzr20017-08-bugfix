"""专项经费领域服务：核拨经费，依赖濒危评估等级确定优先级。

年度资金依据联动：
- 拨款详情/列表会附加“已通过年度资金依据引用本笔拨款的年报”；
- 在拨款详情修改业务日期（或金额）时，若该拨款已被已发布年报引用，
  会生成一张带可追查编号的经费补正单（状态：补正办理中）；
- 原始拨付款行始终保持自身状态（已确认），不会被改成“已补正”。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.business import (
    get_endangerment_level,
    ENDANGER_FUNDING_MULTIPLIER,
    BASE_FUNDING,
    get_heritage_item_names,
    annual_reports_referencing_funding,
    attribute_report_year,
    parse_business_date,
    to_amount,
)


class FundingService(BaseModuleService):
    MODULE = "funding"
    ENTITY = "经费拨付"
    OPERATION_TERM = "核拨经费"
    ACTION_HOLD = None
    LIST_FIELDS = ["拨款项目", "拨付金额", "用途说明", "拨付日期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["拨款项目", "拨付金额", "用途说明"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"核拨经费": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        project = values.get("拨款项目", "")
        if project and project not in get_heritage_item_names():
            values["备注说明"] = (values.get("备注说明", "") +
                                   f"[提醒：「{project}」未在已确认非遗项目中找到]").strip()

        # 根据濒危等级评估拨款合理性
        level = get_endangerment_level(project)
        if level:
            multiplier = ENDANGER_FUNDING_MULTIPLIER.get(level, 1.0)
            recommended = BASE_FUNDING * multiplier
            actual = float(values.get("拨付金额", 0) or 0)
            if actual > 0:
                if actual < recommended * 0.8:
                    values["备注说明"] = (values.get("备注说明", "") +
                                           f"[注意：拨款{actual}元低于建议金额{recommended}元({level}级)]").strip()
                elif actual > recommended * 1.5:
                    values["备注说明"] = (values.get("备注说明", "") +
                                           f"[注意：拨款{actual}元超出建议金额{recommended}元]").strip()

        return super()._create_entry(values)

    # ---- 关联视图：专项经费工作台按年度资金依据反查年报 ----

    def _corrections_for(self, funding_id: int) -> list[dict[str, Any]]:
        # 延迟导入，避免服务注册表初始化时的循环依赖。
        from app.services.funding_correction import funding_correction_service

        return funding_correction_service.list_corrections(funding_id=funding_id)

    def enrich(self, row: dict[str, Any]) -> dict[str, Any]:
        """给拨款行附加引用它的年报与补正单（只读关联，不改原记录状态）。"""
        if not isinstance(row, dict) or row.get("record_kind") == "funding_correction":
            return row
        refs = annual_reports_referencing_funding(
            funding_id=row.get("id"), reg_no=row.get("登记编号")
        )
        corrections = self._corrections_for(int(row["id"])) if row.get("id") is not None else []
        pending = [c for c in corrections if c.get("status") == "补正办理中"]
        enriched = dict(row)
        enriched["linked_annual_reports"] = refs
        enriched["annual_report_refs"] = refs  # 英文别名，便于接口调用方核对
        enriched["linked_report_count"] = len(refs)
        enriched["corrections"] = corrections
        enriched["pending_corrections"] = pending
        enriched["pending_correction_numbers"] = [c.get("补正编号") for c in pending]
        # 原始拨款不得显示成“已经补正”：这里只给一个“有在办补正”的可追查提示。
        enriched["correction_state"] = "补正办理中" if pending else ("已补正办结" if any(
            c.get("status") == "已办结" for c in corrections) else "无补正")
        return enriched

    def list_entries(self, **kwargs: Any) -> tuple[list[dict[str, Any]], int]:
        items, total = super().list_entries(**kwargs)
        return [self.enrich(row) for row in items], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = super().get_entry(entry_id)
        return self.enrich(entry) if entry is not None else None

    # ---- 拨款详情修改业务日期 / 金额：触发跨年度补正留痕 ----

    def _apply_changes(
        self,
        entry: dict[str, Any],
        values: dict[str, Any],
    ) -> dict[str, Any]:
        """在经费写事务内应用白名单字段变更，返回更正上下文。"""
        changes: dict[str, Any] = {}
        for field in self.LIST_FIELDS:
            if field in values and values[field] is not None:
                new_value = values[field]
                if field == "拨付金额":
                    new_value = round(to_amount(new_value), 2)
                if field == "拨付日期":
                    parsed = parse_business_date(new_value)
                    if parsed is None:
                        raise ValueError(f"业务日期「{new_value}」无效，请使用 YYYY-MM-DD 等明确日期")
                    new_value = parsed.isoformat()
                if str(new_value) != str(entry.get(field, "")):
                    entry[field] = new_value
                    changes[field] = new_value

        context: dict[str, Any] = {}
        if "拨付日期" in changes:
            normalized_date = changes["拨付日期"]
            old_date = entry.get("_old_拨付日期") or ""
            context["old_date"] = old_date
            context["new_date"] = normalized_date
            context["old_year"] = attribute_report_year(old_date) if old_date else ""
            context["new_year"] = attribute_report_year(normalized_date)
            context["cross_year"] = bool(context["old_year"]) and context["old_year"] != context["new_year"]
            context["correction_type"] = (
                "跨年度业务日期更正" if context["cross_year"] else "业务日期更正"
            )
        if "拨付金额" in changes:
            context["old_amount"] = entry.get("_old_拨付金额")
            context["new_amount"] = changes["拨付金额"]
            context["amount_change"] = True
        return context

    def update_entry(
        self, entry_id: int, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        values = values or {}
        # 先校验日期，避免事务内部分字段已改、日期非法导致半提交。
        if "拨付日期" in values and values["拨付日期"] is not None:
            raw_date = str(values["拨付日期"]).strip()
            if not raw_date or parse_business_date(raw_date) is None:
                return None, f"业务日期「{values['拨付日期']}」无效，请使用 YYYY-MM-DD 等明确日期"

        correction_context: dict[str, Any] | None = None
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            # 留存更正前值，供补正单追溯。
            entry["_old_拨付日期"] = entry.get("拨付日期", "")
            entry["_old_拨付金额"] = entry.get("拨付金额")
            context = self._apply_changes(entry, values)
            for temp_key in ("_old_拨付日期", "_old_拨付金额"):
                entry.pop(temp_key, None)

            date_or_amount_changed = bool(context)
            referenced = (
                annual_reports_referencing_funding(
                    funding_id=entry_id, reg_no=entry.get("登记编号")
                )
                if date_or_amount_changed
                else []
            )
            if date_or_amount_changed and referenced:
                correction_context = {
                    "funding_id": entry_id,
                    "原拨付编号": entry.get("登记编号", ""),
                    "拨款项目": entry.get("拨款项目", ""),
                    "reason": values.get("更正原因") or values.get("reason") or "",
                    "operator": values.get("经办人") or values.get("operator") or "",
                    "linked_reports": [
                        {
                            "report_id": r.get("report_id"),
                            "报告登记编号": r.get("报告登记编号"),
                            "报告年度": r.get("报告年度"),
                            "回执编号": r.get("回执编号"),
                        }
                        for r in referenced
                    ],
                    **context,
                }

        # 经费事务已提交后再写补正单集合，避免跨模块嵌套写事务。
        if correction_context is not None:
            from app.services.funding_correction import funding_correction_service

            correction, err = funding_correction_service.create_correction(correction_context)
            if err:
                return self.enrich(store.find(self.MODULE, entry_id)), f"拨款已更新，但补正单登记失败：{err}"
            updated = self.enrich(store.find(self.MODULE, entry_id))
            message = (
                f"{self.ENTITY}业务信息已更新；该拨款已被 {len(correction_context['linked_reports'])} 份年报"
                f"通过年度资金依据引用，更正已登记为补正单 {correction['补正编号']}（补正办理中，可追查）；"
                f"原拨付款状态保持「已确认」，未标记为已补正"
            )
            return updated, message

        if not context:
            return self.enrich(store.find(self.MODULE, entry_id)), "没有需要更新的字段"
        return self.enrich(store.find(self.MODULE, entry_id)), f"{self.ENTITY}已更新"

    def change_business_date(
        self,
        entry_id: int,
        new_date: str,
        reason: str = "",
        operator: str = "",
    ) -> dict[str, Any]:
        """拨款详情“改业务日期”专用入口，返回关联年报与补正单。"""
        entry, message = self.update_entry(
            entry_id,
            {"拨付日期": new_date, "更正原因": reason, "经办人": operator},
        )
        if entry is None:
            return {"ok": False, "message": message, "funding": None,
                    "linked_annual_reports": [], "correction": None}
        corrections = self._corrections_for(entry_id)
        latest = corrections[-1] if corrections else None
        return {
            "ok": True,
            "message": message,
            "funding": entry,
            "linked_annual_reports": entry.get("linked_annual_reports", []),
            "correction": latest,
            "corrections": corrections,
        }

    def create_correction(
        self,
        entry_id: int,
        data: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str]:
        """财务对已引用拨款主动发起补正（可带新日期/新金额与原因）。"""
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        from app.services.funding_correction import funding_correction_service

        new_date = data.get("new_date") or data.get("新业务日期") or entry.get("拨付日期")
        parsed = parse_business_date(new_date)
        if parsed is None:
            return None, f"新业务日期「{new_date}」无效，请使用 YYYY-MM-DD"
        new_date_iso = parsed.isoformat()
        old_date = entry.get("拨付日期", "")
        referenced = entry.get("linked_annual_reports") or annual_reports_referencing_funding(
            funding_id=entry_id, reg_no=entry.get("登记编号")
        )
        payload = {
            "funding_id": entry_id,
            "原拨付编号": entry.get("登记编号", ""),
            "拨款项目": entry.get("拨款项目", ""),
            "old_date": old_date,
            "new_date": new_date_iso,
            "old_year": attribute_report_year(old_date),
            "new_year": attribute_report_year(new_date_iso),
            "cross_year": attribute_report_year(old_date) != attribute_report_year(new_date_iso),
            "correction_type": data.get("correction_type") or "跨年度业务日期更正",
            "reason": data.get("reason") or data.get("更正原因") or "财务更正横跨年界拨付",
            "operator": data.get("operator") or data.get("经办人") or "",
            "old_amount": entry.get("拨付金额"),
            "new_amount": data.get("new_amount") or data.get("新拨付金额"),
            "amount_change": bool(data.get("new_amount") or data.get("新拨付金额")),
            "linked_reports": [
                {"report_id": r.get("report_id"), "报告登记编号": r.get("报告登记编号"),
                 "报告年度": r.get("报告年度"), "回执编号": r.get("回执编号")}
                for r in referenced
            ],
        }
        correction, err = funding_correction_service.create_correction(payload)
        if err:
            return None, err
        return correction, f"补正单 {correction['补正编号']} 已登记，状态：补正办理中"
