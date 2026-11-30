import { useEffect, useRef, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Newspaper, ScanSearch, ArrowUpRight, ArrowDownRight, Minus } from "lucide-react";
import CandleChart from "./charts/CandleChart";
import PeriodPanel from "./charts/PeriodPanel";
import { toBars } from "./charts/indicators";
import { metaFor, benchmarkOf, RISK, trendClass, fmtPct } from "./MarketCard";
import Flag from "./art/Flag";

const fmt = (v, d = 2) => (v == null ? "—" : v.toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d }));
const fmtVol = (v) => (!v ? "—" : v >= 1e9 ? `${fmt(v / 1e9, 2)} bi` : v >= 1e6 ? `${fmt(v / 1e6, 1)} mi` : v.toLocaleString("pt-BR"));

const BOLL_SIGNAL = {
  sobrecomprado: "Sobrecomprado", sobrevendido: "Sobrevendido", alta_volatilidade: "Alta volatilidade",
  "compressão_bollinger": "Compressão (movimento iminente)", neutro: "Neutro",
};

// Nomes legíveis dos índices secundários de cada país
const INDEX_LABEL = {
  ibovespa: "Ibovespa", dolar_brl: "Dólar (USD/BRL)", sp500: "S&P 500", nasdaq: "Nasdaq", dow_jones: "Dow Jones",
  vix: "VIX (medo nos EUA)", dax: "DAX 40", eur_usd: "Euro (EUR/USD)", ftse100: "FTSE 100", gbp_usd: "Libra (GBP/USD)",
  nikkei225: "Nikkei 225", usd_jpy: "Iene (USD/JPY)", bist100: "BIST 100", usd_try: "Lira (USD/TRY)",
  cac40: "CAC 40", hangseng: "Hang Seng", nifty50: "Nifty 50", usd_inr: "Rúpia (USD/INR)",
  tsx: "S&P/TSX", usd_cad: "Dólar canadense (USD/CAD)", kospi: "KOSPI", usd_krw: "Won (USD/KRW)",
  asx200: "ASX 200", aud_usd: "Dólar australiano (AUD/USD)",
};

function MarketTabs({ markets, current, onSelect }) {
  // Com 12 mercados a barra rola na horizontal: traz a aba ativa para a vista
  // (ex.: clicar no card da Austrália no painel).
  const bar = useRef(null);
  const drag = useRef(null);
  const [edges, setEdges] = useState({ left: false, right: false });

  const measure = () => {
    const el = bar.current;
    if (!el) return;
    setEdges({ left: el.scrollLeft > 2, right: el.scrollLeft + el.clientWidth < el.scrollWidth - 2 });
  };

  useEffect(() => {
    bar.current?.querySelector('[aria-selected="true"]')?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    measure();
  }, [current]);

  // Rodinha do mouse rola a barra na horizontal. Só segura a rolagem da
  // página enquanto a barra ainda tem para onde ir.
  useEffect(() => {
    const el = bar.current;
    if (!el) return;
    const onWheel = (e) => {
      const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
      const max = el.scrollWidth - el.clientWidth;
      if (max <= 0) return;
      if ((d < 0 && el.scrollLeft <= 0) || (d > 0 && el.scrollLeft >= max - 1)) return;
      e.preventDefault();
      el.scrollLeft += d;
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    window.addEventListener("resize", measure);
    measure();
    return () => { el.removeEventListener("wheel", onWheel); window.removeEventListener("resize", measure); };
  }, []);

  // Arrastar com o mouse também rola; um arraste não conta como clique na aba.
  const onPointerDown = (e) => {
    if (e.pointerType !== "mouse" || e.button !== 0) return;
    drag.current = { x: e.clientX, left: bar.current.scrollLeft, moved: false };
  };
  const onPointerMove = (e) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x;
    if (!d.moved && Math.abs(dx) < 5) return;
    d.moved = true;
    bar.current.classList.add("dragging");
    bar.current.scrollLeft = d.left - dx;
  };
  const endDrag = () => {
    bar.current?.classList.remove("dragging");
    setTimeout(() => { drag.current = null; }, 0);
  };
  const onClickCapture = (e) => {
    if (drag.current?.moved) { e.stopPropagation(); e.preventDefault(); }
  };

  return (
    <div className={`tabs-wrap${edges.left ? " fade-l" : ""}${edges.right ? " fade-r" : ""}`}>
    <div ref={bar} className="tabs" role="tablist" aria-label="Mercados" onScroll={measure}
      onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={endDrag}
      onPointerLeave={endDrag} onClickCapture={onClickCapture}>
      {markets.map(m => {
        const meta = metaFor(m.market_key);
        const ch = benchmarkOf(m)?.change_pct;
        const sel = m.market_key === current;
        return (
          <button key={m.market_key} role="tab" aria-selected={sel} className="tab" onClick={() => onSelect(m.market_key)}>
            {sel && <motion.span layoutId="tab-bg" className="tab-bg" transition={{ type: "spring", stiffness: 500, damping: 38 }} />}
            <span><Flag market={m.market_key} size={18} /></span>
            <span>{meta.label}</span>
            <span className={`num ${trendClass(ch)}`}>{fmtPct(ch)}</span>
          </button>
        );
      })}
    </div>
    </div>
  );
}

