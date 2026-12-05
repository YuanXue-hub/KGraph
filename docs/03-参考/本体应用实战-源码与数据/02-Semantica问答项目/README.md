# 02｜Semantica 问答项目

读取已有客户订单本体，通过真实 Semantica Python SDK 检索候选与图路径，再调用 OpenRouter 生成带依据的回答。支持精确编号查单、模糊描述查单和证据核对。

输入直接沿用第一晚生成的 `业务本体.owl`，放在 `data/` 中，保持原文件名和内容。当前配套文件与第一晚原件的 SHA256 一致，没有重新生成或转换本体。学员可将第一晚成果按原名放入 `data/`；若使用其他位置，可通过 `main.py --owl 路径` 指定。

## 源码结构

```text
main.py                  命令行入口：inspect / prepare / retrieve / ask
demo.py                  六个可选择的真实问答示例
ontology_qa/
  service.py             初始化 ContextRetriever，组织检索与回答
  ontology.py            读取本体，关联订单事实、事件时间与来源
  adapters.py            将图数据与在线向量结果接入 SDK
  openrouter.py          Embeddings 与问答模型接口
  __init__.py
data/
  业务本体.owl           第一晚生成的原始本体，只读使用
  来源.json              数据来源、时点与校验值
tests/test_qa.py          离线自动测试
scripts/
  run.py                 无回显输入 Key 的可选运行入口
  package.py             按白名单生成源码包
pyproject.toml           项目依赖
uv.lock                  锁定依赖版本
```

`service.py` 实际调用 `semantica.context.ContextRetriever` 的 `retrieve()` 和 `query_with_reasoning()`。本项目代码负责业务字段映射、订单范围、事件时间比较与完整证据；SDK 负责组织检索、图路径及模型调用。

## 安装与配置

需要 Python 3.12 和 uv。在项目目录执行：

```sh
uv sync --frozen
```

Semantica 依赖锁定到官方 commit `c5e2fbffca38cb9e44ba5dc52369832a47f22379`，由 `pyproject.toml` 和 `uv.lock` 指定，不需要手工安装其他版本。

在线查询使用 `OPENROUTER_API_KEY` 环境变量，或复制 `.env.example` 为 `.env` 后自行配置。默认问答模型与向量模型可通过模板中的环境变量调整。`.env` 不进入 Git 或源码包。

也可通过无回显入口输入 Key：

```sh
uv run --frozen scripts/run.py ask "订单 20260919001042 的主机和奶泡壶都签收了吗？"
```

## 运行 demo.py 的六个示例

```sh
uv run --frozen demo.py --list
uv run --frozen demo.py
uv run --frozen demo.py 2
uv run --frozen demo.py 3
uv run --frozen demo.py all
```

不带参数时仍运行原来的示例 1。`--list` 只显示问题，`all` 顺序运行全部示例。每次运行都读取本体并执行对应链路，文件中不预存回答。

| 编号 | 问题 | 核对重点 |
| --- | --- | --- |
| 1 | 主机和奶泡壶是否都签收 | 区分整单与各包裹状态 |
| 2 | 奶泡壶的包裹、运单与轨迹 | 商品关联与最后事件时间 |
| 3 | 不给编号，根据客户描述查单 | 真实向量召回后核对物流事实 |
| 4 | 奶泡壶为什么没送到 | 证据不足时说明未知 |
| 5 | 查询另一笔料理机订单 | 回答与依据随实际对象变化 |
| 6 | 查询不存在的订单编号 | 明确未找到，不拿相似订单替代 |

终端会显示实际读取的业务事实、来源、SDK 调用信息、OpenRouter HTTP 状态、请求 ID（接口提供时）和 token 用量。示例 6 在本体中核对编号后返回，不调用在线模型，这是正常的未找到分支。示例 3 需要向量接口，其余已知编号问答使用聊天接口；运行会产生对应服务费用。

## 测试流程

### 1. 运行离线自动测试

```sh
uv run --frozen python -m unittest discover -s tests -v
```

这组测试不请求在线模型，覆盖真实 SDK 接入、订单与商品关联、最新事件和时区、缺失记录、未知编号、来源、上游失败及无效引用。网络错误分支使用测试替身。

### 2. 检查本体与精确检索

```sh
uv run --frozen main.py inspect
uv run --frozen main.py retrieve "订单 20260919001042 的物流"
```

两条命令都不调用在线模型。配套本体应显示 180 笔订单、1,983 个实例和 30,882 条三元组；精确检索应定位目标订单并返回关联实体。

### 3. 核对在线问答

配置好接口后执行：

```sh
uv run --frozen main.py ask "订单 20260919001042 一共几个包裹，各自最新物流状态是什么？" --output .cache/answer.json
uv run --frozen main.py ask "订单 20260919001042 的奶泡壶为什么迟迟没有送到？能确认什么，不能确认什么？"
uv run --frozen main.py ask "订单 99999999999999 是否签收？"
```

检查目标订单是否正确、是否按时间读取最新状态、引用是否对应返回证据、资料不足时是否明确说明。不存在的编号应返回未找到，不使用相似订单替代。需要运行更多现成问题时，使用上面的 `demo.py` 示例编号。

### 4. 核对语义检索

```sh
uv run --frozen main.py prepare
uv run --frozen main.py ask "客户说咖啡机主机收到了，但奶泡壶一直没到。帮我找到相关订单并核对物流记录。" --output .cache/semantic-answer.json
```

`prepare` 建立或复用向量索引。首次建立会请求在线 embedding，模糊查询还需要问题向量与问答接口。检查候选、商品与包裹关联及来源，区分客户陈述和物流记录。在线请求会发送相关文本并产生服务费用。

## 使用边界与文件管理

- 本项目适配当前客户订单模型。更换领域本体时，需调整 `ontology.py` 中的业务映射。
- 数据是固定业务快照，不能代表实时物流；图路径不等于 OWL 公理推理，有限候选不代表全量订单。
- 这是 SDK 问答实战代码，尚未完成企业权限、并发与容量验收。
- `.venv/` 是运行依赖，可用锁文件重建；`.cache/index/` 是可复用向量索引，不是模型权重。删除索引后需要重新请求 embedding。
- 测试默认在终端查看结果。仅在需要核对完整证据时使用 `--output`，不预存演示答案或单独维护过程报告。
- 需要分发时运行 `python3 scripts/package.py`。生成的 `dist/semantica-ontology-qa.zip` 排除环境、缓存、Key 和过程输出，用完可删除。

## 依赖来源

- [Semantica 官方仓库](https://github.com/semantica-agi/semantica)
- [本项目锁定的 ContextRetriever 源码](https://github.com/semantica-agi/semantica/blob/c5e2fbffca38cb9e44ba5dc52369832a47f22379/semantica/context/context_retriever.py)

上游许可与配套代码说明见 `NOTICE.md`。
