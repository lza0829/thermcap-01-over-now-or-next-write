import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Half() {
  const [data, setData] = useState(null);
  const [payload, setPayload] = useState("半烫乙");
  const [err, setErr] = useState("");
  const load = () => api("/半烫").then(setData).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  const start = async () => {
    setErr("");
    try {
      await api("/半烫/开始", { method: "POST", body: JSON.stringify({ payload }) });
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  const finish = async (id, success) => {
    setErr("");
    try {
      await api("/半烫/收口", { method: "POST", body: JSON.stringify({ id, success }) });
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  return (
    <div>
      <h1>半烫</h1>
      <p className="lead">降档过程中的在途写。收口按升档后现档判定；失败必须回到半烫开始时的档名与最高温。</p>
      {err && <div className="err">{err}</div>}
      <div className="row">
        <input value={payload} onChange={(e) => setPayload(e.target.value)} />
        <button className="primary" onClick={start}>开始半烫</button>
        <button onClick={load}>刷新</button>
      </div>
      <div className="card">
        <table>
          <thead><tr><th>载荷</th><th>状态</th><th>起档</th><th>起窗</th><th>起测最高</th><th>操作</th></tr></thead>
          <tbody>
            {(data?.在途 || []).map((r) => (
              <tr key={r.id}>
                <td>{r.payload}</td>
                <td>{r.state}</td>
                <td>{r.tier_at_start}</td>
                <td>{r.window_no ?? "-"}</td>
                <td>{r.max_at_start?.toFixed?.(1) ?? "-"}</td>
                <td>
                  {r.state === "在途" && (
                    <>
                      <button onClick={() => finish(r.id, true)}>成功收口</button>{" "}
                      <button onClick={() => finish(r.id, false)}>回退</button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
