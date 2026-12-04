# 非遗文化传承保护平台

非遗传承人、保护单位和专家协作管理非遗项目申报、传承人认定、技艺记录、文化活动组织和濒危等级评估，确保每项非遗技艺得到系统性记录与活态传承。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 非遗项目 | `heritage_item` | 项目档案 | 项目名称、所属类别、申报地区 |
| 传承人名录 | `inheritor` | 传承人 | 姓名、代表技艺、传承谱系 |
| 技艺实录 | `skill_record` | 记录影像 | 关联项目、记录日期、记录形式 |
| 传习所 | `workshop` | 传习场所 | 场所名称、依托单位、学员容量 |
| 授徒记录 | `training` | 授徒台账 | 师傅姓名、徒弟姓名、传授技艺 |
| 展演活动 | `exhibition` | 活动方案 | 活动名称、展演形式、举办时间 |
| 田野调查 | `survey` | 调查报告 | 调查地点、调查对象、发现内容 |
| 濒危评估 | `endangerment` | 评估档案 | 评估项目、濒危等级、评估依据 |
| 专项经费 | `funding` | 经费拨付 | 拨款项目、拨付金额、用途说明 |
| 专家评审 | `audit` | 评审意见 | 评审项目、评审专家、评审结论 |
| 文献档案 | `documentation` | 文献条目 | 文献标题、文献类型、索引编号 |
| 修复保护 | `restoration` | 修复记录 | 修复对象、病害描述、修复方案 |
| 文创开发 | `product_dev` | 产品档案 | 产品名称、融入技艺、设计稿号 |
| 民俗节庆 | `festival` | 节庆安排 | 节庆名称、举办地点、时间安排 |
| 数字档案 | `digital_archive` | 数字化 | 源文件、格式转换、分辨率 |
| 合作交流 | `cooperation` | 合作协议 | 合作方、合作内容、签署日期 |
| 知识产权 | `rights` | 产权登记 | 权利类型、登记号、权利人 |
| 年度报告 | `annual_report` | 年报档案 | 报告年度、完成事项、资金使用 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 年度报告资金依据与经费补正

年度归集一律按记录的**明确业务日期**归属报告年度（经费取 `拨付日期`）：
`2025-12-31` 归入 2025、`2026-01-01` 归入 2026，互不串年；缺少或无法解析
有效日期的已确认拨付进入 `待核` 清单，不计入任何年度。同一笔拨付在同一次
归集内按 id/编号去重，不会出现在同一报表的两个归属中。

- `GET /api/business/aggregate/{year}`：年度聚合，`funding_basis` 含当年
  采用的拨付条目（编号、金额、日期、归属年度）、合计与 `pending_verification`。
- `GET /api/business/annual-funding/{year}`：仅预览年度资金依据。
- `POST /api/annual_report/submit`（兼容 `/api/annual-reports/submit`、
  `/api/business/annual-report/submit`）：提交年报，返回 `receipt` 回执
  （`回执编号`、当次采用的 `adopted_fundings` 拨付编号与金额、合计、待核）。
  接受 `submission_key`/`提交编号` 做幂等；同年度已有已发布年报时重放只返回
  原回执，不生成第二份报告。提交时把依据固化到年报的 `资金依据` 快照。
- `GET /api/annual_report/{id}/funding-basis`（别名 `/basis`）：已发布年报
  复核自己提交时的当年依据快照，拨款后续改日期不改写快照。
- `PUT/PATCH /api/funding/{id}`（体为 `{"values": {...}}` 或扁平字段）：修改
  拨款字段，如 `拨付日期`；`POST /api/funding/{id}/business-date`
  （别名 `update-date`、`correct-date`）为专用改日期入口。
- `GET /api/funding/{id}/annual-reports`：专项经费工作台经年度资金依据反查
  已引用该拨款的年报；`GET /api/funding/{id}` 详情同样带
  `linked_annual_reports` 与 `corrections`。
- 已被年报引用的拨款发生日期/金额更正时，自动生成独立补正单
  （`funding_correction` 集合，编号形如 `BZ-2026-0001`），状态为
  `补正办理中`，记录原/新日期、归属年度与关联年报；原拨付款始终保持
  `已确认`，不会被标记为“已补正”。台账见 `GET /api/funding-corrections`
  （别名 `/api/funding_correction`），办理见
  `POST /api/funding-corrections/{id}/actions`。

对应场景测试见 `backend/tests/test_annual_funding_year.py`（12 个用例覆盖
跨年边界、待核、回执核对、重放幂等、快照不变、反查关联与补正留痕）。
