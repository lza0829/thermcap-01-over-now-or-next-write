import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Load() {
  const [data, setData] = useState(null);
  const [last, setLast] = useState(null);
  const [delta, setDelta] = useState(8);
  const [err, setErr] = useState("");
  const load = () => api("/负载").then(setData).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  const run = async (path) => {
    setErr("");
    try {
      const r = await api(path, { method: "POST", body: JSON.stringify({ delta_c: Number(delta) }) });
      setLast(r);
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  return (
    <div>
      <h1>负载</h1>
      <p className="lead">加压抬温，卸压降温。过阈这一下档位立刻离开全速，并冻结本刷新窗。</p>
      {err && <div className="err">{err}</div>}
      <div className="row">
        <input type="number" value={delta} onChange={(e) => setDelta(e.target.value)} />
        <button className="primary" onClick={() => run("/负载/加压")}>加压</button>
        <button onClick={() => run("/负载/卸压")}>卸压</button>
        <button onClick={load}>刷新</button>
      </div>
      {last && (
        <div className="card" style={{ marginBottom: 12 }}>
          <h2>最近加压回应</h2>
          <div className="muted">测温最高 {last.最高?.toFixed?.(1) ?? "-"}℃ · 档位 {last.档位} · 过阈 {last.过阈} · 窗 {last.窗}</div>
        </div>
      )}
      <div className="card">
        <h2>加压记录</h2>
        <table>
          <thead><tr><th>动作</th><th>Δ℃</th><th>结果</th><th>时间</th></tr></thead>
          <tbody>
            {(data?.记录 || []).map((r) => (
              <tr key={r.id}><td>{r.action}</td><td>{r.delta_c}</td><td>{r.result}</td><td>{r.at}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
