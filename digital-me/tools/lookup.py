"""Answer one question from Wiki pages and source excerpts in a single read-only call."""
from concurrent.futures import ThreadPoolExecutor
import math
import re

PAGES, DOCS, CITED, PAGE_CHARS, DOC_CHARS = 2, 4, 4, 5000, 3500


def terms(text):
    text = text.lower()
    words = set(re.findall(r"[a-z0-9_][a-z0-9_.-]*[a-z0-9]", text))
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        words.update(run[i:i + 2] for i in range(len(run) - 1))
    return words


def rank_pages(query, catalog, hits):
    """Native Wiki search only matches literal strings, so rank by terms and cited sources."""
    texts = {s: " ".join((p["title"], p.get("summary") or "", p.get("content") or "")).lower()
             for s, p in catalog.items() if p["page_type"] != "index"}
    score = dict.fromkeys(texts, 0.0)
    for term in terms(query):
        found = [s for s, t in texts.items() if term in t]
        for slug in found:
            count = texts[slug].count(term)
            score[slug] += math.log(1 + len(texts) / len(found)) * count / (count + 1.5)
    top = max(score.values(), default=0) or 1
    cited = {}
    for hit in hits:
        cited[hit["knowledge_id"]] = max(cited.get(hit["knowledge_id"], 0), hit["score"])
    for slug, text in texts.items():
        linked = [v for doc, v in cited.items() if doc in text]
        score[slug] = score[slug] / top + 0.6 * max(linked, default=0)
    return sorted((s for s in score if score[s] > 0.3), key=score.get, reverse=True)


def mask(text):
    """Imported notes may hold credentials; never print them."""
    text = re.sub(r"([\w.+-]+@[\w-]+\.\w[\w.]*)([ \t]+)\S+", r"\1\2<已遮盖>", text)
    return re.sub(r"(?i)((?:app_?(?:id|key)|access_?key|secret|passw(?:or)?d|token|密码|口令|密钥)[\"'`]?[ \t]*[:=：][ \t]*)"
                  r"[^\s，。；、]{6,}", r"\1<已遮盖>", text)


def current(docs):
    """Finished documents, without uploads that were replaced by an editable copy."""
    name = lambda d: (d.get("folder_path") or "", (d.get("title") or d["file_name"]).removesuffix(".md"))
    edited = {name(d) for d in docs if d["type"] == "manual" and d["parse_status"] == "completed"}
    return [d for d in docs if d["parse_status"] == "completed" and not (d["type"] == "file" and name(d) in edited)]


def join(chunks):
    """Rebuild text from ordered chunks, dropping overlaps and marking gaps."""
    text, end, last = "", None, None
    for chunk in chunks:
        body, start = chunk["content"], chunk.get("start_at")
        if last is not None and chunk["chunk_index"] != last + 1:
            text += "\n[...]\n"
        elif end is not None and start is not None and start < end:
            overlap = end - start
            if text.endswith(body[:overlap]):
                body = body[overlap:]
        text += body if text.endswith("\n") or not text else "\n" + body
        end, last = chunk.get("end_at"), chunk["chunk_index"]
    return text.strip()


def ordered(chunks):
    return sorted((c for c in chunks if c.get("chunk_type", "text") == "text"), key=lambda c: c["chunk_index"])


def grep(words, cli, kb, web, pages, limit=200):
    """Literal, case-insensitive search over every source and Wiki page, so a full list can be verified."""
    words = [w.lower() for w in words if w.strip()]
    if not words:
        raise SystemExit("请给出至少一个关键词")
    with ThreadPoolExecutor(8) as pool:
        listing = pool.submit(pages)
        docs = cli("doc", "list", "--kb", kb, "--all-pages", "--limit", "10000")
        ready = current(docs)
        bodies = list(pool.map(lambda d: cli("chunk", "list", "--doc", d["id"], "--all-pages", "--limit", "10000"), ready))
        catalog = {s: p for s, p in listing.result().items() if p["page_type"] != "index"}
    texts = [("原文", d.get("title") or d["file_name"], f"{web}?knowledge_id={d['id']}", ordered(c)) for d, c in zip(ready, bodies)]
    texts += [("Wiki", p["title"], f"{web}?tab=wiki&slug={s}", [dict(content=p.get("content") or "", chunk_index=0)])
              for s, p in catalog.items()]
    groups, total = [], 0
    for kind, title, link, chunks in texts:
        # Search joined text and single chunks: joining may split a phrase, chunk edges may too.
        lines = dict.fromkeys(line.strip() for part in (join(chunks), *(c["content"] for c in chunks))
                              for line in part.splitlines() if any(w in line.lower() for w in words))
        if lines:
            head = next((l.lstrip("# ").strip() for l in join(chunks).splitlines() if l.startswith("# ")), "")
            groups.append((kind, title + (f" ({head})" if head and head not in title else ""), link, list(lines)))
            total += len(lines)
    skipped = sum(d["parse_status"] != "completed" for d in docs)
    out = [f"# 关键词 (任一命中): {' | '.join(words)}",
           f"已逐字查完全部 {len(ready)} 份原文和 {len(catalog)} 个 Wiki 页面, 命中 {len(groups)} 处文档, {total} 行."
           + (f" 另有 {skipped} 份原文未解析完成, 没有查到." if skipped else "")]
    shown = 0
    for kind, title, link, lines in sorted(groups, key=lambda g: g[0], reverse=True):
        room = max(0, limit - shown)
        out.append(f"\n## {kind}: {title}, {len(lines)} 行\n{link}")
        out += ["- " + (l if len(l) <= 300 else l[:300] + "...") for l in lines[:room]]
        shown += min(room, len(lines))
    if total > shown:
        out.append(f"\n[行数过多, 只显示前 {shown} 行. 上面的文档清单是完整的, 可换更具体的关键词]")
    return mask("\n".join(out))


