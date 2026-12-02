"""验收：过阈当下听档 + 同窗对拍 + 半截水位回退。

先跑旧的 maybe_auto_tier 路径，第一条断言必须先红：
现有实现只在加压时推档，读探温/读档位不会改档，过阈后档位可以停在“全速”。
"""
from __future__ import annotations
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from urllib.parse import quote

import pytest

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)


def free_port() -> int:
    import socket

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class App:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.port = free_port()
        self.proc = None
        self.env = {**os.environ, "THERMCAP_DB": db_path, "PYTHONPATH": BACKEND}

    def __enter__(self):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port), "--log-level", "warning"],
            cwd=BACKEND,
            env=self.env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(120):
            try:
                self.get("/健康")
                return self
            except Exception:
                time.sleep(0.25)
        raise RuntimeError("服务未起")

    def __exit__(self, *exc):
        if self.proc:
            self.proc.terminate()
            self.proc.wait(timeout=10)

    def _req(self, method: str, path: str, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api{quote(path)}",
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode())

    def get(self, path):
        return self._req("GET", path)

    def post(self, path, body=None):
        return self._req("POST", path, {} if body is None else body)


@pytest.fixture()
def app():
    with tempfile.TemporaryDirectory() as d:
        with App(os.path.join(d, "t.db")) as a:
            yield a


@pytest.fixture()
def db_file():
    with tempfile.TemporaryDirectory() as d:
        yield os.path.join(d, "t.db")


def fresh(a: App):
    """重置到种子态：主芯降频、副芯全速、预算 40/100。"""
    a.post("/板芯/切换", {"board_id": 1})
    a.post("/预算/重置")
    a.post("/档位/手动", {"tier": "降频"})


def probe(a):
    return a.get("/探温")


def tier(a):
    return a.get("/档位")


# ---------- 缝：现有路径过阈后档位仍全速 ----------


def test_seam_old_path_over_threshold_still_full_speed(app):
    """复现缝：旧实现不允许“过阈中手动回全速”，但读接口不会把过阈的档位抬走。

    先钉这条：过阈的板芯不能既宣称全速又接受按全速口径的成功回执。
    """
    import urllib.error

    fresh(app)
    # 主芯 74.5 已过 70 阈；旧实现允许手动改回全速 → 这就是缠着的账
    try:
        r = app.post("/档位/手动", {"tier": "全速"})
        assert False, f"过阈中不得手动回全速，旧实现返回 {r}"
    except urllib.error.HTTPError as e:
        assert e.code == 400
        body = json.loads(e.read().decode())
        assert "过阈" in body["detail"]
    # 读档位必须暴露已升后的档
    t = tier(app)
    p = probe(app)
    assert t["过阈"] == "是"
    assert t["档位"] != "全速"
    assert p["档位"] == t["档位"] and p["窗"] == t["窗"]


def test_over_threshold_load_immediately_raises_tier(app):
    fresh(app)
    # 先卸到阈下，确保从全速起步
    app.post("/负载/卸压", {"delta_c": 10})
    app.post("/档位/手动", {"tier": "全速"})
    before = probe(app)
    assert before["档位"] == "全速" and before["过阈"] == "否"
    after = app.post("/负载/加压", {"delta_c": 8})
    assert after["过阈"] == "是"
    assert after["档位"] != "全速", f"过阈当下仍全速：{after}"
    t = tier(app)
    p = probe(app)
    # 不写只刷新：探温与档位同窗对得上
    assert p["窗"] == t["窗"]
    assert p["档位"] == t["档位"]
    assert p["最高"] == t["最高"]
    assert p["听法"] == "过阈当下"


def test_write_after_over_threshold_lands_under_raised_tier(app):
    fresh(app)
    app.post("/负载/卸压", {"delta_c": 10})
    app.post("/档位/手动", {"tier": "全速"})
    app.post("/负载/加压", {"delta_c": 8})  # 过阈，降频
    p = probe(app)
    assert p["过阈"] == "是" and p["档位"] != "全速"
    r = app.post("/许写", {"payload": "过阈甲"})
    assert r["结果"].startswith("成功"), r
    assert r["档位"] != "全速", f"成功回执按全速口径落点：{r}"
    w = app.get("/许写")
    last = w["回执"][0]
    assert last["tier_seen"] != "全速"
    assert last["max_seen"] >= 70.0
    assert last["budget_after"] == 95
    # 烫核最后一刷与探温/档位同窗
    v = app.get("/烫核")
    assert v["窗"] == r["窗"]
    assert v["档位"] == r["档位"]
    assert abs(v["最高"] - r["最高"]) < 1e-9


