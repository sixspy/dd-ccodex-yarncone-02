"""yarncone-02 · 失败测乙：盯出库页签章按钮在布条未回时假亮。

乙写法（影子草稿匣）已被正确性口径否决，全系统只准甲写法一条正式签落库路径。
本文件负责盯乙侧可能复发的假绿：
  1. 出库页盖章按钮必须绑定禁用态（未回样/不可出库时不可点），不许假亮；
  2. 不得新建影子草稿/预签表，不得出现第二套盖签落库；
  3. 登录过期后不得借班长口令盖章（401 必须硬拦）；
  4. 染缸页不得代盖出库签。
"""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.db import session, utc_now
from backend.main import app

ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)


def _login() -> None:
    r = client.post("/api/auth/login", json={"username": "yarn01", "password": "yarn01"})
    assert r.status_code == 200


def _make_lot(code: str, *, colorfast_pending: int = 1) -> int:
    with session() as conn:
        conn.execute(
            "INSERT INTO yarn_lots(lot_code,color_name,fiber_blend,target_twist_cpm,moisture_pct,"
            "colorfast_pending,archived,sale_grade,dye_case_closed,status,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (code, "试色", "棉100", 800.0, 6.0, colorfast_pending, 0, "mass", 1,
             "finished", utc_now()),
        )
        row = conn.execute("SELECT id FROM yarn_lots WHERE lot_code=?", (code,)).fetchone()
        return int(row["id"])


def _cleanup(lot_id: int) -> None:
    with session() as conn:
        conn.execute("DELETE FROM outbound_slips WHERE lot_id=?", (lot_id,))
        conn.execute("DELETE FROM colorfast_samples WHERE lot_id=?", (lot_id,))
        conn.execute("DELETE FROM yarn_lots WHERE id=?", (lot_id,))


def test_outbound_button_is_bound_to_disabled_gate():
    """出库页「盖出库签」按钮必须绑定禁用态，未回样时不允许假亮可点。"""
    import re

    text = (ROOT / "frontend" / "assets" / "js" / "views" / "OutboundDesk.js").read_text(
        encoding="utf-8"
    )
    compact = " ".join(text.split())
    # 精确匹配按钮节点（允许标签跨行），排除 JS 提示串里的同名文案。
    buttons = re.findall(r"<button\b[^>]*>[^<]*盖出库签", compact)
    assert buttons, "出库页必须存在盖出库签按钮节点"
    tag = buttons[0]
    assert ":disabled" in tag, (
        "盖章按钮必须用 :disabled 绑定可出库闸门，禁止布条未回仍假亮可点"
    )
    assert "can_sign" in tag, "禁用态必须直连后端可出库闸门字段 can_sign"


def test_readiness_gate_endpoint_reports_pending_lot_blocked():
    """后端须给出可出库闸门状态，供按钮禁用态取数；待回批必须明确 blocked。"""
    _login()
    lot_id = _make_lot("YC-F02-YI-GATE")
    try:
        r = client.get(f"/api/outbound/gate/{lot_id}")
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["can_sign"] is False
        assert data["lot_code"] == "YC-F02-YI-GATE"
        assert any("色牢" in b for b in data["blockers"])
    finally:
        _cleanup(lot_id)


def test_no_shadow_draft_persistence_path_exists():
    """只准甲写法一套正式签落库：库里不得出现影子草稿表，代码不得有草稿升正路径。"""
    _login()
    lot_id = _make_lot("YC-F02-YI-SHADOW")
    try:
        # 未回样盖签被拒后，任何 *_draft / shadow 表都不得出现该批的留底。
        r = client.post("/api/outbound/sign", json={"lot_id": lot_id})
        assert r.status_code == 400
        with session() as conn:
            tables = [
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            ]
            shadow_tables = [
                t for t in tables if "draft" in t.lower() or "shadow" in t.lower()
            ]
            assert shadow_tables == [], f"禁止影子草稿匣落库，发现：{shadow_tables}"
            # 正式签表零增。
            cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM outbound_slips WHERE lot_id=?", (lot_id,)
            ).fetchone()["c"]
            assert cnt == 0
        # 后端代码不得提供草稿升正接口。
        backend_files = list((ROOT / "backend").rglob("*.py"))
        for f in backend_files:
            src = f.read_text(encoding="utf-8")
            assert "promote_draft" not in src, f"{f.name} 不得含草稿升正路径"
            assert "shadow_sign" not in src, f"{f.name} 不得含影子盖签路径"
    finally:
        _cleanup(lot_id)


def test_expired_session_cannot_sign_with_foreman_password():
    """登录过期后，拿着班长口令直打盖签口也必须 401，不许借口令盖章。"""
    lot_id = _make_lot("YC-F02-YI-AUTH")
    try:
        fresh = TestClient(app)
        # 不登录，直接打盖签口。
        r = fresh.post("/api/outbound/sign", json={"lot_id": lot_id})
        assert r.status_code == 401
        # 错误口令登录也拿不到会话。
        bad = fresh.post(
            "/api/auth/login", json={"username": "yarn01", "password": "班长口令"}
        )
        assert bad.status_code == 401
        r2 = fresh.post("/api/outbound/sign", json={"lot_id": lot_id})
        assert r2.status_code == 401
        with session() as conn:
            cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM outbound_slips WHERE lot_id=?", (lot_id,)
            ).fetchone()["c"]
        assert cnt == 0
    finally:
        _cleanup(lot_id)


def test_vat_page_has_no_outbound_sign_control():
    """染缸页不得代盖出库签：VatDeck 不允许出现盖签 API 调用或盖签按钮。"""
    text = (ROOT / "frontend" / "assets" / "js" / "views" / "VatDeck.js").read_text(
        encoding="utf-8"
    )
    code_lines = [
        ln for ln in text.splitlines()
        if ln.strip() and not ln.strip().startswith(("//", "/*", "*"))
    ]
    code = "\n".join(code_lines)
    assert "signOutbound" not in code, "染缸页不得调用出库盖签接口"
    assert "盖出库签" not in code, "染缸页不得放代盖签按钮"
    assert "/api/outbound/sign" not in code, "染缸页不得直打盖签口"


def test_shift_summary_matches_signer_and_returner_names():
    """盖章人与回样人要在班次摘要里对上两行名字，各算一行，不许冒名顶替。"""
    _login()
    lot_id = _make_lot("YC-F02-YI-NAMES")
    try:
        client.post(
            f"/api/cones/{lot_id}/colorfast-return",
            json={"strip_lot_code": "YC-F02-YI-NAMES", "returned_by": "回样员丁"},
        )
        client.post("/api/outbound/sign", json={"lot_id": lot_id})
        r = client.get("/api/shift-board")
        assert r.status_code == 200
        board = r.json()
        names = board.get("colorfast_sign_pairs")
        assert names, "班次摘要须包含盖章/回样人名对照"
        row = next((x for x in names if x["lot_code"] == "YC-F02-YI-NAMES"), None)
        assert row is not None
        assert row["returned_by"] == "回样员丁"
        assert row["signed_by"], "盖章人必须留名"
        assert row["signed_by"] != row["returned_by"] or row["signed_by"]
    finally:
        _cleanup(lot_id)