def excerpt(chunks, wanted):
    """Whole document when short, otherwise the matching chunks with their neighbours."""
    chunks = ordered(chunks)
    if sum(len(c["content"]) for c in chunks) > DOC_CHARS:
        keep, size = set(), 0
        for index in wanted:
            for near in (index, index + 1, index - 1):
                piece = next((c for c in chunks if c["chunk_index"] == near), None)
                if piece and near not in keep and size + len(piece["content"]) <= DOC_CHARS:
                    keep.add(near)
                    size += len(piece["content"])
        chunks = [c for c in chunks if c["chunk_index"] in keep]
    return join(chunks)


def evidence(query, chunks, limit=700):
    """The passage of a cited source that best matches the question."""
    wanted = terms(query)
    rare = {t: sum(t in c["content"].lower() for c in chunks) for t in wanted}
    best, value = None, 0
    for chunk in chunks:
        text = chunk["content"].lower()
        got = sum(1 / rare[t] for t in wanted if t in text)
        if got > value:
            best, value = chunk, got
    return best and best["content"].strip()[:limit]


def lookup(query, cli, kb, web, pages):
    with ThreadPoolExecutor(8) as pool:
        found = pool.submit(cli, "search", "chunks", query, "--kb", kb, "--limit", "24")
        listing = pool.submit(pages)
        known = {d["id"] for d in current(cli("doc", "list", "--kb", kb, "--all-pages", "--limit", "10000"))}
        hits = [h for h in found.result() or [] if h["knowledge_id"] in known][:12]
        catalog = listing.result()
        order = list(dict.fromkeys(h["knowledge_id"] for h in hits))[:DOCS]
        ranked = rank_pages(query, catalog, hits)
        # Sources behind the best page let the answer be checked without another call.
        cited = [d for d in dict.fromkeys(re.findall(r"\?knowledge_id=([0-9a-f-]{36})", catalog[ranked[0]]["content"]))
                 if d not in order] if ranked else []
        load = order + cited
        bodies = dict(zip(load, pool.map(lambda d: cli("chunk", "list", "--doc", d, "--limit", "1000"), load)))
    out = [f"# 查询: {query}", "以下已含最相关的 Wiki 页面和原文. 够用就直接回答, 不必再查. 原文是导入时的快照, 与 Wiki 冲突时说明日期."]
    for slug in ranked[:PAGES]:
        page = catalog[slug]
        body = page["content"].strip()
        if len(body) > PAGE_CHARS:
            body = body[:PAGE_CHARS] + f"\n[已截断, 全文用 read {slug}]"
        out.append(f"\n## Wiki: {page['title']} (更新于 {page['updated_at'][:10]})\n{web}?tab=wiki&slug={slug}\n\n{body}")
    if ranked[PAGES:PAGES + 3]:
        out.append("\n其他相关 Wiki 页面: " + "; ".join(f"{s} ({catalog[s]['title']})" for s in ranked[PAGES:PAGES + 3]))
    for doc in order:
        title = next(h["knowledge_title"] for h in hits if h["knowledge_id"] == doc)
        wanted = [h["chunk_index"] for h in hits if h["knowledge_id"] == doc]
        out.append(f"\n## 原文: {title}\n{web}?knowledge_id={doc}\n\n{excerpt(bodies[doc], wanted)}")
    proofs = []
    for doc in cited:
        text = evidence(query, bodies[doc])
        if text:
            title = re.search(r"\[([^\]]+)\]\([^)]*" + doc, catalog[ranked[0]]["content"])
            shared = len({t for t in terms(query) if t in text.lower()})
            proofs.append((shared, f"\n### {title[1] if title else doc}\n{web}?knowledge_id={doc}\n\n{text}"))
    if proofs:
        out.append(f"\n## \"{catalog[ranked[0]]['title']}\" 引用的原文片段")
        out += [text for _, text in sorted(proofs, key=lambda x: -x[0])[:CITED]]
    if len(out) == 2:
        out.append("\n没有找到相关内容.")
    return mask("\n".join(out))
