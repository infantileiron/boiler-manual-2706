# 晨芦洗衣房·洗涤设备手册问答

晨芦团洗中心按直营网点和操作人权限检索日常交接手册，保留可对照的原文出处。

## 本地运行

运行环境为 Python 3.11.2。只使用标准库，SQLite 以 WAL 模式保存状态。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app deltas --limit 4
python3 -m app --actor demo-viewer --role viewer search examples/query.json
python3 -m app --actor demo-viewer --role viewer search examples/dirty-query.json
python3 -m app operate examples/operation.json --key sample-operation
python3 -m app lookups examples/lookups.json
python3 -m app receipts examples/receipts.json --key september-batch
python3 -m app report 2026-09
python3 -m unittest
```

正常样例首条结果为 `CL-H-LINT`。异常样例结果为空或需澄清。

## 月度查阅汇总

总部通报不再只给一条总办结率。`report YYYY-MM`（HTTP 为 `GET /v1/report?period=YYYY-MM`）同时给出：

- 各门店查阅量、办结数、办结率和环比判定 `steady/improved/declined`，以及查阅量占比。
- 总率环比变化的分解：`structure_effect`（门店查阅量结构变化的混合效应）与 `within_branch_effect`（门店自身办结率变化），二者之和严格等于总率变化。
- 顶层 `verdict`：总率下降但没有门店自身退步时判为 `structure_shift`，不再据此点名门店整改。
- `reconciliation`：门店明细之和与总数、总率逐项对账，任一不符即 `ok=false`。

示例（八月滨河 900/95%、塔东 100/30%；九月滨河 600/95%、塔东 200/30%）：两店办结率均未变，总率却由 88.5% 降到 78.75%（-9.75 个百分点）。分解结果 `structure_effect=-0.0975`、`within_branch_effect=0`，判定为结构变化而非塔东退步。

回执规则：

- 查阅登记时记录当时生效的手册 `generation` 和查阅月份 `period`；回执即使次月才到，也按该月份和版本归属，补录不窜月、不窜版本，`by_generation` 可按版本核对。
- 回执批次必须带幂等键（`--key` / `Idempotency-Key`），同键重试读回首次响应且只落一条业务变化；回执表主键再兜底防重。
- 两万条查阅加回执的登记与汇总在 10 秒内完成（SQLite WAL、按月份与门店索引）。

## 业务流程

- 07:30 店长清点滨河、塔东两店的日常操作说明和当前印发页。
- 08:00 领班用本人账号查本店洗涤剂补领卡和绒屑盒登记页。
- 08:15 接续上一问时，系统复核同一操作人、会话序号和可访问的手册快照。
- 08:25 原样引用匹配句并标出章节和页码；无足够证据时建议现场核对。
- 09:00 收回旧交接页，当前快照立即使旧会话承接标识失效。
- 10:00 复核新印发页，在变化记录中记录网点并重新提问。

## HTTP 服务

设置三个不同的 CATALOG_*_TOKEN 后运行 `python3 -m app serve --seed`。使用 Docker 时，也可运行 `docker compose up --build`。默认绑定同机的 8000 端口。

可用接口见 [HTTP 字段](docs/http.md)，上线与回滚规则见 [变更发布](docs/releases.md)。
