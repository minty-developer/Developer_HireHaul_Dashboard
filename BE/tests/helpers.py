"""테스트용 데이터 준비 함수.

- 테스트마다 PostgreSQL에 새 스키마를 만들고, 끝나면 지운다. 테스트끼리 데이터가 섞이지 않는다.
  접속할 DB는 `TEST_DATABASE_URL`(기본값: BE/compose.yaml의 로컬 PostgreSQL)이다.
- 실제 게시글 저장(수집·중복 처리)은 RSS 담당 코드의 몫이라, 테스트에서는
  articles 테이블에 바로 INSERT 한다.
"""
from __future__ import annotations

import os
import uuid

import psycopg
from psycopg.conninfo import make_conninfo

from app.config import LOCAL_DATABASE_URL
from app.db import close_pool, connect

BASE_URL = os.getenv("TEST_DATABASE_URL", LOCAL_DATABASE_URL)

ARTICLE_DEFAULTS = {
    "author": "",
    "summary": "",
    "content": "",
    "published_at": None,
    "feed_updated_at": None,
}


def create_test_database(test_case) -> str:
    """빈 스키마를 만들고 그 스키마만 쓰는 접속 주소를 돌려준다. 테스트가 끝나면 지운다."""
    schema = f"test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(BASE_URL, autocommit=True) as conn:
        # 확장은 DB 단위라 public에 한 번만 설치해 두고 모든 테스트 스키마가 같이 쓴다.
        conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        conn.execute(f'CREATE SCHEMA "{schema}"')
    url = make_conninfo(BASE_URL, options=f"-c search_path={schema},public")

    def drop() -> None:
        close_pool(url)
        with psycopg.connect(BASE_URL, autocommit=True) as conn:
            conn.execute(f'DROP SCHEMA "{schema}" CASCADE')

    test_case.addCleanup(drop)
    return url


def insert_articles(database_url: str, articles: list[dict]) -> None:
    rows = [{**ARTICLE_DEFAULTS, **article} for article in articles]
    with connect(database_url) as db, db.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO articles (
                blog_id, entry_key, title, url, author, summary, content,
                published_at, feed_updated_at, fetched_at
            ) VALUES (
                %(blog_id)s, %(entry_key)s, %(title)s, %(url)s, %(author)s, %(summary)s,
                %(content)s, %(published_at)s, %(feed_updated_at)s, %(fetched_at)s
            )
            """,
            rows,
        )
