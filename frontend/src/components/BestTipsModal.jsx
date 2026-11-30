import useEscapeKey from "../hooks/useEscapeKey";
import { useState, useEffect } from "react";
import { createPortal } from "react-dom";
import { X, RefreshCw, Star, ChevronLeft, ChevronRight, Trophy } from "lucide-react";
import { apiClient } from "../api/client";
import StockDetailModal from "./StockDetailModal";
import Flag from "./art/Flag";
import EmptyArt from "./art/EmptyArt";

const SCORE_COLOR = (s) => s >= 95 ? "#34d399" : s >= 90 ? "#3b82f6" : "#f59e0b";

const MARKET_ORDER = ["brasil", "eua", "alemanha", "inglaterra", "japao", "turquia"];

const avgOf = (tips = []) => (tips.length ? Math.round(tips.reduce((s, t) => s + (t.score || 0), 0) / tips.length) : 0);

// Do 1º ao último: maior nota primeiro; empate mantém a ordem original
const byScore = (tips = []) => tips.map((t, i) => [t, i])
  .sort((a, b) => (b[0].score || 0) - (a[0].score || 0) || a[1] - b[1]).map(([t]) => t);

function Pos({ n }) {
  return <span className="rank-pos num" aria-label={`${n}º lugar`}>{n}º</span>;
}

function ScoreBadge({ score }) {
  const color = SCORE_COLOR(score);
  return (
    <span style={{
      display: "inline-flex", alignItems: "center", gap: "0.25rem",
      fontSize: "0.72rem", fontWeight: 800, color,
      background: `${color}15`, border: `1px solid ${color}30`,
      borderRadius: "3px", padding: "0.15rem 0.45rem",
    }}>
      <Star size={9} fill={color} />{score}
    </span>
  );
}

// ── Market selector grid ──────────────────────────────────────────────────────
function MarketGrid({ byMarket, onSelect }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: "0.75rem" }}>
      {MARKET_ORDER.filter(k => byMarket[k])
        // mercados do 1º ao último pela nota média; sem ações vão para o fim
        .sort((a, b) => avgOf(byMarket[b].tips) - avgOf(byMarket[a].tips) || MARKET_ORDER.indexOf(a) - MARKET_ORDER.indexOf(b))
        .map((key, pos) => {
        const m = byMarket[key];
        const tips = m.tips || [];
        const avgScore = avgOf(tips);
        const color = SCORE_COLOR(avgScore);
        return (
          <button
            key={key}
            onClick={() => onSelect(key)}
            style={{
              background: "var(--bg)", border: `1px solid ${color}30`,
              borderRadius: "4px", padding: "1rem 0.875rem",
              cursor: "pointer", textAlign: "center",
              display: "flex", flexDirection: "column", alignItems: "center", gap: "0.4rem",
              transition: "border-color 0.15s", position: "relative",
            }}
          >
            {avgScore > 0 && <span style={{ position: "absolute", top: 8, left: 8 }}><Pos n={pos + 1} /></span>}
            <Flag emoji={m.flag} market={m.market_key} size={34} />
            <span style={{ fontSize: "0.78rem", fontWeight: 700, color: "var(--fg)" }}>{m.pais}</span>
            <span style={{ fontSize: "0.68rem", color: "var(--fg-subtle)" }}>{tips.length} ações</span>
            {avgScore > 0 && <ScoreBadge score={avgScore} />}
          </button>
        );
      })}
    </div>
  );
}

