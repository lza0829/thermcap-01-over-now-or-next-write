import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Trail() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api("/烫迹").then(setData).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  return (
    <div>
      <h1>烫迹</h1>
      <p className="lead">升档、降档、许写、加压、急冷事件流水。每条带刷新窗，跟探温档位烫核对拍。</p>
      {err && <div className="err">{err}</div>}
      <div className="card">
        <table>
          <thead><tr><th>种类</th><th>详情</th><th>窗</th><th>时间</th></tr></thead>
          <tbody>
            {(data?.事件 || []).map((r) => (
              <tr key={r.id}><td>{r.kind}</td><td>{r.detail}</td><td>{r.window_no ?? "-"}</td><td>{r.at}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row"><button onClick={load}>刷新</button></div>
    </div>
  );
}
