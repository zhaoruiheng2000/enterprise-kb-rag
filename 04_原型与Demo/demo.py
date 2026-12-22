# -*- coding: utf-8 -*-
"""本地可运行 RAG Demo（CLI）。运行：python -X utf8 demo.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "09_脚本与可复现环境"))
from rag_core import RAGEngine

ROLES = {"1": "人力资源", "2": "财务", "3": "行政", "4": "IT", "5": "法务", "6": "运营", "7": "管理员"}

def main():
    eng = RAGEngine(strategy="v3")
    print("=" * 60)
    print("企业知识库 RAG 智能问答 Demo（模拟数据）")
    print("=" * 60)
    print("选择角色：")
    for k, v in ROLES.items():
        print(f"  {k}. {v}")
    role = ROLES.get(input("角色编号(默认1): ").strip() or "1", "人力资源")
    print(f"\n当前角色：{role}。输入问题（输入 q 退出）\n")
    while True:
        q = input("Q> ").strip()
        if q.lower() == "q":
            break
        if not q:
            continue
        r = eng.answer(q, user_role=role)
        print(f"\n[{r['status'].upper()}] 耗时 {r['latency_ms']}ms")
        print(f"A: {r['answer']}")
        if r["citations"]:
            print("引用溯源：")
            for c in r["citations"]:
                print(f"  - 【{c['doc_id']} {c['section']} {c['version']}】 score={c['score']}")
        if r["status"] == "escalate":
            print("  → 转人工入口已打开（演示）")
        print("-" * 60)

if __name__ == "__main__":
    main()
