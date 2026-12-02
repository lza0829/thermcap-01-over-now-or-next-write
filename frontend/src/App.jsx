import React from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import Probe from "./pages/Probe";
import Tier from "./pages/Tier";
import Admit from "./pages/Admit";
import Load from "./pages/Load";
import Cool from "./pages/Cool";
import Budget from "./pages/Budget";
import Board from "./pages/Board";
import Rules from "./pages/Rules";
import Trail from "./pages/Trail";
import Half from "./pages/Half";
import Verify from "./pages/Verify";
import Force from "./pages/Force";

const links = [
  ["/", "探温"],
  ["/tier", "档位"],
  ["/admit", "许写"],
  ["/load", "负载"],
  ["/cool", "冷却"],
  ["/budget", "预算"],
  ["/board", "板芯"],
  ["/rules", "温规"],
  ["/trail", "烫迹"],
  ["/half", "半烫"],
  ["/verify", "烫核"],
  ["/force", "急冷"]
];

export default function App() {
  return (
    <div className="shell">
      <header className="brand">
        <div className="brand-mark">烫</div>
        <div>
          <div className="brand-name">烫限匣</div>
          <div className="brand-sub">芯片发烫就降档限写，凉了再恢复。探温、档位、许写回执和热预算必须对得上。</div>
        </div>
      </header>
      <nav className="topnav">
        {links.map(([to, label]) => (
          <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => (isActive ? "on" : "")}>
            {label}
          </NavLink>
        ))}
      </nav>
      <main className="stage">
        <Routes>
            <Route path="/" element={<Probe />} />
            <Route path="/tier" element={<Tier />} />
            <Route path="/admit" element={<Admit />} />
            <Route path="/load" element={<Load />} />
            <Route path="/cool" element={<Cool />} />
            <Route path="/budget" element={<Budget />} />
            <Route path="/board" element={<Board />} />
            <Route path="/rules" element={<Rules />} />
            <Route path="/trail" element={<Trail />} />
            <Route path="/half" element={<Half />} />
            <Route path="/verify" element={<Verify />} />
            <Route path="/force" element={<Force />} />
        </Routes>
      </main>
    </div>
  );
}
