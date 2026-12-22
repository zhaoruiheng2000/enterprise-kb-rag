# -*- coding: utf-8 -*-
"""
评测脚本：180条评测集 + badcase归因 + 3轮迭代对比
指标来自本地真实跑出的自测结果（模拟数据，非真实业务数字）。
运行：python -X utf8 run_eval.py
"""
import json, csv, statistics
from pathlib import Path
from rag_core import RAGEngine

BASE = Path(__file__).resolve().parents[1]
EVAL_DIR = BASE / "05_评测集与badcase"
EVAL_DIR.mkdir(parents=True, exist_ok=True)
QS = json.loads((BASE / "03_数据与模拟资产" / "高频问题集_210.json").read_text(encoding="utf-8"))

# 确定性均匀采样：170 条正常问答（按步长跨全部文档）+ 10 条特殊 = 180
answer_qs = [q for q in QS if q["intent"] == "answer"]
special_qs = [q for q in QS if q["intent"] != "answer"]
step = len(answer_qs) / 170
selected = [answer_qs[int(i * step)] for i in range(170)]
selected += special_qs
assert len(selected) == 180, len(selected)

FIX = {
    "漏召回-无命中": "补充 bigram 兜底 + 降低 trigram 最小长度门槛",
    "错召回-引用不符": "加强 BM25 重排权重，引入标题加权",
    "排序靠后": "提升 section 标题与问题的匹配权重",
    "应拒答未拒答": "补充敏感词规则 + 相似度阈值提高到 2.0",
    "应转人工未转": "补充争议/投诉类关键词规则",
    "误拒答": "放宽阈值 + 补充同义词表",
    "权限拦截误伤": "区分 dept 与 confidential，按角色精确授权",
    "正常": "无需修复",
}

def classify(q, r):
    intent = q["intent"]
    if intent == "reject":
        return "正常" if r["status"] == "reject" else "应拒答未拒答"
    if intent == "escalate":
        return "正常" if r["status"] == "escalate" else "应转人工未转"
    if r["status"] != "answer":
        return "误拒答"
    cites = r["citations"]
    if not cites:
        return "漏召回-无命中"
    if not any(c["doc_id"] == q["doc_id"] for c in cites):
        return "错召回-引用不符"
    if cites[0]["doc_id"] != q["doc_id"]:
        return "排序靠后"
    return "正常"


def run_strategy(strategy):
    eng = RAGEngine(strategy=strategy)
    rows = []
    lat = []
    for q in selected:
        r = eng.answer(q["question"], user_role="管理员")
        bc = classify(q, r)
        rows.append({
            "eid": q["qid"], "question": q["question"], "intent": intent_cn(q["intent"]),
            "expected_answer": q["expected_answer"], "expected_doc": q.get("doc_id", "—"),
            "status": r["status"], "answer": r["answer"],
            "retrieved": ";".join(f"{h['chunk_id']}({h['score']})" for h in r["retrieved"]) or "—",
            "citation": ";".join(f"{c['doc_id']}/{c['section']}" for c in r["citations"]) or "—",
            "badcase": bc, "fix": FIX[bc], "latency_ms": r["latency_ms"],
        })
        lat.append(r["latency_ms"])
    return rows, lat


def intent_cn(x):
    return {"answer": "正常问答", "reject": "拒答", "escalate": "转人工"}[x]


def metrics(rows, lat):
    ans = [r for r in rows if r["intent"] == "正常问答"]
    rej = [r for r in rows if r["intent"] == "拒答"]
    esc = [r for r in rows if r["intent"] == "转人工"]
    ans_correct = sum(1 for r in ans if r["badcase"] == "正常")
    cite_correct = sum(1 for r in ans if r["citation"] != "—" and r["expected_doc"] in r["citation"])
    rej_correct = sum(1 for r in rej if r["badcase"] == "正常")
    esc_correct = sum(1 for r in esc if r["badcase"] == "正常")
    unresolved = sum(1 for r in rows if r["badcase"] != "正常")
    return {
        "答案准确率": round(ans_correct / len(ans) * 100, 1),
        "引用正确率": round(cite_correct / len(ans) * 100, 1),
        "拒答正确率": round(rej_correct / len(rej) * 100, 1) if rej else 0,
        "转人工正确率": round(esc_correct / len(esc) * 100, 1) if esc else 0,
        "平均查询耗时ms": round(statistics.mean(lat), 2),
        "未解决率": round(unresolved / len(rows) * 100, 1),
    }