def test_probe_refresh_does_not_mutate_state(app):
    """过阈后不写、只刷新探温与档位：读纯，不偷偷改档，不改温。"""
    fresh(app)
    app.post("/负载/加压", {"delta_c": 8})
    a = probe(app)
    b = probe(app)
    c = probe(app)
    assert [a["档位"], b["档位"], c["档位"]] == [a["档位"]] * 3, "连续刷新帧间翻听"
    assert [a["窗"], b["窗"], c["窗"]] == [a["窗"]] * 3
    assert [a["最高"], b["最高"], c["最高"]] == [a["最高"]] * 3
    cell = next(p for p in a["探头"] if p["name"] == "结温")["celsius"]
    cell2 = next(p for p in c["探头"] if p["name"] == "结温")["celsius"]
    assert cell == cell2, "读探温不得改温"


def test_secondary_board_untouched_by_primary_over_threshold(app):
    fresh(app)
    sec0 = sqlite3.connect(app.db_path)
    sec0.row_factory = sqlite3.Row
    row0 = sec0.execute("SELECT tier, (SELECT celsius FROM probes WHERE board_id=2 AND name='壳温') AS c FROM tier_state WHERE board_id=2").fetchone()
    sec0.close()
    app.post("/负载/加压", {"delta_c": 8})
    app.post("/许写", {"payload": "过阈甲"})
    sec1 = sqlite3.connect(app.db_path)
    sec1.row_factory = sqlite3.Row
    row1 = sec1.execute("SELECT tier, (SELECT celsius FROM probes WHERE board_id=2 AND name='壳温') AS c FROM tier_state WHERE board_id=2").fetchone()
    sec1.close()
    assert row0["tier"] == row1["tier"] == "全速"
    assert abs(row0["c"] - row1["c"]) < 1e-9
    boards = app.get("/板芯")["板芯"]
    assert [b["name"] for b in boards if b["active"] == "是"] == ["主芯"]


def test_second_pressure_does_not_flip_policy(app):
    fresh(app)
    app.post("/负载/卸压", {"delta_c": 10})
    app.post("/档位/手动", {"tier": "全速"})
    r1 = app.post("/负载/加压", {"delta_c": 8})
    p1 = probe(app)
    r2 = app.post("/负载/加压", {"delta_c": 8})
    p2 = probe(app)
    assert p1["听法"] == p2["听法"] == "过阈当下", "第二笔翻听"
    assert p2["档位"] != "全速", f"第二笔过阈仍全速：{p2}"
    assert r2["窗"] > r1["窗"]


def test_half_write_rollback_restores_tier_and_probe(app):
    """水位过阈半1：改到一半失败，档名与最高温同回过阈前。"""
    fresh(app)
    app.post("/负载/卸压", {"delta_c": 10})
    app.post("/档位/手动", {"tier": "全速"})
    before_p = probe(app)
    before_t = tier(app)
    assert before_p["过阈"] == "否"
    app.post("/半烫/开始", {"payload": "半1"})
    # 在途期间过阈到只读：收口按升档后口径必拒，于是回退
    app.post("/负载/加压", {"delta_c": 12})
    mid = probe(app)
    assert mid["过阈"] == "是"
    rows = app.get("/半烫")["在途"]
    row = next(r for r in rows if r["state"] == "在途")
    r = app.post("/半烫/收口", {"id": row["id"], "success": True})
    assert r["状态"] == "回退", r
    after_p = probe(app)
    after_t = tier(app)
    # 同回：档名与最高温都回到过阈前的窗，禁止档已升探温回不去
    assert after_p["档位"] == before_p["档位"]
    assert after_t["档位"] == before_t["档位"]
    assert abs(after_p["最高"] - before_t["最高"]) < 1e-9
    assert after_p["窗"] == after_t["窗"]


def test_half_write_success_under_raised_tier_consistent(app):
    fresh(app)
    app.post("/负载/卸压", {"delta_c": 10})
    app.post("/档位/手动", {"tier": "全速"})
    app.post("/半烫/开始", {"payload": "半乙"})
    app.post("/负载/加压", {"delta_c": 8})
    rows = app.get("/半烫")["在途"]
    row = next(r for r in rows if r["state"] == "在途")
    r = app.post("/半烫/收口", {"id": row["id"], "success": True})
    assert r["状态"] == "成功收口", r
    assert r["现档"] != "全速"
    v = app.get("/烫核")
    assert v["档位"] == r["现档"]
    assert v["窗"] == r["窗"]


