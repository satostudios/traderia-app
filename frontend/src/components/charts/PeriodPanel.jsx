import { useEffect, useRef, useState } from "react";
import { periodStats } from "./periodStats";

// Painel "Análise do período", abaixo do gráfico da aba Mercados.
// Tudo é calculado no navegador a partir dos mesmos pregões do gráfico:
// números do período + quatro mini gráficos (queda desde o topo, retorno
// diário, volatilidade móvel e comparação em base 100 com outra bolsa).

const fmtP = (v, d = 2) => (v == null || !isFinite(v) ? "—" : `${v > 0 ? "+" : ""}${v.toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d })}%`);
const fmtN = (v, d = 1) => (v == null || !isFinite(v) ? "—" : v.toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d }));
const fmtD = (d) => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}` : "");

function useWidth() {
  const ref = useRef(null);
  const [w, setW] = useState(300);
  useEffect(() => {
    if (!ref.current || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(120, Math.floor(e.contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

// Mini gráfico genérico em SVG. series: [{ values, color, kind: "line"|"area"|"bars", label }]
function Mini({ title, hint, dates, series, height = 96, zero = false, fmt = fmtN, legend }) {
  const [ref, width] = useWidth();
  const [hi, setHi] = useState(null);
  const n = dates.length;
  const all = series.flatMap(s => s.values).filter(v => v != null && isFinite(v));
  if (n < 2 || !all.length) {
    return (
      <div className="mini">
        <div className="mini-head"><span className="mini-title">{title}</span></div>
        <p className="mini-empty">Sem pregões suficientes.</p>
      </div>
    );
  }
  let min = Math.min(...all), max = Math.max(...all);
  if (zero) { min = Math.min(min, 0); max = Math.max(max, 0); }
  const pad = (max - min) * 0.08 || 1;
  min -= pad; max += pad;
  const L = 4, R = 44, T = 6, B = 16;
  const iw = width - L - R, ih = height - T - B;
  const x = i => L + (i / (n - 1)) * iw;
  const y = v => T + (1 - (v - min) / (max - min)) * ih;
  const bw = Math.max(1, iw / n - 1);

  const path = vals => {
    let d = "", open = false;
    vals.forEach((v, i) => {
      if (v == null || !isFinite(v)) { open = false; return; }
      d += `${open ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      open = true;
    });
    return d;
  };

  const onMove = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    const i = Math.round(((e.clientX - r.left - L) / iw) * (n - 1));
    setHi(Math.max(0, Math.min(n - 1, i)));
  };
  const ticks = [max - pad, (max + min) / 2, min + pad];

  return (
    <div className="mini">
      <div className="mini-head">
        <span className="mini-title">{title}</span>
        {hint && <span className="mini-hint">{hint}</span>}
        {legend && <span className="mini-legend">{legend}</span>}
      </div>
      <div ref={ref} style={{ position: "relative" }} onMouseMove={onMove} onMouseLeave={() => setHi(null)}>
        <svg width={width} height={height} role="img" aria-label={title}>
          {ticks.map((t, i) => (
            <g key={i}>
              <line x1={L} x2={L + iw} y1={y(t)} y2={y(t)} stroke="var(--border)" strokeDasharray={i === 1 ? "2 3" : undefined} />
              <text x={width - R + 4} y={y(t) + 3.5} className="mini-axis">{fmt(t)}</text>
            </g>
          ))}
          {zero && <line x1={L} x2={L + iw} y1={y(0)} y2={y(0)} stroke="var(--fg-subtle)" strokeOpacity=".6" />}
          {series.map((s, si) => {
            if (s.kind === "bars") {
              return s.values.map((v, i) => v == null ? null : (
                <rect key={`${si}-${i}`} x={x(i) - bw / 2} width={bw} y={Math.min(y(v), y(0))}
                  height={Math.max(1, Math.abs(y(v) - y(0)))} fill={v >= 0 ? "var(--up)" : "var(--down)"} opacity={hi === i ? 1 : 0.75} />
              ));
            }
            const d = path(s.values);
            return (
              <g key={si}>
                {s.kind === "area" && (
                  <path d={`${d}L${x(n - 1)},${y(zero ? 0 : min)}L${x(s.values.findIndex(v => v != null))},${y(zero ? 0 : min)}Z`}
                    fill={s.color} opacity=".16" />
                )}
                <path d={d} fill="none" stroke={s.color} strokeWidth="1.5" strokeLinejoin="round" strokeDasharray={s.dash} />
              </g>
            );
          })}
          <text x={L} y={height - 3} className="mini-axis">{fmtD(dates[0])}</text>
          <text x={L + iw} y={height - 3} className="mini-axis" textAnchor="end">{fmtD(dates[n - 1])}</text>
          {hi != null && <line x1={x(hi)} x2={x(hi)} y1={T} y2={T + ih} stroke="var(--fg-subtle)" strokeDasharray="2 2" />}
        </svg>
        {hi != null && (
          <div className="mini-tip num" style={{ left: Math.min(Math.max(x(hi) + 8, 0), width - 150) }}>
            <strong>{fmtD(dates[hi]) || `#${hi + 1}`}</strong>
            {series.map((s, i) => (
              <span key={i} style={{ color: s.kind === "bars" ? undefined : s.color }}>
                {s.label ? `${s.label}: ` : ""}{fmt(s.values[hi])}
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function Stat({ label, value, cls, sub }) {
  return (
    <div className="pstat">
      <span className="pstat-label">{label}</span>
      <span className={`pstat-value num ${cls || ""}`}>{value}</span>
      {sub && <span className="pstat-sub">{sub}</span>}
    </div>
  );
}

const tone = v => (v == null ? "" : v > 0 ? "up" : v < 0 ? "down" : "");

// compare: { label, bars } — outra bolsa para comparar em base 100 (alinhada por data)
export default function PeriodPanel({ bars, label, compare }) {
  if (!bars || bars.length < 3) return null;
  const s = periodStats(bars);
  const dates = bars.map(b => b.d);

  // base 100 nas datas em comum
  let base = null;
  if (compare?.bars?.length) {
    const map = new Map(compare.bars.map(b => [b.d, b.c]));
    const i0 = bars.findIndex(b => map.has(b.d));
    if (i0 >= 0) {
      const a0 = bars[i0].c, b0 = map.get(bars[i0].d);
      let last = null;
      const mine = bars.map((b, i) => (i < i0 ? null : (b.c / a0) * 100));
      const other = bars.map((b, i) => {
        if (i < i0) return null;
        if (map.has(b.d)) last = (map.get(b.d) / b0) * 100;
        return last; // feriado só lá: repete o último fechamento conhecido
      });
      base = { mine, other };
    }
  }

  return (
    <section className="panel" aria-labelledby="periodo-titulo">
      <div className="panel-head">
        <strong id="periodo-titulo" style={{ fontSize: 13 }}>Análise do período</strong>
        <span style={{ color: "var(--fg-subtle)", fontSize: 12 }}>
          {bars.length} pregões{dates[0] ? ` · ${fmtD(dates[0])} a ${fmtD(dates[dates.length - 1])}` : ""}
        </span>
      </div>
      <div className="panel-body">
        <div className="pstats">
          <Stat label="Retorno no período" value={fmtP(s.total)} cls={tone(s.total)} />
          <Stat label="Maior queda desde o topo" value={fmtP(s.maxDD)} cls={tone(s.maxDD)} />
          <Stat label="Melhor dia" value={fmtP(s.best)} cls="up" sub={fmtD(s.bestDay)} />
          <Stat label="Pior dia" value={fmtP(s.worst)} cls="down" sub={fmtD(s.worstDay)} />
          <Stat label="Dias de alta" value={s.upShare == null ? "—" : `${fmtN(s.upShare, 0)}%`} />
          <Stat label="Vol. 20 dias (ano)" value={s.volNow == null ? "—" : `${fmtN(s.volNow)}%`} />
        </div>
        <div className="minis">
          <Mini title="Queda desde o topo" hint="quanto o índice está abaixo da máxima do período"
            dates={dates} zero fmt={v => fmtP(v, 1)}
            series={[{ values: s.dd, color: "var(--down)", kind: "area" }]} />
          <Mini title="Retorno diário" hint="variação de cada pregão"
            dates={dates} zero fmt={v => fmtP(v, 2)}
            series={[{ values: s.ret, kind: "bars" }]} />
          <Mini title="Volatilidade móvel" hint="20 pregões, anualizada"
            dates={dates} fmt={v => `${fmtN(v)}%`}
            series={[{ values: s.vol, color: "var(--accent)", kind: "area" }]} />
          {base ? (
            <Mini title="Base 100" hint="desempenho relativo nas datas em comum"
              legend={<><i style={{ background: "var(--fg)" }} />{label}<i style={{ background: "var(--fg-subtle)" }} />{compare.label}</>}
              dates={dates} fmt={v => fmtN(v)}
              series={[
                { values: base.mine, color: "var(--fg)", kind: "line", label },
                { values: base.other, color: "var(--fg-subtle)", kind: "line", dash: "4 3", label: compare.label },
              ]} />
          ) : (
            <Mini title="Base 100" dates={dates} series={[]} />
          )}
        </div>
      </div>
    </section>
  );
}
