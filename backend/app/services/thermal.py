from __future__ import annotations
import json
import sqlite3
from app.services.common import TIERS, now

# 一次只听一种：过阈之后，档位听“探温过阈这一下”。
TIER_POLICY = "过阈当下"


def active_board_id(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT id FROM boards WHERE active='是' LIMIT 1").fetchone()
    if not row:
        raise RuntimeError("无活动板芯")
    return int(row["id"])


def get_tier(conn: sqlite3.Connection, board_id: int) -> str:
    row = conn.execute("SELECT tier FROM tier_state WHERE board_id=?", (board_id,)).fetchone()
    return row["tier"] if row else "全速"


def get_budget(conn: sqlite3.Connection, board_id: int) -> tuple[int, int]:
    row = conn.execute("SELECT points_left, points_cap FROM budget WHERE board_id=?", (board_id,)).fetchone()
    return (int(row["points_left"]), int(row["points_cap"])) if row else (0, 0)


def get_rules(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM rules WHERE id=1").fetchone()


def max_probe_c(conn: sqlite3.Connection, board_id: int) -> float:
    row = conn.execute(
        "SELECT MAX(celsius) AS c FROM probes WHERE board_id=? AND alive='是'",
        (board_id,),
    ).fetchone()
    return float(row["c"] or 0.0)


def add_event(conn: sqlite3.Connection, board_id: int, kind: str, detail: str = "", window_no: int | None = None) -> None:
    conn.execute(
        "INSERT INTO events(board_id, kind, detail, window_no, at) VALUES (?,?,?,?,?)",
        (board_id, kind, detail, window_no, now()),
    )


def set_tier(conn: sqlite3.Connection, board_id: int, tier: str, detail: str, window_no: int | None = None) -> None:
    if tier not in TIERS:
        raise ValueError("未知档位")
    conn.execute(
        "INSERT INTO tier_state(board_id, tier, at) VALUES (?,?,?) "
        "ON CONFLICT(board_id) DO UPDATE SET tier=excluded.tier, at=excluded.at",
        (board_id, tier, now()),
    )
    add_event(conn, board_id, "改档", f"{tier}|{detail}", window_no)


def threshold_c(conn: sqlite3.Connection) -> float:
    rules = get_rules(conn)
    return float(rules["up_celsius"]) if rules else 70.0


def is_over(conn: sqlite3.Connection, board_id: int, celsius: float | None = None) -> bool:
    c = max_probe_c(conn, board_id) if celsius is None else float(celsius)
    return c >= threshold_c(conn)


def capture_probes(conn: sqlite3.Connection, board_id: int) -> str:
    rows = conn.execute("SELECT id, celsius FROM probes WHERE board_id=?", (board_id,)).fetchall()
    return json.dumps({str(r["id"]): float(r["celsius"]) for r in rows}, ensure_ascii=False)


def restore_probes(conn: sqlite3.Connection, board_id: int, blob: str) -> None:
    try:
        state = json.loads(blob or "{}")
    except ValueError:
        state = {}
    for pid, celsius in state.items():
        conn.execute(
            "UPDATE probes SET celsius=?, at=? WHERE id=? AND board_id=?",
            (float(celsius), now(), int(pid), board_id),
        )


def read_snapshot(conn: sqlite3.Connection, board_id: int) -> dict:
    """只读当前刷新窗。读接口不得因刷新而改档或改温。"""
    row = conn.execute("SELECT * FROM thermal_snapshot WHERE board_id=?", (board_id,)).fetchone()
    if not row:
        c = max_probe_c(conn, board_id)
        return {
            "window_no": 0,
            "max_c": c,
            "tier": get_tier(conn, board_id),
            "over": "是" if is_over(conn, board_id, c) else "否",
            "policy": TIER_POLICY,
            "at": "",
        }
    return {
        "window_no": int(row["window_no"]),
        "max_c": float(row["max_c"]),
        "tier": row["tier"],
        "over": row["over"],
        "policy": TIER_POLICY,
        "at": row["at"],
    }


def _write_snapshot(conn: sqlite3.Connection, board_id: int, window_no: int) -> dict:
    tier = get_tier(conn, board_id)
    c = max_probe_c(conn, board_id)
    over = "是" if is_over(conn, board_id, c) else "否"
    ts = now()
    conn.execute(
        "INSERT INTO thermal_snapshot(board_id, window_no, max_c, tier, over, policy, at) "
        "VALUES (?,?,?,?,?,?,?) "
        "ON CONFLICT(board_id) DO UPDATE SET window_no=excluded.window_no, max_c=excluded.max_c, "
        "tier=excluded.tier, over=excluded.over, policy=excluded.policy, at=excluded.at",
        (board_id, window_no, c, tier, over, TIER_POLICY, ts),
    )
    return {
        "window_no": window_no,
        "max_c": c,
        "tier": tier,
        "over": over,
        "policy": TIER_POLICY,
        "at": ts,
    }


def next_window_no(conn: sqlite3.Connection, board_id: int) -> int:
    prev = conn.execute(
        "SELECT window_no FROM thermal_snapshot WHERE board_id=?", (board_id,)
    ).fetchone()
    return (int(prev["window_no"]) + 1) if prev else 1


def commit_window(conn: sqlite3.Connection, board_id: int, detail: str = "刷新", window_no: int | None = None) -> dict:
    """把“探温最高温 + 档名”一次性冻结进同一个刷新窗，供各页对拍。"""
    if window_no is None:
        window_no = next_window_no(conn, board_id)
    snap = _write_snapshot(conn, board_id, window_no)
    refresh_verify(conn, board_id, snap)
    return snap


def refresh_verify(conn: sqlite3.Connection, board_id: int, snap: dict | None = None) -> None:
    snap = snap or read_snapshot(conn, board_id)
    left, cap = get_budget(conn, board_id)
    cool = conn.execute("SELECT remain_sec, forced, fan FROM cool_state WHERE board_id=?", (board_id,)).fetchone()
    proj = (
        f"听法={snap['policy']};窗={snap['window_no']};过阈={snap['over']};"
        f"档位={snap['tier']};探温最高={snap['max_c']:.1f};预算={left}/{cap};"
        f"冷却秒={cool['remain_sec'] if cool else 0};急冷={cool['forced'] if cool else '否'}"
    )
    conn.execute("DELETE FROM verify_proj WHERE board_id=?", (board_id,))
    conn.execute(
        "INSERT INTO verify_proj(board_id, kind, projection, at) VALUES (?,?,?,?)",
        (board_id, "综合", proj, now()),
    )


def maybe_auto_tier(conn: sqlite3.Connection, board_id: int, window_no: int | None = None) -> str | None:
    """过阈当下必须离开全速。温规冻结只挡手动改阈，不挡这道保护。"""
    rules = get_rules(conn)
    if not rules:
        return None
    c = max_probe_c(conn, board_id)
    cur = get_tier(conn, board_id)
    up = float(rules["up_celsius"])
    down = float(rules["down_celsius"])
    target = None
    if c >= up + 15 and cur != "停写":
        target = "停写"
    elif c >= up + 5 and cur in ("全速", "降频"):
        target = "只读"
    elif c >= up and cur == "全速":
        target = "降频"
    elif c <= down and cur != "全速":
        cool = conn.execute("SELECT remain_sec FROM cool_state WHERE board_id=?", (board_id,)).fetchone()
        if cool and int(cool["remain_sec"]) <= 0:
            target = "全速"
    if target and target != cur:
        reason = "过阈" if c >= up else "冷却后"
        set_tier(conn, board_id, target, f"{reason}{c:.1f}", window_no)
    return target


def settle(conn: sqlite3.Connection, board_id: int) -> dict:
    """温变之后：先占好本窗，再按“过阈当下”改档，最后把档名与最高温同窗冻结。"""
    window_no = next_window_no(conn, board_id)
    maybe_auto_tier(conn, board_id, window_no)
    return commit_window(conn, board_id, window_no=window_no)


def startup_reconcile(conn: sqlite3.Connection) -> None:
    """冷启动对齐旧库：高温仍是全速的，首屏前就按所听升档并暴露。"""
    boards = conn.execute("SELECT id FROM boards ORDER BY id").fetchall()
    for b in boards:
        bid = int(b["id"])
        prev = conn.execute("SELECT * FROM thermal_snapshot WHERE board_id=?", (bid,)).fetchone()
        maybe_auto_tier(conn, bid)
        tier = get_tier(conn, bid)
        c = max_probe_c(conn, bid)
        over = "是" if is_over(conn, bid, c) else "否"
        changed = (
            prev is None
            or prev["tier"] != tier
            or abs(float(prev["max_c"]) - c) > 1e-9
            or prev["over"] != over
        )
        if changed:
            commit_window(conn, bid)
        else:
            refresh_verify(conn, bid)
