import { useEffect, useId, useRef, useState } from "react";

// Mini gráfico dos cards (SVG próprio):
// - a linha e a área se apagam num degradê curto nas duas pontas;
// - uma micro cruz marca o último pregão (deixa claro que é um gráfico);
// - passar o mouse mostra o valor do pregão.
const PriceChart = ({ history, color = "var(--fg-muted)", height = 64 }) => {
  const id = useId().replace(/:/g, "");
  const wrap = useRef(null);
  const [width, setWidth] = useState(200);
  const [hover, setHover] = useState(null);

  useEffect(() => {
    if (!wrap.current || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.max(60, Math.floor(e.contentRect.width))));
    ro.observe(wrap.current);
    return () => ro.disconnect();
  }, []);

  if (!history || history.length < 2) return null;

  const prices = history.map(h => (typeof h === "object" ? (h.Close ?? h.c ?? h.val ?? 0) : h));
  const n = prices.length;
  const min = Math.min(...prices), max = Math.max(...prices);
  const pad = (max - min) * 0.18 || 1;
  const top = 6, bottom = height - 2;
  const x = (i) => (i / (n - 1)) * (width - 10) + 2;   // 8 px livres à direita para a cruz
  const y = (v) => top + (1 - (v - (min - pad)) / (max - min + 2 * pad)) * (bottom - top);
  const line = prices.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const area = `${line}L${x(n - 1).toFixed(1)},${height}L${x(0).toFixed(1)},${height}Z`;
  const lx = x(n - 1), ly = y(prices[n - 1]);
  const hi = hover;

  const onMove = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    const i = Math.round(((e.clientX - r.left - 2) / (width - 10)) * (n - 1));
    setHover(Math.max(0, Math.min(n - 1, i)));
  };

  return (
    <div ref={wrap} className="spark" style={{ height, position: "relative" }}
      onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
      <svg width={width} height={height} aria-hidden>
        <defs>
          {/* degradê das pontas: some à esquerda, quase inteiro à direita */}
          <linearGradient id={`edge${id}`} x1="0" y1="0" x2={width} y2="0" gradientUnits="userSpaceOnUse">
            <stop offset="0" stopColor="#fff" stopOpacity="0" />
            <stop offset="0.16" stopColor="#fff" stopOpacity="1" />
            <stop offset="0.9" stopColor="#fff" stopOpacity="1" />
            <stop offset="1" stopColor="#fff" stopOpacity="0.55" />
          </linearGradient>
          <mask id={`m${id}`}><rect width={width} height={height} fill={`url(#edge${id})`} /></mask>
          <linearGradient id={`fill${id}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor={color} stopOpacity="0.26" />
            <stop offset="1" stopColor={color} stopOpacity="0" />
          </linearGradient>
        </defs>
        <g mask={`url(#m${id})`}>
          <path d={area} fill={`url(#fill${id})`} />
          <path d={line} fill="none" stroke={color} strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="round" className="spark-line" pathLength={1} />
        </g>
        {/* micro cruz no último pregão */}
        <g className="spark-cross" stroke={color} strokeWidth="1">
          <line x1={lx - 4} x2={lx + 4} y1={ly} y2={ly} />
          <line x1={lx} x2={lx} y1={ly - 4} y2={ly + 4} />
          <circle cx={lx} cy={ly} r="1.6" fill="var(--bg-card)" />
        </g>
        {hi != null && (
          <g className="spark-hover">
            <line x1={x(hi)} x2={x(hi)} y1={0} y2={height} stroke="var(--fg-subtle)" strokeDasharray="2 2" />
            <circle cx={x(hi)} cy={y(prices[hi])} r="2.6" fill={color} stroke="var(--bg-card)" />
          </g>
        )}
      </svg>
      {hi != null && (
        <div className="spark-tip num" style={{ left: Math.min(Math.max(x(hi) - 30, 0), width - 64) }}>
          {prices[hi].toLocaleString("pt-BR", { maximumFractionDigits: 2 })}
        </div>
      )}
    </div>
  );
};

export default PriceChart;
