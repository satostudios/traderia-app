import { useEffect, useMemo, useRef, useState } from "react";
import { dshort, dt } from "./fmt";

// Gráfico de linhas com várias séries (carteiras e referências), dica por data,
// legenda e alternativa em tabela. series: [{ id, name, points: [{data, valor}], dashed }]
const SERIES_COLORS = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)", "var(--s5)"];

function useWidth() {
  const ref = useRef(null);
  const [w, setW] = useState(600);
  useEffect(() => {
    if (!ref.current || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(260, Math.floor(e.contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

export default function MultiLine({ series, height = 300, fmt = (v) => v, zero = false, title }) {
  const [ref, width] = useWidth();
  const [hi, setHi] = useState(null);
  const [asTable, setAsTable] = useState(false);

  const { dates, maps } = useMemo(() => {
    const set = new Set();
    const maps = series.map(s => {
      const m = new Map();
      for (const p of s.points || []) if (p.valor != null) { m.set(p.data, Number(p.valor)); set.add(p.data); }
      return m;
    });
    return { dates: [...set].sort(), maps };
  }, [series]);

  const colored = series.map((s, i) => ({ ...s, color: s.color || (s.dashed ? "var(--fg-subtle)" : SERIES_COLORS[i % SERIES_COLORS.length]) }));

  if (dates.length < 2) return <p className="mini-empty">Sem dados suficientes no período.</p>;

  const all = maps.flatMap(m => [...m.values()]);
  let min = Math.min(...all), max = Math.max(...all);
  if (zero) { min = Math.min(min, 0); max = Math.max(max, 0); }
  const pad = (max - min) * 0.06 || 1;
  min -= pad; max += pad;
  const L = 6, R = 64, T = 10, B = 22;
  const iw = width - L - R, ih = height - T - B;
  const n = dates.length;
  const x = i => L + (i / (n - 1)) * iw;
  const y = v => T + (1 - (v - min) / (max - min)) * ih;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map(f => min + pad + f * (max - min - 2 * pad));
  const xticks = [0, Math.floor(n / 3), Math.floor((2 * n) / 3), n - 1];

  const path = (m) => {
    let d = "", open = false;
    dates.forEach((dd, i) => {
      const v = m.get(dd);
      if (v == null) { open = false; return; }
      d += `${open ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      open = true;
    });
    return d;
  };

  const onMove = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    setHi(Math.max(0, Math.min(n - 1, Math.round(((e.clientX - r.left - L) / iw) * (n - 1)))));
  };
  const onKey = (e) => {
    if (e.key === "ArrowRight") setHi(h => Math.min(n - 1, (h ?? n - 1) + 1));
    if (e.key === "ArrowLeft") setHi(h => Math.max(0, (h ?? n - 1) - 1));
  };

  return (
    <div className="ml">
      <div className="ml-legend">
        {colored.map(s => (
          <span key={s.id}><i style={{ borderTopColor: s.color, borderTopStyle: s.dashed ? "dashed" : "solid" }} />{s.name}</span>
        ))}
        <button className="btn-ghost" style={{ marginLeft: "auto" }} onClick={() => setAsTable(t => !t)} aria-pressed={asTable}>
          {asTable ? "Ver gráfico" : "Ver como tabela"}
        </button>
      </div>
      {asTable ? (
        <div className="ml-table">
          <table className="mtable">
            <caption className="sr-only">{title}</caption>
            <thead><tr><th>Data</th>{colored.map(s => <th key={s.id} className="r">{s.name}</th>)}</tr></thead>
            <tbody>
              {[...dates].reverse().map(dd => (
                <tr key={dd}><td>{dt(dd)}</td>{maps.map((m, i) => <td key={i} className="r num">{m.has(dd) ? fmt(m.get(dd)) : "—"}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div ref={ref} style={{ position: "relative" }} onMouseMove={onMove} onMouseLeave={() => setHi(null)}
          tabIndex={0} onKeyDown={onKey} onFocus={() => setHi(n - 1)} onBlur={() => setHi(null)}
          role="img" aria-label={`${title}. Use as setas para percorrer as datas, ou abra a versão em tabela.`}>
          <svg width={width} height={height} aria-hidden>
            {ticks.map((t, i) => (
              <g key={i}>
                <line x1={L} x2={L + iw} y1={y(t)} y2={y(t)} stroke="var(--border)" />
                <text x={L + iw + 6} y={y(t) + 3.5} className="mini-axis">{fmt(t)}</text>
              </g>
            ))}
            {zero && <line x1={L} x2={L + iw} y1={y(0)} y2={y(0)} stroke="var(--fg-subtle)" />}
            {xticks.map(i => <text key={i} x={x(i)} y={height - 6} className="mini-axis" textAnchor={i === 0 ? "start" : i === n - 1 ? "end" : "middle"}>{dshort(dates[i])}</text>)}
            {colored.map((s, i) => (
              <path key={s.id} d={path(maps[i])} fill="none" stroke={s.color} strokeWidth={s.dashed ? 1.3 : 1.8}
                strokeDasharray={s.dashed ? "5 4" : undefined} strokeLinejoin="round" />
            ))}
            {hi != null && (
              <>
                <line x1={x(hi)} x2={x(hi)} y1={T} y2={T + ih} stroke="var(--fg-subtle)" strokeDasharray="2 2" />
                {colored.map((s, i) => maps[i].has(dates[hi]) && (
                  <circle key={s.id} cx={x(hi)} cy={y(maps[i].get(dates[hi]))} r="3" fill={s.color} stroke="var(--bg-card)" />
                ))}
              </>
            )}
          </svg>
          {hi != null && (
            <div className="mini-tip num" style={{ left: Math.min(Math.max(x(hi) + 10, 0), width - 230), minWidth: 180 }}>
              <strong>{dt(dates[hi])}</strong>
              {colored.map((s, i) => (
                <span key={s.id}><i className="ml-dot" style={{ background: s.color }} />{s.name}: {maps[i].has(dates[hi]) ? fmt(maps[i].get(dates[hi])) : "—"}</span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
