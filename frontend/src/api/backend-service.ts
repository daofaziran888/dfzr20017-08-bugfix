import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  EntryRow,
  FundingCorrection,
  FundingDateChangeResult,
  FundingDetail,
  FundingReportRef,
  FundingReceipt,
  OverviewResult,
  PageResult,
  ReportFundingBasis,
  SubmitAnnualResult,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ---- 年度报告提交回执与年度资金依据 ----

export async function submitAnnualReport(body: {
  year: string
  submission_key?: string
  values?: Record<string, string>
}): Promise<SubmitAnnualResult> {
  const response = await request('/api/annual_report/submit', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return await response.json()
}

export async function getReportFundingBasis(reportId: number): Promise<ReportFundingBasis> {
  return await fetchJson<ReportFundingBasis>(`/api/annual_report/${reportId}/funding-basis`)
}

export async function getReportReceipt(reportId: number): Promise<{
  report_id: number
  报告年度: string
  receipt: FundingReceipt
}> {
  return await fetchJson(`/api/annual_report/${reportId}/receipt`)
}

export async function getAnnualFundingBasis(year: string): Promise<{
  report_year: string
  items: FundingReceipt['adopted_fundings']
  pending_verification: FundingReceipt['pending_verification']
  item_count: number
  pending_count: number
  total_amount: number
}> {
  return await fetchJson(`/api/business/annual-funding/${encodeURIComponent(year)}`)
}

// ---- 专项经费：拨款-年报关联与业务日期更正 ----

export async function getFundingAnnualReports(fundingId: number): Promise<{
  funding_id: number
  拨付编号: string
  拨付日期: string
  linked_annual_reports: FundingReportRef[]
  total: number
}> {
  return await fetchJson(`/api/funding/${fundingId}/annual-reports`)
}

export async function getFundingDetail(fundingId: number): Promise<FundingDetail> {
  return await fetchJson(`/api/funding/${fundingId}`)
}

export async function changeFundingBusinessDate(
  fundingId: number,
  payload: { date: string; reason?: string; operator?: string },
): Promise<FundingDateChangeResult> {
  const response = await request(`/api/funding/${fundingId}/business-date`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function listFundingCorrections(
  fundingId?: number,
  status?: string,
): Promise<{ items?: FundingCorrection[]; corrections?: FundingCorrection[]; total: number }> {
  const query = new URLSearchParams()
  if (fundingId !== undefined) query.set('funding_id', String(fundingId))
  if (status) query.set('status', status)
  const suffix = query.toString() ? `?${query.toString()}` : ''
  return await fetchJson(`/api/funding-corrections${suffix}`)
}

export async function listCorrectionsForFunding(fundingId: number): Promise<{
  funding_id: number
  corrections: FundingCorrection[]
  total: number
}> {
  return await fetchJson(`/api/funding/${fundingId}/corrections`)
}

export async function actFundingCorrection(
  correctionId: number,
  action: string,
  remark?: string,
): Promise<{ ok: boolean; message: string; correction: FundingCorrection | null }> {
  const response = await request(`/api/funding-corrections/${correctionId}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, remark }),
  })
  return await response.json()
}

export async function updateModuleEntry(
  key: string,
  id: number,
  values: Record<string, string | number>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}`, {
    method: 'PUT',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

async function fetchJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`接口返回 ${response.status}，数据未更新`)
  return (await response.json()) as T
}
