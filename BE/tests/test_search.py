import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app import create_app
from app.db import connect, upsert_blog
from app.security import hash_password, verify_password
from tests.helpers import create_test_database, insert_articles


def article(blog_id, key, title, summary="", content="", published="2026-10-01"):
    return {
        "blog_id": blog_id,
        "entry_key": key,
        "title": title,
        "url": f"https://example.com/{key}",
        "summary": summary,
        "content": content,
        "published_at": f"{published}T00:00:00+00:00",
        "fetched_at": "2026-10-06T00:00:00+00:00",
    }


class ArticleSearchTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database_url = create_test_database(self)
        self.app = create_app({
            "TESTING": True,
            "APP_ENV": "testing",
            "DATABASE_URL": self.database_url,
            "ADMIN_API_KEY": "test-admin-key",
        })
        self.client = TestClient(self.app)
        self.kakao = upsert_blog(self.database_url, {
            "name": "Kakao Tech", "company": "카카오",
            "feed_url": "https://kakao.example/feed", "site_url": "https://kakao.example",
        })
        self.naver = upsert_blog(self.database_url, {
            "name": "NAVER D2", "company": "네이버",
            "feed_url": "https://naver.example/feed", "site_url": "https://naver.example",
        })
        insert_articles(self.database_url, [
            article(self.kakao, "k1", "쿠버네티스 운영 가이드", "클러스터 모니터링", published="2026-10-03"),
            article(self.kakao, "k2", "Kafka 이벤트 처리", "쿠버네티스 위에서 Kafka 운영", published="2026-10-04"),
            article(self.naver, "n1", "검색 엔진 개선기", "형태소 분석과 색인", published="2026-10-02"),
            article(self.naver, "n2", "100% 할인_이벤트 회고", "마케팅 시스템", published="2026-10-01"),
        ])

    def tearDown(self):
        self.temp.cleanup()

    def search(self, query):
        response = self.client.get(f"/api/articles?{query}")
        self.assertEqual(response.status_code, 200, response.text)
        return [item["title"] for item in response.json()["articles"]]

    def test_korean_substring_uses_full_text_index(self):
        self.assertEqual(
            sorted(self.search("q=쿠버네티스")),
            ["Kafka 이벤트 처리", "쿠버네티스 운영 가이드"],
        )
        self.assertEqual(self.search("q=버네티"), self.search("q=쿠버네티스"))

    def test_multiple_terms_must_all_match(self):
        self.assertEqual(self.search("q=쿠버네티스 Kafka"), ["Kafka 이벤트 처리"])
        self.assertEqual(self.search("q=쿠버네티스 없는단어"), [])

    def test_short_terms_fall_back_to_like(self):
        self.assertEqual(self.search("q=검색"), ["검색 엔진 개선기"])
        self.assertEqual(self.search("q=색인 검색"), ["검색 엔진 개선기"])

    def test_search_is_case_insensitive(self):
        self.assertEqual(self.search("q=kafka"), ["Kafka 이벤트 처리"])

    def test_like_wildcards_are_literal(self):
        self.assertEqual(self.search("q=%25"), ["100% 할인_이벤트 회고"])
        self.assertEqual(self.search("q=_"), ["100% 할인_이벤트 회고"])

    def test_fts_syntax_is_treated_as_text(self):
        for query in ('q="', "q=AND", "q=a*b", "q=NOT OR", "q=-(x)"):
            with self.subTest(query=query):
                self.client.get(f"/api/articles?{query}").raise_for_status()

    def test_relevance_sort_prefers_title_match(self):
        self.assertEqual(
            self.search("q=쿠버네티스&sort=relevance")[0], "쿠버네티스 운영 가이드"
        )
        self.assertEqual(self.search("q=쿠버네티스")[0], "Kafka 이벤트 처리")
        self.assertEqual(self.client.get("/api/articles?sort=random").status_code, 400)

    def test_filters_by_company(self):
        self.assertEqual(
            sorted(self.search("company=네이버")),
            ["100% 할인_이벤트 회고", "검색 엔진 개선기"],
        )

    def test_index_follows_updates_and_deletes(self):
        with connect(self.database_url) as db:
            db.execute(
                "UPDATE articles SET title = %s, summary = %s WHERE entry_key = 'k1'",
                ("서비스 메시 도입기", "Istio 적용"),
            )
        self.assertEqual(self.search("q=서비스 메시"), ["서비스 메시 도입기"])
        self.assertEqual(self.search("q=쿠버네티스"), ["Kafka 이벤트 처리"])
        with connect(self.database_url) as db:
            db.execute("DELETE FROM articles WHERE entry_key = 'k2'")
        self.assertEqual(self.search("q=Kafka"), [])

    def test_inactive_blog_is_excluded(self):
        with connect(self.database_url) as db:
            db.execute("UPDATE blogs SET active = 0 WHERE id = %s", (self.naver,))
        self.assertEqual(self.search("q=검색"), [])

    def test_validation_errors_are_readable(self):
        response = self.client.get("/api/articles?limit=0")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {"ok": False, "error": "limit은 1~100, offset은 0 이상의 정수여야 합니다."},
        )


class PasswordHashTest(unittest.TestCase):
    def test_hash_round_trip_and_rejects_garbage(self):
        stored = hash_password("비밀번호123")
        self.assertTrue(stored.startswith("scrypt:32768:8:1$"))
        self.assertTrue(verify_password(stored, "비밀번호123"))
        self.assertFalse(verify_password(stored, "wrong"))
        self.assertFalse(verify_password("not-a-hash", "wrong"))


class ApiDocsTest(unittest.TestCase):
    def test_swagger_ui_and_security_schemes(self):
        with tempfile.TemporaryDirectory() as temp:
            client = TestClient(create_app({
                "TESTING": True, "DATABASE_URL": create_test_database(self),
            }))
            self.assertEqual(client.get("/api/docs").status_code, 200)
            spec = client.get("/api/openapi.json").json()
            self.assertIn("HTTPBearer", spec["components"]["securitySchemes"])
            self.assertIn("APIKeyHeader", spec["components"]["securitySchemes"])
            client.close()

    def test_spec_matches_real_error_and_response_shapes(self):
        with tempfile.TemporaryDirectory() as temp:
            client = TestClient(create_app({
                "TESTING": True, "DATABASE_URL": create_test_database(self),
            }))
            spec = client.get("/api/openapi.json").json()
            client.close()
        paths = spec["paths"]
        self.assertNotIn('"422"', str(spec).replace("'", '"'))
        self.assertNotIn("HTTPValidationError", spec["components"]["schemas"])
        self.assertIn("400", paths["/api/articles"]["get"]["responses"])
        self.assertIn("401", paths["/api/auth/me"]["get"]["responses"])
        self.assertIn("401", paths["/api/admin/blogs"]["get"]["responses"])
        for path, method in [
            ("/api/auth/login", "post"), ("/api/auth/me", "get"),
            ("/api/subscriptions", "get"), ("/api/subscriptions", "post"),
            ("/api/health", "get"),
        ]:
            with self.subTest(path=path, method=method):
                ok = next(v for k, v in paths[path][method]["responses"].items() if k.startswith("2"))
                self.assertIn("$ref", str(ok["content"]["application/json"]["schema"]))


if __name__ == "__main__":
    unittest.main()
