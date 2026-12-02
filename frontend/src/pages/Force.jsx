import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Force() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api("/急冷").then(setData).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  const run = async () => {
    setErr("");
    try {
      const d = await api("/急冷", { method: "POST", body: "{}" });
      setData({ 急冷: d.冷却, 板芯: data?.板芯 });
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  const c = data?.急冷 || {};
  return (
    <div>
      <h1>急冷</h1>
      <p className="lead">强制降温并拉强风。急冷成功与档位恢复是否同票，题面再钉。</p>
      {err && <div className="err">{err}</div>}
      <div className="grid">
        <div className="card"><h2>急冷标记</h2><div className="metric">{c.forced ?? "-"}</div></div>
        <div className="card"><h2>风扇</h2><div className="metric">{c.fan ?? "-"}</div></div>
        <div className="card"><h2>剩余秒</h2><div className="metric">{c.remain_sec ?? "-"}</div></div>
      </div>
      <div className="row">
        <button className="primary" onClick={run}>执行急冷</button>
        <button onClick={load}>刷新</button>
      </div>
    </div>
  );
}
