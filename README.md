<p align="center">
  <img src="assets/logo.svg" width="96" alt="KGraph Logo" />
</p>

<h1 align="center">KGraph 知识图谱管理系统</h1>

> 基于 Vue 3 + Spring Boot + FastAPI 的知识图谱构建、管理、训练与问答一体化平台。

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License" /></a>
</p>

KGraph 覆盖从语料接入、知识抽取、图谱构建、可视化探索到智能问答的完整链路，支持结构化、KOS、深度学习、LLM 四种抽取方式，集成 Neo4j 图数据库与 AntV G6 可视化。内置规则推理引擎，规则条件编译为图查询匹配事实，推导出的新关系经人在回路确认后写回图谱。

## 系统截图

### 首页 Dashboard
![系统首页](assets/images/系统首页.png)

### 图谱探索
基于 AntV G6 的交互式可视化，三栏布局，节点详情挤压式展开。
![图谱探索](assets/images/图谱探索.png)

### 语料管理与文本分块
支持文本输入与文档上传（MinerU 解析），四种切分策略（定长滑窗、句子感知、递归分割、结构优先），实时预览。
![语料管理](assets/%E8%AF%AD%E6%96%99%E7%AE%A1%E7%90%86.png)
![语料分块](assets/%E8%AF%AD%E6%96%99%E5%88%86%E5%9D%97.png)

### 知识抽取
四种抽取方式：结构化、KOS、深度学习、LLM。LLM 抽取采用两阶段流水线（节点抽取、关系抽取），支持双时态关系。
![LLM抽取](assets/LLM%E6%8A%BD%E5%8F%96.png)

### 质量评估
内在指标（孤立实体率、平均度、证据覆盖率等）与 LLM-as-Judge 五维裁判（G-Eval 风格），支持 SSE 流式出分。
![质量评估](assets/%E8%B4%A8%E9%87%8F%E8%AF%84%E4%BC%B0.png)

### 智能问答
LangGraph Agent + 12 个图谱工具，全链路 SSE 流式推送（思考过程、工具调用、回答逐字输出）；规则推理命中推导动作时会中断对话，等待用户确认后再写入图谱。
![智能问答](assets/%E6%99%BA%E8%83%BD%E9%97%AE%E7%AD%94.png)

### 模型管理与调用监控
多供应商模型配置（Ollama、OpenAI、Qwen、DeepSeek、GLM），按用户隔离；调用监控含统计卡片、趋势图与各模型消耗详情。
![模型管理](assets/%E6%A8%A1%E5%9E%8B%E7%AE%A1%E7%90%86.png)

## 核心功能

- 项目与本体建模：多项目隔离，自定义实体类型、关系类型与属性，schema 多模型隔离
- 语料管理：文本输入、文档上传（MinerU 解析 PDF/Word）、四种文本切分策略，保留原文偏移可溯源
- 知识抽取：结构化（Excel/CSV 映射）、KOS（词表 + TF-IDF + 三层结构）、深度学习（CRF + 22 种实体）、LLM（两阶段流水线 + 双时态）
- 图谱探索：G6 交互式可视化，拖拽、缩放、邻居展开、属性详情
- 模型训练：训练任务管理、曲线监控、效果评估
- 数据标注：BIO 标签体系
- 智能问答：LangGraph Agent 编排，12 个图谱工具（含规则查询与规则推理），SSE 全链路流式，会话持久化，模型动态切换
- 规则推理：规则 = 条件（实体类型 / 属性 / 关系 / 时序，AND 组合）+ 动作（建议文案或推导关系）；条件编译为参数化 Cypher 在图谱中匹配，推导结论以 interrupt 中断对话、经用户确认后写入 `:DERIVED` 关系
- 质量评估：内在指标 + LLM-as-Judge，SSE 流式出分
- MCP Server：知识抽取与评估能力封装为 MCP Tool，支持 stdio、SSE、streamable-http 三种传输层，供 Trae、Claude Desktop 等客户端调用

## 规则推理

