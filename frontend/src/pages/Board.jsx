import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Board() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api("/板芯").then(setData).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  const sw = async (id) => {
    setErr("");
    try {
      await api("/板芯/切换", { method: "POST", body: JSON.stringify({ board_id: id }) });
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  return (
    <div>
      <h1>板芯</h1>
      <p className="lead">主芯副芯各有探温与档位。切换当前板芯后，其它页跟当前板。</p>
      {err && <div className="err">{err}</div>}
      <div className="grid">
        {(data?.板芯 || []).map((b) => (
          <div className="card" key={b.id}>
            <h2>{b.name}</h2>
            <div className="metric">{b.active === "是" ? "当前" : "待命"}</div>
            <div className="row">
              <button className="primary" disabled={b.active === "是"} onClick={() => sw(b.id)}>切到此芯</button>
            </div>
          </div>
        ))}
      </div>
      <div className="row"><button onClick={load}>刷新</button></div>
    </div>
  );
}
