# README｜项目1 可复现环境（零第三方依赖）

## 环境要求
- Python 3.13+（本机 3.13.14 验证通过），标准库即可（含 sqlite3 FTS5）。
- 无网络、无 pip 依赖也能跑。
- 终端：PowerShell（Windows）。中文输出加 `-X utf8`。

## 脚本清单与运行顺序（PowerShell）

```
cd D:\SaaS个人项目\01_企业知识库RAG智能问答\09_脚本与可复现环境

# 1. 生成 20 文档 + 210 问题
python -X utf8 gen_assets.py

# 2. 校验资产（元数据/数量/真实信息）
python -X utf8 verify_assets.py

# 3. 引擎自测（4 类问答：正常/拒答/转人工）
python -X utf8 rag_core.py

# 4. 生成 180 评测集 + badcase + 3 轮迭代对比
python -X utf8 run_eval.py
```

## Demo 运行

```
cd D:\SaaS个人项目\01_企业知识库RAG智能问答\04_原型与Demo
python -X utf8 demo.py
```

## 可点原型
- 打开 `04_原型与Demo/index.html`（浏览器直接打开，无需服务器）。
- 内置真实引擎跑出的样例结果，可点击 chip 快速体验三态。

## 关键设计
- **检索**：SQLite FTS5 trigram（≥3 字）+ bigram 兜底（2 字词）。
- **重排**：纯 Python BM25；v3 叠加 section 标题匹配加权。
- **权限**：internal/dept/confidential 三级，检索前 + 生成前 + 生成后三检，fail-close。
- **三态**：answer / reject / escalate，规则驱动。
- **引用**：每条答案带 doc_id/section/version/chunk_id/score。

## 数据性质
- 全部模拟虚构，无真实公司信息（`verify_assets.py` 校验）。
- 所有指标为本地自测结果，非真实业务数字，验证方式见 `06_指标看板与复盘`。
- 不接生产系统、不接真实数据。

## 目录索引

| 目录 | 内容 |
|---|---|
| 00_前置准备与索引 | 前置报告、人工待办 |
| 01_PRD与业务方案 | PRD |
| 02_流程图与状态机 | Mermaid + 4 张 SVG |
| 03_数据与模拟资产 | 20 文档、210 问题、SOP |
| 04_原型与Demo | CLI Demo + HTML 原型 |
| 05_评测集与badcase | 180 评测集、归因、3 轮对比 |
| 06_指标看板与复盘 | 看板、复盘、盲区盘点 |
| 07_录屏脚本与演示物料 | 3 分钟分镜脚本 |
| 08_简历写法与面试考点 | 简历写法、8 道考点卡 |
| 09_脚本与可复现环境 | 本 README + 4 脚本 |
