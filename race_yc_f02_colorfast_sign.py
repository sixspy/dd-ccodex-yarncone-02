#!/usr/bin/env python3
"""yarncone-02 并发对打脚本：两名开单员同时对同一批打盖签口。

用法：
  python -I race_yc_f02_colorfast_sign.py                 # 进程内自起隔离临时库 + TestClient
  python -I race_yc_f02_colorfast_sign.py --base-url http://127.0.0.1:13611  # 打活服务

判读：
  退出码 0 = 闸住了（恰好一成功一拒绝、正式签一条）；
  退出码 1 = 复现争用假绿（两人都成功 / 正式签多于一条）。
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# 仅在进程内模式下需要把仓库根目录放进 sys.path
ROOT = Path(__file__).resolve().parent
LOT_CODE = "YC-F02-RACESTRIP"


def _build_inprocess_client():
    tmp_dir = tempfile.mkdtemp(prefix="yarncone_race_")
    db_file = Path(tmp_dir) / "race.db"
    os.environ["YARNCONE_DB"] = str(db_file)
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient  # noqa: E402

    from backend.db import init_db, session, utc_now  # noqa: E402
    from backend.auth import ensure_seed_user  # noqa: E402
    from backend.main import app  # noqa: E402

    init_db()
    ensure_seed_user()
    with session() as conn:
        conn.execute(
            "INSERT INTO yarn_lots(lot_code,color_name,fiber_blend,target_twist_cpm,moisture_pct,"
            "colorfast_pending,archived,sale_grade,dye_case_closed,status,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (LOT_CODE, "对打米", "棉100", 800.0, 6.0, 0, 0, "mass", 1,
             "finished", utc_now()),
        )
        lot_id = int(conn.execute(
            "SELECT id FROM yarn_lots WHERE lot_code=?", (LOT_CODE,)
        ).fetchone()["id"])
        # 新表可能尚未存在（旧代码），存在则补本批布条回样，排除色牢闸、只看并发。
        try:
            conn.execute(
                "INSERT INTO colorfast_samples(lot_id,strip_lot_code,returned_by,returned_at) "
                "VALUES(?,?,?,?)",
                (lot_id, LOT_CODE, "回样员对打", utc_now()),
            )
        except Exception:
            pass
    return TestClient(app), lot_id, db_file


def _build_http_client(base_url: str):
    import httpx

    client = httpx.Client(base_url=base_url)
    r = client.post("/api/auth/login", json={"username": "yarn01", "password": "yarn01"})
    r.raise_for_status()
    lots = client.get("/api/cones").json()["items"]
    lot = next((x for x in lots if x["lot_code"] == LOT_CODE), None)
    if lot is None:
        raise SystemExit(f"活服务里找不到对打批 {LOT_CODE}，请先在该环境造批并回齐布条")
    return client, lot["id"], None


def _login_worker(app_client) -> None:
    r = app_client.post("/api/auth/login", json={"username": "yarn01", "password": "yarn01"})
    r.raise_for_status()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="", help="留空则进程内自起隔离库")
    args = parser.parse_args()

    if args.base_url:
        import httpx

        client, lot_id, db_file = _build_http_client(args.base_url)

        def hit(_idx: int):
            c = httpx.Client(base_url=args.base_url)
            c.post("/api/auth/login", json={"username": "yarn01", "password": "yarn01"})
            r = c.post("/api/outbound/sign", json={"lot_id": lot_id})
            return r.status_code, r.text
    else:
        client, lot_id, db_file = _build_inprocess_client()

        def hit(_idx: int):
            # 每个线程独立 TestClient（独立 cookie 罐），模拟两名开单员。
            from fastapi.testclient import TestClient
            from backend.main import app as yarn_app

            c = TestClient(yarn_app)
            _login_worker(c)
            r = c.post("/api/outbound/sign", json={"lot_id": lot_id})
            return r.status_code, r.text

    barrier = threading.Barrier(2)

    def locked_hit(idx: int):
        barrier.wait()
        return hit(idx)

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(locked_hit, [1, 2]))

    print("=== 并发盖签对打结果 ===")
    for idx, (code, text) in enumerate(outcomes, start=1):
        print(f"开单员{idx}: HTTP {code} | {text[:160]}")

    with __import__("backend.db", fromlist=["session"]).session() as conn:
        slip_cnt = int(conn.execute(
            "SELECT COUNT(*) AS c FROM outbound_slips WHERE lot_id=?", (lot_id,)
        ).fetchone()["c"])
    print(f"正式签表 outbound_slips 该批条数：{slip_cnt}")
    if db_file:
        print(f"隔离库：{db_file}")

    ok_count = sum(1 for code, _ in outcomes if code == 200)
    if ok_count == 1 and slip_cnt == 1:
        print("判定：闸住，恰一人成功，无重复放行。")
        return 0
    print("判定：复现争用假绿——两名开单员并发盖签均成功/正式签重复。")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
