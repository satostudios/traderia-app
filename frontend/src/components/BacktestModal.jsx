import useEscapeKey from "../hooks/useEscapeKey";
import { useState, useEffect, useRef, Fragment } from "react";
import { createPortal } from "react-dom";
import { X, RefreshCw, TrendingUp, TrendingDown, BarChart2, ChevronLeft } from "lucide-react";
import { apiClient } from "../api/client";
import Flag from "./art/Flag";
import EmptyArt from "./art/EmptyArt";

const MARKET_META = {
  brasil:     { flag: "🇧🇷", name: "Brasil" },
  eua:        { flag: "🇺🇸", name: "EUA" },
  alemanha:   { flag: "🇩🇪", name: "Alemanha" },
  inglaterra: { flag: "🇬🇧", name: "Inglaterra" },
  japao:      { flag: "🇯🇵", name: "Japão" },
  turquia:    { flag: "🇹🇷", name: "Turquia" },
};

const MARKET_ORDER = ["brasil", "eua", "alemanha", "inglaterra", "japao", "turquia"];

function rateColor(wr) { return wr >= 50 ? "#34d399" : wr >= 40 ? "#f59e0b" : "#f87171"; }
function retColor(r)   { return r >= 0 ? "#34d399" : "#f87171"; }

function StatCard({ label, value, color }) {
  return (
    <div style={{ background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "4px", padding: "0.875rem", textAlign: "center" }}>
      <div style={{ fontSize: "0.6rem", textTransform: "uppercase", letterSpacing: "0.07em", color: "var(--fg-subtle)", marginBottom: "0.35rem" }}>{label}</div>
      <div style={{ fontSize: "1.25rem", fontWeight: 900, color: color || "var(--fg)" }}>{value}</div>
    </div>
  );
}