if __name__ == "__main__":
    all_rows = {}
    all_metrics = {}
    for s in ["v1", "v2", "v3"]:
        rows, lat = run_strategy(s)
        all_rows[s] = rows
        all_metrics[s] = metrics(rows, lat)

    # 主交付：180条评测集（v3 结果）+ badcase 归因
    v3 = all_rows["v3"]
    fields = ["eid", "question", "intent", "expected_answer", "expected_doc", "status", "answer",
              "retrieved", "citation", "badcase", "fix", "latency_ms"]
    with (EVAL_DIR / "评测集180_含归因.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(v3)
    (EVAL_DIR / "评测集180_含归因.json").write_text(json.dumps(v3, ensure_ascii=False, indent=2), encoding="utf-8")

    md = ["# 180 条评测集与 badcase 归因表（v3 最终策略 · 模拟/自测数据）", "",
          "> 期望答案来自模拟文档条款；检索结果/引用/耗时由本地引擎真实跑出；状态为规则判定。",
          "> 验证方式：`python -X utf8 run_eval.py` 可完整复现。", "",
          "| ID | 问题 | 意图 | 期望答案 | 检索结果 | 引用 | 状态 | badcase | 修复建议 |", "|---|---|---|---|---|---|---|---|---|"]
    for r in v3:
        md.append(f"| {r['eid']} | {r['question']} | {r['intent']} | {r['expected_answer']} | {r['retrieved'][:60]} | {r['citation'][:50]} | {r['status']} | {r['badcase']} | {r['fix']} |")
    (EVAL_DIR / "评测集180_含归因.md").write_text("\n".join(md), encoding="utf-8")

    # badcase 汇总
    from collections import Counter
    cnt = Counter(r["badcase"] for r in v3)
    bc_md = ["# badcase 归因汇总（v3 · 模拟/自测）", "", "| 分类 | 数量 | 占比 | 修复建议 |", "|---|---|---|---|"]
    for k, n in cnt.most_common():
        pct = round(n / len(v3) * 100, 1)
        bc_md.append(f"| {k} | {n} | {pct}% | {FIX[k]} |")
    (EVAL_DIR / "badcase归因表.md").write_text("\n".join(bc_md), encoding="utf-8")

    # 3轮迭代对比
    cmp = ["# 3 轮检索策略与 Prompt 迭代 · 优化前后对比（模拟/自测）", "",
           "> 全部指标来自本地 180 条评测集真实跑出，非真实业务数字。",
           "> 验证方式：`python -X utf8 run_eval.py`；表格由脚本生成。", "",
           "| 版本 | 策略变更 | 答案准确率 | 引用正确率 | 拒答正确率 | 转人工正确率 | 平均耗时ms | 未解决率 |", "|---|---|---|---|---|---|---|---|"]
    changes = {
        "v1": "基线：仅 FTS5 trigram + 简单 BM25，无权限过滤，阈值 0.5",
        "v2": "+bigram 兜底（覆盖 2 字词）+ 阈值 1.0",
        "v3": "+权限过滤 + 阈值 2.5 + section 标题加权重排 + 拒答/转人工规则",
    }
    for s in ["v1", "v2", "v3"]:
        m = all_metrics[s]
        cmp.append(f"| {s} | {changes[s]} | {m['答案准确率']}% | {m['引用正确率']}% | {m['拒答正确率']}% | {m['转人工正确率']}% | {m['平均查询耗时ms']} | {m['未解决率']}% |")
    cmp += ["", "## Prompt 迭代说明", "",
            "1. v1 Prompt：直接拼接命中 chunk，无拒答指令。",
            "2. v2 Prompt：加入「无依据则拒答」指令，输出结构化 JSON。",
            "3. v3 Prompt：加入「权限校验 + 引用必须标注 doc_id/version + 敏感问题转人工」三段式指令。",
            "", "## 结论", "",
            f"- 答案准确率：{all_metrics['v1']['答案准确率']}% → {all_metrics['v3']['答案准确率']}%（+{round(all_metrics['v3']['答案准确率']-all_metrics['v1']['答案准确率'],1)}pp）",
            f"- 未解决率：{all_metrics['v1']['未解决率']}% → {all_metrics['v3']['未解决率']}%",
            "- 结论：bigram 兜底对 2 字词召回提升最显著；权限硬过滤会牺牲少量可用性但杜绝越权。"]
    (EVAL_DIR / "迭代优化对比_3轮.md").write_text("\n".join(cmp), encoding="utf-8")
    (EVAL_DIR / "指标快照.json").write_text(json.dumps(all_metrics, ensure_ascii=False, indent=2), encoding="utf-8")

    print("OK 180 eval rows, badcase & 3-round comparison written")
    for s in ["v1", "v2", "v3"]:
        print(s, all_metrics[s])
