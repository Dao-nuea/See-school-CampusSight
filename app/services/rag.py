"""Lightweight RAG: chunk storage + SQLite FTS5 trigram retrieval."""
from __future__ import annotations

import re

from sqlalchemy import or_, text
from sqlmodel import Session, select

from app.models import FaqChunk

# Phrases that commonly appear in natural-language campus questions.
_STOPWORDS = [
    "在哪里", "在哪儿", "怎么走", "怎么去", "怎么", "如何", "什么", "哪些", "哪个",
    "哪里", "在哪", "怎样", "是否", "可以", "能否", "有没有", "请问", "一下",
    "我想", "我要", "需要", "校园", "学校", "的", "了", "吗", "呢", "啊", "吧",
    "我", "你", "请",
]
_STOPWORDS = sorted(_STOPWORDS, key=len, reverse=True)


def _query_terms(query: str) -> list[str]:
    cleaned = query.strip()
    for word in _STOPWORDS:
        cleaned = cleaned.replace(word, " ")
    terms = re.findall(r"[\u4e00-\u9fffA-Za-z0-9]{2,}", cleaned)
    # Deduplicate while preserving order and keep the query small.
    result: list[str] = []
    for term in terms:
        if term not in result:
            result.append(term)
    return result[:6]


def _fts_terms(terms: list[str]) -> list[str]:
    """Create safe trigram-friendly terms; FTS5 trigram needs >= 3 chars."""
    output: list[str] = []
    for term in terms:
        if len(term) >= 3:
            candidates = [term]
            if len(term) > 4:
                candidates.extend(term[i:i + 3] for i in range(len(term) - 2))
            for c in candidates:
                if c not in output:
                    output.append(c)
    return output[:24]


def rebuild_fts(db: Session) -> None:
    """Rebuild the standalone FTS5 table from faq_chunk rows."""
    db.execute(text("DELETE FROM faq_fts"))
    chunks = db.exec(select(FaqChunk)).all()
    for chunk in chunks:
        db.execute(
            text("INSERT INTO faq_fts(rowid, title, content) VALUES (:id, :title, :content)"),
            {"id": chunk.id, "title": chunk.title, "content": chunk.content},
        )
    db.commit()


def search_knowledge(db: Session, query: str, k: int = 3) -> list[dict]:
    """Search the local FAQ chunks by FTS5, then LIKE fallback. Empty list if no hit."""
    terms = _query_terms(query)
    if not terms:
        return []

    found: list[FaqChunk] = []
    fts_tokens = _fts_terms(terms)
    if fts_tokens:
        match_query = " OR ".join(f'"{t}"' for t in fts_tokens)
        try:
            rows = db.execute(
                text(
                    "SELECT rowid FROM faq_fts "
                    "WHERE faq_fts MATCH :q ORDER BY bm25(faq_fts) LIMIT :k"
                ),
                {"q": match_query, "k": k},
            ).all()
            ids = [row[0] for row in rows]
            if ids:
                by_id = {chunk.id: chunk for chunk in db.exec(select(FaqChunk)).all()}
                found = [by_id[i] for i in ids if i in by_id]
        except Exception:
            # FTS5 trigram may be unavailable or the query syntax may fail on
            # an unusual user input; fall back to a simple LIKE search instead.
            db.rollback()

    if not found:
        conditions = []
        for term in terms:
            conditions.append(FaqChunk.title.contains(term))
            conditions.append(FaqChunk.content.contains(term))
        if conditions:
            statement = select(FaqChunk).where(or_(*conditions)).limit(k)
            found = list(db.exec(statement).all())

    return [
        {"id": chunk.id, "title": chunk.title, "source": chunk.source, "content": chunk.content}
        for chunk in found
    ]
