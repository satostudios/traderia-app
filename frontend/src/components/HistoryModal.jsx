import useEscapeKey from "../hooks/useEscapeKey";
import { useState } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../api/client";
import { X, Calendar, Loader2, AlertCircle } from "lucide-react";
import EmptyArt from "./art/EmptyArt";

const SENTIMENT_CONFIG = {
  otimista:   { label: "Otimista", color: "#34d399", bg: "rgba(52, 211, 153, 0.1)" },
  pessimista: { label: "Pessimista", color: "#f87171", bg: "rgba(248, 113, 113, 0.1)" },
  neutro:     { label: "Neutro", color: "#fbbf24", bg: "rgba(251, 191, 36, 0.1)" },
};

const PERIODS = [
  { days: 30, label: "30 dias" },
  { days: 90, label: "3 meses" },
  { days: 180, label: "6 meses" },
  { days: 365, label: "1 ano" },
];

export default function HistoryModal({ onClose, onSelectDate }) {
  useEscapeKey(onClose);
  const [selectedDate, setSelectedDate] = useState(null);
  const [loadingDate, setLoadingDate] = useState(false);
  const [dateError, setDateError] = useState(null);
  const [days, setDays] = useState(90);
  const period = PERIODS.find(p => p.days === days);

  const { data: historyData, isLoading, isError } = useQuery({
    queryKey: ["history", days],
    queryFn: () => apiClient.get(`/history?days=${days}`),
  });

  const uniqueDates = historyData?.history
    ? historyData.history.reduce((acc, item) => {
        const dateKey = item.date.split("T")[0];
        if (!acc.find(d => d.date.split("T")[0] === dateKey)) {
          acc.push(item);
        }
        return acc;
      }, [])
    : [];
  const simulatedCount = uniqueDates.filter(d => d.origem === "simulado").length;

  const formatDate = (dateStr) => {
    const date = new Date(dateStr);
    return date.toLocaleDateString("pt-BR", {
      timeZone: "UTC",
      weekday: "long",
      year: "numeric",
      month: "long",
      day: "numeric",
    });
  };

  const formatShortDate = (dateStr) => {
    const date = new Date(dateStr);
    return date.toLocaleDateString("pt-BR", { timeZone: "UTC" });
  };

  const handleSelectDate = async (item) => {
    setSelectedDate(item);
    setLoadingDate(true);
    setDateError(null);

    try {
      const dateKey = item.date.split("T")[0];
      const report = await apiClient.get(`/history/report/date/${dateKey}`);
      onSelectDate(report, formatShortDate(item.date));
    } catch (err) {
      setDateError(err.message || "Erro ao carregar dados históricos");
    } finally {
      setLoadingDate(false);
    }
  };

  const modal = (
    <div
      onClick={onClose}
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 9999,
        background: "rgba(0,0,0,0.7)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: "1rem",
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          background: "var(--bg-card)",
          border: "1px solid var(--border)",
          borderRadius: "4px",
          width: "100%",
          maxWidth: "640px",
          maxHeight: "80vh",
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
          boxShadow: "0 32px 80px rgba(0,0,0,0.5)",
        }}
      >
        {/* Header */}
        <div style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "1.5rem",
          borderBottom: "1px solid var(--border)",
        }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            <Calendar size={20} style={{ color: "var(--primary)" }} />
            <div>
              <h2 style={{ fontWeight: 900, fontSize: "1.1rem", color: "var(--fg)" }}>Histórico de Análises</h2>
              <p style={{ fontSize: "0.75rem", color: "var(--fg-subtle)", marginTop: "0.25rem" }}>
                Selecione uma data para ver a análise do dia
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            style={{
              padding: "0.5rem",
              borderRadius: "3px",
              background: "transparent",
              border: "none",
              cursor: "pointer",
              transition: "background 0.2s",
            }}
            onMouseEnter={e => e.currentTarget.style.background = "rgba(255,255,255,0.05)"}
            onMouseLeave={e => e.currentTarget.style.background = "transparent"}
          >
            <X size={18} style={{ color: "var(--fg-subtle)" }} />
          </button>
        </div>

        {/* Período */}
        <div role="group" aria-label="Período do histórico" style={{
          display: "flex", gap: "0.375rem", flexWrap: "wrap",
          padding: "0.75rem 1.5rem", borderBottom: "1px solid var(--border)",
        }}>
          {PERIODS.map(p => (
            <button key={p.days} onClick={() => setDays(p.days)} aria-pressed={days === p.days}
              style={{
                padding: "0.35rem 0.75rem", borderRadius: "3px", cursor: "pointer",
                fontSize: "0.75rem", fontWeight: 600,
                border: `1px solid ${days === p.days ? "var(--primary)" : "var(--border)"}`,
                background: days === p.days ? "var(--bg-subtle, rgba(255,255,255,0.05))" : "transparent",
                color: days === p.days ? "var(--fg)" : "var(--fg-subtle)",
              }}>
              {p.label}
            </button>
          ))}
        </div>

        {/* Content */}
        <div style={{
          overflowY: "auto",
          padding: "1.5rem",
          flex: 1,
        }}>
          {isLoading && (
            <div style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              padding: "3rem 0",
              gap: "0.75rem",
            }}>
              <Loader2 className="animate-spin" size={24} style={{ color: "var(--primary)" }} />
              <p style={{ fontSize: "0.875rem", color: "var(--fg-subtle)" }}>Carregando histórico...</p>
            </div>
          )}

          {isError && (
            <div style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              padding: "3rem 0",
              gap: "0.75rem",
            }}>
              <AlertCircle size={24} style={{ color: "#f87171" }} />
              <p style={{ fontSize: "0.875rem", color: "var(--fg-subtle)" }}>Erro ao carregar histórico</p>
            </div>
          )}

          {!isLoading && !isError && uniqueDates.length === 0 && (
            <EmptyArt kind="calendario" title={`Nenhuma análise salva em ${period.label}.`}>
              A análise roda sozinha nos dias úteis às 10h19 (Brasília) e aparece aqui no dia seguinte.
            </EmptyArt>
          )}

          {!isLoading && !isError && uniqueDates.length > 0 && (
            <>
              <p style={{ fontSize: "0.75rem", color: "var(--fg-subtle)", marginBottom: "1rem" }}>
                {uniqueDates.length} dias com análise em {period.label}
                {simulatedCount > 0 && <> · {simulatedCount} simulados (banco reserva, números sintéticos para estudo)</>}
              </p>

              <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                {uniqueDates.map((item, index) => {
                  const sentiment = item.summary?.sentiment || "neutro";
                  const config = SENTIMENT_CONFIG[sentiment] || SENTIMENT_CONFIG.neutro;
                  const isSelected = selectedDate?.pipeline_id === item.pipeline_id;
                  const isLoadingThis = loadingDate && isSelected;

                  return (
                    <button
                      key={`${item.pipeline_id}-${index}`}
                      onClick={() => handleSelectDate(item)}
                      disabled={loadingDate}
                      style={{
                        width: "100%",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        padding: "1rem",
                        borderRadius: "3px",
                        border: `1px solid ${isSelected ? "var(--primary)" : "var(--border)"}`,
                        background: isSelected ? "var(--primary), 0.1" : "transparent",
                        cursor: loadingDate ? "not-allowed" : "pointer",
                        textAlign: "left",
                        transition: "all 0.2s",
                      }}
                      onMouseEnter={e => {
                        if (!loadingDate) {
                          e.currentTarget.style.background = "rgba(255,255,255,0.03)";
                        }
                      }}
                      onMouseLeave={e => {
                        if (!loadingDate) {
                          e.currentTarget.style.background = isSelected ? "var(--primary), 0.1" : "transparent";
                        }
                      }}
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: "1rem" }}>
                        <div style={{
                          width: "0.75rem",
                          height: "0.75rem",
                          borderRadius: "50%",
                          background: config.color,
                        }} />
                        <div>
                          <div style={{ fontSize: "0.875rem", fontWeight: 600, color: "var(--fg)" }}>
                            {formatDate(item.date)}
                          </div>
                          <div style={{ fontSize: "0.75rem", color: "var(--fg-subtle)", marginTop: "0.125rem", display: "flex", gap: "0.5rem", alignItems: "center" }}>
                            Pipeline: {item.pipeline_id}
                            {item.origem === "simulado" && (
                              <span title="Dia gerado com dados sintéticos para estudo. Não é análise real das IAs."
                                style={{
                                  padding: "0.05rem 0.4rem", borderRadius: "3px", fontWeight: 600,
                                  border: "1px dashed var(--fg-subtle)", color: "var(--fg-muted)",
                                }}>
                                Simulado
                              </span>
                            )}
                          </div>
                        </div>
                      </div>

                      <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
                        {isLoadingThis && (
                          <Loader2 className="animate-spin" size={16} style={{ color: "var(--primary)" }} />
                        )}
                        <span style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: "0.375rem",
                          padding: "0.375rem 0.75rem",
                          borderRadius: "3px",
                          fontSize: "0.75rem",
                          fontWeight: 600,
                          color: config.color,
                          background: config.bg,
                        }}>
                          {config.label}
                          {item.summary?.score && (
                            <span style={{ opacity: 0.7 }}>({item.summary.score}%)</span>
                          )}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </>
          )}

          {dateError && (
            <div style={{
              marginTop: "1rem",
              padding: "1rem",
              borderRadius: "3px",
              border: "1px solid rgba(248, 113, 113, 0.3)",
              background: "rgba(248, 113, 113, 0.1)",
            }}>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", color: "#f87171", fontSize: "0.875rem" }}>
                <AlertCircle size={14} />
                {dateError}
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div style={{
          padding: "1rem 1.5rem",
          borderTop: "1px solid var(--border)",
        }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", fontSize: "0.75rem", color: "var(--fg-subtle)" }}>
            <Calendar size={12} />
            <span>
              {uniqueDates.some(d => d.reserva)
                ? "Inclui dias do banco reserva; os marcados como simulados têm números sintéticos. "
                : "Análises salvas no banco deste servidor. "}
              A análise real roda nos dias úteis às 10h19 (Brasília).
            </span>
          </div>
        </div>
      </div>
    </div>
  );

  return createPortal(modal, document.body);
}
