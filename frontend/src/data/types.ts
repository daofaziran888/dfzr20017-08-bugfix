/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
}

export type FundingBasisItem = {
  funding_id?: number
  拨付编号: string
  登记编号?: string
  拨款项目?: string
  拨付金额: number
  拨付日期?: string
  业务日期?: string
  归属年度?: string
  status?: string
}

export type PendingBasisItem = FundingBasisItem & { 问题?: string }

export type FundingReceipt = {
  回执编号: string
  receipt_no?: string
  提交编号: string
  submission_key?: string | null
  报告年度: string
  提交时间: string
  adopted_count: number
  item_count: number
  采用拨付合计金额: number
  total_amount: number
  待核笔数: number
  pending_count: number
  adopted_fundings: FundingBasisItem[]
  pending_verification: PendingBasisItem[]
  basis_fingerprint?: string
  核对说明?: string
  replayed?: boolean
}

export type SubmitAnnualResult = {
  ok: boolean
  message: string
  entry: EntryRow | null
  receipt: FundingReceipt | null
  replayed: boolean
}

export type ReportFundingBasis = {
  report_id: number
  报告登记编号?: string | null
  报告年度: string
  normalized_year?: string | null
  status: string
  published: boolean
  receipt?: FundingReceipt | null
  snapshot_basis?: {
    items?: FundingBasisItem[]
    adopted_fundings?: FundingBasisItem[]
    pending_verification?: PendingBasisItem[]
    item_count?: number
    pending_count?: number
    total_amount?: number
    fingerprint?: string
    generated_at?: string
  } | null
  资金依据?: unknown
  current_basis?: unknown
  note?: string
}

export type FundingReportRef = {
  report_id: number
  报告登记编号?: string | null
  报告年度: string
  status: string
  回执编号?: string | null
  引用依据指纹?: string
  依据生成时间?: string
  matched_fundings?: FundingBasisItem[]
}

export type FundingCorrection = {
  id: number
  补正编号: string
  funding_id: number
  原拨付编号: string
  拨款项目: string
  更正类型: string
  原业务日期: string
  新业务日期: string
  原归属年度: string
  新归属年度: string
  跨年度: boolean
  更正原因: string
  关联年报: FundingReportRef[]
  经办人: string
  status: string
  状态?: string
  创建时间: string
  办理时间?: string | null
  备注说明?: string
}

export type FundingDetail = EntryRow & {
  linked_annual_reports: FundingReportRef[]
  annual_report_refs: FundingReportRef[]
  linked_report_count: number
  corrections: FundingCorrection[]
  pending_corrections: FundingCorrection[]
  pending_correction_numbers: string[]
  correction_state: string
}

export type FundingDateChangeResult = {
  ok: boolean
  message: string
  funding: FundingDetail | null
  linked_annual_reports: FundingReportRef[]
  correction: FundingCorrection | null
  corrections: FundingCorrection[]
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
