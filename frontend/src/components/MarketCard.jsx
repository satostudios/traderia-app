import { motion } from "framer-motion";
import { ArrowUpRight, ArrowDownRight, Minus } from "lucide-react";
import PriceChart from "./PriceChart";
import Flag from "./art/Flag";

export const MARKET_META = {
  brasil:     { flag: "🇧🇷", code: "BR", currency: "BRL", label: "Brasil",     index: "Ibovespa",   benchmark: "ibovespa" },
  eua:        { flag: "🇺🇸", code: "US", currency: "USD", label: "EUA",        index: "S&P 500",    benchmark: "sp500" },
  alemanha:   { flag: "🇩🇪", code: "DE", currency: "EUR", label: "Alemanha",   index: "DAX 40",     benchmark: "dax" },
  inglaterra: { flag: "🇬🇧", code: "GB", currency: "GBP", label: "Inglaterra", index: "FTSE 100",   benchmark: "ftse100" },
  japao:      { flag: "🇯🇵", code: "JP", currency: "JPY", label: "Japão",      index: "Nikkei 225", benchmark: "nikkei225" },
  turquia:    { flag: "🇹🇷", code: "TR", currency: "TRY", label: "Turquia",    index: "BIST 100",   benchmark: "bist100" },
  // Mercados extras: dados, gráfico, volatilidade, notícias e análise das IAs. Sem Screener (não há lista de ações).
  franca:     { flag: "🇫🇷", code: "FR", currency: "EUR", label: "França",     index: "CAC 40",     benchmark: "cac40",    extra: true },
  hongkong:   { flag: "🇭🇰", code: "HK", currency: "HKD", label: "Hong Kong",  index: "Hang Seng",  benchmark: "hangseng", extra: true },
  india:      { flag: "🇮🇳", code: "IN", currency: "INR", label: "Índia",      index: "Nifty 50",   benchmark: "nifty50",  extra: true },
  canada:     { flag: "🇨🇦", code: "CA", currency: "CAD", label: "Canadá",     index: "S&P/TSX",    benchmark: "tsx",      extra: true },
  coreia:     { flag: "🇰🇷", code: "KR", currency: "KRW", label: "Coreia do Sul", index: "KOSPI",   benchmark: "kospi",    extra: true },
  australia:  { flag: "🇦🇺", code: "AU", currency: "AUD", label: "Austrália",  index: "ASX 200",    benchmark: "asx200",   extra: true },
};

export const RISK = {
  muito_baixo: { label: "Muito baixo", color: "var(--up)" },
  baixo:       { label: "Baixo",       color: "var(--up)" },
  moderado:    { label: "Moderado",    color: "var(--warn)" },
  alto:        { label: "Alto",        color: "var(--down)" },
  muito_alto:  { label: "Muito alto",  color: "var(--down)" },
};

export const metaFor = (key) =>
  MARKET_META[key] || { flag: "🌐", code: "", currency: "", label: key, index: "", benchmark: "" };

// Índice principal pelo nome: a ordem das chaves muda entre relatórios
// (nos EUA o VIX pode vir antes do S&P 500).
export const benchmarkOf = (market) => {
  const indices = market?.indices || {};
  return indices[metaFor(market?.market_key).benchmark] || Object.values(indices)[0];
};

export const trendClass = (v) => (v > 0 ? "up" : v < 0 ? "down" : "flat");

export const fmtPct = (v, digits = 2) =>
  v == null ? "—" : `${v > 0 ? "+" : ""}${v.toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits })}%`;

// Card de um mercado: índice, preço, variação, gráfico e as métricas de risco.
// Clicar abre o mercado na aba Mercados (gráfico completo e dados).
export default function MarketCard({ market, volatility, onOpen, index = 0 }) {
  const meta = metaFor(market.market_key);
  const benchmark = benchmarkOf(market);
  const change = benchmark?.change_pct ?? 0;
  const vol = volatility?.volatility;
  const ret = volatility?.returns;
  const fear = vol?.fear_score ?? vol?.vix_score;
  const risk = RISK[vol?.risk_level];
  const Arrow = change > 0 ? ArrowUpRight : change < 0 ? ArrowDownRight : Minus;
  const color = change > 0 ? "var(--up)" : change < 0 ? "var(--down)" : "var(--fg-muted)";

  return (
    <motion.button
      className="mcard"
      onClick={() => onOpen(market.market_key)}
      aria-label={`${meta.label}: abrir gráfico e dados`}
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: index * 0.05, ease: [0.2, 0.8, 0.2, 1] }}
      whileHover={{ y: -2 }}
      whileTap={{ scale: 0.99 }}
    >
      <div className="mcard-head">
        <Flag market={market.market_key} size={26} />
        <div style={{ minWidth: 0 }}>
          <div className="mcard-name">{meta.label}</div>
          <div className="mcard-index">{meta.index}</div>
        </div>
        {risk && (
          <span className="risk-pill" style={{ color: risk.color, borderColor: `color-mix(in srgb, ${risk.color} 40%, transparent)` }}>
            {risk.label}
          </span>
        )}
        {meta.currency && <span className="cur">{meta.currency}</span>}
      </div>

      <div>
        <div className="mcard-price num">{benchmark?.current?.toLocaleString("pt-BR") ?? "—"}</div>
        <div className="mcard-row" style={{ marginTop: "0.25rem" }}>
          <span className={`pill num ${trendClass(change)}`}><Arrow size={12} />{fmtPct(change)}</span>
        </div>
      </div>

      <div className="mcard-chart">
        <PriceChart history={benchmark?.history} color={color} height={44} />
      </div>

      <div className="mcard-metrics">
        <div><span>Medo</span><b className="num">{fear != null ? fear.toFixed(1) : "—"}</b></div>
        <div><span title="Volatilidade anualizada">Vol./ano</span><b className="num">{vol?.annual_pct != null ? `${vol.annual_pct.toFixed(1)}%` : "—"}</b></div>
        <div><span>7 dias</span><b className={`num ${trendClass(ret?.weekly)}`}>{fmtPct(ret?.weekly, 1)}</b></div>
        <div><span>30 dias</span><b className={`num ${trendClass(ret?.monthly)}`}>{fmtPct(ret?.monthly, 1)}</b></div>
      </div>
    </motion.button>
  );
}