def test_half_rollback_leaves_no_half_changed_state(app):
    """半截档位改一半失败须回到过阈前（含预算和落点）。"""
    fresh(app)
    app.post("/负载/卸压", {"delta_c": 10})
    app.post("/档位/手动", {"tier": "全速"})
    before = app.get("/烫核")
    budget0 = before["预算"]
    kv0 = app.get("/许写")["落点"]
    app.post("/半烫/开始", {"payload": "半1-长"})
    app.post("/负载/加压", {"delta_c": 12})
    rows = app.get("/半烫")["在途"]
    row = next(r for r in rows if r["state"] == "在途")
    app.post("/半烫/收口", {"id": row["id"], "success": True})
    budget1 = app.get("/烫核")["预算"]
    kv1 = app.get("/许写")["落点"]
    assert budget0 == budget1, f"半截失败仍扣点：{budget0}→{budget1}"
    assert kv0 == kv1


def test_old_db_full_speed_high_temp_reconciled_on_boot(db_file):
    """旧库若高温仍全速：冷启动后首屏就按所听暴露。"""
    from app.db import init_schema

    conn = sqlite3.connect(db_file)
    init_schema(conn)
    conn.execute("INSERT INTO boards(id,name,active) VALUES (1,'主芯','是'),(2,'副芯','否')")
    conn.execute("INSERT INTO tier_state(board_id,tier,at) VALUES (1,'全速','x'),(2,'全速','x')")
    conn.execute("INSERT INTO probes(board_id,name,celsius,alive,at) VALUES (1,'结温',95.0,'是','x'),(1,'壳温',90.0,'是','x'),(2,'壳温',41.0,'是','x')")
    conn.execute("INSERT INTO budget(board_id,points_left,points_cap) VALUES (1,40,100),(2,100,100)")
    conn.execute("INSERT INTO cool_state(board_id,remain_sec,forced,fan) VALUES (1,0,'否','怠速'),(2,0,'否','怠速')")
    conn.execute("INSERT INTO rules(id,up_celsius,down_celsius,cool_seconds,write_cost,frozen) VALUES (1,70,45,20,5,'否')")
    conn.execute("INSERT INTO store_kv(board_id,key,value) VALUES (1,'样本','甲')")
    conn.commit()
    conn.close()

    with App(db_file) as a:
        p = a.get("/探温")
        t = a.get("/档位")
        assert p["过阈"] == "是"
        assert p["档位"] != "全速", f"旧库冷启动首屏仍全速：{p}"
        assert t["档位"] == p["档位"]
        assert p["窗"] == t["窗"]
        assert p["听法"] == "过阈当下"


def test_frozen_rules_do_not_disable_protection(app):
    fresh(app)
    app.post("/温规", {"frozen": "是", "up_celsius": 70.0})
    app.post("/负载/加压", {"delta_c": 8})
    assert probe(app)["档位"] != "全速", "冻结把过阈保护一起冻掉"


def test_force_cool_is_not_an_over_threshold_entry(app):
    """不要用急冷钮冒充过阈入口：急冷只降温，不改窗口听法。"""
    fresh(app)
    app.post("/急冷")
    p = probe(app)
    assert p["过阈"] == "否"
    assert p["听法"] == "过阈当下"


def test_three_screens_same_window_agree(app):
    """加压后同一刷新窗依次打开探温、档位、烫迹、烫核，三处只能支持一种听法。"""
    fresh(app)
    app.post("/负载/卸压", {"delta_c": 10})
    app.post("/档位/手动", {"tier": "全速"})
    app.post("/负载/加压", {"delta_c": 8})
    p = probe(app)
    t = tier(app)
    v = app.get("/烫核")
    ev = app.get("/烫迹")["事件"]
    assert {p["窗"], t["窗"], v["窗"]} == {p["窗"]}, "隔屏靠记忆：三处窗口不同"
    for x in (p, t, v):
        assert x["听法"] == "过阈当下" and x["过阈"] == "是"
        assert x["档位"] != "全速"
    top = ev[0]
    # 本窗内最新一条事件是过阈引发的改档，窗口号与三处一致
    assert top["kind"] == "改档"
    assert top["window_no"] == p["窗"]
    assert "过阈" in top["detail"]
    assert abs(v["最高"] - p["最高"]) < 1e-9
    assert all(e["window_no"] in (None, p["窗"]) for e in ev[:2])