function CompareTable({ markets, volatility, consensus, current, onSelect }) {
  return (
    <div className="table-wrap">
      <table className="mtable">
        <thead>
          <tr>
            <th>Mercado</th>
            <th className="r">Preço</th>
            <th className="r">Dia</th>
            <th className="r">7 dias</th>
            <th className="r">30 dias</th>
            <th className="r">Vol. anual</th>
            <th>Medo (0–100)</th>
            <th>Leitura da IA</th>
          </tr>
        </thead>
        <tbody>
          {markets.map(m => {
            const key = m.market_key;
            const meta = metaFor(key);
            const b = benchmarkOf(m);
            const vol = volatility?.[key]?.volatility;
            const ret = volatility?.[key]?.returns;
            const fear = vol?.fear_score ?? vol?.vix_score;
            const risk = RISK[vol?.risk_level];
            return (
              <tr key={key} onClick={() => onSelect(key)} style={{ cursor: "pointer" }}
                aria-selected={key === current} className={key === current ? "row-sel" : ""}>
                <td><div className="cell-market"><Flag market={key} size={20} />{meta.label}<span>{meta.index}</span></div></td>
                <td className="r num">{fmt(b?.current)}</td>
                <td className={`r num ${trendClass(b?.change_pct)}`}>{fmtPct(b?.change_pct)}</td>
                <td className={`r num ${trendClass(ret?.weekly)}`}>{fmtPct(ret?.weekly, 1)}</td>
                <td className={`r num ${trendClass(ret?.monthly)}`}>{fmtPct(ret?.monthly, 1)}</td>
                <td className="r num">{vol?.annual_pct != null ? `${vol.annual_pct.toFixed(1)}%` : "—"}</td>
                <td>
                  {fear != null ? (
                    <div className="fear" title={risk ? `Risco ${risk.label.toLowerCase()}` : undefined}>
                      <div className="fear-bar"><span style={{ width: `${Math.min(fear, 100)}%`, background: risk?.color || "var(--fg-muted)" }} /></div>
                      <span className="num">{Math.round(fear)}</span>
                    </div>
                  ) : "—"}
                </td>
                <td style={{ color: "var(--fg-muted)", textTransform: "capitalize" }}>{consensus.mercados?.[key]?.sentimento || "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default function MarketsView({ markets, volatility, consensus, marketKey, onSelect, onNews, onScreener }) {
  const [mode, setMode] = useState("candles");
  const [showMA, setShowMA] = useState(true);
  const [showVolume, setShowVolume] = useState(true);
  const [showMacd, setShowMacd] = useState(true);

  const market = markets.find(m => m.market_key === marketKey) || markets[0];
  if (!market) return <div className="state"><p>Nenhum mercado neste relatório.</p></div>;

  const key = market.market_key;
  const meta = metaFor(key);
  const b = benchmarkOf(market);
  const bars = toBars(b);
  const v = volatility?.[key];
  const vol = v?.volatility;
  const ret = v?.returns;
  const risk = RISK[vol?.risk_level];
  const reading = consensus.mercados?.[key];
  const prevClose = bars.length > 1 ? bars[bars.length - 2].c : null;
  const Arrow = b?.change_pct > 0 ? ArrowUpRight : b?.change_pct < 0 ? ArrowDownRight : Minus;
  const others = Object.entries(market.indices || {}).filter(([k, i]) => i !== b && !i.error);
  // Base 100: compara com o S&P 500 (ou com o Ibovespa, quando o mercado aberto é o dos EUA)
  const refKey = key === "eua" ? "brasil" : "eua";
  const refMarket = markets.find(m => m.market_key === refKey);
  const compare = refMarket ? { label: metaFor(refKey).index, bars: toBars(benchmarkOf(refMarket)) } : null;

  return (
    <>
      <MarketTabs markets={markets} current={key} onSelect={onSelect} />

      <AnimatePresence mode="wait">
        <motion.div key={key} className="mk-layout"
          initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }}
          transition={{ duration: 0.22, ease: [0.2, 0.8, 0.2, 1] }}>

          <div className="mk-main">
          {/* gráfico */}
          <section className="panel" aria-label={`Gráfico de ${meta.index}`}>
            <div className="panel-head">
              <div className="mk-title">
                <Flag market={key} size={22} />
                <strong style={{ fontSize: 14 }}>{meta.index}</strong>
                <span style={{ color: "var(--fg-subtle)", fontSize: 12 }}>{meta.label} · {meta.currency}</span>
                <span className="price num">{fmt(b?.current)}</span>
                <span className={`pill num ${trendClass(b?.change_pct)}`}><Arrow size={12} />{fmtPct(b?.change_pct)}</span>
              </div>
              <div style={{ marginLeft: "auto", display: "flex", gap: "0.6rem", alignItems: "center", flexWrap: "wrap" }}>
                <div className="seg" role="group" aria-label="Tipo de gráfico">
                  <button aria-pressed={mode === "candles"} onClick={() => setMode("candles")}>Velas</button>
                  <button aria-pressed={mode === "line"} onClick={() => setMode("line")}>Linha</button>
                </div>
                <label className="toggle"><input type="checkbox" checked={showMA} onChange={e => setShowMA(e.target.checked)} />Médias 9/21</label>
                <label className="toggle"><input type="checkbox" checked={showVolume} onChange={e => setShowVolume(e.target.checked)} />Volume</label>
                <label className="toggle"><input type="checkbox" checked={showMacd} onChange={e => setShowMacd(e.target.checked)} />MACD</label>
              </div>
            </div>
            <div className="panel-body">
              <CandleChart bars={bars} mode={mode} showMA={showMA} showVolume={showVolume} showMacd={showMacd} />
            </div>
          </section>

          {/* números e mini gráficos do período, no espaço abaixo do gráfico */}
          <PeriodPanel bars={bars} label={meta.index} compare={compare} />
          </div>

          {/* dados do mercado */}
          <aside className="panel panel-body" aria-label="Dados do mercado">
            <div className="side-block side-actions">
              <button className="btn-ghost" onClick={() => onNews(key)}><Newspaper size={13} />Notícias</button>
              {!meta.extra && <button className="btn-ghost" onClick={() => onScreener(key)}><ScanSearch size={13} />Screener</button>}
            </div>
            <div className="side-block">
              <h3 className="side-title">Último pregão</h3>
              <dl className="kv">
                <dt>Abertura</dt><dd>{fmt(b?.open)}</dd>
                <dt>Máxima</dt><dd>{fmt(b?.high)}</dd>
                <dt>Mínima</dt><dd>{fmt(b?.low)}</dd>
                <dt>Fechamento</dt><dd>{fmt(b?.current)}</dd>
                <dt>Fech. anterior</dt><dd>{fmt(prevClose)}</dd>
                <dt>Volume</dt><dd>{fmtVol(b?.volume)}</dd>
              </dl>
            </div>

            <div className="side-block">
              <h3 className="side-title">Retornos</h3>
              <dl className="kv">
                <dt>Dia</dt><dd className={trendClass(ret?.daily)}>{fmtPct(ret?.daily)}</dd>
                <dt>7 dias</dt><dd className={trendClass(ret?.weekly)}>{fmtPct(ret?.weekly)}</dd>
                <dt>30 dias</dt><dd className={trendClass(ret?.monthly)}>{fmtPct(ret?.monthly)}</dd>
              </dl>
            </div>

            <div className="side-block">
              <h3 className="side-title">Volatilidade e risco</h3>
              <dl className="kv">
                <dt>Risco</dt><dd style={{ color: risk?.color }}>{risk?.label ?? "—"}</dd>
                <dt>Medo (0–100)</dt><dd>{fmt(vol?.fear_score ?? vol?.vix_score, 1)}</dd>
                <dt>Vol. anual</dt><dd>{vol?.annual_pct != null ? `${fmt(vol.annual_pct, 1)}%` : "—"}</dd>
                <dt>Vol. diária</dt><dd>{vol?.daily_pct != null ? `${fmt(vol.daily_pct, 2)}%` : "—"}</dd>
                <dt>ATR ({vol?.atr?.period ?? 14}d)</dt><dd>{vol?.atr?.value != null ? `${fmt(vol.atr.value)} (${fmt(vol.atr.pct)}%)` : "—"}</dd>
              </dl>
            </div>

            {vol?.bollinger && (
              <div className="side-block">
                <h3 className="side-title">Bandas de Bollinger (20d)</h3>
                <dl className="kv">
                  <dt>Superior</dt><dd>{fmt(vol.bollinger.upper)}</dd>
                  <dt>Média</dt><dd>{fmt(vol.bollinger.middle)}</dd>
                  <dt>Inferior</dt><dd>{fmt(vol.bollinger.lower)}</dd>
                  <dt>%B</dt><dd>{fmt(vol.bollinger.percent_b, 2)}</dd>
                  <dt>Largura</dt><dd>{fmt(vol.bollinger.bandwidth_pct, 2)}%</dd>
                  <dt>Sinal</dt><dd>{BOLL_SIGNAL[vol.bollinger.signal] || vol.bollinger.signal}</dd>
                </dl>
              </div>
            )}

            {others.length > 0 && (
              <div className="side-block">
                <h3 className="side-title">Outros indicadores do país</h3>
                <dl className="kv">
                  {others.map(([k, i]) => (
                    <FragmentRow key={k} label={INDEX_LABEL[k] || k} value={fmt(i.current)} change={i.change_pct} />
                  ))}
                </dl>
              </div>
            )}

            <div className="side-block">
              <h3 className="side-title">Leitura das IAs{reading?.sentimento ? `: ${reading.sentimento}` : ""}</h3>
              {reading ? (
                <>
                  {reading.resumo && <p style={{ margin: 0, fontSize: 12.5, color: "var(--fg-muted)" }}>{reading.resumo}</p>}
                  {reading.oportunidades?.length > 0 && (<><div className="side-title" style={{ marginTop: 8 }}>Oportunidades</div><ul className="list-dash">{reading.oportunidades.map((o, i) => <li key={i}>{o}</li>)}</ul></>)}
                  {reading.riscos?.length > 0 && (<><div className="side-title" style={{ marginTop: 8 }}>Riscos</div><ul className="list-dash">{reading.riscos.map((o, i) => <li key={i}>{o}</li>)}</ul></>)}
                </>
              ) : <p style={{ margin: 0, fontSize: 12.5, color: "var(--fg-subtle)" }}>
                {meta.extra
                  ? "Mercado acompanhado só com dados e notícias. A análise das IAs cobre os 6 mercados principais."
                  : "As IAs não analisaram este mercado nesta análise."}
              </p>}
            </div>

          </aside>
        </motion.div>
      </AnimatePresence>

      <section aria-labelledby="comparativo">
        <div className="section-head">
          <h2 className="section-title" id="comparativo">Comparativo dos {markets.length} mercados</h2>
          <p className="section-sub">Clique numa linha para abrir o mercado acima.</p>
        </div>
        <CompareTable markets={markets} volatility={volatility} consensus={consensus} current={key} onSelect={onSelect} />
      </section>
    </>
  );
}

function FragmentRow({ label, value, change }) {
  return (
    <>
      <dt>{label}</dt>
      <dd>{value} <span className={trendClass(change)} style={{ fontSize: 11.5 }}>{fmtPct(change)}</span></dd>
    </>
  );
}
