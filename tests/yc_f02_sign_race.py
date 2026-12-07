"""yarncone-02 · 争用失败测：两名开单员并发盖同一批出库签，不许双双成功。

失败口径（当前实现的红）：
  同批两个并发盖签请求都返回成功，outbound_slips 长出两条正式签，
  等于一批纱被放行两次。硬闸后必须恰好一人成功、另一人被业务规则拒绝，
  正式签表对该批只增一条。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from backend.db import session, utc_now
from backend.main import app


def _login(client: TestClient) -> None:
    r = client.post("/api/auth/login", json={"username": "yarn01", "password": "yarn01"})
    assert r.status_code == 200


def _make_lot(code: str) -> int:
    with session() as conn:
        conn.execute(
            "INSERT INTO yarn_lots(lot_code,color_name,fiber_blend,target_twist_cpm,moisture_pct,"
            "colorfast_pending,archived,sale_grade,dye_case_closed,status,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (code, "试色", "棉100", 800.0, 6.0, 1, 0, "mass", 1, "finished", utc_now()),
        )
        row = conn.execute("SELECT id FROM yarn_lots WHERE lot_code=?", (code,)).fetchone()
        lot_id = int(row["id"])
        # 本批布条先回齐，排除色牢闸门，纯粹暴露并发盖签争用。
        conn.execute(
            "INSERT INTO colorfast_samples(lot_id,strip_lot_code,returned_by,returned_at) "
            "VALUES(?,?,?,?)",
            (lot_id, code, "回样员戊", utc_now()),
        )
        conn.execute("UPDATE yarn_lots SET colorfast_pending=0 WHERE id=?", (lot_id,))
        return lot_id


def _cleanup(lot_id: int) -> None:
    with session() as conn:
        conn.execute("DELETE FROM outbound_slips WHERE lot_id=?", (lot_id,))
        conn.execute("DELETE FROM colorfast_samples WHERE lot_id=?", (lot_id,))
        conn.execute("DELETE FROM yarn_lots WHERE id=?", (lot_id,))


def test_two_clerks_concurrent_sign_only_one_wins():
    lot_id = _make_lot("YC-F02-RACE")
    try:
        results: list[tuple[int, bool]] = []

        def clerk(idx: int) -> tuple[int, int, str]:
            client = TestClient(app)
            _login(client)
            r = client.post("/api/outbound/sign", json={"lot_id": lot_id})
            return idx, r.status_code, r.text

        with ThreadPoolExecutor(max_workers=2) as pool:
            outs = list(pool.map(clerk, [1, 2]))

        statuses = sorted(s for _, s, _ in outs)
        successes = [s for s in statuses if s == 200]
        rejected = [s for s in statuses if s >= 400]
        assert len(successes) == 1, f"并发盖签必须只成功一次，实际成功 {len(successes)} 次：{outs}"
        assert len(rejected) == 1, f"另一请求必须被拒，实际：{outs}"

        with session() as conn:
            rows = conn.execute(
                "SELECT COUNT(*) AS c FROM outbound_slips WHERE lot_id=?", (lot_id,)
            ).fetchone()
            shipped = conn.execute(
                "SELECT status FROM yarn_lots WHERE id=?", (lot_id,)
            ).fetchone()
        assert int(rows["c"]) == 1, "一批纱只能有一条正式出库签"
        assert shipped["status"] == "shipped"
    finally:
        _cleanup(lot_id)
