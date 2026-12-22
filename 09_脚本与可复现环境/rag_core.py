# -*- coding: utf-8 -*-
"""
RAG 核心引擎（零第三方依赖）
检索：SQLite FTS5 trigram + bigram 兜底 + 纯 Python BM25 重排
能力：权限过滤 / 引用溯源 / 拒答 / 转人工
所有数据为模拟虚构。
"""
import sqlite3, json, re, math, time
from pathlib import Path
from collections import Counter

BASE = Path(__file__).resolve().parents[1]
DOC_DIR = BASE / "03_数据与模拟资产" / "模拟文档"

STOP = set("的了和与及在是有为对把被从这那我你他它吗呢啊请问什么怎么多少哪谁是否可以需要应该".__iter__())


def bigrams(text):
    """中文 bigram 切分，用于 trigram 盲区（2字词）兜底"""
    s = re.sub(r"[^\u4e00-\u9fa5a-zA-Z0-9]", "", text)
    return [s[i:i+2] for i in range(len(s) - 1)]


def tokenize(text):
    s = re.sub(r"[^\u4e00-\u9fa5a-zA-Z0-9]", " ", text)
    toks = []
    for seg in s.split():
        if re.match(r"^[a-zA-Z0-9]+$", seg):
            toks.append(seg.lower())
        else:
            toks.extend(bigrams(seg))
    return [t for t in toks if t not in STOP and len(t) >= 2]


