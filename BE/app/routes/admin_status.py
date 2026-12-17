from fastapi import APIRouter

from ..db import connect
from ..deps import AdminOnly, DatabaseUrl

router = APIRouter(tags=["admin"], dependencies=[AdminOnly])


@router.get("/api/admin/status", summary="DB·수집 운영 상태")
def admin_status(database_url: DatabaseUrl):
    with connect(database_url) as db:
        counts = {
            table: db.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
            for table in ("blogs", "articles", "users", "subscriptions")
        }
        sync = db.execute(
            """
            SELECT MAX(last_checked_at) AS last_checked_at,
                   MAX(last_success_at) AS last_success_at,
                   SUM(CASE WHEN last_error IS NOT NULL THEN 1 ELSE 0 END) AS failed_blogs
            FROM blogs
            """
        ).fetchone()
        size = db.execute("SELECT pg_database_size(current_database()) AS n").fetchone()["n"]
    return {
        "status": "ok",
        "database_size_bytes": size,
        "counts": counts,
        "sync": dict(sync),
    }