// ── Trades table ──────────────────────────────────────────────────────────────
function TradesTable({ trades }) {
  const [expanded, setExpanded] = useState(null);

  if (!trades || trades.length === 0) return <p style={{ color: "var(--fg-muted)", textAlign: "center", padding: "2rem 0" }}>Nenhum trade encontrado para este filtro.</p>;
  return (
    <div style={{ overflowX: "auto" }}>
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.78rem" }}>
        <thead>
          <tr style={{ borderBottom: "1px solid var(--border)" }}>
            {["Data", "Ticker", "Score", "Direção", "Entrada", "Atual", "Ganho %", ""].map(h => (
              <th key={h} style={{ padding: "0.5rem 0.6rem", textAlign: "left", color: "var(--fg-subtle)", fontWeight: 600, fontSize: "0.62rem", textTransform: "uppercase", whiteSpace: "nowrap" }}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {trades.map((t, i) => {
            const win = t.result === "win";
            const tie = t.result === "empate";
            const gc = tie ? "var(--fg-muted)" : win ? "#34d399" : "#f87171";
            const isExp = expanded === i;
            return (
              <Fragment key={i}>
                <tr onClick={() => setExpanded(isExp ? null : i)} style={{ borderBottom: isExp ? "none" : "1px solid var(--border)", background: i % 2 === 0 ? "transparent" : "var(--bg)", cursor: "pointer" }}>
                  <td style={{ padding: "0.45rem 0.6rem", color: "var(--fg-subtle)" }}>{t.date}</td>
                  <td style={{ padding: "0.45rem 0.6rem", fontWeight: 700 }}>{t.ticker}</td>
                  <td style={{ padding: "0.45rem 0.6rem", color: "#8b5cf6", fontWeight: 700 }}>{t.score}</td>
                  <td style={{ padding: "0.45rem 0.6rem" }}>
                    <span style={{ fontSize: "0.62rem", fontWeight: 700, padding: "0.12rem 0.4rem", borderRadius: "3px",
                      color: t.direction === "compra" ? "#34d399" : "#f87171",
                      background: t.direction === "compra" ? "#34d39915" : "#f8717115" }}>
                      {t.direction}
                    </span>
                  </td>
                  <td style={{ padding: "0.45rem 0.6rem", color: "var(--fg-muted)" }}>{t.entry_price.toLocaleString("pt-BR")}</td>
                  <td style={{ padding: "0.45rem 0.6rem", color: "var(--fg-muted)" }}>{t.current_price.toLocaleString("pt-BR")}</td>
                  <td style={{ padding: "0.45rem 0.6rem", fontWeight: 700, color: gc }}>{t.gain_pct > 0 ? "+" : ""}{t.gain_pct}%</td>
                  <td style={{ padding: "0.45rem 0.6rem" }}>
                    {tie ? <span style={{ color: "var(--fg-muted)", fontWeight: 700 }}>=</span> : win ? <TrendingUp size={13} style={{ color: "#34d399" }} /> : <TrendingDown size={13} style={{ color: "#f87171" }} />}
                  </td>
                </tr>
                {isExp && (
                  <tr style={{ background: i % 2 === 0 ? "transparent" : "var(--bg)", borderBottom: "1px solid var(--border)" }}>
                    <td colSpan={8} style={{ padding: "0 0.6rem 0.6rem", fontSize: "0.7rem", color: "var(--fg-subtle)", fontStyle: "italic" }}>
                      <div style={{ background: "var(--bg-card)", border: "1px solid var(--border)", borderRadius: "3px", padding: "0.5rem 0.75rem" }}>
                        <strong>Justificativa IA:</strong> {t.reason || "Sem detalhes disponíveis para este trade."}
                      </div>
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// ── Market detail view ────────────────────────────────────────────────────────
function MarketDetail({ marketKey, data, onBack }) {
  const meta = MARKET_META[marketKey] || { flag: "🌐", name: marketKey };
  return (
    <div>
      <button onClick={onBack} style={{ display: "flex", alignItems: "center", gap: "0.4rem", background: "none", border: "none", cursor: "pointer", color: "var(--fg-muted)", fontSize: "0.8rem", fontWeight: 600, marginBottom: "1rem", padding: 0 }}>
        <ChevronLeft size={15} /> Voltar
      </button>

      <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", marginBottom: "1.25rem" }}>
        <Flag market={marketKey} size={28} />
        <div style={{ fontWeight: 800, fontSize: "1rem" }}>{meta.name}</div>
      </div>

      <div className="grid-stats-5" style={{ marginBottom: "1.25rem" }}>
        <StatCard label="Trades" value={data.total} />
        <StatCard label="Win Rate" value={`${data.win_rate}%`} color={rateColor(data.win_rate)} />
        <StatCard label="Vitórias" value={data.wins} color="#34d399" />
        <StatCard label="Derrotas" value={data.losses ?? 0} color="#f87171" />
        <StatCard label="Retorno médio" value={`${data.avg_return > 0 ? "+" : ""}${data.avg_return}%`} color={retColor(data.avg_return)} />
      </div>

      <TradesTable trades={data.trades} />
    </div>
  );
}

// ── Market grid ───────────────────────────────────────────────────────────────
function MarketGrid({ byMarket, globalSummary, onSelect }) {
  const s = globalSummary;
  return (
    <>
      {/* Global summary */}
      <div className="grid-stats-5" style={{ marginBottom: "1.5rem" }}>
        <StatCard label="Total" value={s.total} />
        <StatCard label="Win Rate" value={`${s.win_rate}%`} color={rateColor(s.win_rate)} />
        <StatCard label="Vitórias" value={s.wins} color="#34d399" />
        <StatCard label="Derrotas" value={s.losses ?? 0} color="#f87171" />
        <StatCard label="Retorno médio" value={`${s.avg_return > 0 ? "+" : ""}${s.avg_return}%`} color={retColor(s.avg_return)} />
      </div>

      <div style={{ fontSize: "0.7rem", color: "var(--fg-subtle)", marginBottom: "0.875rem" }}>
        Clique em um mercado para ver os trades detalhados
      </div>

      {/* Flag grid */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: "0.75rem" }}>
        {MARKET_ORDER.map(key => {
          const m = byMarket[key];
          const meta = MARKET_META[key];
          if (!m) return (
            <div key={key} style={{ background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "4px", padding: "1rem", textAlign: "center", opacity: 0.4 }}>
              <div style={{ display: "grid", placeItems: "center", marginBottom: "0.4rem" }}><Flag market={key} size={30} /></div>
              <div style={{ fontSize: "0.78rem", fontWeight: 700 }}>{meta.name}</div>
              <div style={{ fontSize: "0.65rem", color: "var(--fg-subtle)", marginTop: "0.25rem" }}>Sem dados</div>
            </div>
          );
          const wr = m.win_rate;
          const color = rateColor(wr);
          return (
            <button key={key} onClick={() => onSelect(key)} style={{
              background: "var(--bg)", border: `1px solid ${color}30`,
              borderRadius: "4px", padding: "1rem", cursor: "pointer",
              textAlign: "center", display: "flex", flexDirection: "column", alignItems: "center", gap: "0.35rem",
            }}>
              <Flag market={key} size={30} />
              <span style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--fg)" }}>{meta.name}</span>
              <span style={{ fontSize: "0.68rem", color: "var(--fg-subtle)" }}>{m.total} trades</span>
              <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap", justifyContent: "center" }}>
                <span style={{ fontSize: "0.68rem", fontWeight: 800, color, background: `${color}15`, border: `1px solid ${color}30`, borderRadius: "3px", padding: "0.1rem 0.4rem" }}>
                  {wr}% win
                </span>
                <span style={{ fontSize: "0.68rem", fontWeight: 700, color: retColor(m.avg_return), background: `${retColor(m.avg_return)}15`, border: `1px solid ${retColor(m.avg_return)}30`, borderRadius: "3px", padding: "0.1rem 0.4rem" }}>
                  {m.avg_return > 0 ? "+" : ""}{m.avg_return}%
                </span>
              </div>
            </button>
          );
        })}
      </div>
    </>
  );
}

// ── Main modal ────────────────────────────────────────────────────────────────
export default function BacktestModal({ onClose }) {
  useEscapeKey(onClose);
  const [data, setData]         = useState(null);
  const [loading, setLoading]   = useState(true);
  const [error, setError]       = useState(null);
  const [days, setDays]         = useState(30);
  const [minScore, setMinScore] = useState(85);
  const [activeMarket, setActiveMarket] = useState(null);

  // Evita repetir a mesma consulta a cada clique nos filtros e impede que
  // uma resposta antiga sobrescreva a seleção atual do usuário.
  const cache = useRef({});
  const requestId = useRef(0);

  const load = (d, s) => {
    const key = `${d}:${s}`;
    const seq = ++requestId.current;
    setActiveMarket(null);

    if (cache.current[key]) {
      setData(cache.current[key]);
      setError(null);
      setLoading(false);
      return;
    }

    setLoading(true); setError(null);
    apiClient.get(`/backtest?days=${d}&min_score=${s}`)
      .then(r => {
        cache.current[key] = r;
        if (seq !== requestId.current) return;
        setData(r); setLoading(false);
      })
      .catch(e => {
        if (seq !== requestId.current) return;
        setError(e.message); setLoading(false);
      });
  };

  useEffect(() => { load(days, minScore); }, []);

  return createPortal(
    <div onClick={onClose} style={{
      position: "fixed", inset: 0, zIndex: 9999,
      background: "rgba(0,0,0,0.65)",
      display: "flex", alignItems: "center", justifyContent: "center",
      padding: "1rem",
    }}>
      <div onClick={e => e.stopPropagation()} style={{
        background: "var(--bg-card)", border: "1px solid var(--border)",
        borderRadius: "4px", padding: "1.25rem", width: "100%",
        maxWidth: "780px", maxHeight: "88vh", overflowY: "auto",
        boxShadow: "0 32px 80px rgba(0,0,0,0.5)", color: "var(--fg)",
      }}>

        {/* Header */}
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "1.5rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            <div style={{ background: "#8b5cf615", border: "1px solid #8b5cf630", borderRadius: "3px", padding: "0.5rem" }}>
              <BarChart2 size={22} style={{ color: "#8b5cf6" }} />
            </div>
            <div>
              <div style={{ fontWeight: 900, fontSize: "1.1rem" }}>Backtesting — Screener</div>
              <div style={{ fontSize: "0.7rem", color: "var(--fg-subtle)" }}>Recomendações passadas vs preços atuais</div>
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
            <button
              onClick={() => { cache.current = {}; load(days, minScore); }}
              title="Recarregar resultados"
              style={{ background: "none", border: "1px solid var(--border)", borderRadius: "3px", padding: "0.4rem 0.6rem", cursor: "pointer", color: "var(--fg-muted)" }}
            >
              <RefreshCw size={16} />
            </button>
            <button onClick={onClose} style={{ background: "none", border: "1px solid var(--border)", borderRadius: "3px", padding: "0.4rem 0.6rem", cursor: "pointer", color: "var(--fg-muted)" }}>
              <X size={16} />
            </button>
          </div>
        </div>

        {/* Filters */}
        <div style={{ display: "flex", gap: "0.75rem", marginBottom: "1.5rem", flexWrap: "wrap" }}>
          {[30, 60, 90].map(d => (
            <button key={d} onClick={() => { setDays(d); load(d, minScore); }}
              style={{ padding: "0.35rem 0.875rem", borderRadius: "3px", border: "1px solid var(--border)", cursor: "pointer", fontSize: "0.78rem", fontWeight: 600,
                background: days === d ? "#8b5cf620" : "var(--bg)", color: days === d ? "#8b5cf6" : "var(--fg-muted)",
                borderColor: days === d ? "#8b5cf640" : "var(--border)" }}>
              {d} dias
            </button>
          ))}
          <div style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap", justifyContent: "flex-end" }}>
            <span
              title="Confiança do consenso das IAs — não é taxa de acerto"
              style={{ fontSize: "0.72rem", color: "var(--fg-subtle)" }}
            >
              Confiança IA mín.
            </span>
            {[50, 60, 70, 75, 85, 90].map(sc => (
              <button key={sc} onClick={() => { setMinScore(sc); load(days, sc); }}
                style={{ padding: "0.35rem 0.75rem", borderRadius: "3px", border: "1px solid var(--border)", cursor: "pointer", fontSize: "0.78rem", fontWeight: 600,
                  background: minScore === sc ? "#8b5cf620" : "var(--bg)", color: minScore === sc ? "#8b5cf6" : "var(--fg-muted)",
                  borderColor: minScore === sc ? "#8b5cf640" : "var(--border)" }}>
                {sc}%
              </button>
            ))}
          </div>
        </div>

        {loading && (
          <div style={{ textAlign: "center", padding: "3rem 0" }}>
            <RefreshCw size={28} style={{ animation: "spin 1s linear infinite", color: "#8b5cf6", margin: "0 auto 0.75rem" }} />
            <p style={{ color: "var(--fg-subtle)", fontSize: "0.875rem" }}>Carregando resultados...</p>
          </div>
        )}

        {error && <p style={{ color: "#f87171", textAlign: "center", padding: "2rem 0" }}>{error}</p>}

        {data && !loading && data.summary.total === 0 && (
          <EmptyArt kind="semSinais" title={`Nenhuma recomendação atingiu confiança ≥ ${minScore}% nos últimos ${days} dias.`}>
            Só entram sinais que a IA aprovou, de dias anteriores. Tente um período maior ou uma confiança menor.
          </EmptyArt>
        )}

        {data && !loading && (
          activeMarket
            ? <MarketDetail marketKey={activeMarket} data={data.by_market[activeMarket]} onBack={() => setActiveMarket(null)} />
            : <MarketGrid byMarket={data.by_market || {}} globalSummary={data.summary} onSelect={setActiveMarket} />
        )}

        {data && !loading && (
          <p style={{ fontSize: "0.65rem", color: "var(--fg-subtle)", marginTop: "1.25rem", textAlign: "center" }}>
            {data.computed_at && `Calculado em ${new Date(data.computed_at).toLocaleString("pt-BR")} · `}
            Resultados históricos não garantem performance futura. Conteúdo educacional.
          </p>
        )}
      </div>
      <style>{`@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }`}</style>
    </div>,
    document.body
  );
}
