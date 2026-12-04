<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button
          v-if="meta.key === 'funding'"
          class="btn"
          data-testid="open-corrections-ledger"
          type="button"
          @click="openCorrectionsLedger"
        >
          经费补正台账
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <!-- 年度报告：按业务日期归集年度资金依据并提交，回执可核对编号与金额 -->
    <form
      v-if="meta.key === 'annual_report'"
      class="annual-submit-panel"
      data-testid="annual-submit-panel"
      @submit.prevent="submitAnnual"
    >
      <div class="panel-title">按年度提交年报（归集当年资金依据）</div>
      <div class="annual-submit-row">
        <label class="create-field annual-year-field">
          <span>报告年度（按拨付日期归属）</span>
          <input
            v-model="submitYear"
            data-testid="annual-year-input"
            placeholder="如 2025；年末/次年初各归其年"
            required
          />
        </label>
        <label class="create-field annual-key-field">
          <span>提交编号（可选，用于重放幂等）</span>
          <input
            v-model="submitKey"
            data-testid="annual-key-input"
            placeholder="同一提交重放填相同编号"
          />
        </label>
        <button class="btn primary" data-testid="submit-annual" type="submit" :disabled="submitting">
          {{ submitting ? '提交中…' : '提交年报并出具回执' }}
        </button>
      </div>
      <p v-if="annualError" class="error-text" data-testid="annual-error">{{ annualError }}</p>
      <p class="panel-hint">
        系统只归集拨付日期属于该年度的已确认拨款；缺少有效日期的拨付列入待核。提交后固化资金依据快照，重放不生成第二份已发布报告。
      </p>
    </form>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>
            {{ row.status }}
            <span
              v-if="meta.key === 'funding' && fundingExtra(row).correction_state && fundingExtra(row).correction_state !== '无补正'"
              class="correction-badge"
              :data-testid="`correction-badge-${row.id}`"
            >
              {{ fundingExtra(row).correction_state }}
              <template v-if="fundingExtra(row).pending_correction_numbers.length">
                （{{ fundingExtra(row).pending_correction_numbers.join('、') }}）
              </template>
            </span>
          </td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="meta.key === 'annual_report'"
              class="link special-link"
              type="button"
              :data-testid="`basis-${row.id}`"
              @click="openBasis(row)"
            >
              复核资金依据
            </button>
            <button
              v-if="meta.key === 'funding'"
              class="link special-link"
              type="button"
              :data-testid="`funding-detail-${row.id}`"
              @click="openFundingDetail(row)"
            >
              详情/改业务日期
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 年报提交回执 -->
    <div v-if="receiptModal" class="modal-backdrop" data-testid="receipt-modal" @click.self="receiptModal = null">
      <div class="modal modal-wide">
        <h3>年报提交回执
          <span class="receipt-no" data-testid="receipt-no">{{ receiptModal.receipt?.回执编号 }}</span>
          <span v-if="receiptModal.replayed" class="replay-tag" data-testid="receipt-replayed">同一提交重放</span>
        </h3>
        <p class="modal-message">{{ receiptModal.message }}</p>
        <dl class="receipt-meta">
          <div><dt>报告年度</dt><dd>{{ receiptModal.receipt?.报告年度 }}</dd></div>
          <div><dt>提交时间</dt><dd>{{ receiptModal.receipt?.提交时间 }}</dd></div>
          <div><dt>采用拨付</dt><dd>{{ receiptModal.receipt?.item_count }} 笔</dd></div>
          <div><dt>采用合计</dt><dd class="money">{{ money(receiptModal.receipt?.total_amount) }} 元</dd></div>
          <div><dt>待核</dt><dd>{{ receiptModal.receipt?.pending_count }} 笔</dd></div>
        </dl>
        <table class="sub-table" data-testid="receipt-items">
          <thead><tr><th>拨付编号</th><th>拨款项目</th><th>拨付日期</th><th>归属年度</th><th>拨付金额(元)</th></tr></thead>
          <tbody>
            <tr v-for="item in receiptModal.receipt?.adopted_fundings ?? []" :key="item.拨付编号">
              <td>{{ item.拨付编号 }}</td>
              <td>{{ item.拨款项目 }}</td>
              <td>{{ item.拨付日期 }}</td>
              <td>{{ item.归属年度 }}</td>
              <td class="money">{{ money(item.拨付金额) }}</td>
            </tr>
            <tr v-if="!receiptModal.receipt?.adopted_fundings.length">
              <td colspan="5" class="empty-state">该年度暂无已确认拨付依据</td>
            </tr>
          </tbody>
        </table>
        <div v-if="receiptModal.receipt?.pending_verification.length" class="pending-box" data-testid="receipt-pending">
          <strong>待核（缺少有效业务日期，不计入年度归属）：</strong>
          <ul>
            <li v-for="item in receiptModal.receipt.pending_verification" :key="item.拨付编号">
              {{ item.拨付编号 }} ｜ {{ item.拨款项目 }} ｜ 金额 {{ money(item.拨付金额) }} 元 ｜ {{ item.问题 ?? '缺少有效日期' }}
            </li>
          </ul>
        </div>
        <p class="panel-hint">{{ receiptModal.receipt?.核对说明 }}</p>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="receiptModal = null">知道了</button>
        </div>
      </div>
    </div>

    <!-- 已发布年报资金依据复核 -->
    <div v-if="basisModal" class="modal-backdrop" data-testid="basis-modal" @click.self="basisModal = null">
      <div class="modal modal-wide">
        <h3>年报当年资金依据复核
          <span class="receipt-no">{{ basisModal.报告登记编号 ?? `年报#${basisModal.report_id}` }}（{{ basisModal.报告年度 }}）</span>
        </h3>
        <p v-if="basisLoading" class="panel-hint">正在读取依据快照…</p>
        <p v-else-if="basisError" class="error-text">{{ basisError }}</p>
        <template v-else>
          <p class="modal-message">
            状态：{{ basisModal.status }}
            <template v-if="basisModal.receipt">；回执 {{ basisModal.receipt.回执编号 }}，提交于 {{ basisModal.receipt.提交时间 }}</template>
          </p>
          <table class="sub-table" data-testid="basis-items">
            <thead><tr><th>拨付编号</th><th>拨款项目</th><th>拨付日期（提交时快照）</th><th>归属年度</th><th>金额(元)</th></tr></thead>
            <tbody>
              <tr v-for="item in basisItems(basisModal)" :key="`${item.拨付编号}-${item.拨付日期}`">
                <td>{{ item.拨付编号 }}</td>
                <td>{{ item.拨款项目 }}</td>
                <td>{{ item.拨付日期 }}</td>
                <td>{{ item.归属年度 }}</td>
                <td class="money">{{ money(item.拨付金额) }}</td>
              </tr>
              <tr v-if="!basisItems(basisModal).length">
                <td colspan="5" class="empty-state">该年报没有固化的资金依据条目（可能是历史样例年报）</td>
              </tr>
            </tbody>
          </table>
          <p class="panel-hint">{{ basisModal.note }}</p>
        </template>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="basisModal = null">关闭</button>
        </div>
      </div>
    </div>

    <!-- 拨款详情：关联年报 + 补正单 + 改业务日期 -->
    <div v-if="fundingModal" class="modal-backdrop" data-testid="funding-modal" @click.self="closeFundingModal">
      <div class="modal modal-wide">
        <h3>经费拨付详情
          <span class="receipt-no">{{ fundingModal.登记编号 ?? `拨款#${fundingModal.id}` }}</span>
        </h3>
        <p v-if="fundingLoading" class="panel-hint">正在读取拨款详情与关联…</p>
        <p v-else-if="fundingError" class="error-text">{{ fundingError }}</p>
        <template v-else>
          <dl class="detail-grid">
            <div v-for="field in meta.fields" :key="field"><dt>{{ field }}</dt><dd>{{ fundingModal[field] ?? '—' }}</dd></div>
            <div><dt>当前状态</dt><dd>{{ fundingModal.status }}（{{ fundingModal.correction_state }}）</dd></div>
          </dl>

          <section class="link-section">
            <h4>已通过年度资金依据引用本笔拨款的年报（{{ fundingModal.linked_annual_reports.length }}）</h4>
            <table v-if="fundingModal.linked_annual_reports.length" class="sub-table" data-testid="funding-linked-reports">
              <thead><tr><th>年报</th><th>年度</th><th>状态</th><th>回执编号</th></tr></thead>
              <tbody>
                <tr v-for="ref in fundingModal.linked_annual_reports" :key="ref.report_id">
                  <td>{{ ref.报告登记编号 ?? `年报#${ref.report_id}` }}</td>
                  <td>{{ ref.报告年度 }}</td>
                  <td>{{ ref.status }}</td>
                  <td>{{ ref.回执编号 ?? '—' }}</td>
                </tr>
              </tbody>
            </table>
            <p v-else class="panel-hint">暂无已提交年报引用本笔拨款。</p>
          </section>

          <section class="link-section">
            <h4>补正办理（{{ fundingModal.corrections.length }}）</h4>
            <table v-if="fundingModal.corrections.length" class="sub-table" data-testid="funding-corrections">
              <thead><tr><th>补正编号</th><th>类型</th><th>原日期→新日期</th><th>状态</th></tr></thead>
              <tbody>
                <tr v-for="corr in fundingModal.corrections" :key="corr.id">
                  <td>{{ corr.补正编号 }}</td>
                  <td>{{ corr.更正类型 }}{{ corr.跨年度 ? '（跨年度）' : '' }}</td>
                  <td>{{ corr.原业务日期 }} → {{ corr.新业务日期 }}（{{ corr.原归属年度 }}→{{ corr.新归属年度 }}）</td>
                  <td>{{ corr.status }}</td>
                </tr>
              </tbody>
            </table>
            <p v-else class="panel-hint">本笔拨款尚无补正单；原拨付款保持自身业务状态。</p>
          </section>

          <form class="date-edit-form" data-testid="date-edit-form" @submit.prevent="saveBusinessDate">
            <h4>修改业务日期（跨年年界更正）</h4>
            <label class="create-field">
              <span>新拨付/业务日期（YYYY-MM-DD）</span>
              <input v-model="dateForm.date" data-testid="new-date-input" placeholder="如 2026-01-01" required />
            </label>
            <label class="create-field">
              <span>更正原因</span>
              <input v-model="dateForm.reason" data-testid="date-reason-input" placeholder="如 财务更正横跨年界拨付" />
            </label>
            <div class="page-actions">
              <button class="btn primary" data-testid="save-date" type="submit" :disabled="dateSaving">
                {{ dateSaving ? '保存中…' : '保存业务日期并留痕补正' }}
              </button>
            </div>
            <p v-if="dateMessage" :class="dateOk ? 'ok-text' : 'error-text'" data-testid="date-save-message">{{ dateMessage }}</p>
          </form>
        </template>
        <div class="page-actions">
          <button class="btn" type="button" @click="closeFundingModal">关闭</button>
        </div>
      </div>
    </div>

    <!-- 经费补正台账 -->
    <div v-if="ledgerModal" class="modal-backdrop" data-testid="corrections-ledger-modal" @click.self="ledgerModal = null">
      <div class="modal modal-wide">
        <h3>经费补正台账 <span class="receipt-no">补正办理中 / 已办结</span></h3>
        <p v-if="ledgerLoading" class="panel-hint">正在读取补正台账…</p>
        <p v-else-if="ledgerError" class="error-text">{{ ledgerError }}</p>
        <template v-else>
          <table class="sub-table" data-testid="ledger-table">
            <thead>
              <tr><th>补正编号</th><th>原拨付编号</th><th>更正</th><th>日期归属变化</th><th>关联年报</th><th>状态</th><th>办理</th></tr>
            </thead>
            <tbody>
              <tr v-for="corr in ledgerModal ?? []" :key="corr.id">
                <td>{{ corr.补正编号 }}</td>
                <td>{{ corr.原拨付编号 }}</td>
                <td>{{ corr.更正类型 }}</td>
                <td>{{ corr.原归属年度 }} → {{ corr.新归属年度 }}<br /><span class="muted">{{ corr.原业务日期 }} → {{ corr.新业务日期 }}</span></td>
                <td>{{ corr.关联年报.length }} 份</td>
                <td><span class="correction-badge">{{ corr.status }}</span></td>
                <td>
                  <button
                    v-if="corr.status === '补正办理中'"
                    class="link"
                    type="button"
                    :data-testid="`resolve-correction-${corr.id}`"
                    @click="resolveCorrection(corr)"
                  >
                    办结补正
                  </button>
                  <span v-else class="muted">已办理</span>
                </td>
              </tr>
              <tr v-if="!(ledgerModal ?? []).length">
                <td colspan="7" class="empty-state">暂无补正单</td>
              </tr>
            </tbody>
          </table>
        </template>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="ledgerModal = null">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  actFundingCorrection,
  changeFundingBusinessDate,
  createEntry,
  downloadEntries,
  getFundingDetail,
  getReportFundingBasis,
  listEntries,
  moduleMeta,
  runAction as applyAction,
  submitAnnualReport,
  listFundingCorrections,
} from '@/api/backend-service'
import type {
  EntryRow,
  FundingBasisItem,
  FundingCorrection,
  FundingDetail,
  ReportFundingBasis,
  SubmitAnnualResult,
} from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function money(value: unknown): string {
  const num = typeof value === 'number' ? value : Number(value ?? 0)
  return Number.isFinite(num)
    ? num.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : '0.00'
}

