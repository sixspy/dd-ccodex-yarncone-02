"""出库签盖章、捻度栏、放行闸门。"""
from __future__ import annotations

import secrets
import sqlite3
from typing import Any

from backend.cones.service import get_lot
from backend.db import row_to_dict, session, utc_now
from backend.outbound.colorfast import colorfast_returned, lot_lock
from backend.pending_cuts import colorfast_sample_blocks_outbound
from backend.pending_cuts import dye_open_blocks_outbound_release
from backend.pending_cuts import outbound_twist_prefill_before_print
from backend.pending_cuts import sample_yarn_marked_mass_sale


def list_slips(limit: int = 100) -> list[dict[str, Any]]:
    with session() as conn:
        rows = conn.execute(
            "SELECT * FROM outbound_slips ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [row_to_dict(r) for r in rows]  # type: ignore[misc]


def sign_outbound(
    lot_id: int,
    *,
    actor: str,
    twist_value: float | None = None,
    prefill_twist: bool = False,
) -> dict[str, Any]:
    lot = get_lot(lot_id)
    if not lot:
        raise ValueError("纱批不存在")
    if prefill_twist and twist_value is not None:
        outbound_twist_prefill_before_print.enforce({"lot_id": lot_id})
    # 甲写法：核验与落库同一事务、同一把按批锁；任一闸不过则整笔失败、正式签零增。
    with lot_lock(lot_id), session() as conn:
        # 锁内重读，避免检查与写入之间被并发请求钻空。
        row = conn.execute(
            "SELECT * FROM yarn_lots WHERE id=?", (lot_id,)
        ).fetchone()
        live = row_to_dict(row)
        assert live is not None
        # 色牢度布条必须真回（有本批批号同框的回样记录），布尔位不能顶替布条。
        if not colorfast_returned(lot_id):
            raise ValueError(colorfast_sample_blocks_outbound.RULE_LABEL)
        if live.get("sale_grade") == "sample":
            sample_yarn_marked_mass_sale.check({"lot_id": lot_id})
            raise ValueError(sample_yarn_marked_mass_sale.RULE_LABEL)
        if not live.get("dye_case_closed"):
            raise ValueError(dye_open_blocks_outbound_release.RULE_LABEL)
        dup = conn.execute(
            "SELECT id FROM outbound_slips WHERE lot_id=? AND released=1 LIMIT 1",
            (lot_id,),
        ).fetchone()
        if dup:
            raise ValueError("该批已盖出库签，禁止重复盖章放行")
        slip_code = f"OB-{live['lot_code']}-{secrets.token_hex(3).upper()}"
        try:
            conn.execute(
                "INSERT INTO outbound_slips(lot_id,slip_code,twist_printed,twist_value,"
                "dye_stamp_ok,cone_stamp_ok,signed_at,signed_by,released) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    lot_id,
                    slip_code,
                    1 if twist_value is not None else 0,
                    twist_value,
                    1,
                    1,
                    utc_now(),
                    actor,
                    1,
                ),
            )
            conn.execute(
                "UPDATE yarn_lots SET status=? WHERE id=?", ("shipped", lot_id)
            )
        except sqlite3.IntegrityError as exc:
            # 部分唯一索引兜底：并发下另一请求已签，本笔回滚，不放行第二次。
            raise ValueError("该批已盖出库签，禁止重复盖章放行") from exc
    return {"ok": True, "slip_code": slip_code, "actor": actor}


def print_twist_on_slip(slip_code: str, twist_value: float) -> dict[str, Any]:
    with session() as conn:
        row = conn.execute(
            "SELECT * FROM outbound_slips WHERE slip_code=?", (slip_code,)
        ).fetchone()
        if not row:
            raise ValueError("出库签不存在")
        if not row["twist_printed"]:
            conn.execute(
                "UPDATE outbound_slips SET twist_printed=1, twist_value=? WHERE slip_code=?",
                (twist_value, slip_code),
            )
        else:
            conn.execute(
                "UPDATE outbound_slips SET twist_value=? WHERE slip_code=?",
                (twist_value, slip_code),
            )
    return {"ok": True, "slip_code": slip_code, "twist_value": twist_value}