规则由「条件 + 动作」组成：条件限定实体类型、属性、关系与时序（AND 组合），运行时编译为参数化 Cypher 到图谱中匹配；动作分两类，`recommend` 直接产出建议文案，`derive_relation` 生成待确认的新关系。

推导结论不会自动落库：Agent 在工具执行后中断对话、下发候选，用户确认后由确认节点写入 `:DERIVED` 关系（带 `derivedFromRule` 溯源），拒绝则不写。

- 详细设计见 [规则推理引擎技术方案.md](docs/01-设计文档/规则推理引擎技术方案.md)
- 验证记录见 [规则推理引擎测试报告.md](docs/01-设计文档/规则推理引擎测试报告.md)

## 技术栈

| 层级 | 技术 |
|------|------|
| 前端 | Vue 3、Element Plus、Vite、TypeScript、AntV G6、ECharts、Pinia、Axios、marked |
| Java 主服务 | Spring Boot 3、MyBatis-Plus、MySQL 8、Neo4j 5、MinIO、Spring WebFlux（SSE）、Knife4j |
| Python 微服务 | FastAPI、OpenAI SDK、Neo4j Driver、LangChain、LangGraph、langchain-openai、MCP SDK |
| 外部服务 | MinerU（PDF/Word 解析） |

## 快速开始

### Docker 部署（推荐）

一键启动应用层（frontend、java、pybackend）；MySQL、Neo4j、Redis、MinIO 由外部提供。完整说明见 [docs/Docker部署指南.md](docs/Docker部署指南.md)。

前置条件：Docker 20.10+、Compose v2、已就绪的 MySQL/Neo4j/Redis/MinIO。

```bash
# 1. 配置容器专用地址（localhost 改为 host.docker.internal 或外部 IP）
vim docker/config/config.json
vim docker/config/application-local.yml

# 2. 初始化数据库（外部 MySQL 与 Neo4j）
mysql -h <host> -uroot -p seedboot < sql/init_all.sql   # 全量建表（25 张）
cypher-shell -a bolt://<neo4j-host>:7687 -u neo4j -p <pwd> -f sql/graph.sql

# 3. 构建并启动
docker compose up -d

# 4. 验证
curl http://localhost:8888/api/doc.html   # Java API 文档
curl http://localhost:8001/docs           # Python API 文档
curl http://localhost/                    # 前端登录页
```

### 本地开发

环境要求：JDK 17+、Node 18+、Python 3.10+、MySQL 8、Neo4j 5、Redis 7、MinIO、MinerU。

```bash
# 数据库初始化（见上方 SQL 导入）

# Java 主服务
cp src/main/resources/application-local.example.yml src/main/resources/application-local.yml
./mvnw spring-boot:run                    # http://localhost:8888/api

# Python 微服务
cd pybackend
cp config.example.json config.json
pip install -r requirements.txt
python main.py                            # http://localhost:8001

# 前端
cd frontend
npm install
npm run dev                               # http://localhost:5173
```

### MCP Server（可选）

独立进程，运行期仅依赖 LLM API，供 LLM 客户端调用知识抽取与评估工具。

```bash
cd pybackend
python mcp_server.py --transport stdio                       # 本地 Trae/Claude 接入
python mcp_server.py --transport streamable-http --port 8003 # Docker/远程部署
```

| Tool | 说明 |
|------|------|
| `kg_extract_full` | 两阶段 LLM 抽取与质量管道，输出实体、关系、时间锚点 |
| `kg_evaluate` | 内在指标与 G-Eval 五维裁判，对抽取结果打分 |

## 案例研究：合同纠纷 001

用 7 份真实文书体例的卷宗（起诉状摘要、买卖合同、银行回单、交货确认单、催款函、微信聊天记录、对账单）
跑通「两阶段抽取 → 证据校验 → 跨文档归并 → 时间线/矛盾检测 → 可复核事实底稿」的完整链路。

