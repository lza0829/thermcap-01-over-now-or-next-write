from __future__ import annotations
from app.db import db, init_schema
from app.services.common import now
from app.services.thermal import commit_window, refresh_verify, startup_reconcile


def seed_if_empty() -> None:
    with db() as conn:
        init_schema(conn)
        n = conn.execute("SELECT COUNT(*) AS c FROM boards").fetchone()["c"]
        if n:
            # 已有库：按“过阈当下”对齐档位，并把首屏的刷新窗冻结出来。
            startup_reconcile(conn)
            return
        conn.execute("INSERT INTO boards(id, name, active) VALUES (1, '主芯', '是')")
        conn.execute("INSERT INTO boards(id, name, active) VALUES (2, '副芯', '否')")
        ts = now()
        conn.execute(
            "INSERT INTO probes(board_id, name, celsius, alive, at) VALUES (1, '壳温', 72.0, '是', ?)",
            (ts,),
        )
        conn.execute(
            "INSERT INTO probes(board_id, name, celsius, alive, at) VALUES (1, '结温', 74.5, '是', ?)",
            (ts,),
        )
        conn.execute(
            "INSERT INTO probes(board_id, name, celsius, alive, at) VALUES (2, '壳温', 41.0, '是', ?)",
            (ts,),
        )
        conn.execute("INSERT INTO tier_state(board_id, tier, at) VALUES (1, '降频', ?)", (ts,))
        conn.execute("INSERT INTO tier_state(board_id, tier, at) VALUES (2, '全速', ?)", (ts,))
        conn.execute("INSERT INTO budget(board_id, points_left, points_cap) VALUES (1, 40, 100)")
        conn.execute("INSERT INTO budget(board_id, points_left, points_cap) VALUES (2, 100, 100)")
        conn.execute(
            "INSERT INTO cool_state(board_id, remain_sec, forced, fan) VALUES (1, 12, '否', '怠速')"
        )
        conn.execute(
            "INSERT INTO cool_state(board_id, remain_sec, forced, fan) VALUES (2, 0, '否', '怠速')"
        )
        conn.execute(
            "INSERT INTO rules(id, up_celsius, down_celsius, cool_seconds, write_cost, frozen) "
            "VALUES (1, 70.0, 45.0, 20, 5, '否')"
        )
        conn.execute(
            "INSERT INTO events(board_id, kind, detail, at) VALUES (1, '种子', '主芯降频待命', ?)",
            (ts,),
        )
        conn.execute(
            "INSERT INTO store_kv(board_id, key, value) VALUES (1, '样本', '甲')"
        )
        refresh_verify(conn, 1)
        refresh_verify(conn, 2)
        commit_window(conn, 1, "种子")
        commit_window(conn, 2, "种子")
