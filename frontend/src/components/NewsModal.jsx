import useEscapeKey from "../hooks/useEscapeKey";
import { useState, useEffect } from "react";
import { createPortal } from "react-dom";
import { X, ExternalLink, RefreshCw } from "lucide-react";
import { apiClient } from "../api/client";
import Flag from "./art/Flag";
import { MARKET_META } from "./MarketCard";

// O backend grava a fonte como texto ("source": "CNBC"); o NewsAPI usa {name}.
const sourceName = (a) => (typeof a.source === "string" ? a.source : a.source?.name) || "";
// Manchetes dos dias simulados apontam para um endereço .local que não existe: mostra sem link.
const linkOf = (a) => (a.url && !/^https?:\/\/[^/]+\.local(\/|$)/i.test(a.url) ? a.url : undefined);

// preload: no modo histórico, as notícias vêm do relatório daquele dia (sem nova busca).
export default function NewsModal({ market, label, flag, onClose, preload, dateLabel }) {
  useEscapeKey(onClose);
  const fixed = preload !== undefined;
  const [fetched, setData]   = useState(null);
  const [busy, setLoading]   = useState(!fixed);
  const [failed, setError]   = useState(null);

  useEffect(() => {
    if (fixed) return;
    // cada mercado abre um modal novo (key no Dashboard), então não há estado para zerar
    apiClient.get(`/news/${market}`)
      .then(d => { setData(d); setLoading(false); })
      .catch(e => { setError(e.message); setLoading(false); });
  }, [market, fixed]);

  const data = fixed ? preload : fetched;
  const loading = fixed ? false : busy;
  const error = fixed ? (!preload || preload.error ? "Não há notícias deste mercado nessa data." : null) : failed;

  const overlay = (
    <div
      onClick={onClose}
      style={{
        position: "fixed", inset: 0, zIndex: 9999,
        background: "rgba(0,0,0,0.65)",
        display: "flex", alignItems: "center", justifyContent: "center",
        padding: "1rem",
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          background: "var(--bg-card)",
          border: "1px solid var(--border)",
          borderRadius: "4px",
          padding: "1.25rem",
          width: "100%",
          maxWidth: "520px",
          maxHeight: "80vh",
          overflowY: "auto",
          boxShadow: "0 32px 80px rgba(0,0,0,0.5)",
          color: "var(--fg)",
        }}
      >
        {/* Header */}
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "1.5rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            <Flag market={market} emoji={flag} size={30} />
            <div>
              <div style={{ fontWeight: 900, fontSize: "1.1rem" }}>{label}</div>
              <div style={{ fontSize: "0.7rem", color: "var(--fg-subtle)", textTransform: "uppercase", letterSpacing: "0.08em" }}>
                {dateLabel ? `Notícias de ${dateLabel}` : "Impacto Econômico · IA"}
              </div>
            </div>
          </div>
          <button onClick={onClose} style={{
            background: "none", border: "1px solid var(--border)", borderRadius: "3px",
            padding: "0.4rem 0.6rem", cursor: "pointer", color: "var(--fg-muted)",
          }}>
            <X size={16} />
          </button>
        </div>

        {/* Body */}
        {loading && (
          <div style={{ textAlign: "center", padding: "3rem 0" }}>
            <RefreshCw size={28} style={{ animation: "spin 1s linear infinite", color: "#3b82f6", margin: "0 auto 0.75rem" }} />
            <p style={{ color: "var(--fg-subtle)", fontSize: "0.875rem" }}>Carregando análise...</p>
          </div>
        )}

        {error && (
          <p style={{ color: "#f87171", textAlign: "center", padding: "2rem 0" }}>{error}</p>
        )}

        {data && !loading && (
          <div>
            {/* AI Summary */}
            <div style={{
              background: "var(--bg)", border: "1px solid var(--border)",
              borderRadius: "4px", padding: "1.25rem", marginBottom: "1.5rem",
            }}>
              <div style={{ fontSize: "0.7rem", color: "#3b82f6", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: "0.5rem" }}>
                {MARKET_META[market]?.extra ? "Sobre estas notícias" : "Resumo IA"}
              </div>
              <p style={{ fontSize: "0.875rem", lineHeight: 1.7, color: "var(--fg-muted)" }}>
                {data.summary}
              </p>
            </div>

            {/* Headlines */}
            {data.articles?.length > 0 && (
              <div>
                <div style={{ fontSize: "0.7rem", color: "var(--fg-subtle)", textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: "0.75rem" }}>
                  Manchetes · {new Set(data.articles.map(sourceName).filter(Boolean)).size} jornais
                </div>
                {data.articles.map((a, i) => (
                  <a key={i} href={linkOf(a)} target="_blank" rel="noopener noreferrer"
                    style={{
                      display: "flex", alignItems: "flex-start", gap: "0.75rem",
                      padding: "0.75rem", borderRadius: "3px",
                      border: "1px solid var(--border)", marginBottom: "0.5rem",
                      textDecoration: "none", background: "transparent",
                    }}
                  >
                    <span style={{ fontSize: "0.7rem", fontWeight: 700, color: "var(--fg-subtle)", marginTop: 2, minWidth: 14 }}>{i + 1}</span>
                    <div style={{ flex: 1 }}>
                      <p style={{ fontSize: "0.8rem", fontWeight: 600, color: "var(--fg)", margin: 0, lineHeight: 1.4 }}>{a.title}</p>
                      {sourceName(a) && <p style={{ fontSize: "0.7rem", color: "var(--fg-subtle)", margin: "0.2rem 0 0" }}>{sourceName(a)}</p>}
                    </div>
                    {linkOf(a) && <ExternalLink size={12} style={{ color: "var(--fg-subtle)", flexShrink: 0, marginTop: 2 }} />}
                  </a>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      <style>{`@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }`}</style>
    </div>
  );

  return createPortal(overlay, document.body);
}
