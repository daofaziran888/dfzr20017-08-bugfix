"""年度报告领域服务：按明确业务日期归集年度资金依据，提交时出具可核对回执。

关键约束：
- 年度归属只认拨付日期等业务日期，年末/次年初各归其年，无效日期列待核；
- 提交时把当次采用的拨付编号、金额固化为“年度资金依据”快照，已发布年报
  日后仍可复核自己的当年依据，不受拨款后续改日期影响；
- 同一提交（同一提交编号，或同一年度已发布年报）重放只返回原回执，
  不会生成第二份已发布的同次报告。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.business import (
    aggregate_annual_data,
    build_funding_basis,
    normalize_report_year,
    to_amount,
)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class AnnualReportService(BaseModuleService):
    MODULE = "annual_report"
    ENTITY = "年报档案"
    OPERATION_TERM = "提交年报"
    ACTION_HOLD = None
    LIST_FIELDS = ["报告年度", "完成事项", "资金使用", "下年计划", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["报告年度", "完成事项", "资金使用"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交年报": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ---- 聚合登记（保留原有登记入口，聚合口径已改为按业务日期错年） ----

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        year = normalize_report_year(values.get("报告年度", ""))
        if year:
            try:
                summary = aggregate_annual_data(year)
                basis = summary.get("funding_basis") or {}
                values["备注说明"] = (
                    values.get("备注说明", "")
                    + f"[系统聚合：{summary['total_confirmed_records']}条本年度已确认记录，"
                    f"濒危项目{summary['endangered_items']}个，"
                    f"年度资金依据{basis.get('item_count', 0)}笔拨付合计{summary['total_funding']:.0f}元"
                    f"（待核{basis.get('pending_count', 0)}笔）]"
                ).strip()
            except Exception:
                pass
        return super()._create_entry(values)

    # ---- 回执与依据快照 ----

    def _build_receipt(
        self,
        year: str,
        basis: dict[str, Any],
        submission_key: str | None,
        rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        seq = 0
        prefix = f"AR-RCPT-{year}-"
        for row in rows:
            no = str((row.get("提交回执") or {}).get("回执编号") or row.get("回执编号") or "")
            if no.startswith(prefix):
                tail = no[len(prefix):]
                if tail.isdigit():
                    seq = max(seq, int(tail))
        receipt_no = f"{prefix}{seq + 1:04d}"
        return {
            "回执编号": receipt_no,
            "receipt_no": receipt_no,
            "提交编号": submission_key or f"SUB-{year}-{receipt_no[-4:]}",
            "submission_key": submission_key,
            "报告年度": year,
            "提交时间": _now(),
            "adopted_count": basis.get("item_count", 0),
            "item_count": basis.get("item_count", 0),
            "采用拨付合计金额": basis.get("total_amount", 0.0),
            "total_amount": basis.get("total_amount", 0.0),
            "待核笔数": basis.get("pending_count", 0),
            "pending_count": basis.get("pending_count", 0),
            "adopted_fundings": basis.get("adopted_fundings", []),
            "items": basis.get("items", []),
            "funding_items": basis.get("items", []),
            "pending_verification": basis.get("pending_items", []),
            "basis_fingerprint": basis.get("fingerprint", ""),
            "核对说明": "回执所列拨付编号与金额即本次年报采用的年度资金依据；"
                        "年末与次年年初拨付按拨付日期各归其年，缺日期者列待核。",
        }

    def submit_report(self, payload: dict[str, Any] | str | None) -> dict[str, Any]:
        """``submit_annual_report`` 的短名别名，供领域调用方使用。"""
        return self.submit_annual_report(payload)

    @staticmethod
    def _snapshot_basis(year: str, basis: dict[str, Any], receipt: dict[str, Any]) -> dict[str, Any]:
        """固化提交时点的年度资金依据，已发布年报据此永久复核当年依据。"""
        return {
            "basis_name": "年度资金依据",
            "report_year": year,
            "generated_at": receipt["提交时间"],
            "receipt_no": receipt["回执编号"],
            "items": basis.get("items", []),
            "adopted_fundings": basis.get("adopted_fundings", []),
            "pending_verification": basis.get("pending_items", []),
            "item_count": basis.get("item_count", 0),
            "pending_count": basis.get("pending_count", 0),
            "total_amount": basis.get("total_amount", 0.0),
            "fingerprint": basis.get("fingerprint", ""),
        }

    @staticmethod
    def _receipt_view(receipt: dict[str, Any], replayed: bool = False) -> dict[str, Any]:
        view = dict(receipt)
        view["replayed"] = replayed
        return view

    # ---- 专用提交入口（幂等） ----

    def submit_annual_report(self, payload: dict[str, Any] | str | None) -> dict[str, Any]:
        """提交年度报告并生成回执。

        既可传 payload 字典（含 ``year``/``报告年度``、``submission_key``/
        ``提交编号`` 幂等键、``values`` 年报其余字段），也可直接传年度字符串。
        """
        if isinstance(payload, str):
            payload = {"year": payload}
        payload = payload or {}
        values = payload.get("values") if isinstance(payload.get("values"), dict) else {}
        year_raw = (
            payload.get("year")
            or payload.get("报告年度")
            or values.get("报告年度")
        )
        year = normalize_report_year(year_raw)
        if not year:
            return {
                "ok": False,
                "message": "报告年度无效：请提供四位年度（如 2025），系统按拨付日期归集年度资金依据",
                "entry": None,
                "receipt": None,
                "replayed": False,
            }

        submission_key = (
            payload.get("submission_key")
            or payload.get("提交编号")
            or payload.get("idempotency_key")
            or payload.get("request_id")
        )
        submission_key = str(submission_key).strip() if submission_key else None

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)

            # 1) 显式提交编号重放：原样返回首次回执，不新建报告。
            if submission_key:
                for row in rows:
                    receipt = row.get("提交回执") or {}
                    if receipt.get("提交编号") == submission_key or row.get("提交编号") == submission_key:
                        return {
                            "ok": True,
                            "message": f"同一提交重放：返回年报 {row.get('登记编号') or row.get('id')} 的原回执 {receipt.get('回执编号')}",
                            "entry": row,
                            "receipt": self._receipt_view(receipt, replayed=True),
                            "replayed": True,
                        }

            # 2) 同一年度已有已发布（已确认）年报：同一提交重放，返回原回执。
            published = [
                row for row in rows
                if normalize_report_year(row.get("报告年度")) == year
                and row.get("status") == "已确认"
                and row.get("提交回执")
            ]
            if published:
                row = published[-1]
                receipt = row.get("提交回执") or {}
                return {
                    "ok": True,
                    "message": f"{year} 年度年报已发布，回执 {receipt.get('回执编号')}；重放不生成第二份报告",
                    "entry": row,
                    "receipt": self._receipt_view(receipt, replayed=True),
                    "replayed": True,
                }

            # 3) 复用同年度未发布的草稿/待确认档案，避免重复建档。
            candidates = [
                row for row in rows
                if normalize_report_year(row.get("报告年度")) == year
                and row.get("status") != "已撤回"
            ]
            entry = max(candidates, key=lambda r: int(r.get("id", 0))) if candidates else None

            basis = build_funding_basis(year)
            receipt = self._build_receipt(year, basis, submission_key, rows)
            snapshot = self._snapshot_basis(year, basis, receipt)

            if entry is None:
                next_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
                entry = {"id": next_id}
                entry.update({field: values.get(field, "") for field in self.LIST_FIELDS})
                entry["报告年度"] = year
                entry["status"] = self.STATUS_ORDER[0]
                entry["pending"] = True
                entry["abnormal"] = False
                rows.append(entry)
            else:
                for field in self.LIST_FIELDS:
                    if field in values and values[field] is not None and str(values[field]) != "":
                        entry[field] = values[field]
                entry["报告年度"] = year

            # 年报正文缺省时，用归集结果回填资金使用说明，保证档案可核查。
            if not str(entry.get("资金使用") or "").strip():
                entry["资金使用"] = (
                    f"本年度采用拨付{basis['item_count']}笔，合计{basis['total_amount']:.2f}元"
                    f"；待核{basis['pending_count']}笔（见提交回执）"
                )
            if not str(entry.get("完成事项") or "").strip():
                entry["完成事项"] = f"按{year}年度业务日期归集各模块已确认记录并形成年度保护报告"

            if not str(entry.get("登记编号") or "").strip():
                entry["登记编号"] = f"ANNU-{year}-{int(entry['id']):04d}"

            entry["status"] = "已确认"
            entry["pending"] = False
            entry["abnormal"] = False
            entry["资金依据"] = snapshot
            entry["年度资金依据"] = snapshot
            entry["提交回执"] = receipt
            entry["回执"] = receipt
            entry["回执编号"] = receipt["回执编号"]
            entry["发布时间"] = receipt["提交时间"]

        message = (
            f"年报提交成功，回执 {receipt['回执编号']}：当次采用 {basis['item_count']} 笔拨付、"
            f"合计 {basis['total_amount']:.2f} 元"
            + (f"，{basis['pending_count']} 笔缺有效日期列为待核" if basis["pending_count"] else "")
        )
        return {
            "ok": True,
            "message": message,
            "entry": entry,
            "receipt": receipt,
            "replayed": False,
        }

    # ---- 通用动作流中的“提交年报”也走同一套归集/回执/幂等规则 ----

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action != "提交年报":
            return super()._run_action(entry_id, action)

        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        existing_receipt = entry.get("提交回执") or entry.get("回执") or {}
        if entry.get("status") == "已确认" and existing_receipt:
            return entry, (
                f"年报已提交并发布，回执编号 {existing_receipt.get('回执编号')}；"
                "同一提交重放返回原回执，不重复生成报告"
            )

        year = normalize_report_year(entry.get("报告年度"))
        if not year:
            return None, (
                f"报告年度「{entry.get('报告年度', '')}」缺少有效年度，"
                "无法按业务日期归集年度资金依据，请先补正报告年度"
            )

        rows = store.rows(self.MODULE)
        basis = build_funding_basis(year)
        receipt = self._build_receipt(year, basis, None, rows)
        entry["资金依据"] = self._snapshot_basis(year, basis, receipt)
        entry["年度资金依据"] = entry["资金依据"]
        entry["提交回执"] = receipt
        entry["回执"] = receipt
        entry["回执编号"] = receipt["回执编号"]
        entry["发布时间"] = receipt["提交时间"]
        if not str(entry.get("登记编号") or "").strip():
            entry["登记编号"] = f"ANNU-{year}-{int(entry.get('id', 0)):04d}"
        entry["status"] = "已确认"
        entry["pending"] = False
        entry["abnormal"] = False
        return entry, (
            f"{self.ENTITY}已提交年报，回执 {receipt['回执编号']}："
            f"采用 {basis['item_count']} 笔拨付、合计 {basis['total_amount']:.2f} 元"
            + (f"，待核 {basis['pending_count']} 笔" if basis["pending_count"] else "")
        )

    # ---- 已发布年报复核自己的当年依据 ----

    def get_funding_basis(self, entry_id: int) -> dict[str, Any] | None:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None
        snapshot = entry.get("资金依据") or entry.get("年度资金依据")
        receipt = entry.get("提交回执") or entry.get("回执")
        year = normalize_report_year(entry.get("报告年度"))
        live_basis = build_funding_basis(year) if year else None
        return {
            "report_id": entry.get("id"),
            "报告登记编号": entry.get("登记编号"),
            "报告年度": entry.get("报告年度"),
            "normalized_year": year,
            "status": entry.get("status"),
            "published": entry.get("status") == "已确认",
            "receipt": receipt,
            "snapshot_basis": snapshot,
            "资金依据": snapshot or live_basis,
            "current_basis": live_basis,
            "note": "已发布年报以提交时固化的快照为准复核当年依据；拨款事后更正走补正单，不改写本快照。",
        }