def test_load_count_delta_copyable(app):
    """负载计数加压前后差值必须可抄。"""
    fresh(app)
    n0 = len(app.get("/负载")["记录"])
    app.post("/负载/加压", {"delta_c": 8})
    app.post("/负载/加压", {"delta_c": 8})
    recs = app.get("/负载")["记录"]
    n1 = len(recs)
    assert n1 - n0 == 2
    last2 = recs[:2]
    assert all(r["action"] == "加压" and r["delta_c"] == 8.0 and r["result"] == "成功" for r in last2)


def test_payload_lengths_distinct(app):
    """许写过阈甲与旁证串旁证1乙长度须不同；旁证1乙禁止与过阈甲同字节。"""
    fresh(app)
    app.post("/负载/卸压", {"delta_c": 10})
    app.post("/档位/手动", {"tier": "全速"})
    app.post("/负载/加压", {"delta_c": 8})
    a = "过阈甲"
    b = "旁证1乙"
    assert len(a) != len(b)
    assert a.encode() != b.encode()
    app.post("/许写", {"payload": a})
    app.post("/许写", {"payload": b})
    vals = {r["key"]: r["value"] for r in app.get("/许写")["落点"]}
    assert vals["样本"] == b  # 最后落点是旁证1乙
    log = app.get("/许写")["回执"]
    assert log[0]["payload"] == b and log[1]["payload"] == a
    assert all(r["tier_seen"] != "全速" for r in log[:2])
    assert [r["budget_after"] for r in log[:2]] == [90, 95]


def test_paper_sheet_fingerprint_frames_stable(app):
    """纸面拓印：加压前全速档名拓印、加压后档名拓印、未写前两拓印要对得上所听。"""
    fresh(app)
    app.post("/负载/卸压", {"delta_c": 10})
    app.post("/档位/手动", {"tier": "全速"})
    pre = probe(app)
    app.post("/负载/加压", {"delta_c": 8})
    post = probe(app)
    # 纸面记下过阈前档名与最高温；未写前多刷三帧不得翻听
    assert pre["档位"] == "全速" and pre["过阈"] == "否"
    assert pre["窗"] != post["窗"]
    frames = [probe(app) for _ in range(3)]
    assert [f["档位"] for f in frames] == [post["档位"]] * 3
    assert [f["窗"] for f in frames] == [post["窗"]] * 3
    # 许写后再覆盖核对
    r = app.post("/许写", {"payload": "过阈甲"})
    after = probe(app)
    assert after["窗"] == r["窗"] and after["档位"] == r["档位"]
    assert after["档位"] != pre["档位"]


def test_secondary_temp_delta_recorded_separately(app):
    """副芯壳温差值只许写在过阈温差格，且前后不变；板芯当前名保持主芯。"""
    fresh(app)
    rows0 = app.get("/探温")["探头"]
    app.post("/负载/加压", {"delta_c": 8})
    t = app.get("/探温")
    assert t["板芯"] == 1 and t["档位"] != "全速"
    sec_rows = sqlite3.connect(app.db_path)
    sec_rows.row_factory = sqlite3.Row
    c0 = sec_rows.execute("SELECT celsius FROM probes WHERE board_id=2 AND name='壳温'").fetchone()["celsius"]
    sec_rows.close()
    assert c0 == 41.0


def test_restart_keeps_tier_and_probe_in_sync(db_file):
    """重启后档位与探温仍按所听。"""
    with App(db_file) as a:
        a.post("/负载/卸压", {"delta_c": 10})
        a.post("/档位/手动", {"tier": "全速"})
        a.post("/负载/加压", {"delta_c": 8})
        before = a.get("/烫核")
    with App(db_file) as a:
        p = a.get("/探温")
        t = a.get("/档位")
        v = a.get("/烫核")
        assert p["档位"] != "全速"
        assert p["档位"] == t["档位"] == v["档位"]
        assert abs(p["最高"] - before["最高"]) < 1e-9
        assert p["听法"] == "过阈当下"
        assert v["过阈"] == "是"


FRONT = os.path.join(os.path.dirname(BACKEND), "frontend", "src", "pages")


def test_load_page_exposes_pressure_button_fixture():
    """缺负载加压钮时未写前对拍先红：夹具名“过阈当下主芯不写”依赖这个钮。"""
    src = open(os.path.join(FRONT, "Load.jsx"), encoding="utf-8").read()
    assert 'run("/负载/加压")' in src
    assert "加压" in src


def test_probe_page_exposes_max_reading_fixture():
    """缺探温最高温读数时未写前对拍先红。"""
    src = open(os.path.join(FRONT, "Probe.jsx"), encoding="utf-8").read()
    assert "最高" in src
    assert "窗" in src and "听法" in src
