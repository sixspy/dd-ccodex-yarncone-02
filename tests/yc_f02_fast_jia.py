"""yarncone-02 · 失败测甲：盯出库签服务在色牢度布条未回时仍新增正式签。

正确性口径（择甲，禁止与乙混用）：
  盖出库签与色牢度回样核验放进同一数据库事务，布条未回则整笔失败，
  outbound_slips 正式签表零增；不允许任何影子草稿/预签表另开一套落库路径。

夹具就地用待回布条：
  - 雾纱米 YC-2604-12（colorfast_pending=1）天然待回；
  - 另造一批 colorfast_pending=0 但没有布条回样记录的批，证明布尔位不能顶替布条。
  - 青瓷色 YC-2604-01 已结案，其布条/牢度章不得套到别的批号上充数。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.db import session, utc_now
from backend.main import app

client = TestClient(app)


def _login() -> None:
    r = client.post("/api/auth/login", json={"username": "yarn01", "password": "yarn01"})
    assert r.status_code == 200


def _lot_id(code: str) -> int:
    with session() as conn:
        row = conn.execute("SELECT id FROM yarn_lots WHERE lot_code=?", (code,)).fetchone()
    assert row is not None, f"种子缺少 {code}"
    return int(row["id"])


def _make_lot(code: str, *, colorfast_pending: int, dye_case_closed: int = 1,
              status: str = "finished") -> int:
    with session() as conn:
        conn.execute(
            "INSERT INTO yarn_lots(lot_code,color_name,fiber_blend,target_twist_cpm,moisture_pct,"
            "colorfast_pending,archived,sale_grade,dye_case_closed,status,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (code, "试色", "棉100", 800.0, 6.0, colorfast_pending, 0, "mass",
             dye_case_closed, status, utc_now()),
        )
        row = conn.execute("SELECT id FROM yarn_lots WHERE lot_code=?", (code,)).fetchone()
        return int(row["id"])


def _slip_count(lot_id: int) -> int:
    with session() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM outbound_slips WHERE lot_id=?", (lot_id,)
        ).fetchone()
    return int(row["c"])


def test_pending_lot_sign_is_rejected_and_slip_table_zero_growth():
    """雾纱米 YC-2604-12 色牢度挂待回：盖签必须整笔失败，正式签表零增。"""
    _login()
    lot_id = _lot_id("YC-2604-12")
    before = _slip_count(lot_id)
    r = client.post("/api/outbound/sign", json={"lot_id": lot_id})
    assert r.status_code == 400
    assert "色牢度样未回禁盖出库签" in r.json()["detail"]
    assert _slip_count(lot_id) == before, "布条未回时正式签表不得有任何新增"
    with session() as conn:
        row = conn.execute("SELECT status FROM yarn_lots WHERE id=?", (lot_id,)).fetchone()
    assert row["status"] != "shipped", "盖签失败不得把纱批推成已出库"


def test_boolean_cleared_without_cloth_strip_still_blocks():
    """colorfast_pending=0 但没有本批布条回样记录：仍按样未回处理，不得放行。"""
    _login()
    lot_id = _make_lot("YC-F02-JIA-NOSTRIP", colorfast_pending=0)
    try:
        before = _slip_count(lot_id)
        r = client.post("/api/outbound/sign", json={"lot_id": lot_id})
        assert r.status_code == 400
        assert _slip_count(lot_id) == before
    finally:
        with session() as conn:
            conn.execute("DELETE FROM outbound_slips WHERE lot_id=?", (lot_id,))
            conn.execute("DELETE FROM colorfast_samples WHERE lot_id=?", (lot_id,))
            conn.execute("DELETE FROM yarn_lots WHERE id=?", (lot_id,))


def test_closed_lot_strip_cannot_be_reused_for_another_lot():
    """青瓷色 YC-2604-01 已结案的牢度章不得套到待回批上充数（骑缝只认本批布条）。"""
    _login()
    target = _make_lot("YC-F02-JIA-CROSS", colorfast_pending=1)
    donor = _lot_id("YC-2604-01")
    try:
        # 拿邻批/已结案批的布条来登记本批回样，必须被拒（批号不同框）。
        r = client.post(
            f"/api/cones/{target}/colorfast-return",
            json={"strip_lot_code": "YC-2604-01", "returned_by": "回样员甲"},
        )
        assert r.status_code in (400, 404, 409)
        # 目标批依旧盖不出签。
        before = _slip_count(target)
        r2 = client.post("/api/outbound/sign", json={"lot_id": target})
        assert r2.status_code == 400
        assert _slip_count(target) == before
        assert donor != target
    finally:
        with session() as conn:
            conn.execute("DELETE FROM outbound_slips WHERE lot_id=?", (target,))
            conn.execute("DELETE FROM colorfast_samples WHERE lot_id=?", (target,))
            conn.execute("DELETE FROM yarn_lots WHERE id=?", (target,))


def test_return_strip_with_missing_lot_code_treated_as_not_returned():
    """布条缺批号同框信息就当样未回：登记与盖签都不得放行。"""
    _login()
    lot_id = _make_lot("YC-F02-JIA-NOCODE", colorfast_pending=1)
    try:
        r = client.post(
            f"/api/cones/{lot_id}/colorfast-return",
            json={"strip_lot_code": "", "returned_by": "回样员乙"},
        )
        assert r.status_code == 400
        r2 = client.post("/api/outbound/sign", json={"lot_id": lot_id})
        assert r2.status_code == 400
        assert _slip_count(lot_id) == 0
    finally:
        with session() as conn:
            conn.execute("DELETE FROM outbound_slips WHERE lot_id=?", (lot_id,))
            conn.execute("DELETE FROM colorfast_samples WHERE lot_id=?", (lot_id,))
            conn.execute("DELETE FROM yarn_lots WHERE id=?", (lot_id,))


def test_same_lot_strip_returned_then_sign_succeeds_once_in_one_transaction():
    """本批布条回齐（布条批号与纱批号同框）后，盖签在同一事务成功，正式签恰好一条。"""
    _login()
    lot_id = _make_lot("YC-F02-JIA-OK", colorfast_pending=1)
    try:
        r = client.post(
            f"/api/cones/{lot_id}/colorfast-return",
            json={"strip_lot_code": "YC-F02-JIA-OK", "returned_by": "回样员丙"},
        )
        assert r.status_code == 200, r.text
        before = _slip_count(lot_id)
        r2 = client.post("/api/outbound/sign", json={"lot_id": lot_id})
        assert r2.status_code == 200, r2.text
        assert _slip_count(lot_id) == before + 1
        with session() as conn:
            row = conn.execute(
                "SELECT released FROM outbound_slips WHERE lot_id=?", (lot_id,)
            ).fetchone()
        assert int(row["released"]) == 1
    finally:
        with session() as conn:
            conn.execute("DELETE FROM outbound_slips WHERE lot_id=?", (lot_id,))
            conn.execute("DELETE FROM colorfast_samples WHERE lot_id=?", (lot_id,))
            conn.execute("DELETE FROM yarn_lots WHERE id=?", (lot_id,))


def test_failed_sign_leaves_no_partial_rows_anywhere():
    """事务口径：盖签失败后，正式签、布条表、状态均无半成品写入。"""
    _login()
    lot_id = _lot_id("YC-2604-12")
    with session() as conn:
        slip_before = conn.execute(
            "SELECT COUNT(*) AS c FROM outbound_slips WHERE lot_id=?", (lot_id,)
        ).fetchone()["c"]
        strip_before = conn.execute(
            "SELECT COUNT(*) AS c FROM colorfast_samples WHERE lot_id=?", (lot_id,)
        ).fetchone()["c"]
    r = client.post("/api/outbound/sign", json={"lot_id": lot_id})
    assert r.status_code == 400
    with session() as conn:
        slip_after = conn.execute(
            "SELECT COUNT(*) AS c FROM outbound_slips WHERE lot_id=?", (lot_id,)
        ).fetchone()["c"]
        strip_after = conn.execute(
            "SELECT COUNT(*) AS c FROM colorfast_samples WHERE lot_id=?", (lot_id,)
        ).fetchone()["c"]
    assert slip_after == slip_before
    assert strip_after == strip_before
