# FDE 可视化实战工作台

本目录是独立的前后端教学 MVP，与上级第一晚构建工作区及企业多模态知识库分开。用户已授权本项目开发与具体案例测试。

- backend/ 为 FastAPI 和 LangGraph 编排；frontend/ 为 React 可视化；tools/ 为真实查询与文档检索。
- 原课件、原始本体、原 Skills、既有问答项目和工作台只读。本目录 data/ 为随源码分发的课程数据快照。
- 不做聊天界面、账户、部署平台或企业级治理。内存任务状态即可，重点为真实执行过程和结果展示。
- 只用 OpenRouter 在线模型，不下载本地模型权重；凭证仅通过已获授权的环境注入使用。
- .venv、node_modules、.cache、artifacts、dist 是可再生或运行产物，不进入 Git。
- Python 3.12，uv sync；后端 uv run uvicorn backend.app:app；前端 npm ci 与 npm run dev。
- 用当前课程实例验证三种检索、Agent 核查／确认、文档检索与事实条款核对，实际查看前端。
