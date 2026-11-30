import useEscapeKey from "../hooks/useEscapeKey";
import { useState, useEffect } from "react";
import { createPortal } from "react-dom";
import { X, TrendingUp, TrendingDown, RefreshCw, AlertTriangle, Brain, Users, ArrowUp, ArrowDown, ArrowRight,
  BarChart3, CalendarDays, Flame, Check, Crosshair, Ruler, ChevronUp, ChevronDown, Zap } from "lucide-react";
import { apiClient } from "../api/client";
import Flag from "./art/Flag";
import EmptyArt from "./art/EmptyArt";

function signalColor(sig) {
  if (sig.includes("Bull") || sig.includes("Sobrevendido"))  return "#34d399";
  if (sig.includes("Bear") || sig.includes("Sobrecomprado")) return "#f87171";
  return "#f59e0b";
}

const dirColor = (direcao) => direcao === "venda" ? "#f87171" : "#34d399";

// ── Bollinger signal → color ──────────────────────────────────────────────────
function bollingerSignalColor(signal) {
  if (signal === "acima_banda_superior") return "#f87171";
  if (signal === "abaixo_banda_inferior") return "#34d399";
  return "#f59e0b";
}

// ── Trend badge ───────────────────────────────────────────────────────────────
function TrendBadge({ trend }) {
  if (!trend) return null;
  const map = {
    alta:       { color: "#34d399", icon: <ArrowUp size={10} />, label: "ALTA" },
    baixa:      { color: "#f87171", icon: <ArrowDown size={10} />, label: "BAIXA" },
    transição:  { color: "#f59e0b", icon: <ArrowRight size={10} />, label: "TRANSIÇÃO" },
    indefinido: { color: "#64748b", icon: "—", label: "INDEFINIDO" },
  };
  const cfg = map[trend] || map.indefinido;
  return (
    <span style={{
      fontSize: "0.6rem", fontWeight: 800, padding: "0.15rem 0.5rem",
      borderRadius: "3px", color: cfg.color,
      background: `${cfg.color}18`, border: `1px solid ${cfg.color}30`,
      textTransform: "uppercase", letterSpacing: "0.06em",
    }}>
      {cfg.icon} {cfg.label}
    </span>
  );
}

// ── Multi-Timeframe Panel (MA Ribbon 9/21/50) ───────────────────────────────
const MTF_CONFIG = [
  { key: "daily",   label: "Diário",   icon: <BarChart3 size={11} /> },
  { key: "weekly",  label: "Semanal",  icon: <TrendingUp size={11} /> },
  { key: "monthly", label: "Mensal",   icon: <CalendarDays size={11} /> },
];

const ALIGNMENT_COLORS = {
  bullish: "#34d399",
  bearish: "#f87171",
  mixed:   "#f59e0b",
  unavailable: "#64748b",
};

const STRENGTH_LABELS = {
  forte:             { label: "FORTE",     color: "#34d399", icon: <Flame size={11} /> },
  moderada:          { label: "MODERADA",  color: "#3b82f6", icon: <Check size={11} /> },
  fraca:             { label: "FRACA",     color: "#f59e0b", icon: <AlertTriangle size={11} /> },
  sem_confluencia:   { label: "SEM CONFLUÊNCIA", color: "#f87171", icon: <X size={11} /> },
  unavailable:       { label: "INDISPONÍVEL",     color: "#64748b", icon: "—" },
};