function fundingExtra(row: EntryRow): FundingDetail {
  return row as unknown as FundingDetail
}

function basisItems(basis: ReportFundingBasis): FundingBasisItem[] {
  const snapshot = basis.snapshot_basis
  return snapshot?.items ?? snapshot?.adopted_fundings ?? basis.receipt?.adopted_fundings ?? []
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

// ---- 年度报告提交与回执 ----

const submitYear = ref('')
const submitKey = ref('')
const submitting = ref(false)
const annualError = ref('')
const receiptModal = ref<SubmitAnnualResult | null>(null)
const basisModal = ref<ReportFundingBasis | null>(null)
const basisLoading = ref(false)
const basisError = ref('')

async function submitAnnual() {
  annualError.value = ''
  submitting.value = true
  try {
    const year = submitYear.value.trim()
    const result = await submitAnnualReport({
      year,
      submission_key: submitKey.value.trim() || undefined,
    })
    if (!result.ok) throw new Error(result.message)
    receiptModal.value = result
    submitKey.value = ''
    await reload()
  } catch (error) {
    annualError.value = error instanceof Error ? error.message : '年报提交失败'
  } finally {
    submitting.value = false
  }
}

async function openBasis(row: EntryRow) {
  basisError.value = ''
  basisLoading.value = true
  basisModal.value = {
    report_id: Number(row.id),
    报告年度: String(row['报告年度'] ?? ''),
    status: String(row.status),
    published: row.status === '已确认',
  }
  try {
    basisModal.value = await getReportFundingBasis(Number(row.id))
  } catch (error) {
    basisError.value = error instanceof Error ? error.message : '资金依据读取失败'
  } finally {
    basisLoading.value = false
  }
}

// ---- 经费详情、改业务日期与补正 ----

const fundingModal = ref<FundingDetail | null>(null)
const fundingLoading = ref(false)
const fundingError = ref('')
const dateForm = ref({ date: '', reason: '' })
const dateSaving = ref(false)
const dateMessage = ref('')
const dateOk = ref(false)
const ledgerModal = ref<FundingCorrection[] | null>(null)
const ledgerLoading = ref(false)
const ledgerError = ref('')

async function openFundingDetail(row: EntryRow) {
  fundingError.value = ''
  dateMessage.value = ''
  dateOk.value = false
  dateForm.value = { date: String(row['拨付日期'] ?? ''), reason: '' }
  fundingModal.value = fundingExtra(row)
  fundingLoading.value = true
  try {
    const detail = await getFundingDetail(Number(row.id))
    fundingModal.value = detail
  } catch (error) {
    fundingError.value = error instanceof Error ? error.message : '拨款详情读取失败'
  } finally {
    fundingLoading.value = false
  }
}

function closeFundingModal() {
  fundingModal.value = null
  dateMessage.value = ''
}

async function saveBusinessDate() {
  if (!fundingModal.value) return
  dateSaving.value = true
  dateMessage.value = ''
  try {
    const result = await changeFundingBusinessDate(fundingModal.value.id, {
      date: dateForm.value.date.trim(),
      reason: dateForm.value.reason.trim(),
    })
    if (!result.ok) throw new Error(result.message)
    dateOk.value = true
    dateMessage.value = result.message
    fundingModal.value = result.funding ?? fundingModal.value
    await reload()
  } catch (error) {
    dateOk.value = false
    dateMessage.value = error instanceof Error ? error.message : '业务日期更新失败'
  } finally {
    dateSaving.value = false
  }
}

async function openCorrectionsLedger() {
  ledgerModal.value = null
  ledgerError.value = ''
  ledgerLoading.value = true
  try {
    const data = await listFundingCorrections()
    ledgerModal.value = data.items ?? data.corrections ?? []
  } catch (error) {
    ledgerError.value = error instanceof Error ? error.message : '补正台账读取失败'
    ledgerModal.value = []
  } finally {
    ledgerLoading.value = false
  }
}

async function resolveCorrection(corr: FundingCorrection) {
  try {
    const result = await actFundingCorrection(corr.id, '办结补正')
    if (!result.ok) throw new Error(result.message)
    const data = await listFundingCorrections()
    ledgerModal.value = data.items ?? data.corrections ?? []
    if (fundingModal.value && fundingModal.value.id === corr.funding_id) {
      fundingModal.value = await getFundingDetail(corr.funding_id)
    }
    await reload()
  } catch (error) {
    ledgerError.value = error instanceof Error ? error.message : '补正办理失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.annual-submit-panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
  margin-bottom: 12px;
}
.panel-title { font-weight: 600; font-size: 14px; margin-bottom: 8px; }
.annual-submit-row { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; }
.annual-year-field { width: 180px; margin-bottom: 0; }
.annual-key-field { flex: 1; min-width: 220px; margin-bottom: 0; }
.panel-hint { color: var(--muted); font-size: 12px; margin: 8px 0 0; line-height: 1.6; }
.special-link { font-weight: 600; }
.correction-badge {
  display: inline-block;
  margin-left: 6px;
  padding: 1px 8px;
  border-radius: 999px;
  background: #fff4e5;
  color: #b54708;
  border: 1px solid #f5c26b;
  font-size: 12px;
  white-space: nowrap;
}
.modal-wide { width: min(860px, 100%); }
.receipt-no { font-size: 13px; color: var(--muted); font-weight: 400; margin-left: 8px; }
.replay-tag {
  margin-left: 8px;
  padding: 1px 8px;
  border-radius: 999px;
  background: #e8f1ff;
  color: #1f6feb;
  border: 1px solid #9cc2ff;
  font-size: 12px;
  font-weight: 400;
}
.modal-message { font-size: 13px; background: #f2f7ff; border: 1px solid #cfe0ff; border-radius: 8px; padding: 8px 10px; }
.receipt-meta { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px 16px; margin: 12px 0; }
.receipt-meta dt { font-size: 12px; color: var(--muted); }
.receipt-meta dd { margin: 2px 0 0; font-size: 14px; font-weight: 600; }
.sub-table { width: 100%; border-collapse: collapse; margin: 8px 0; background: #fff; }
.sub-table th, .sub-table td { border: 1px solid var(--border); padding: 6px 8px; font-size: 12.5px; text-align: left; }
.sub-table th { background: #f8fafc; }
.money { text-align: right; font-variant-numeric: tabular-nums; }
.pending-box { background: #fff8eb; border: 1px solid #f5d79a; border-radius: 8px; padding: 8px 12px; font-size: 12.5px; }
.pending-box ul { margin: 6px 0 0; padding-left: 18px; }
.detail-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 6px 16px; margin: 10px 0; }
.detail-grid dt { font-size: 12px; color: var(--muted); }
.detail-grid dd { margin: 1px 0 6px; font-size: 13px; word-break: break-all; }
.link-section { margin-top: 14px; }
.link-section h4, .date-edit-form h4 { margin: 0 0 6px; font-size: 14px; }
.date-edit-form { margin-top: 16px; border-top: 1px dashed var(--border); padding-top: 12px; }
.ok-text { color: #067647; font-size: 13px; }
.muted { color: var(--muted); font-size: 12px; }
@media (max-width: 720px) {
  .receipt-meta, .detail-grid { grid-template-columns: 1fr; }
}
</style>