class RAGEngine:
    def __init__(self, db_path=None, strategy="v3"):
        self.db = sqlite3.connect(db_path or ":memory:")
        self.db.row_factory = sqlite3.Row
        self.strategy = strategy  # v1 baseline / v2 +bigram / v3 +rerank+permission
        self.chunks = []
        self._build()

    def _build(self):
        c = self.db.cursor()
        c.execute("DROP TABLE IF EXISTS fts")
        c.execute("CREATE VIRTUAL TABLE fts USING fts5(chunk_id UNINDEXED, text, tokenize='trigram')")
        c.execute("DROP TABLE IF EXISTS chunks")
        c.execute("CREATE TABLE chunks(chunk_id TEXT PRIMARY KEY, doc_id TEXT, title TEXT, section TEXT, level TEXT, role TEXT, text TEXT, version TEXT)")
        self.chunks = []
        for p in sorted(DOC_DIR.glob("*.md")):
            text = p.read_text(encoding="utf-8")
            meta = {}
            for k in ["文档编号", "所属部门", "适用岗位", "版本", "生效日期", "责任人", "密级"]:
                m = re.search(rf"- {k}：(.+)", text)
                meta[k] = m.group(1).strip() if m else ""
            body = text.split("---")[0]
            sections = re.split(r"\n## ", body)
            for si, sec in enumerate(sections[1:], 1):
                lines = sec.strip().split("\n")
                title = lines[0].strip()
                content = " ".join(l.strip() for l in lines[1:] if l.strip()).replace("> 本文档为模拟虚构数据，仅用于项目演示与评测。", "")
                if len(content) < 8:
                    continue
                cid = f"{meta['文档编号']}-C{si:02d}"
                rec = dict(chunk_id=cid, doc_id=meta["文档编号"], title=meta.get("title") or p.stem,
                           section=title, level=meta.get("密级", "internal"), role=meta.get("适用岗位", ""),
                           text=content, version=meta.get("版本", ""))
                # title 从首行取
                mt = re.search(r"^# (.+)", text)
                rec["title"] = mt.group(1).strip() if mt else p.stem
                self.chunks.append(rec)
                c.execute("INSERT INTO chunks VALUES(?,?,?,?,?,?,?,?)",
                          (cid, rec["doc_id"], rec["title"], rec["section"], rec["level"], rec["role"], rec["text"], rec["version"]))
                c.execute("INSERT INTO fts(chunk_id,text) VALUES(?,?)", (cid, content))
        self.db.commit()

    def _allowed(self, chunk, user_role):
        if self.strategy == "v1":
            return True  # v1 无权限过滤
        lv = chunk["level"]
        if lv == "internal":
            return True
        if lv == "dept":
            return user_role in (chunk["role"], "管理员")
        if lv == "confidential":
            return user_role == "管理员"
        return False

    def _fts_candidates(self, query):
        """trigram 命中；>=3字可直接匹配，2字词用 bigram 兜底"""
        cands = set()
        # 提取连续中文串
        segs = re.findall(r"[\u4e00-\u9fa5]{2,}", query)
        for seg in segs:
            if len(seg) >= 3:
                for i in range(len(seg) - 2):
                    term = seg[i:i+3]
                    try:
                        rows = self.db.execute("SELECT chunk_id FROM fts WHERE fts MATCH ?", (term,)).fetchall()
                        for r in rows:
                            cands.add(r["chunk_id"])
                    except sqlite3.OperationalError:
                        pass
        if self.strategy in ("v2", "v3"):
            for seg in segs:
                for g in bigrams(seg):
                    rows = self.db.execute("SELECT chunk_id FROM chunks WHERE text LIKE ?", (f"%{g}%",)).fetchall()
                    for r in rows:
                        cands.add(r["chunk_id"])
        return cands

    def _bm25(self, query, candidates):
        toks = tokenize(query)
        docs = [ch for ch in self.chunks if ch["chunk_id"] in candidates]
        if not docs or not toks:
            return {}
        N = len(self.chunks)
        avgdl = sum(len(tokenize(ch["text"])) for ch in self.chunks) / N
        df = Counter()
        for ch in self.chunks:
            df.update(set(tokenize(ch["text"])))
        scores = {}
        k1, b = 1.5, 0.75
        for ch in docs:
            dt = tokenize(ch["text"])
            tf = Counter(dt)
            dl = len(dt)
            s = 0.0
            for t in set(toks):
                if t not in tf:
                    continue
                idf = math.log(1 + (N - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * (tf[t] * (k1 + 1)) / (tf[t] + k1 * (1 - b + b * dl / avgdl))
            if self.strategy == "v3":
                # v3 新增：section 标题与问题 token 的匹配加权
                st = set(tokenize(ch["section"]))
                s += 1.5 * len(st & set(toks))
            if s > 0:
                scores[ch["chunk_id"]] = s
        return scores

    def retrieve(self, query, user_role="人力资源", top_k=3):
        cands = self._fts_candidates(query)
        scores = self._bm25(query, cands)
        results = []
        for cid, sc in sorted(scores.items(), key=lambda x: -x[1])[:top_k]:
            ch = next(x for x in self.chunks if x["chunk_id"] == cid)
            if not self._allowed(ch, user_role):
                continue
            results.append({
                "chunk_id": cid, "doc_id": ch["doc_id"], "title": ch["title"],
                "section": ch["section"], "version": ch["version"], "level": ch["level"],
                "text": ch["text"], "score": round(sc, 3)
            })
        return results

    def answer(self, query, user_role="人力资源"):
        t0 = time.time()
        # 拒答/转人工规则（关键词 + 权限）
        if re.search(r"营收|个人手机号|工资具体|未公开|帮我直接改|是不是错了", query):
            return self._respond("reject", query, "命中敏感/越权/无依据规则", [], t0)
        if re.search(r"投诉|冲突|异议|举报|不公|帮我处理", query):
            return self._respond("escalate", query, "命中需人工判断规则", [], t0)
        hits = self.retrieve(query, user_role)
        if not hits:
            return self._respond("reject", query, "无有效命中或权限过滤后无结果", [], t0)
        top = hits[0]["score"]
        threshold = 2.5 if self.strategy == "v3" else (1.0 if self.strategy == "v2" else 0.5)
        if top < threshold:
            return self._respond("reject", query, f"最高相关分 {top} 低于阈值 {threshold}", hits, t0)
        # 生成：抽取命中句
        answer = self._extract(query, hits[0]["text"])
        citations = [{"doc_id": h["doc_id"], "title": h["title"], "section": h["section"],
                      "version": h["version"], "chunk_id": h["chunk_id"], "score": h["score"]} for h in hits]
        return self._respond("answer", query, answer, citations, t0, hits)

    def _extract(self, query, text):
        sents = re.split(r"[。；]", text)
        toks = set(tokenize(query))
        best = max(sents, key=lambda s: len(toks & set(tokenize(s)))) if sents else text
        return best.strip() + "。"

    def _respond(self, status, query, detail, citations, t0, hits=None):
        if status == "reject":
            answer = "抱歉，当前知识库中没有可依据的内容回答该问题，或您没有查看相关资料的权限。"
        elif status == "escalate":
            answer = "该问题涉及敏感判断或需要人工核实，已为您转接人工客服，请稍候。"
        else:
            answer = detail
        return {
            "status": status, "question": query, "answer": answer,
            "detail": detail if status != "answer" else "基于检索命中生成",
            "citations": citations, "retrieved": hits or [],
            "latency_ms": round((time.time() - t0) * 1000, 1),
            "strategy": self.strategy
        }


if __name__ == "__main__":
    eng = RAGEngine(strategy="v3")
    for q in ["标准工作时间是几点到几点？", "5000元以下谁审批？", "公司今年的整体营收是多少？", "我想投诉绩效评级不公，帮我处理"]:
        r = eng.answer(q, user_role="人力资源")
        print(f"\nQ: {q}\n状态: {r['status']}  耗时: {r['latency_ms']}ms")
        print(f"A: {r['answer']}")
        for c in r["citations"][:2]:
            print(f"   引用: {c['doc_id']} / {c['section']} / {c['version']}")
