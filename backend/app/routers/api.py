from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.db import db
from app.services.common import now, row_dict
from app.services import thermal as th

router = APIRouter()


class WriteIn(BaseModel):
    payload: str = Field(min_length=1, max_length=64)


class LoadIn(BaseModel):
    delta_c: float = 8.0


class CoolTickIn(BaseModel):
    seconds: int = 5


class RulesIn(BaseModel):
    up_celsius: float | None = None
    down_celsius: float | None = None
    cool_seconds: int | None = None
    write_cost: int | None = None
    frozen: str | None = None


class TierIn(BaseModel):
    tier: str


class BoardIn(BaseModel):
    board_id: int


class InflightIn(BaseModel):
    payload: str = Field(min_length=1, max_length=64)


class InflightFinishIn(BaseModel):
    id: int
    success: bool = True


def _refused(tier: str) -> str | None:
    if tier == "停写":
        return "失败:停写档"
    if tier == "只读":
        return "失败:只读档拒写"
    return None


@router.get("/探温")
def list_probes():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM probes WHERE board_id=? ORDER BY id", (bid,)
        ).fetchall()
        snap = th.read_snapshot(conn, bid)
        return {
            "板芯": bid,
            "探头": [row_dict(r) for r in rows],
            "最高": snap["max_c"],
            "档位": snap["tier"],
            "过阈": snap["over"],
            "听法": snap["policy"],
            "窗": snap["window_no"],
        }


@router.get("/档位")
def get_tier():
    with db() as conn:
        bid = th.active_board_id(conn)
        snap = th.read_snapshot(conn, bid)
        return {
            "板芯": bid,
            "档位": snap["tier"],
            "最高": snap["max_c"],
            "过阈": snap["over"],
            "听法": snap["policy"],
            "窗": snap["window_no"],
        }


@router.post("/档位/手动")
def set_tier_manual(body: TierIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        rules = th.get_rules(conn)
        if rules and rules["frozen"] == "是":
            raise HTTPException(400, "温规已冻结，拒手动改档")
        if body.tier not in ("全速", "降频", "只读", "停写"):
            raise HTTPException(400, "未知档位")
        # 手动也不能把过阈的板芯压回全速：那是“未写就把档升走”的反向错账。
        if body.tier == "全速" and th.is_over(conn, bid):
            raise HTTPException(400, "过阈中拒手动回全速，先冷却到降档阈")
        th.set_tier(conn, bid, body.tier, "手动")
        snap = th.commit_window(conn, bid, "手动改档")
        return {"板芯": bid, "档位": snap["tier"], "最高": snap["max_c"], "窗": snap["window_no"]}


@router.get("/许写")
def list_writes():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM write_log WHERE board_id=? ORDER BY id DESC LIMIT 30", (bid,)
        ).fetchall()
        kv = conn.execute(
            "SELECT key, value FROM store_kv WHERE board_id=?", (bid,)
        ).fetchall()
        return {"板芯": bid, "回执": [row_dict(r) for r in rows], "落点": [row_dict(r) for r in kv]}


@router.post("/许写")
def do_write(body: WriteIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        # 许写按下这一拍：先占本窗，再按“过阈当下”收口档位，之后按升档后的口径给回执。
        window_no = th.next_window_no(conn, bid)
        th.maybe_auto_tier(conn, bid, window_no)
        tier = th.get_tier(conn, bid)
        left, _cap = th.get_budget(conn, bid)
        rules = th.get_rules(conn)
        cost = int(rules["write_cost"]) if rules else 5
        snap = th.commit_window(conn, bid, "许写", window_no=window_no)
        seen_max = snap["max_c"]
        refused = _refused(tier)
        if refused:
            result = refused
        elif left < cost:
            result = "失败:预算不足"
        else:
            result = "成功"
            left = left - cost
            conn.execute("UPDATE budget SET points_left=? WHERE board_id=?", (left, bid))
            conn.execute(
                "INSERT INTO store_kv(board_id, key, value) VALUES (?,?,?) "
                "ON CONFLICT(board_id, key) DO UPDATE SET value=excluded.value",
                (bid, "样本", body.payload),
            )
        conn.execute(
            "INSERT INTO write_log(board_id, payload, result, tier_seen, budget_after, max_seen, window_no, at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (bid, body.payload, result, tier, left, seen_max, snap["window_no"], now()),
        )
        th.add_event(conn, bid, "许写", f"{result}|{body.payload}|档={tier}|最高{seen_max:.1f}|窗{snap['window_no']}", snap["window_no"])
        return {
            "结果": result,
            "档位": tier,
            "预算余": left,
            "最高": seen_max,
            "过阈": snap["over"],
            "听法": snap["policy"],
            "窗": snap["window_no"],
        }


@router.get("/负载")
def list_load():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM load_log WHERE board_id=? ORDER BY id DESC LIMIT 30", (bid,)
        ).fetchall()
        return {"板芯": bid, "记录": [row_dict(r) for r in rows]}