// ── Stock list for a market ───────────────────────────────────────────────────
function StockList({ market, onBack, onSelectStock }) {
  const tips = byScore(market.tips || []);
  return (
    <div>
      <button onClick={onBack} style={{ display: "flex", alignItems: "center", gap: "0.4rem", background: "none", border: "none", cursor: "pointer", color: "var(--fg-muted)", fontSize: "0.8rem", fontWeight: 600, marginBottom: "1rem", padding: 0 }}>
        <ChevronLeft size={15} /> Voltar
      </button>

      <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", marginBottom: "1rem" }}>
        <Flag emoji={market.flag} market={market.market_key} size={28} />
        <div>
          <div style={{ fontWeight: 800, fontSize: "1rem" }}>{market.pais}</div>
          {market.resumo_mercado && (
            <div style={{ fontSize: "0.72rem", color: "var(--fg-subtle)", marginTop: "0.1rem" }}>{market.resumo_mercado}</div>
          )}
        </div>
      </div>

      {tips.length === 0 && (
        <EmptyArt kind="semAtivos" title="Nenhuma ação selecionada para este mercado hoje.">
          A IA não encontrou um setup que passasse nos filtros de risco.
        </EmptyArt>
      )}

      <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
        {tips.map((tip, i) => {
          const color = SCORE_COLOR(tip.score);
          return (
            <button
              key={i}
              onClick={() => onSelectStock(tip)}
              style={{
                background: `${color}05`, border: `1px solid ${color}25`,
                borderRadius: "4px", padding: "0.875rem 1rem",
                cursor: "pointer", textAlign: "left", width: "100%",
                display: "flex", alignItems: "center", justifyContent: "space-between",
                gap: "0.75rem",
              }}
            >
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.25rem" }}>
                  <Pos n={i + 1} />
                  <span style={{ fontWeight: 900, fontSize: "0.95rem", color: "var(--fg)" }}>{tip.ticker}</span>
                  <span style={{ fontSize: "0.7rem", color: "var(--fg-subtle)", fontWeight: 500 }}>{tip.nome}</span>
                </div>
                <div style={{ fontSize: "0.7rem", color: "var(--fg-subtle)" }}>
                  {tip.setor}
                  {/* setor "Blue chips" cobre relatórios antigos, gravados antes do campo fallback */}
                  {(tip.fallback || tip.setor === "Blue chips") && (
                    <span
                      title="A IA não indicou ações para este mercado; este ativo veio da lista fixa de blue chips (o setup de entrada/stop ainda é da IA)."
                      style={{ marginLeft: "0.5rem", fontSize: "0.62rem", fontWeight: 700, padding: "0.1rem 0.4rem", borderRadius: "3px", color: "#f59e0b", background: "#f59e0b15", border: "1px solid #f59e0b30" }}
                    >
                      Reserva · não escolhido pela IA
                    </span>
                  )}
                </div>
                {tip.entrada && (
                  <div style={{ fontSize: "0.7rem", color: "var(--fg-muted)", marginTop: "0.2rem" }}>
                    Entrada: <strong>{tip.entrada?.toLocaleString("pt-BR", { maximumFractionDigits: 2 })}</strong>
                    {" · "}Stop: <strong style={{ color: "#f87171" }}>{tip.stop?.toLocaleString("pt-BR", { maximumFractionDigits: 2 })}</strong>
                    {tip.risco_retorno && <span style={{ color: SCORE_COLOR(tip.score) }}> · R/R {tip.risco_retorno}</span>}
                  </div>
                )}
              </div>
              <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: "0.3rem", flexShrink: 0 }}>
                <ScoreBadge score={tip.score} />
                <span style={{ fontSize: "0.65rem", color: "var(--fg-subtle)" }}>Ver detalhes <ChevronRight size={11} style={{ verticalAlign: -2 }} /></span>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}

// ── Main modal ────────────────────────────────────────────────────────────────
export default function BestTipsModal({ onClose }) {
  useEscapeKey(onClose);
  const [data, setData]           = useState(null);
  const [loading, setLoading]     = useState(true);
  const [error, setError]         = useState(null);
  const [activeMarket, setActiveMarket] = useState(null); // market_key
  const [activeStock, setActiveStock]   = useState(null); // tip object

  useEffect(() => {
    apiClient.get("/best-tips")
      .then(d => { setData(d); setLoading(false); })
      .catch(e => { setError(e.message); setLoading(false); });
  }, []);

  const byMarket = data?.by_market || {};
  const currentMarket = activeMarket ? byMarket[activeMarket] : null;

  return createPortal(
    <>
      <div onClick={onClose} style={{
        position: "fixed", inset: 0, zIndex: 9999,
        background: "rgba(0,0,0,0.65)",
        display: "flex", alignItems: "center", justifyContent: "center",
        padding: "1rem",
      }}>
        <div onClick={e => e.stopPropagation()} style={{
          background: "var(--bg-card)", border: "1px solid var(--border)",
          borderRadius: "4px", padding: "1.25rem", width: "100%",
          maxWidth: "560px", maxHeight: "88vh", overflowY: "auto",
          boxShadow: "0 32px 80px rgba(0,0,0,0.5)", color: "var(--fg)",
        }}>
          {/* Header */}
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "1.5rem" }}>
            <div>
              <div style={{ fontWeight: 900, fontSize: "1.1rem", display: "flex", alignItems: "center", gap: "0.6rem" }}><span className="ico-box"><Trophy size={17} /></span>AI Best Tips</div>
              <div style={{ fontSize: "0.7rem", color: "var(--fg-subtle)", marginTop: "0.15rem" }}>
                Até 5 ações por mercado · Score de seleção da IA · Setup validado com preços reais
              </div>
            </div>
            <button onClick={onClose} style={{ background: "none", border: "1px solid var(--border)", borderRadius: "3px", padding: "0.4rem 0.6rem", cursor: "pointer", color: "var(--fg-muted)" }}>
              <X size={16} />
            </button>
          </div>

          {loading && (
            <div style={{ textAlign: "center", padding: "3rem 0" }}>
              <RefreshCw size={28} style={{ animation: "spin 1s linear infinite", color: "#3b82f6", margin: "0 auto 0.75rem" }} />
              <p style={{ color: "var(--fg-subtle)", fontSize: "0.875rem" }}>Analisando 6 mercados globais...</p>
            </div>
          )}

          {error && <p style={{ color: "#f87171", textAlign: "center", padding: "2rem 0" }}>{error}</p>}

          {data && !loading && (
            activeMarket
              ? <StockList
                  market={currentMarket}
                  onBack={() => setActiveMarket(null)}
                  onSelectStock={setActiveStock}
                />
              : <MarketGrid byMarket={byMarket} onSelect={setActiveMarket} />
          )}
        </div>
      </div>

      {/* Stock detail — z-index above the market modal */}
      {activeStock && currentMarket && (
        <StockDetailModal
          tip={activeStock}
          flag={currentMarket.flag}
          pais={currentMarket.pais}
          onClose={() => setActiveStock(null)}
        />
      )}

      <style>{`@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }`}</style>
    </>,
    document.body
  );
}
