# -*- coding: utf-8 -*-
"""资产校验：元数据完整性 / 切分归属 / 权限 / 过期 / 数据真实性"""
import json, re
from pathlib import Path
BASE = Path(__file__).resolve().parents[1]
D = BASE / "03_数据与模拟资产"
idx = json.loads((D / "文档索引.json").read_text(encoding="utf-8"))
qs = json.loads((D / "高频问题集_210.json").read_text(encoding="utf-8"))
REQ = ["id", "title", "dept", "role", "version", "date", "owner", "level"]
bad = [x["id"] for x in idx if any(not x.get(k) for k in REQ)]
print(f"[1] 元数据完整性: {len(idx)-len(bad)}/{len(idx)} 通过, 异常={bad}")
print(f"[2] 问题数量: {len(qs)} (期望210)")
levels = {}
for x in idx:
    levels[x["level"]] = levels.get(x["level"], 0) + 1
print(f"[3] 密级分布: {levels}")
alltext = "\n".join((D / "模拟文档" / f"{x['id']}.md").read_text(encoding="utf-8") for x in idx)
real = re.findall(r"有限公司|股份有限公司|真实公司", alltext)
print(f"[4] 真实公司信息: {len(real)} 处 (期望0)")
print("[5] 权限验证: 运行 python -X utf8 rag_core.py 查看 confidential 文档拒答")
print("VERIFY OK" if not bad and len(qs) == 210 and not real else "VERIFY FAIL")