function MultiTimeframePanel({ hit }) {
  const mtf = hit.multi_timeframe;
  const confluence = hit.mtf_confluence;
  if (!mtf || Object.keys(mtf).length === 0) return null;

  const fmt = (v) => v != null ? v.toLocaleString("pt-BR", { maximumFractionDigits: 2 }) : "—";

  return (
    <div style={{
      marginTop: "0.75rem", padding: "0.75rem", borderRadius: "3px",
      background: "var(--bg)", border: "1px solid var(--border)",
      display: "flex", flexDirection: "column", gap: "0.6rem",
    }}>
      {/* Header */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <span style={{ fontSize: "0.6rem", fontWeight: 800, color: "#818cf8", textTransform: "uppercase", letterSpacing: "0.1em" }}>
          <Crosshair size={11} style={{ verticalAlign: -1 }} /> Multi-Timeframe · MA Ribbon 9/21/50
        </span>
        {confluence && confluence.alignment !== "unavailable" && (
          <span style={{
            fontSize: "0.58rem", fontWeight: 800, padding: "0.15rem 0.5rem",
            borderRadius: "3px",
            color: ALIGNMENT_COLORS[confluence.alignment] || "#64748b",
            background: `${ALIGNMENT_COLORS[confluence.alignment] || "#64748b"}18`,
            border: `1px solid ${ALIGNMENT_COLORS[confluence.alignment] || "#64748b"}30`,
          }}>
            {STRENGTH_LABELS[confluence.strength]?.icon} {confluence.description}
          </span>
        )}
      </div>

      {/* 3-column grid: daily / weekly / monthly */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: "0.5rem" }}>
        {MTF_CONFIG.map(({ key, label, icon }) => {
          const tf = mtf[key] || {};
          const hasError = tf.error;
          const align = tf.alignment || "unavailable";
          const alignColor = ALIGNMENT_COLORS[align];

          return (
            <div key={key} style={{
              padding: "0.5rem", borderRadius: "3px",
              background: `${alignColor}08`, border: `1px solid ${alignColor}20`,
            }}>
              <div style={{ fontSize: "0.58rem", fontWeight: 800, color: "var(--fg-subtle)", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: "0.35rem" }}>
                {icon} {label}
              </div>

              {hasError ? (
                <div style={{ fontSize: "0.6rem", color: "#64748b" }}>{tf.error}</div>
              ) : (
                <>
                  {/* MA values */}
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: "0.2rem", marginBottom: "0.3rem" }}>
                    {[
                      { label: "MA9",  value: tf.ma9,  color: "#34d399" },
                      { label: "MA21", value: tf.ma21, color: "#3b82f6" },
                      { label: "MA50", value: tf.ma50, color: "#f59e0b" },
                    ].map(m => (
                      <div key={m.label} style={{ textAlign: "center" }}>
                        <div style={{ fontSize: "0.52rem", color: m.color, fontWeight: 700 }}>{m.label}</div>
                        <div style={{ fontSize: "0.68rem", fontWeight: 700, color: "var(--fg)" }}>{fmt(m.value)}</div>
                      </div>
                    ))}
                  </div>

                  {/* Alignment badge */}
                  <div style={{ textAlign: "center", marginBottom: "0.2rem" }}>
                    <span style={{
                      fontSize: "0.55rem", fontWeight: 800, padding: "0.1rem 0.4rem",
                      borderRadius: "3px",
                      color: alignColor, background: `${alignColor}18`,
                      textTransform: "uppercase", letterSpacing: "0.05em",
                    }}>
                      {align}
                    </span>
                  </div>

                  {/* Cross indicator */}
                  {tf.recent_cross && tf.recent_cross !== "none" && (
                    <div style={{ textAlign: "center", fontSize: "0.55rem", color: tf.recent_cross.includes("golden") ? "#34d399" : "#f87171", fontWeight: 700 }}>
                      {tf.recent_cross === "double_golden" ? "⬆⬆ Double Golden" :
                       tf.recent_cross === "double_death"  ? "⬇⬇ Double Death" :
                       tf.recent_cross === "golden"        ? "⬆ Golden Cross" :
                       tf.recent_cross === "death"         ? "⬇ Death Cross" : ""}
                    </div>
                  )}

                  {/* Price vs MA50 */}
                  <div style={{ textAlign: "center", fontSize: "0.52rem", color: "var(--fg-subtle)", marginTop: "0.15rem" }}>
                    Preço {tf.price_vs_ma50 === "above" ? "acima" : "abaixo"} MA50
                  </div>
                </>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ── Technical Indicators Panel ────────────────────────────────────────────────
function TechnicalPanel({ hit }) {
  const { ema50, ema200, trend, bollinger, volume, pivots } = hit;
  const hasEma     = ema200 != null;
  const hasBoll    = bollinger && Object.keys(bollinger).length > 0;
  const hasVol     = volume  && Object.keys(volume).length  > 0;
  const hasPivots  = pivots  && Object.keys(pivots).length  > 0;

  if (!hasEma && !hasBoll && !hasVol && !hasPivots) return null;

  const labelStyle  = { fontSize: "0.62rem", color: "var(--fg-subtle)", textTransform: "uppercase", letterSpacing: "0.07em" };
  const valueStyle  = { fontSize: "0.82rem", fontWeight: 700, color: "var(--fg)" };
  const sectionHead = { fontSize: "0.6rem", fontWeight: 800, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: "0.5rem" };

  return (
    <div style={{
      marginTop: "0.5rem", padding: "0.75rem", borderRadius: "3px",
      background: "var(--bg)", border: "1px solid var(--border)",
      display: "flex", flexDirection: "column", gap: "0.75rem",
    }}>
      <div style={{ ...sectionHead, color: "#94a3b8" }}><Ruler size={11} style={{ verticalAlign: -1 }} /> Indicadores Técnicos</div>

      {/* ── EMA Block ── */}
      {hasEma && (
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.4rem" }}>
            <span style={{ ...sectionHead, color: "#3b82f6", margin: 0 }}>Tendência EMA</span>
            <TrendBadge trend={trend} />
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem" }}>
            <div>
              <div style={labelStyle}>EMA 50</div>
              <div style={valueStyle}>{ema50?.toLocaleString("pt-BR", { maximumFractionDigits: 4 }) ?? "N/A"}</div>
            </div>
            <div>
              <div style={labelStyle}>EMA 200</div>
              <div style={valueStyle}>{ema200?.toLocaleString("pt-BR", { maximumFractionDigits: 4 }) ?? "N/A"}</div>
            </div>
          </div>
          {ema50 != null && ema200 != null && (
            <div style={{ marginTop: "0.35rem", fontSize: "0.7rem", color: ema50 > ema200 ? "#34d399" : "#f87171" }}>
              {ema50 > ema200 ? <><Check size={11} style={{ verticalAlign: -1 }} /> Golden Cross (EMA50 &gt; EMA200)</> : <><X size={11} style={{ verticalAlign: -1 }} /> Death Cross (EMA50 &lt; EMA200)</>}
            </div>
          )}
        </div>
      )}

      {/* ── Bollinger Block ── */}
      {hasBoll && (
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.4rem" }}>
            <span style={{ ...sectionHead, color: "#a78bfa", margin: 0 }}>Bollinger Bands</span>
            <span style={{
              fontSize: "0.6rem", fontWeight: 700, padding: "0.15rem 0.45rem",
              borderRadius: "3px",
              color: bollingerSignalColor(bollinger.signal),
              background: `${bollingerSignalColor(bollinger.signal)}15`,
            }}>
              {bollinger.signal?.replace(/_/g, " ")}
            </span>
          </div>

          {/* %B progress bar */}
          {bollinger.percent_b != null && (
            <div style={{ marginBottom: "0.5rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", marginBottom: "0.2rem" }}>
                <span style={{ fontSize: "0.62rem", color: "#34d399" }}>Banda Inf.</span>
                <span style={{ fontSize: "0.65rem", fontWeight: 700, color: "var(--fg)" }}>
                  %B {bollinger.percent_b.toFixed(3)}
                </span>
                <span style={{ fontSize: "0.62rem", color: "#f87171" }}>Banda Sup.</span>
              </div>
              <div style={{ height: "5px", background: "var(--border)", borderRadius: "3px", overflow: "hidden" }}>
                <div style={{
                  height: "100%",
                  width: `${Math.min(100, Math.max(0, bollinger.percent_b * 100))}%`,
                  background: bollinger.percent_b > 0.95 ? "#f87171"
                            : bollinger.percent_b < 0.05 ? "#34d399"
                            : "#3b82f6",
                  borderRadius: "3px",
                  transition: "width 0.3s",
                }} />
              </div>
            </div>
          )}

          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: "0.4rem" }}>
            <div>
              <div style={labelStyle}>Superior</div>
              <div style={{ ...valueStyle, color: "#f87171", fontSize: "0.75rem" }}>
                {bollinger.upper?.toLocaleString("pt-BR", { maximumFractionDigits: 4 })}
              </div>
            </div>
            <div>
              <div style={labelStyle}>Média (MA20)</div>
              <div style={{ ...valueStyle, fontSize: "0.75rem" }}>
                {bollinger.middle?.toLocaleString("pt-BR", { maximumFractionDigits: 4 })}
              </div>
            </div>
            <div>
              <div style={labelStyle}>Inferior</div>
              <div style={{ ...valueStyle, color: "#34d399", fontSize: "0.75rem" }}>
                {bollinger.lower?.toLocaleString("pt-BR", { maximumFractionDigits: 4 })}
              </div>
            </div>
          </div>
          {bollinger.bandwidth_pct != null && (
            <div style={{ marginTop: "0.3rem", fontSize: "0.68rem", color: "var(--fg-subtle)" }}>
              Bandwidth: {bollinger.bandwidth_pct}%
              {bollinger.bandwidth_pct < 2 && <span style={{ color: "#f59e0b" }}> <AlertTriangle size={11} style={{ verticalAlign: -1 }} /> Compressão: movimento iminente</span>}
              {bollinger.bandwidth_pct > 5 && <span style={{ color: "#f87171" }}> <AlertTriangle size={11} style={{ verticalAlign: -1 }} /> Alta volatilidade</span>}
            </div>
          )}
        </div>
      )}

      {/* ── Volume Block ── */}
      {hasVol && (
        <div>
          <div style={{ ...sectionHead, color: "#38bdf8", marginBottom: "0.4rem" }}>Volume</div>
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            <div>
              <div style={labelStyle}>Relativo (vs. Média 20p)</div>
              <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", marginTop: "0.15rem" }}>
                <span style={{ fontSize: "1rem", fontWeight: 800, color: volume.above_average ? "#34d399" : "#f59e0b" }}>
                  {volume.relative?.toFixed(2)}x
                </span>
                <span style={{
                  fontSize: "0.6rem", fontWeight: 700, padding: "0.15rem 0.4rem",
                  borderRadius: "3px",
                  color: volume.above_average ? "#34d399" : "#f59e0b",
                  background: volume.above_average ? "#34d39918" : "#f59e0b18",
                }}>
                  {volume.above_average ? <><Check size={11} style={{ verticalAlign: -1 }} /> Acima da média</> : <><AlertTriangle size={11} style={{ verticalAlign: -1 }} /> Abaixo da média</>}
                </span>
              </div>
            </div>
            <div style={{ marginLeft: "auto", textAlign: "right" }}>
              <div style={labelStyle}>Hoje</div>
              <div style={{ fontSize: "0.75rem", color: "var(--fg-muted)" }}>
                {volume.today?.toLocaleString("pt-BR")}
              </div>
              <div style={labelStyle}>Média 20p</div>
              <div style={{ fontSize: "0.75rem", color: "var(--fg-muted)" }}>
                {volume.ma20?.toLocaleString("pt-BR")}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── Pivots Block ── */}
      {hasPivots && (
        <div>
          <div style={{ ...sectionHead, color: "#fb923c", marginBottom: "0.4rem" }}>Suporte &amp; Resistência</div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem" }}>
            <div>
              <div style={labelStyle}>Resistência 20 dias</div>
              <div style={{ ...valueStyle, color: "#f87171" }}>
                {pivots.resistance_20d?.toLocaleString("pt-BR", { maximumFractionDigits: 4 })}
              </div>
            </div>
            <div>
              <div style={labelStyle}>Suporte 20 dias</div>
              <div style={{ ...valueStyle, color: "#34d399" }}>
                {pivots.support_20d?.toLocaleString("pt-BR", { maximumFractionDigits: 4 })}
              </div>
            </div>
            <div>
              <div style={labelStyle}>Máxima 52 semanas</div>
              <div style={{ ...valueStyle, color: "#f87171", fontSize: "0.75rem" }}>
                {pivots.high_52w?.toLocaleString("pt-BR", { maximumFractionDigits: 4 })}
              </div>
            </div>
            <div>
              <div style={labelStyle}>Mínima 52 semanas</div>
              <div style={{ ...valueStyle, color: "#34d399", fontSize: "0.75rem" }}>
                {pivots.low_52w?.toLocaleString("pt-BR", { maximumFractionDigits: 4 })}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

const AI_LABELS = {
  screener_groq: "Groq",
  screener_mistral: "Mistral",
  screener_gemini: "Gemini",
  screener_deepseek: "DeepSeek",
  qwen_direct: "IA local",
  screener_auto: "AutoRouter",
  screener_nemotron: "Nemotron",
  groq: "Groq",
  mistral: "Mistral",
};

function AIConsensusPanel({ individualAIs, consensus }) {
  if (!individualAIs || Object.keys(individualAIs).length === 0) return null;

  const entries = Object.entries(individualAIs);
  const nIas = entries.length;
  const nOk = entries.filter(([, v]) => v && !v.error).length;

  return (
    <div style={{
      marginTop: "0.75rem", padding: "0.75rem", borderRadius: "3px",
      background: "var(--bg)", border: "1px solid var(--border)",
    }}>
      {/* Header */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "0.6rem" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
          <Brain size={13} style={{ color: "#a78bfa" }} />
          <span style={{ fontSize: "0.65rem", fontWeight: 800, color: "#a78bfa", textTransform: "uppercase", letterSpacing: "0.08em" }}>
            Consenso Multi-IA
          </span>
        </div>
        <span style={{ fontSize: "0.6rem", color: "var(--fg-subtle)" }}>
          {nOk}/{nIas} IAs responderam
        </span>
      </div>

      {/* Per-AI badges */}
      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem", marginBottom: "0.6rem" }}>
        {entries.map(([key, val]) => {
          const ok = val && !val.error;
          const score = val?.score_confianca;
          const color = !ok ? "#f87171" : score >= 85 ? "#34d399" : score >= 70 ? "#3b82f6" : "#f59e0b";
          return (
            <div key={key} style={{
              display: "flex", alignItems: "center", gap: "0.3rem",
              padding: "0.2rem 0.5rem", borderRadius: "3px",
              background: `${color}12`, border: `1px solid ${color}30`,
              fontSize: "0.62rem", fontWeight: 700, color,
            }}>
              <span>{AI_LABELS[key] || val?.ia_nome || key}</span>
              {ok ? (
                <span style={{ fontWeight: 800 }}>{score}%</span>
              ) : (
                <span style={{ fontSize: "0.58rem", opacity: 0.8 }}>erro</span>
              )}
            </div>
          );
        })}
      </div>

      {nOk === 0 ? (
        <p style={{ fontSize: "0.72rem", color: "var(--fg-muted)", margin: 0 }}>
          Nenhuma das {nIas} IAs respondeu para este ativo, então não há consenso.
        </p>
      ) : (<>
      {/* Consensus score bar */}
      <div style={{ display: "flex", alignItems: "center", gap: "0.6rem" }}>
        <span style={{ fontSize: "0.62rem", color: "var(--fg-subtle)", }}>Score do consenso</span>
        <div style={{ flex: 1, height: "6px", background: "var(--border)", borderRadius: "3px", overflow: "hidden" }}>
          <div style={{
            height: "100%",
            width: `${Math.min(100, consensus?.score_confianca || 0)}%`,
            background: (consensus?.score_confianca || 0) >= 80 ? "#34d399"
                      : (consensus?.score_confianca || 0) >= 60 ? "#3b82f6" : "#f59e0b",
            borderRadius: "3px",
            transition: "width 0.4s",
          }} />
        </div>
        <span style={{
          fontSize: "0.75rem", fontWeight: 800,
          color: (consensus?.score_confianca || 0) >= 80 ? "#34d399"
               : (consensus?.score_confianca || 0) >= 60 ? "#3b82f6" : "#f59e0b",
        }}>
          {consensus?.score_confianca ?? 0}%
        </span>
      </div>

      {/* Swing / Day vote summary */}
      <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.5rem", fontSize: "0.6rem", color: "var(--fg-subtle)" }}>
        <span>Swing: {entries.filter(([, v]) => v?.adequado_swing && !v?.error).length}/{nIas} votos</span>
        <span>·</span>
        <span>Day: {entries.filter(([, v]) => v?.adequado_day && !v?.error).length}/{nIas} votos</span>
      </div>
      </>)}
    </div>
  );
}

function TradeBox({ label, data }) {
  if (!data || (!data.entrada && data.entrada !== 0)) return null;
  const color = dirColor(data.direcao);
  return (
    <div style={{ border: `1px solid ${color}30`, borderRadius: "4px", padding: "1rem", background: `${color}08`, marginBottom: "0.75rem" }}>
      <div style={{ fontSize: "0.7rem", fontWeight: 700, color, textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: "0.6rem" }}>{label}</div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.5rem", marginBottom: "0.6rem" }}>
        {[
          ["Direção",   data.direcao?.toUpperCase()],
          ["Entrada",   data.entrada],
          ["Stop Loss", data.stop_loss],
          ["Alvo 1",    data.alvo1 ?? data.alvo],
          ["Alvo 2",    data.alvo2],
          ["R/R",       data.risco_retorno],
          ["Horizonte", data.horizonte],
        ].filter(([, v]) => v != null).map(([k, v]) => (
          <div key={k}>
            <div style={{ fontSize: "0.65rem", color: "var(--fg-subtle)", textTransform: "uppercase" }}>{k}</div>
            <div style={{ fontSize: "0.85rem", fontWeight: 700, color: k === "Direção" ? color : "var(--fg)" }}>
              {typeof v === "number" ? v.toLocaleString("pt-BR") : v}
            </div>
          </div>
        ))}
      </div>
      {data.motivo && <p style={{ fontSize: "0.78rem", color: "var(--fg-muted)", margin: 0, lineHeight: 1.5 }}>{data.motivo}</p>}
    </div>
  );
}

function HitCard({ hit }) {
  // análise completa (5 mais fortes) aberta; os demais ativos começam fechados
  const [open, setOpen] = useState(!["api", "sem_ia"].includes(hit.nivel_analise));
  const ai = hit.ai_analysis;
  const individualAIs = hit.individual_ais;
  const hasConsensus = individualAIs && Object.keys(individualAIs).length > 0;
  // Todas as IAs falharam: não existe análise. Mostrar "não recomendado" ou 0%
  // seria tratar uma falha técnica como se fosse uma opinião da IA.
  const nOk = hasConsensus ? Object.values(individualAIs).filter(v => v && !v.error).length : null;
  const aiFailed = !!ai && (nOk === 0 || ai.motivo_nao_recomendado === "Nenhuma IA retornou com sucesso.");

  return (
    <div style={{ border: "1px solid var(--border)", borderRadius: "4px", background: "var(--bg)", overflow: "hidden" }}>
      {/* Summary row */}
      <div
        onClick={() => setOpen(o => !o)}
        style={{ padding: "0.875rem 1rem", cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "space-between" }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
          <span style={{ fontWeight: 800, fontSize: "0.95rem" }}>{hit.ticker}</span>
          {hit.filtro_tecnico === false && (
            <span title="Não bateu os critérios técnicos do screener hoje; a IA analisou mesmo assim."
              style={{ fontSize: "0.58rem", fontWeight: 700, padding: "0.1rem 0.4rem", borderRadius: "3px", color: "var(--fg-subtle)", border: "1px dashed var(--border)" }}>
              fora do filtro
            </span>
          )}
          <span style={{ fontWeight: 600, fontSize: "0.85rem", color: "var(--fg-muted)" }}>{hit.close?.toLocaleString("pt-BR")}</span>
          {ai?.adequado_swing && (
            <span style={{ fontSize: "0.6rem", fontWeight: 800, padding: "0.15rem 0.5rem", borderRadius: "3px", color: dirColor(ai.swing_trade?.direcao), background: `${dirColor(ai.swing_trade?.direcao)}18`, textTransform: "uppercase" }}>
              {ai.swing_trade?.direcao}
            </span>
          )}
          <div style={{ display: "flex", gap: "0.3rem", flexWrap: "wrap" }}>
            {hit.signals?.map((sig, j) => (
              <span key={j} style={{ fontSize: "0.6rem", fontWeight: 700, padding: "0.15rem 0.4rem", borderRadius: "3px", color: signalColor(sig), background: `${signalColor(sig)}18` }}>{sig}</span>
            ))}
            {hit.mtf_confluence && hit.mtf_confluence.alignment !== "unavailable" && (
              <span style={{
                fontSize: "0.58rem", fontWeight: 800, padding: "0.15rem 0.4rem",
                borderRadius: "3px",
                color: ALIGNMENT_COLORS[hit.mtf_confluence.alignment] || "#64748b",
                background: `${ALIGNMENT_COLORS[hit.mtf_confluence.alignment] || "#64748b"}18`,
                border: `1px solid ${ALIGNMENT_COLORS[hit.mtf_confluence.alignment] || "#64748b"}25`,
              }}>
                MTF {hit.mtf_confluence.score}/{hit.mtf_confluence.total}
              </span>
            )}
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
          {hasConsensus && aiFailed && (
            <span style={{ fontSize: "0.6rem", fontWeight: 700, padding: "0.15rem 0.5rem", borderRadius: "3px", color: "var(--fg-subtle)", border: "1px solid var(--border)" }}>sem IA</span>
          )}
          {hasConsensus && !aiFailed && (
            <span style={{ display: "flex", alignItems: "center", gap: "0.25rem", fontSize: "0.6rem", fontWeight: 800, padding: "0.15rem 0.5rem", borderRadius: "3px",
              color: (ai?.score_confianca || 0) >= 80 ? "#34d399" : "#f59e0b",
              background: (ai?.score_confianca || 0) >= 80 ? "#34d39918" : "#f59e0b18",
            }}>
              <Users size={10} />
              {ai?.score_confianca ?? 0}%
            </span>
          )}
          {!hasConsensus && ai && (
            <span style={{ fontSize: "0.65rem", color: "#3b82f6", fontWeight: 700 }}>IA {ai.score_confianca}%</span>
          )}
          <span style={{ color: "var(--fg-subtle)", fontSize: "0.8rem" }}>{open ? <ChevronUp size={14} /> : <ChevronDown size={14} />}</span>
        </div>
      </div>

      {/* Expanded content */}
      {open && (
        <div style={{ padding: "0 1rem 1rem", borderTop: "1px solid var(--border)" }}>
          {/* RSI / MACD quick row */}
          <div style={{ display: "flex", gap: "0.5rem", fontSize: "0.7rem", color: "var(--fg-subtle)", padding: "0.6rem 0 0.5rem" }}>
            <span>RSI {hit.rsi}</span><span>·</span>
            <span>MACD {hit.macd}</span><span>·</span>
            <span>Signal {hit.macd_signal}</span>
          </div>

          <TechnicalPanel hit={hit} />
          <MultiTimeframePanel hit={hit} />

          {/* AI Consensus Panel */}
          {hasConsensus && <AIConsensusPanel individualAIs={individualAIs} consensus={ai} />}

          {!ai && <p style={{ color: "var(--fg-subtle)", fontSize: "0.8rem", marginTop: "0.75rem" }}>Análise IA não disponível.</p>}

          {aiFailed && (
            <p style={{ color: "var(--fg-subtle)", fontSize: "0.78rem", margin: "0.75rem 0 0" }}>
              Sem análise da IA para este ativo. Os sinais técnicos acima continuam válidos.
            </p>
          )}

          {ai && !aiFailed && (
            <div style={{ marginTop: "0.75rem" }}>
              {!ai.adequado_swing && !ai.adequado_day && ai.motivo_nao_recomendado && (
                <div style={{ padding: "0.75rem", background: "#f59e0b10", border: "1px solid #f59e0b20", borderRadius: "3px", marginBottom: "0.75rem" }}>
                  <div style={{ fontSize: "0.65rem", color: "#f59e0b", fontWeight: 700, textTransform: "uppercase", marginBottom: "0.3rem" }}><AlertTriangle size={11} style={{ verticalAlign: -1 }} /> Não recomendado agora</div>
                  <p style={{ fontSize: "0.78rem", color: "var(--fg-muted)", margin: 0 }}>{ai.motivo_nao_recomendado}</p>
                </div>
              )}

              {ai.adequado_swing && <TradeBox label={<><TrendingUp size={12} style={{ verticalAlign: -2 }} /> Swing Trade</>} data={ai.swing_trade} />}
              {ai.adequado_day   && <TradeBox label={<><Zap size={12} style={{ verticalAlign: -2 }} /> Day Trade</>} data={ai.day_trade} />}

              {(ai.pontos_positivos?.length > 0 || ai.pontos_negativos?.length > 0) && (
                <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.75rem", marginBottom: "0.75rem" }}>
                  <div>
                    <div style={{ fontSize: "0.65rem", color: "#34d399", fontWeight: 700, textTransform: "uppercase", marginBottom: "0.4rem" }}><Check size={11} style={{ verticalAlign: -1 }} /> Positivos</div>
                    {ai.pontos_positivos?.map((p, i) => <div key={i} style={{ fontSize: "0.75rem", color: "var(--fg-muted)", marginBottom: "0.2rem" }}>• {p}</div>)}
                  </div>
                  <div>
                    <div style={{ fontSize: "0.65rem", color: "#f87171", fontWeight: 700, textTransform: "uppercase", marginBottom: "0.4rem" }}><X size={11} style={{ verticalAlign: -1 }} /> Negativos</div>
                    {ai.pontos_negativos?.map((p, i) => <div key={i} style={{ fontSize: "0.75rem", color: "var(--fg-muted)", marginBottom: "0.2rem" }}>• {p}</div>)}
                  </div>
                </div>
              )}

              {ai.disclaimer?.trim() && (
                <div style={{ display: "flex", gap: "0.4rem", padding: "0.6rem 0.75rem", background: "#f59e0b10", border: "1px solid #f59e0b20", borderRadius: "3px" }}>
                  <AlertTriangle size={12} style={{ color: "#f59e0b", flexShrink: 0, marginTop: 2 }} />
                  <p style={{ fontSize: "0.68rem", color: "#f59e0b", margin: 0, lineHeight: 1.4 }}>{ai.disclaimer}</p>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// preload: no modo histórico, o Screener vem do relatório daquele dia (sem nova busca).
export default function ScreenerModal({ market, label, flag, onClose, preload, dateLabel }) {
  useEscapeKey(onClose);
  const fixed = preload !== undefined;
  const [fetched, setData]   = useState(null);
  const [busy, setLoading]   = useState(!fixed);
  const [failed, setError]   = useState(null);

  useEffect(() => {
    if (fixed) return;
    apiClient.get(`/screener/${market}`)
      .then(d => { setData(d); setLoading(false); })
      .catch(e => { setError(e.message); setLoading(false); });
  }, [market, fixed]);

  const data = fixed ? preload : fetched;
  const loading = fixed ? false : busy;
  const error = fixed ? (preload ? null : "Não há Screener deste mercado nessa data.") : failed;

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
        maxWidth: "580px", maxHeight: "85vh", overflowY: "auto",
        boxShadow: "0 32px 80px rgba(0,0,0,0.5)", color: "var(--fg)",
      }}>
        {/* Header */}
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "1.5rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            <Flag market={market} emoji={flag} size={30} />
            <div>
              <div style={{ fontWeight: 900, fontSize: "1.1rem" }}>{label} · Screener</div>
              <div style={{ fontSize: "0.7rem", color: "var(--fg-subtle)", textTransform: "uppercase", letterSpacing: "0.08em" }}>
                {dateLabel ? `Screener de ${dateLabel}` : "MACD · RSI · Multi-Timeframe MA Ribbon · Swing & Day Trade IA"}
              </div>
            </div>
          </div>
          <button onClick={onClose} style={{ background: "none", border: "1px solid var(--border)", borderRadius: "3px", padding: "0.4rem 0.6rem", cursor: "pointer", color: "var(--fg-muted)" }}>
            <X size={16} />
          </button>
        </div>

        {loading && (
          <div style={{ textAlign: "center", padding: "3rem 0" }}>
            <RefreshCw size={28} style={{ animation: "spin 1s linear infinite", color: "#3b82f6", margin: "0 auto 0.75rem" }} />
            <p style={{ color: "var(--fg-subtle)", fontSize: "0.875rem" }}>Carregando screener...</p>
          </div>
        )}

        {error && <p style={{ color: "#f87171", textAlign: "center", padding: "2rem 0" }}>{error}</p>}

        {data && !loading && (
          <>
            <div style={{ fontSize: "0.75rem", color: "var(--fg-subtle)", marginBottom: "1rem" }}>
              {data.analise_completa != null
                ? `${data.hits?.length ?? 0} ativos analisados de ${data.scanned} · ${data.com_filtro ?? 0} no filtro técnico · os ${data.analise_completa} mais fortes têm análise completa (IA local + APIs)`
                : `${data.hits?.length ?? 0} sinais encontrados · ${data.scanned} ativos escaneados · clique para recolher`}
            </div>

            {data.hits?.length === 0 && (
              <EmptyArt kind="radar" title="Nenhum sinal técnico encontrado hoje.">
                O screener procura cruzamentos de MACD e extremos de RSI; nenhuma ação deste mercado bateu os critérios.
              </EmptyArt>
            )}

            <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
              {data.hits?.map((hit, i) => (
                <div key={`${hit.ticker}-${i}`}>
                  {i > 0 && hit.nivel_analise !== data.hits[i - 1].nivel_analise && hit.nivel_analise !== "completa" && (
                    <div style={{ fontSize: "0.7rem", fontWeight: 700, color: "var(--fg-subtle)", margin: "0.75rem 0 0.4rem", textTransform: "uppercase", letterSpacing: "0.06em" }}>
                      {hit.nivel_analise === "api" ? "Demais ativos · analisados pelas IAs por API" : "Demais ativos · sem IA por API disponível (só indicadores)"}
                    </div>
                  )}
                  <HitCard hit={hit} />
                </div>
              ))}
            </div>
          </>
        )}
      </div>
      <style>{`@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }`}</style>
    </div>,
    document.body
  );
}
