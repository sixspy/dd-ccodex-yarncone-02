"""色牢度布条回样核验与同批盖签锁。

主链路（甲写法）：布条回样与盖出库签核验共用一套正式库落库，不存在影子草稿。
- 布条必须与纱批号同框：colorfast_samples.strip_lot_code == yarn_lots.lot_code；
- 邻缸/已结案批的布条不得粘到本批；
- 缺批号同框信息一律按样未回处理；
- 同批盖签用进程内互斥锁串行化，配合部分唯一索引做数据库兜底。
"""
from __future__ import annotations

import threading
from typing import Any

from backend.cones.service import get_lot
from backend.db import row_to_dict, session, utc_now
from backend.pending_cuts import colorfast_sample_blocks_outbound

# 按 lot_id 串行化盖签/回样写操作，杜绝两名开单员并发双签。
_lot_locks: dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()


def lot_lock(lot_id: int) -> threading.Lock:
    with _locks_guard:
        lock = _lot_locks.get(lot_id)
        if lock is None:
            lock = threading.Lock()
            _lot_locks[lot_id] = lock
        return lock


def get_sample(lot_id: int) -> dict[str, Any] | None:
    with session() as conn:
        row = conn.execute(
            "SELECT * FROM colorfast_samples WHERE lot_id=?", (lot_id,)
        ).fetchone()
    return row_to_dict(row)


def record_colorfast_return(
    lot_id: int, *, strip_lot_code: str, returned_by: str
) -> dict[str, Any]:
    """登记本批色牢布条回样。布条批号必须与纱批号同框，否则拒绝。"""
    lot = get_lot(lot_id)
    if not lot:
        raise ValueError("纱批不存在")
    code = (strip_lot_code or "").strip()
    if not code:
        # 缺批号同框信息，当样未回，禁止登记。
        raise ValueError(colorfast_sample_blocks_outbound.RULE_LABEL)
    if code != lot["lot_code"]:
        # 骑缝只认本批布条，邻缸色样/他批牢度章不能粘上来。
        raise ValueError(
            f"骑缝只认本批布条：布条批号 {code} 与纱批 {lot['lot_code']} 不同框"
        )
    if not (returned_by or "").strip():
        raise ValueError("回样人必须留名")
    with lot_lock(lot_id), session() as conn:
        existing = conn.execute(
            "SELECT id FROM colorfast_samples WHERE lot_id=?", (lot_id,)
        ).fetchone()
        if existing:
            raise ValueError("本批色牢布条已回样，禁止重复登记")
        conn.execute(
            "INSERT INTO colorfast_samples(lot_id,strip_lot_code,returned_by,returned_at) "
            "VALUES(?,?,?,?)",
            (lot_id, code, returned_by.strip(), utc_now()),
        )
        conn.execute(
            "UPDATE yarn_lots SET colorfast_pending=0 WHERE id=?", (lot_id,)
        )
    return {
        "ok": True,
        "lot_id": lot_id,
        "lot_code": lot["lot_code"],
        "strip_lot_code": code,
        "returned_by": returned_by.strip(),
    }


def colorfast_returned(lot_id: int) -> bool:
    """本批布条是否真回：必须有回样记录且布条批号与纱批号同框。"""
    lot = get_lot(lot_id)
    if not lot:
        return False
    sample = get_sample(lot_id)
    if not sample:
        return False
    return (sample.get("strip_lot_code") or "").strip() == lot["lot_code"]


def gate_for_lot(lot_id: int) -> dict[str, Any]:
    """供出库页盖章按钮取数的可出库闸门。"""
    lot = get_lot(lot_id)
    if not lot:
        return {"lot_id": lot_id, "can_sign": False, "blockers": ["纱批不存在"]}
    blockers: list[str] = []
    if not colorfast_returned(lot_id):
        blockers.append(colorfast_sample_blocks_outbound.RULE_LABEL)
    if lot.get("sale_grade") == "sample":
        blockers.append("试样纱不得标量产可售出库")
    if not lot.get("dye_case_closed"):
        blockers.append("染程未结案禁放行出库")
    return {
        "lot_id": lot_id,
        "lot_code": lot["lot_code"],
        "colorfast_pending": bool(lot.get("colorfast_pending")),
        "colorfast_sample": get_sample(lot_id),
        "can_sign": not blockers,
        "blockers": blockers,
    }
