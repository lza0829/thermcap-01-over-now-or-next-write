import React, { useEffect, useState } from "react";
import { api } from "../api";

const TIERS = ["全速", "降频", "只读", "停写"];

export default function Tier() {
  const [tier, setTier] = useState("");
  const [view, setView] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api("/档位").then((d) => { setTier(d.档位); setView(d); }).catch((e) => setErr(String(e.message || e)));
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
      <p className="lead">全速、降频、只读、停写。过阈这一下档位必须离开全速；温规未冻结时可手动改档，但过阈中拒绝回全速。</p>
      {err && <div className="err">{err}</div>}
      <div className="card">
        <h2>当前档位</h2>
        <div className="metric">{tier || "-"}</div>
        <div className="muted">测温最高 {view?.最高?.toFixed?.(1) ?? "-"}℃ · 过阈 {view?.过阈 ?? "-"} · 窗 {view?.窗 ?? "-"}</div>
        <div className="muted">听法 {view?.听法 ?? "-"}（一次只听一种）</div>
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
