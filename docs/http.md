# HTTP 字段

启动前设置 CATALOG_VIEWER_TOKEN、CATALOG_EDITOR_TOKEN 和 CATALOG_PUBLISHER_TOKEN，三个值须各不相同且至少 24 字符。
通过 Authorization: Bearer … 传递凭据。服务监听回环地址时，可直接从同机调用。各角色可用 CATALOG_<ROLE>_ACTOR 绑定稳定业务账号。

| 方法 | 路径 | 输入或作用 |
|---|---|---|
| GET | /healthz | 运行时版本、SQLite 日志模式和当前发布 |
| GET | /v1/profile | 项目场景、查询样例和操作名称 |
| POST | /v1/search | query 对象和可选 observe 布尔值，记录曝光后返回 impression_id |
| POST | /v1/feedback | impression_id、item_id、event |
| GET | /v1/deltas | after、ceiling、limit，游标页只含变更元数据 |
| GET | /v1/releases | 版本、策略摘要和草稿状态 |
| POST | /v1/preview | revision、可选 examples 数组 |
| POST | /v1/ingest | 一个或多个具备 id 和单调 sequence 的 events |
| POST | /v1/stage | policy 对象 |
| POST | /v1/publish | revision、expected_generation、可选校验字段 |
| POST | /v1/rollback | expected_generation、target_generation |
| POST | /v1/operate | command、payload、expected_generation |
| GET | /v1/audit | after |
| GET | /v1/measurements | generation |
| POST | /v1/lookups | lookups 数组，登记门店手册查阅（id、branch、consulted_at，可选 generation） |
| POST | /v1/receipts | receipts 数组，登记办结回执（lookup_id、completed、received_at），必须带 Idempotency-Key |
| GET | /v1/report | period（YYYY-MM，必填）、可选 compare，返回门店明细、总率与结构/门店内分解 |

变更请求需指定 Idempotency-Key。同账号使用相同键重放内容会读回原结果。换内容须换键。
`/v1/receipts` 即使走反馈通道也强制要求该键：同一批回执重试不会重复计数，回执表主键再兜底一次。
输入错误、未授权、版本冲突分别返回 400、401/403、409。错误响应带 error 和 message。

## 月度查阅汇总（/v1/report）

字段 `rate_change_attribution` 把总办结率的环比变化拆成两部分，二者之和等于总率变化（残差为 0）：

- `structure_effect`：各门店查阅量占比变化带来的混合效应（辛普森效应）。门店自身办结率不变、只有查阅量结构变化时，总率变化全部落在这里。
- `within_branch_effect`：保持本期占比时，各门店自身办结率变化带来的效应。门店真退步时此项才为负。

`branches[].verdict` 逐店给出 `steady`、`improved`、`declined`、`new_branch`；顶层 `verdict.code` 在“总率下降但无门店退步”时为 `structure_shift`，避免把结构变化误判成门店整改信号。
`reconciliation.checks` 校验门店查阅数、办结数之和与总数一致，且总率由总数重算相等。
迟到回执按查阅时记录的 `period` 归属，回执行复制当时的 `generation`，因此补录仍计入查阅当月和当时手册版本，`branches[].by_generation` 可按版本核对。
