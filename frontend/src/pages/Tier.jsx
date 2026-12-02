import React, { useEffect, useState } from "react";
import { api } from "../api";

const TIERS = ["全速", "降频", "只读", "停写"];

export default function Tier() {
  const [tier, setTier] = useState("");
  const [err, setErr] = useState("");
  const load = () => api("/档位").then((d) => setTier(d.档位)).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  const setManual = async (t) => {
    setErr("");
    try {
      await api("/档位/手动", { method: "POST", body: JSON.stringify({ tier: t }) });
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  return (
    <div>
      <h1>档位</h1>
      <p className="lead">全速、降频、只读、停写。手动改档在温规未冻结时可做。</p>
      {err && <div className="err">{err}</div>}
      <div className="card">
        <h2>当前档位</h2>
        <div className="metric">{tier || "-"}</div>
      </div>
      <div className="row">
        {TIERS.map((t) => (
          <button key={t} className={t === tier ? "primary" : ""} onClick={() => setManual(t)}>{t}</button>
        ))}
        <button onClick={load}>刷新</button>
      </div>
    </div>
  );
}
