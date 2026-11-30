import useEscapeKey from "../hooks/useEscapeKey";
import { createPortal } from "react-dom";
import { X, Star, TrendingUp, TrendingDown, Target, ShieldAlert } from "lucide-react";
import Flag from "./art/Flag";

const SCORE_COLOR = (s) => s >= 95 ? "#34d399" : s >= 90 ? "#3b82f6" : "#f59e0b";

function Row({ label, value, color }) {
  if (value == null) return null;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.15rem" }}>
      <div style={{ fontSize: "0.62rem", textTransform: "uppercase", letterSpacing: "0.07em", color: "var(--fg-subtle)" }}>{label}</div>
      <div style={{ fontSize: "0.9rem", fontWeight: 700, color: color || "var(--fg)" }}>
        {typeof value === "number" ? value.toLocaleString("pt-BR", { maximumFractionDigits: 2 }) : value}
      </div>
    </div>
  );
}

export default function StockDetailModal({ tip, flag, pais, onClose }) {
  useEscapeKey(onClose);
  const color = SCORE_COLOR(tip.score);
  const isUp = tip.alvo1 > tip.entrada;

  return createPortal(
    <div onClick={onClose} style={{
      position: "fixed", inset: 0, zIndex: 10000,
      background: "rgba(0,0,0,0.72)",
      display: "flex", alignItems: "center", justifyContent: "center",
      padding: "1rem",
    }}>
      <div onClick={e => e.stopPropagation()} style={{
        background: "var(--bg-card)", border: "1px solid var(--border)",
        borderRadius: "4px", padding: "1.75rem", width: "100%",
        maxWidth: "480px", maxHeight: "88vh", overflowY: "auto",
        boxShadow: "0 32px 80px rgba(0,0,0,0.6)", color: "var(--fg)",
      }}>
        {/* Header */}
        <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", marginBottom: "1.25rem" }}>
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", marginBottom: "0.3rem" }}>
              <Flag emoji={flag} size={22} />
              <span style={{ fontWeight: 900, fontSize: "1.3rem" }}>{tip.ticker}</span>
              <div style={{
                display: "flex", alignItems: "center", gap: "0.25rem",
                fontSize: "0.78rem", fontWeight: 800, color,
                background: `${color}15`, border: `1px solid ${color}30`,
                borderRadius: "3px", padding: "0.15rem 0.5rem",
              }}>
                <Star size={10} fill={color} /> {tip.score}
              </div>
            </div>
            <div style={{ fontSize: "0.85rem", fontWeight: 600, color: "var(--fg-muted)" }}>{tip.nome}</div>
            <div style={{ fontSize: "0.72rem", color: "var(--fg-subtle)", marginTop: "0.2rem" }}>
              {pais} · {tip.setor}
            </div>
          </div>
          <button onClick={onClose} style={{ background: "none", border: "1px solid var(--border)", borderRadius: "3px", padding: "0.4rem 0.6rem", cursor: "pointer", color: "var(--fg-muted)", flexShrink: 0 }}>
            <X size={16} />
          </button>
        </div>

        {/* Context badges */}
        <div style={{ display: "flex", gap: "0.5rem", marginBottom: "1.25rem", flexWrap: "wrap" }}>
          {tip.tendencia_pais && (
            <span style={{ fontSize: "0.68rem", fontWeight: 700, padding: "0.2rem 0.6rem", borderRadius: "3px",
              color: tip.tendencia_pais === "alta" ? "#34d399" : tip.tendencia_pais === "baixa" ? "#f87171" : "#f59e0b",
              background: tip.tendencia_pais === "alta" ? "#34d39915" : tip.tendencia_pais === "baixa" ? "#f8717115" : "#f59e0b15",
              border: `1px solid ${tip.tendencia_pais === "alta" ? "#34d39930" : tip.tendencia_pais === "baixa" ? "#f8717130" : "#f59e0b30"}`,
            }}>
              País: {tip.tendencia_pais}
            </span>
          )}
          {tip.forca_setor && (
            <span style={{ fontSize: "0.68rem", fontWeight: 700, padding: "0.2rem 0.6rem", borderRadius: "3px",
              color: tip.forca_setor === "forte" ? "#34d399" : tip.forca_setor === "fraco" ? "#f87171" : "#f59e0b",
              background: tip.forca_setor === "forte" ? "#34d39915" : "#f59e0b15",
              border: `1px solid ${tip.forca_setor === "forte" ? "#34d39930" : "#f59e0b30"}`,
            }}>
              Setor: {tip.forca_setor}
            </span>
          )}
          {tip.horizonte && (
            <span style={{ fontSize: "0.68rem", fontWeight: 600, padding: "0.2rem 0.6rem", borderRadius: "3px", color: "var(--fg-muted)", border: "1px solid var(--border)", background: "var(--bg)" }}>
              ⏱ {tip.horizonte}
            </span>
          )}
        </div>

        {/* Trade levels */}
        <div style={{ background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "4px", padding: "1rem", marginBottom: "1rem" }}>
          <div style={{ fontSize: "0.65rem", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.08em", color: "var(--fg-subtle)", marginBottom: "0.875rem" }}>
            Níveis de Trade
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: "0.875rem" }}>
            <Row label="Preço Atual" value={tip.preco_atual} color="var(--fg)" />
            <Row label="Entrada" value={tip.entrada} color="#3b82f6" />
            <Row label="Stop Loss" value={tip.stop} color="#f87171" />
            <Row label="Alvo 1" value={tip.alvo1} color="#34d399" />
            <Row label="Alvo 2" value={tip.alvo2} color="#34d399" />
            <Row label="R/R" value={tip.risco_retorno} color={color} />
            {tip.rsi != null && <Row label="RSI (14)" value={tip.rsi?.toFixed(1)} color={tip.rsi > 65 ? "#f87171" : tip.rsi < 40 ? "#34d399" : "var(--fg-muted)"} />}
            {tip.atr_pct != null && <Row label="ATR %" value={`${tip.atr_pct?.toFixed(2)}%`} color="var(--fg-muted)" />}
          </div>
        </div>

        {/* Visual price bar */}
        {tip.entrada && tip.stop && tip.alvo1 && (
          <PriceBar entrada={tip.entrada} stop={tip.stop} alvo1={tip.alvo1} alvo2={tip.alvo2} />
        )}

        {/* Justificativa */}
        <div style={{ padding: "0.875rem", background: `${color}08`, border: `1px solid ${color}20`, borderRadius: "4px", marginBottom: "1rem" }}>
          <div style={{ fontSize: "0.62rem", fontWeight: 700, textTransform: "uppercase", color, marginBottom: "0.4rem" }}>Análise</div>
          <p style={{ fontSize: "0.82rem", color: "var(--fg-muted)", margin: 0, lineHeight: 1.6 }}>{tip.justificativa}</p>
        </div>

        <p style={{ fontSize: "0.65rem", color: "var(--fg-subtle)", textAlign: "center", margin: 0 }}>
          Conteúdo educacional. Não constitui recomendação de investimento.
        </p>
      </div>
    </div>,
    document.body
  );
}

