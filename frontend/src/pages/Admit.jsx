import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Admit() {
  const [data, setData] = useState(null);
  const [payload, setPayload] = useState("烫写甲");
  const [last, setLast] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api("/许写").then(setData).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  const submit = async () => {
    setErr("");
    try {
      const r = await api("/许写", { method: "POST", body: JSON.stringify({ payload }) });
      setLast(r);
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  return (
    <div>
      <h1>许写</h1>
      <p className="lead">按升档后的当前档位与预算申请业务写。回执、落点、测温最高与刷新窗要能对上。</p>
      {err && <div className="err">{err}</div>}
      <div className="row">
        <input value={payload} onChange={(e) => setPayload(e.target.value)} />
        <button className="primary" onClick={submit}>申请许写</button>
        <button onClick={load}>刷新</button>
      </div>
      {last && (
        <div className="card">
          <h2>最近回执</h2>
          <div className={String(last.结果).startsWith("成功") ? "ok" : "bad"}>{last.结果}</div>
          <div className="muted">档位 {last.档位} · 预算余 {last.预算余} · 测温最高 {last.最高?.toFixed?.(1) ?? "-"}℃ · 窗 {last.窗}</div>
        </div>
      )}
      <div className="card" style={{ marginTop: 12 }}>
        <h2>落点</h2>
        <table>
          <thead><tr><th>键</th><th>值</th></tr></thead>
          <tbody>
            {(data?.落点 || []).map((r) => <tr key={r.key}><td>{r.key}</td><td>{r.value}</td></tr>)}
          </tbody>
        </table>
      </div>
      <div className="card" style={{ marginTop: 12 }}>
        <h2>回执列表</h2>
        <table>
          <thead><tr><th>结果</th><th>载荷</th><th>所见档</th><th>测温最高</th><th>预算后</th><th>窗</th><th>时间</th></tr></thead>
          <tbody>
            {(data?.回执 || []).map((r) => (
              <tr key={r.id}><td>{r.result}</td><td>{r.payload}</td><td>{r.tier_seen}</td><td>{r.max_seen ?? "-"}</td><td>{r.budget_after}</td><td>{r.window_no ?? "-"}</td><td>{r.at}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
