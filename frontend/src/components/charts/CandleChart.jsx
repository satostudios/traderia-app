import { useEffect, useMemo, useRef, useState } from "react";
import { sma, macd } from "./indicators";

const fmt = (v, d = 2) =>
  v == null || Number.isNaN(v) ? "—" : v.toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d });
const fmtVol = (v) =>
  !v ? "—" : v >= 1e9 ? `${fmt(v / 1e9, 2)} bi` : v >= 1e6 ? `${fmt(v / 1e6, 1)} mi` : v.toLocaleString("pt-BR");
const fmtDate = (d) => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}` : "");

export const MA_STYLES = [
  { n: 9, color: "var(--fg)" },
  { n: 21, color: "var(--accent)" },
];

const AXIS_W = 66;
const PAD_TOP = 8;

/**
 * Gráfico do índice: velas (ou linha) + médias móveis, volume e MACD em painéis
 * separados, no estilo de terminal. Passar o mouse mostra os valores do pregão.
 */
export default function CandleChart({ bars, mode = "candles", showMA = true, showVolume = true, showMacd = true }) {
  const wrap = useRef(null);
  const [width, setWidth] = useState(720);
  const [hover, setHover] = useState(null);

  useEffect(() => {
    if (!wrap.current || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.max(320, Math.floor(e.contentRect.width))));
    ro.observe(wrap.current);
    return () => ro.disconnect();
  }, []);

  const closes = useMemo(() => bars.map(b => b.c), [bars]);
  const mas = useMemo(() => MA_STYLES.map(m => ({ ...m, values: sma(closes, m.n) })), [closes]);
  const md = useMemo(() => macd(closes), [closes]);
  const hasVolume = bars.some(b => b.v > 0);
  const macdOn = showMacd && md.enough;
  const volOn = showVolume && hasVolume;

  const PRICE_H = 260, VOL_H = volOn ? 64 : 0, MACD_H = macdOn ? 84 : 0, GAP = 26;
  const height = PAD_TOP + PRICE_H + (volOn ? GAP + VOL_H : 0) + (macdOn ? GAP + MACD_H : 0) + 20;
  const plotW = width - AXIS_W;
  const n = bars.length;
  const step = plotW / Math.max(n, 1);
  const bodyW = Math.max(2, Math.min(14, step * 0.62));
  const x = (i) => i * step + step / 2;

  // Escala de preço inclui as médias visíveis para nenhuma linha sair do quadro
  const priceVals = bars.flatMap(b => [b.h, b.l]).concat(showMA ? mas.flatMap(m => m.values.filter(v => v != null)) : []);
  const pMax = Math.max(...priceVals), pMin = Math.min(...priceVals);
  const pPad = (pMax - pMin) * 0.06 || 1;
  const yP = (v) => PAD_TOP + (1 - (v - (pMin - pPad)) / (pMax - pMin + 2 * pPad)) * PRICE_H;

  const volTop = PAD_TOP + PRICE_H + GAP;
  const vMax = Math.max(1, ...bars.map(b => b.v || 0));
  const yV = (v) => volTop + VOL_H - (v / vMax) * VOL_H;

  const macdTop = volTop + (volOn ? VOL_H + GAP : 0);
  const mVals = [...md.dif, ...md.dem, ...md.hist].filter(v => v != null);
  const mAbs = Math.max(1e-9, ...mVals.map(Math.abs));
  const yM = (v) => macdTop + MACD_H / 2 - (v / mAbs) * (MACD_H / 2 - 4);

  const linePath = (vals, yFn) => {
    let d = "", pen = false;
    vals.forEach((v, i) => {
      if (v == null) { pen = false; return; }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${yFn(v).toFixed(1)}`;
      pen = true;
    });
    return d;
  };

  const last = bars[n - 1];
  const hi = hover ?? n - 1;
  const hb = bars[hi];
  const up = (b) => b.c >= b.o;
  const ticks = [pMax, (pMax + pMin) / 2, pMin];
  const maxIdx = bars.findIndex(b => b.h === Math.max(...bars.map(z => z.h)));
  const minIdx = bars.findIndex(b => b.l === Math.min(...bars.map(z => z.l)));
  const dateTicks = n > 1 && bars[0].d ? [0, Math.floor(n / 2), n - 1] : [];

  const onMove = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    const i = Math.floor((e.clientX - r.left) / step);
    setHover(i >= 0 && i < n ? i : null);
  };

  if (!n) return <div className="chart-empty">Sem histórico de preços para este índice.</div>;

  return (
    // O contêiner observado pelo ResizeObserver fica estável; só o <svg> é recriado
    // (key) para repetir a animação. Recriar o contêiner deixava o observador preso
    // ao elemento antigo, que media 0 e encolhia o gráfico para 320 px.
    <div ref={wrap} className="candle-chart">
      {/* legenda: OHLC e médias do pregão sob o mouse (o último, se o mouse está fora) */}
      <div className="chart-legend-html num">
        {hb.d && <span className="lg-muted">{fmtDate(hb.d)}</span>}
        <span><span className="lg-muted">A</span> {fmt(hb.o)}</span>
        <span><span className="lg-muted">M</span> {fmt(hb.h)}</span>
        <span><span className="lg-muted">m</span> {fmt(hb.l)}</span>
        <span><span className="lg-muted">F</span> <span className={up(hb) ? "up" : "down"}>{fmt(hb.c)}</span></span>
        {showMA && mas.map(m => (
          <span key={m.n}><span style={{ color: m.color }}>MA({m.n})</span> <span className="lg-muted">{fmt(m.values[hi])}</span></span>
        ))}
      </div>
      <svg key={`${mode}-${n}-${bars[0]?.c}`} width={width} height={height} role="img" aria-label={`Gráfico de ${n} pregões`}
        onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
        {/* grade e eixo de preço */}
        {ticks.map((t, k) => (
          <g key={k}>
            <line x1={0} x2={plotW} y1={yP(t)} y2={yP(t)} className="grid" />
            <text x={plotW + 6} y={yP(t) + 4} className="axis">{fmt(t)}</text>
          </g>
        ))}

        {/* preço: velas ou linha */}
        {mode === "candles" ? bars.map((b, i) => (
          <g key={i} className={`candle ${up(b) ? "c-up" : "c-down"}`} style={{ animationDelay: `${i * 6}ms` }}>
            <line x1={x(i)} x2={x(i)} y1={yP(b.h)} y2={yP(b.l)} />
            <rect x={x(i) - bodyW / 2} width={bodyW} y={yP(Math.max(b.o, b.c))}
              height={Math.max(1, Math.abs(yP(b.o) - yP(b.c)))} />
          </g>
        )) : (
          <path d={linePath(closes, yP)} className="price-line" pathLength={1} />
        )}

        {/* médias móveis */}
        {showMA && mas.map(m => (
          <path key={m.n} d={linePath(m.values, yP)} className="ma-line" style={{ stroke: m.color }} pathLength={1} />
        ))}

        {/* máxima e mínima do período, como no gráfico de referência */}
        {maxIdx >= 0 && <text x={Math.min(x(maxIdx) + 6, plotW - 70)} y={yP(bars[maxIdx].h) - 4} className="axis mark">↙ {fmt(bars[maxIdx].h)}</text>}
        {minIdx >= 0 && <text x={Math.min(x(minIdx) + 6, plotW - 70)} y={yP(bars[minIdx].l) + 13} className="axis mark">↖ {fmt(bars[minIdx].l)}</text>}

        {/* último preço tracejado até o eixo */}
        <line x1={x(n - 1)} x2={plotW} y1={yP(last.c)} y2={yP(last.c)} className="last-line" />
        <rect x={plotW + 2} y={yP(last.c) - 9} width={AXIS_W - 4} height={18} className="last-tag" />
        <text x={plotW + 6} y={yP(last.c) + 4} className="last-txt">{fmt(last.c)}</text>

        {/* volume */}
        {volOn && (
          <g>
            <text x={0} y={volTop - 8} className="pane-label">Vol: <tspan className="pane-val">{fmtVol(hb.v)}</tspan></text>
            {bars.map((b, i) => (
              <rect key={i} className={`vol ${up(b) ? "c-up" : "c-down"}`} style={{ animationDelay: `${i * 6}ms` }}
                x={x(i) - bodyW / 2} width={bodyW} y={yV(b.v || 0)} height={volTop + VOL_H - yV(b.v || 0)} />
            ))}
          </g>
        )}

        {/* MACD 12/26/9 */}
        {macdOn && (
          <g>
            <text x={0} y={macdTop - 8} className="pane-label">
              DIF: <tspan className="pane-val">{fmt(md.dif[hi])}</tspan>  DEM: <tspan className="pane-val">{fmt(md.dem[hi])}</tspan>  MACD: <tspan className={md.hist[hi] >= 0 ? "up" : "down"}>{fmt(md.hist[hi])}</tspan>
            </text>
            <line x1={0} x2={plotW} y1={yM(0)} y2={yM(0)} className="grid" />
            {md.hist.map((v, i) => v == null ? null : (
              <rect key={i} className={`vol ${v >= 0 ? "c-up" : "c-down"}`}
                x={x(i) - bodyW / 2} width={bodyW} y={Math.min(yM(0), yM(v))} height={Math.max(1, Math.abs(yM(v) - yM(0)))} />
            ))}
            <path d={linePath(md.dif, yM)} className="ma-line" style={{ stroke: "var(--fg)" }} pathLength={1} />
            <path d={linePath(md.dem, yM)} className="ma-line" style={{ stroke: "var(--accent)" }} pathLength={1} />
          </g>
        )}

        {/* datas */}
        {dateTicks.map(i => (
          <text key={i} x={Math.min(Math.max(x(i) - 16, 0), plotW - 34)} y={height - 4} className="axis">{fmtDate(bars[i].d)}</text>
        ))}

        {/* cruz do mouse */}
        {hover != null && (
          <g className="crosshair">
            <line x1={x(hover)} x2={x(hover)} y1={PAD_TOP} y2={height - 20} />
            <line x1={0} x2={plotW} y1={yP(bars[hover].c)} y2={yP(bars[hover].c)} />
          </g>
        )}
      </svg>
      {showMacd && !md.enough && (
        <p className="chart-note">MACD precisa de pelo menos 35 pregões; este relatório tem {n}. A próxima análise já traz 90.</p>
      )}
    </div>
  );
}