| 产物 | 说明 |
|------|------|
| [case_study.html](docs/case_study/contract_dispute_001/case_study.html) | 可视化展示版（浏览器直接打开） |
| [case_study.md](docs/case_study/contract_dispute_001/case_study.md) | 完整报告（结论、指标、质量发现、下一步） |
| [metrics.json](docs/case_study/contract_dispute_001/metrics.json) | 全部指标明细，可由 `build_case_view.py` 重算 |
| [KGraph 优化方案](docs/KGraph优化方案-基于CaseStudy.md) | 基于上述真实缺陷的 P0/P1 修复方案（含验收指标与回归计划） |

关键结果：7 份文档 → 162 个归一实体 / 275 条关系 / 58 个时间锚点；关系证据可回溯率 100%，
关键事实覆盖 90%，自动检出 4 个跨文书矛盾；同时暴露出 **W3 近邻消歧改写原文字面值**（22 次近邻合并中
16 次涉及日期/金额）、事件日期挂错（17/52）、跨文档实体未归一三类工程缺陷。

## 项目结构

```
KGraph/
├── frontend/                 # Vue 3 前端（Vite + TypeScript + G6）
├── src/main/java/.../seedboot/  # Spring Boot 主服务
├── pybackend/                # FastAPI 微服务（抽取、评估、Agent）
│   ├── api/                  # 路由
│   ├── core/                 # 核心算法（agent_tools、rule_engine、graph_writer、evaluation_core 等）
│   ├── splitter/             # 文本切分策略
│   ├── main.py               # FastAPI 入口
│   └── mcp_server.py         # MCP Server
├── sql/                      # MySQL 表结构与 Neo4j 约束
├── docs/                     # 设计与部署文档
│   ├── 01-设计文档/          # 架构、方案、部署指南
│   ├── 02-数据与案例/        # 可公开的案例与测试数据
│   └── skills/               # Agent Skill（如 ontology-modeler 本体建模助手）
├── ontology-output/          # 本体建模产物（spec / OWL / 设计说明 / 校验报告）
├── docker/                   # 容器编排与配置
│   └── config/               # config.json、application-local.yml
├── docker-compose.yml
├── Dockerfile                # Java
├── frontend/Dockerfile       # 前端（多阶段：node 构建 + nginx 运行）
├── pybackend/Dockerfile      # Python
└── .gitignore                # 排除敏感配置、本地测试用例与工具目录
```

## 配置说明

包含敏感信息的配置文件已被 .gitignore 排除：

| 文件 | 用途 |
|------|------|
| `src/main/resources/application-local.yml` | Java 本地开发配置 |
| `pybackend/config.json` | Python 本地开发配置 |
| `docker/config/config.json` | Python 容器配置（外部地址） |
| `docker/config/application-local.yml` | Java 容器配置（外部地址） |

本地开发用前两份（localhost），Docker 部署用后两份（host.docker.internal 或外部 IP），互不干扰。

### 本地专用目录（不纳入版本库）

以下目录由 `.gitignore` 排除，仅存在于本机，克隆仓库后不会出现，也不会因提交而上传：

| 目录 | 用途 |
|------|------|
| `.trae/` | Trae 工具目录（含 `.trae/documents` 等本地工作产物） |
| `test_cases/` | 本地联调用测试用例（如 `contract_dispute_001` 卷宗） |

如需在本地复现 `test_cases/` 中的案例，请自行准备对应文件；仓库只保留 `docs/02-数据与案例` 下的可公开案例数据。

## 测试

```bash
# Java 单元测试（纯函数，不需要 MySQL / Neo4j / Redis）
./mvnw -Dtest=ResultUtilsTest test
./mvnw -Dtest=RuleValidationTest test      # 规则动作变量引用校验

# Python 单元测试（不需要 LLM / Neo4j）
cd pybackend
python3 -m unittest test.test_splitter test.test_extraction_validator \
  test.test_evaluation_intrinsic test.test_extraction_json -v
```

> `pybackend/test/test_rt_filter.py`、`test_semantica_eel.py` 是需要 Neo4j 或外部 Semantica 包的集成脚本，不纳入单元测试。

## License

MIT（见 [LICENSE](LICENSE)）