function PriceBar({ entrada, stop, alvo1, alvo2 }) {
  const min = Math.min(stop, entrada, alvo1, alvo2 ?? alvo1) * 0.995;
  const max = Math.max(stop, entrada, alvo1, alvo2 ?? alvo1) * 1.005;
  const range = max - min;
  const pct = (v) => `${((v - min) / range) * 100}%`;

  const points = [
    { v: stop,    label: "Stop",    color: "#f87171" },
    { v: entrada, label: "Entrada", color: "#3b82f6" },
    { v: alvo1,   label: "Alvo 1",  color: "#34d399" },
    ...(alvo2 ? [{ v: alvo2, label: "Alvo 2", color: "#10b981" }] : []),
  ].sort((a, b) => a.v - b.v);

  return (
    <div style={{ marginBottom: "1rem", padding: "0.875rem", background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "4px" }}>
      <div style={{ fontSize: "0.62rem", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.08em", color: "var(--fg-subtle)", marginBottom: "0.75rem" }}>
        Mapa de Preços
      </div>
      <div style={{ position: "relative", height: "6px", background: "var(--border)", borderRadius: "3px", margin: "0.5rem 0 1.5rem" }}>
        {points.map(({ v, color }) => (
          <div key={v} style={{
            position: "absolute", left: pct(v),
            width: "12px", height: "12px", borderRadius: "50%",
            background: color, border: "2px solid var(--bg-card)",
            top: "50%", transform: "translate(-50%, -50%)",
          }} />
        ))}
      </div>
      <div style={{ display: "flex", justifyContent: "space-between" }}>
        {points.map(({ v, label, color }) => (
          <div key={v} style={{ textAlign: "center" }}>
            <div style={{ fontSize: "0.6rem", color, fontWeight: 700 }}>{label}</div>
            <div style={{ fontSize: "0.72rem", color: "var(--fg-muted)", fontWeight: 600 }}>
              {v.toLocaleString("pt-BR", { maximumFractionDigits: 2 })}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
