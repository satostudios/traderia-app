import useEscapeKey from "../hooks/useEscapeKey";
import { createPortal } from "react-dom";
import { X, TrendingUp, AlertTriangle } from "lucide-react";

const SENTIMENT_COLOR = {
  otimista:   "#34d399",
  pessimista: "#f87171",
  neutro:     "#f59e0b",
};

export default function RecommendationsModal({ marketData, label, flag, onClose }) {
  useEscapeKey(onClose);
  const { sentimento, score, resumo, oportunidades = [], riscos = [] } = marketData;
  const color = SENTIMENT_COLOR[sentimento] || "#94a3b8";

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
        maxWidth: "480px", maxHeight: "80vh", overflowY: "auto",
        boxShadow: "0 32px 80px rgba(0,0,0,0.5)", color: "var(--fg)",
      }}>
        {/* Header */}
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "1.5rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            <span style={{ fontSize: 28 }}>{flag}</span>
            <div>
              <div style={{ fontWeight: 900, fontSize: "1.1rem" }}>{label}</div>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginTop: "0.2rem" }}>
                <span style={{ fontSize: "0.7rem", fontWeight: 700, textTransform: "uppercase", color, background: `${color}18`, padding: "0.15rem 0.5rem", borderRadius: "3px" }}>
                  {sentimento}
                </span>
                <span style={{ fontSize: "0.7rem", color: "var(--fg-subtle)" }}>Score {score}</span>
              </div>
            </div>
          </div>
          <button onClick={onClose} style={{
            background: "none", border: "1px solid var(--border)", borderRadius: "3px",
            padding: "0.4rem 0.6rem", cursor: "pointer", color: "var(--fg-muted)",
          }}><X size={16} /></button>
        </div>

        {/* Resumo */}
        {resumo && (
          <div style={{ background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "4px", padding: "1rem 1.25rem", marginBottom: "1.25rem" }}>
            <p style={{ fontSize: "0.85rem", lineHeight: 1.6, color: "var(--fg-muted)", margin: 0 }}>{resumo}</p>
          </div>
        )}

        {/* Oportunidades */}
        {oportunidades.length > 0 && (
          <div style={{ marginBottom: "1.25rem" }}>
            <div style={{ fontSize: "0.7rem", color: "#34d399", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: "0.6rem", display: "flex", alignItems: "center", gap: "0.4rem" }}>
              <TrendingUp size={11} /> Oportunidades
            </div>
            {oportunidades.map((o, i) => (
              <div key={i} style={{ fontSize: "0.82rem", color: "var(--fg-muted)", padding: "0.4rem 0.75rem", borderLeft: "2px solid #34d39940", marginBottom: "0.35rem" }}>{o}</div>
            ))}
          </div>
        )}

        {/* Riscos */}
        {riscos.length > 0 && (
          <div>
            <div style={{ fontSize: "0.7rem", color: "#f87171", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: "0.6rem", display: "flex", alignItems: "center", gap: "0.4rem" }}>
              <AlertTriangle size={11} /> Riscos
            </div>
            {riscos.map((r, i) => (
              <div key={i} style={{ fontSize: "0.82rem", color: "var(--fg-muted)", padding: "0.4rem 0.75rem", borderLeft: "2px solid #f8717140", marginBottom: "0.35rem" }}>{r}</div>
            ))}
          </div>
        )}
      </div>
    </div>,
    document.body
  );
}