@router.post("/负载/加压")
def load_up(body: LoadIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        delta = float(body.delta_c)
        conn.execute(
            "UPDATE probes SET celsius = celsius + ?, at=? WHERE board_id=? AND alive='是'",
            (delta, now(), bid),
        )
        conn.execute(
            "INSERT INTO load_log(board_id, action, delta_c, result, at) VALUES (?,?,?,?,?)",
            (bid, "加压", delta, "成功", now()),
        )
        th.add_event(conn, bid, "加压", f"+{delta}")
        cool_sec = int(th.get_rules(conn)["cool_seconds"])
        conn.execute(
            "UPDATE cool_state SET remain_sec=? WHERE board_id=?", (cool_sec, bid)
        )
        snap = th.settle(conn, bid)
        return {
            "最高": snap["max_c"],
            "档位": snap["tier"],
            "过阈": snap["over"],
            "听法": snap["policy"],
            "窗": snap["window_no"],
        }


@router.post("/负载/卸压")
def load_down(body: LoadIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        delta = abs(float(body.delta_c))
        conn.execute(
            "UPDATE probes SET celsius = MAX(20.0, celsius - ?), at=? WHERE board_id=? AND alive='是'",
            (delta, now(), bid),
        )
        conn.execute(
            "INSERT INTO load_log(board_id, action, delta_c, result, at) VALUES (?,?,?,?,?)",
            (bid, "卸压", -delta, "成功", now()),
        )
        th.add_event(conn, bid, "卸压", f"-{delta}")
        snap = th.settle(conn, bid)
        return {
            "最高": snap["max_c"],
            "档位": snap["tier"],
            "过阈": snap["over"],
            "听法": snap["policy"],
            "窗": snap["window_no"],
        }


@router.get("/冷却")
def get_cool():
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT * FROM cool_state WHERE board_id=?", (bid,)).fetchone()
        return {"板芯": bid, "冷却": row_dict(row)}


@router.post("/冷却/滴答")
def cool_tick(body: CoolTickIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT remain_sec FROM cool_state WHERE board_id=?", (bid,)).fetchone()
        remain = max(0, int(row["remain_sec"]) - max(0, int(body.seconds)))
        conn.execute("UPDATE cool_state SET remain_sec=? WHERE board_id=?", (remain, bid))
        conn.execute(
            "UPDATE probes SET celsius = MAX(20.0, celsius - ?), at=? WHERE board_id=? AND alive='是'",
            (max(1.0, body.seconds * 0.4), now(), bid),
        )
        th.add_event(conn, bid, "冷却滴答", f"剩余{remain}")
        snap = th.settle(conn, bid)
        return {
            "剩余秒": remain,
            "档位": snap["tier"],
            "最高": snap["max_c"],
            "过阈": snap["over"],
            "听法": snap["policy"],
            "窗": snap["window_no"],
        }


@router.get("/预算")
def get_budget():
    with db() as conn:
        bid = th.active_board_id(conn)
        left, cap = th.get_budget(conn, bid)
        return {"板芯": bid, "余量": left, "上限": cap}


@router.post("/预算/重置")
def reset_budget():
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT points_cap FROM budget WHERE board_id=?", (bid,)).fetchone()
        cap = int(row["points_cap"])
        conn.execute("UPDATE budget SET points_left=? WHERE board_id=?", (cap, bid))
        th.add_event(conn, bid, "预算重置", str(cap))
        th.refresh_verify(conn, bid)
        return {"余量": cap, "上限": cap}


@router.get("/板芯")
def list_boards():
    with db() as conn:
        rows = conn.execute("SELECT * FROM boards ORDER BY id").fetchall()
        return {"板芯": [row_dict(r) for r in rows]}


@router.post("/板芯/切换")
def switch_board(body: BoardIn):
    with db() as conn:
        exists = conn.execute("SELECT id FROM boards WHERE id=?", (body.board_id,)).fetchone()
        if not exists:
            raise HTTPException(404, "板芯不存在")
        conn.execute("UPDATE boards SET active='否'")
        conn.execute("UPDATE boards SET active='是' WHERE id=?", (body.board_id,))
        th.add_event(conn, body.board_id, "切板芯", "")
        th.refresh_verify(conn, body.board_id)
        return {"当前": body.board_id}


@router.get("/温规")
def get_rules():
    with db() as conn:
        return {"温规": row_dict(th.get_rules(conn))}


@router.post("/温规")
def set_rules(body: RulesIn):
    with db() as conn:
        cur = th.get_rules(conn)
        if cur and cur["frozen"] == "是" and body.frozen != "否":
            # allow unfreeze
            if body.up_celsius is not None or body.down_celsius is not None or body.cool_seconds is not None or body.write_cost is not None:
                raise HTTPException(400, "冻结中拒改阈值")
        fields = []
        vals = []
        for k in ("up_celsius", "down_celsius", "cool_seconds", "write_cost", "frozen"):
            v = getattr(body, k)
            if v is not None:
                fields.append(f"{k}=?")
                vals.append(v)
        if not fields:
            raise HTTPException(400, "无改动")
        conn.execute(f"UPDATE rules SET {', '.join(fields)} WHERE id=1", vals)
        bid = th.active_board_id(conn)
        th.add_event(conn, bid, "改温规", ",".join(fields))
        # 改动升档阈可能让已有高温当场过阈：按“过阈当下”收口并冻结本窗。
        snap = th.settle(conn, bid)
        return {"温规": row_dict(th.get_rules(conn)), "档位": snap["tier"], "最高": snap["max_c"], "窗": snap["window_no"]}


@router.get("/烫迹")
def list_events():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM events WHERE board_id=? ORDER BY id DESC LIMIT 50", (bid,)
        ).fetchall()
        return {"板芯": bid, "事件": [row_dict(r) for r in rows]}


@router.get("/半烫")
def list_inflight():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM inflight WHERE board_id=? ORDER BY id DESC", (bid,)
        ).fetchall()
        return {"板芯": bid, "在途": [row_dict(r) for r in rows]}


@router.post("/半烫/开始")
def inflight_start(body: InflightIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        cur = conn.execute(
            "SELECT id FROM inflight WHERE board_id=? AND state='在途' LIMIT 1", (bid,)
        ).fetchone()
        if cur:
            raise HTTPException(400, "已有半烫在途")
        window_no = th.next_window_no(conn, bid)
        th.maybe_auto_tier(conn, bid, window_no)
        tier = th.get_tier(conn, bid)
        snap = th.commit_window(conn, bid, "半烫开始", window_no=window_no)
        probes_at_start = th.capture_probes(conn, bid)
        budget_at_start = th.get_budget(conn, bid)[0]
        store_row = conn.execute(
            "SELECT value FROM store_kv WHERE board_id=? AND key='样本'", (bid,)
        ).fetchone()
        store_at_start = store_row["value"] if store_row else None
        conn.execute(
            "INSERT INTO inflight(board_id, payload, state, tier_at_start, max_at_start, window_no, "
            "probes_at_start, budget_at_start, store_at_start, at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (bid, body.payload, "在途", tier, snap["max_c"], snap["window_no"],
             probes_at_start, budget_at_start, store_at_start, now()),
        )
        th.add_event(conn, bid, "半烫开始", f"{body.payload}|起档={tier}|最高{snap['max_c']:.1f}|窗{snap['window_no']}", snap["window_no"])
        th.refresh_verify(conn, bid)
        row = conn.execute(
            "SELECT * FROM inflight WHERE board_id=? AND state='在途'", (bid,)
        ).fetchone()
        return {**row_dict(row), "档位": tier, "最高": snap["max_c"], "窗": snap["window_no"]}


@router.post("/半烫/收口")
def inflight_finish(body: InflightFinishIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT * FROM inflight WHERE id=?", (body.id,)).fetchone()
        if not row or row["board_id"] != bid:
            raise HTTPException(404, "半烫行不存在")
        if row["state"] != "在途":
            raise HTTPException(400, "非在途")

        # 半截水位：失败必须回到“半烫开始”那一刻（过阈前），档名与最高温同回。
        before_tier = row["tier_at_start"]
        before_probes = row["probes_at_start"]
        before_budget = int(row["budget_at_start"] if row["budget_at_start"] is not None else th.get_budget(conn, bid)[0])
        before_store = row["store_at_start"]
        if before_probes is None:  # 旧库升级前起的半烫行没有留底，退到收口前快照
            before_tier = th.get_tier(conn, bid)
            before_probes = th.capture_probes(conn, bid)
            before_store_row = conn.execute(
                "SELECT value FROM store_kv WHERE board_id=? AND key='样本'", (bid,)
            ).fetchone()
            before_store = before_store_row["value"] if before_store_row else None

        def rollback(reason: str):
            conn.execute(
                "UPDATE tier_state SET tier=?, at=? WHERE board_id=?",
                (before_tier, now(), bid),
            )
            th.restore_probes(conn, bid, before_probes)
            conn.execute(
                "UPDATE budget SET points_left=? WHERE board_id=?", (before_budget, bid)
            )
            if before_store is not None:
                conn.execute(
                    "INSERT INTO store_kv(board_id, key, value) VALUES (?,?,?) "
                    "ON CONFLICT(board_id, key) DO UPDATE SET value=excluded.value",
                    (bid, "样本", before_store),
                )
            conn.execute("UPDATE inflight SET state=? WHERE id=?", ("回退", body.id))
            th.add_event(conn, bid, "半烫回退", f"{reason}|回到过阈前档={before_tier}", row["window_no"])
            snap = th.commit_window(conn, bid, "半烫回退")
            return {
                "状态": "回退",
                "说明": reason,
                "现档": snap["tier"],
                "最高": snap["max_c"],
                "过阈": snap["over"],
                "窗": snap["window_no"],
            }

        window_no = th.next_window_no(conn, bid)
        try:
            # 收口这一拍先按“过阈当下”收档，再按升档后口径判定成功与否。
            th.maybe_auto_tier(conn, bid, window_no)
        except Exception:
            return rollback("改档失败")

        tier_now = th.get_tier(conn, bid)
        if not body.success:
            return rollback("主动失败")

        left, _ = th.get_budget(conn, bid)
        rules = th.get_rules(conn)
        cost = int(rules["write_cost"])
        if tier_now in ("只读", "停写"):
            return rollback(f"现档{tier_now}")
        if left < cost:
            return rollback("预算不足")

        conn.execute("UPDATE budget SET points_left=? WHERE board_id=?", (left - cost, bid))
        conn.execute(
            "INSERT INTO store_kv(board_id, key, value) VALUES (?,?,?) "
            "ON CONFLICT(board_id, key) DO UPDATE SET value=excluded.value",
            (bid, "样本", row["payload"]),
        )
        snap = th.commit_window(conn, bid, "半烫收口", window_no=window_no)
        conn.execute("UPDATE inflight SET state=? WHERE id=?", ("成功收口", body.id))
        detail = f"起档{row['tier_at_start']}|现档{tier_now}"
        th.add_event(conn, bid, "半烫收口", f"成功收口|{detail}|最高{snap['max_c']:.1f}|窗{snap['window_no']}", snap["window_no"])
        return {"状态": "成功收口", "说明": detail, "现档": tier_now, "最高": snap["max_c"], "窗": snap["window_no"]}


@router.get("/烫核")
def get_verify():
    with db() as conn:
        bid = th.active_board_id(conn)
        snap = th.read_snapshot(conn, bid)
        th.refresh_verify(conn, bid, snap)
        rows = conn.execute(
            "SELECT * FROM verify_proj WHERE board_id=? ORDER BY id", (bid,)
        ).fetchall()
        return {
            "板芯": bid,
            "投影": [row_dict(r) for r in rows],
            "档位": snap["tier"],
            "最高": snap["max_c"],
            "过阈": snap["over"],
            "听法": snap["policy"],
            "窗": snap["window_no"],
            "预算": th.get_budget(conn, bid),
        }


@router.get("/急冷")
def get_force_cool():
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT * FROM cool_state WHERE board_id=?", (bid,)).fetchone()
        snap = th.read_snapshot(conn, bid)
        return {"板芯": bid, "急冷": row_dict(row), "档位": snap["tier"], "最高": snap["max_c"], "窗": snap["window_no"]}


@router.post("/急冷")
def force_cool():
    with db() as conn:
        bid = th.active_board_id(conn)
        conn.execute(
            "UPDATE cool_state SET remain_sec=0, forced='是', fan='强风' WHERE board_id=?",
            (bid,),
        )
        conn.execute(
            "UPDATE probes SET celsius = MAX(20.0, celsius - 20.0), at=? WHERE board_id=? AND alive='是'",
            (now(), bid),
        )
        th.add_event(conn, bid, "急冷", "强风")
        snap = th.settle(conn, bid)
        return {
            "最高": snap["max_c"],
            "档位": snap["tier"],
            "过阈": snap["over"],
            "窗": snap["window_no"],
            "冷却": row_dict(
                conn.execute("SELECT * FROM cool_state WHERE board_id=?", (bid,)).fetchone()
            ),
        }
