"""게시글 검색.

- 검색어는 공백으로 나눠 모든 단어가 포함된 글만 찾는다(AND).
- 단어마다 제목·요약·본문·작성자에서 대소문자 구분 없이(ILIKE) 찾는다.
  pg_trgm 색인이 3글자 이상 단어의 부분 검색을 빠르게 해 준다. 1~2글자 단어도
  같은 조건으로 찾으므로 결과에서 빠지지 않는다.
- sort=relevance면 관련도 점수순, 기본값 latest면 게시일 최신순으로 정렬한다.
  관련도는 단어가 들어 있는 곳의 가중치 합이다(제목 10, 요약 3, 작성자 2, 본문 1).
"""
from __future__ import annotations

from dataclasses import dataclass

from .db import connect

SORTS = ("latest", "relevance")
MAX_TERMS = 10
FIELD_WEIGHTS = (("title", 10), ("summary", 3), ("author", 2), ("content", 1))
LIST_COLUMNS = """
    a.id, a.blog_id, a.entry_key, a.title, a.url, a.author,
    a.summary, a.published_at, a.feed_updated_at, a.fetched_at,
    b.name AS blog_name, b.company
"""


@dataclass
class ArticleQuery:
    q: str = ""
    blog_id: int | None = None
    company: str = ""
    date_from: str = ""
    date_to: str = ""
    sort: str = "latest"
    limit: int = 20
    offset: int = 0


def split_terms(query: str) -> list[str]:
    seen: list[str] = []
    for term in query.split():
        if term.casefold() not in (existing.casefold() for existing in seen):
            seen.append(term)
    return seen[:MAX_TERMS]


def _like_pattern(term: str) -> str:
    # %, _ 를 일반 글자로 찾도록 이스케이프한다(PostgreSQL LIKE의 기본 이스케이프 문자는 \).
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def search_articles(database_url: str, query: ArticleQuery) -> tuple[int, list[dict]]:
    terms = split_terms(query.q)
    patterns = [_like_pattern(term) for term in terms]

    clauses = ["b.active = 1"]
    values: list[object] = []

    for pattern in patterns:
        clauses.append(
            "(" + " OR ".join(f"a.{field} ILIKE %s" for field, _ in FIELD_WEIGHTS) + ")"
        )
        values.extend([pattern] * len(FIELD_WEIGHTS))
    if query.blog_id is not None:
        clauses.append("a.blog_id = %s")
        values.append(query.blog_id)
    if query.company:
        clauses.append("b.company = %s")
        values.append(query.company)
    if query.date_from:
        clauses.append("substr(a.published_at, 1, 10) >= %s")
        values.append(query.date_from)
    if query.date_to:
        clauses.append("substr(a.published_at, 1, 10) <= %s")
        values.append(query.date_to)

    latest = "COALESCE(a.published_at, a.fetched_at) DESC, a.id DESC"
    order, order_values = latest, []
    if query.sort == "relevance" and patterns:
        score = " + ".join(
            f"(CASE WHEN a.{field} ILIKE %s THEN {weight} ELSE 0 END)"
            for _ in patterns
            for field, weight in FIELD_WEIGHTS
        )
        order = f"({score}) DESC, {latest}"
        order_values = [pattern for pattern in patterns for _ in FIELD_WEIGHTS]
    source = f"articles a JOIN blogs b ON b.id = a.blog_id WHERE {' AND '.join(clauses)}"

    with connect(database_url) as db:
        total = db.execute(f"SELECT COUNT(*) AS n FROM {source}", values).fetchone()["n"]
        rows = db.execute(
            f"SELECT {LIST_COLUMNS} FROM {source} ORDER BY {order} LIMIT %s OFFSET %s",
            [*values, *order_values, query.limit, query.offset],
        ).fetchall()
    return total, [dict(row) for row in rows]
