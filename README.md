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
python3 -m unittest
```

正常样例首条结果为 `CL-H-LINT`。异常样例结果为空或需澄清。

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
