import useEscapeKey from "../hooks/useEscapeKey";
import { useState, useEffect, Fragment } from "react";
import { createPortal } from "react-dom";
import { X, RefreshCw, BarChart2, ChevronLeft, Zap, DollarSign, Target, Activity, AlertTriangle } from "lucide-react";
import { apiClient } from "../api/client";
import { BarChart, Bar, XAxis, YAxis, ResponsiveContainer, Tooltip, Cell, LineChart, Line, CartesianGrid } from "recharts";

const PROVIDER_COLORS = {
  claude: "#d97706", mistral: "#6366f1", gemini: "#4285f4",
  groq: "#f97316", deepseek: "#06b6d4", or_stealth_ox_alpha: "#a855f7",
};

function providerColor(name) {
  return PROVIDER_COLORS[name] || "#888";
}

function successColor(pct) {
  if (pct >= 90) return "#34d399";
  if (pct >= 70) return "#fbbf24";
  return "#f87171";
}

function scoreColor(score) {
  if (score >= 80) return "#34d399";
  if (score >= 60) return "#fbbf24";
  return "#f87171";
}

function StatCard({ icon: Icon, label, value, color }) {
  return (
    <div style={{ background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "4px", padding: "0.875rem", textAlign: "center" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: "0.35rem", marginBottom: "0.3rem" }}>
        <Icon size={12} style={{ color: color || "var(--fg-subtle)" }} />
        <div style={{ fontSize: "0.6rem", textTransform: "uppercase", letterSpacing: "0.07em", color: "var(--fg-subtle)" }}>{label}</div>
      </div>
      <div style={{ fontSize: "1.15rem", fontWeight: 900, color: color || "var(--fg)" }}>{value}</div>
    </div>
  );
}

function ProviderDetail({ provider, days, onBack }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    apiClient.get(`/ai-responses/provider/${provider}?days=${days}`)
      .then(r => { setData(r); setLoading(false); })
      .catch(e => { setError(e.message); setLoading(false); });
  }, [provider, days]);

  if (loading) return (
    <div style={{ textAlign: "center", padding: "3rem 0" }}>
      <RefreshCw size={24} style={{ animation: "spin 1s linear infinite", color: providerColor(provider), margin: "0 auto 0.5rem" }} />
      <p style={{ color: "var(--fg-subtle)", fontSize: "0.8rem" }}>Carregando histórico...</p>
    </div>
  );

  if (error) return <p style={{ color: "#f87171", textAlign: "center", padding: "2rem 0", fontSize: "0.85rem" }}>{error}</p>;

  const history = data?.history || [];

  const chartData = history.map(h => ({
    date: h.report_date?.slice(5) || "?",
    score: h.score_confianca || 0,
  })).reverse();

  const avgScore = history.length ? (history.reduce((s, h) => s + (h.score_confianca || 0), 0) / history.length).toFixed(1) : "—";
  const successRate = history.length ? ((history.filter(h => h.success).length / history.length) * 100).toFixed(1) : "—";
  const totalTokens = history.reduce((s, h) => s + (h.prompt_tokens || 0) + (h.completion_tokens || 0), 0);
  const totalCost = history.reduce((s, h) => s + (h.cost_usd || 0), 0);
  const errorCount = history.filter(h => !h.success).length;

  return (
    <div>
      <button onClick={onBack} style={{ display: "flex", alignItems: "center", gap: "0.4rem", background: "none", border: "none", cursor: "pointer", color: "var(--fg-muted)", fontSize: "0.8rem", fontWeight: 600, marginBottom: "1rem", padding: 0 }}>
        <ChevronLeft size={15} /> Voltar ao ranking
      </button>

      <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", marginBottom: "1.25rem" }}>
        <span style={{ width: 10, height: 10, borderRadius: "50%", backgroundColor: providerColor(provider), display: "inline-block" }} />
        <div style={{ fontWeight: 800, fontSize: "1rem" }}>{provider}</div>
        <span style={{ fontSize: "0.7rem", color: "var(--fg-subtle)", marginLeft: "0.25rem" }}>
          Últimos {days} dias · {history.length} chamadas
        </span>
      </div>

      <div className="grid-stats-4" style={{ marginBottom: "1.25rem" }}>
        <StatCard icon={Target} label="Score Médio" value={avgScore} color={scoreColor(parseFloat(avgScore))} />
        <StatCard icon={Zap} label="Sucesso" value={`${successRate}%`} color={successColor(parseFloat(successRate))} />
        <StatCard icon={Activity} label="Tokens" value={totalTokens.toLocaleString()} />
        <StatCard icon={DollarSign} label="Custo USD" value={`$${totalCost.toFixed(4)}`} color={totalCost > 0.1 ? "#f87171" : "#34d399"} />
      </div>

      {chartData.length > 1 && (
        <div style={{ background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "4px", padding: "1rem 1rem 0.5rem", marginBottom: "1rem" }}>
          <div style={{ fontSize: "0.68rem", color: "var(--fg-subtle)", marginBottom: "0.5rem", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.05em" }}>
            Evolução do Score
          </div>
          <ResponsiveContainer width="100%" height={160}>
            <LineChart data={chartData} margin={{ top: 5, right: 10, left: -15, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
              <XAxis dataKey="date" tick={{ fontSize: 9, fill: "var(--fg-subtle)" }} />
              <YAxis domain={[0, 100]} tick={{ fontSize: 9, fill: "var(--fg-subtle)" }} />
              <Tooltip
                contentStyle={{ background: "var(--bg-card)", border: "1px solid var(--border)", borderRadius: "3px", fontSize: "0.72rem" }}
                labelStyle={{ color: "var(--fg-subtle)" }}
              />
              <Line type="monotone" dataKey="score" stroke={providerColor(provider)} strokeWidth={2} dot={{ r: 2, fill: providerColor(provider) }} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {history.length > 0 && (
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.72rem" }}>
            <thead>
              <tr style={{ borderBottom: "1px solid var(--border)" }}>
                {["Data", "Modelo", "OK", "Sentimento", "Score", "Tokens", "Custo", "Latência"].map(h => (
                  <th key={h} style={{ padding: "0.45rem 0.5rem", textAlign: "left", color: "var(--fg-subtle)", fontWeight: 600, fontSize: "0.6rem", textTransform: "uppercase", whiteSpace: "nowrap" }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {history.slice().reverse().map((h, i) => (
                <tr key={i} style={{ borderBottom: "1px solid var(--border)", background: i % 2 === 0 ? "transparent" : "var(--bg)" }}>
                  <td style={{ padding: "0.4rem 0.5rem", color: "var(--fg-subtle)" }}>{h.report_date?.slice(5) || "—"}</td>
                  <td style={{ padding: "0.4rem 0.5rem", color: "var(--fg-muted)", fontSize: "0.65rem" }}>{h.model}</td>
                  <td style={{ padding: "0.4rem 0.5rem" }}>
                    <span style={{ width: 7, height: 7, borderRadius: "50%", backgroundColor: h.success ? "#34d399" : "#f87171", display: "inline-block" }} />
                  </td>
                  <td style={{ padding: "0.4rem 0.5rem" }}>
                    <span style={{ fontSize: "0.62rem", fontWeight: 700, padding: "0.1rem 0.35rem", borderRadius: "3px",
                      color: h.sentimento_geral === "otimista" ? "#34d399" : h.sentimento_geral === "pessimista" ? "#f87171" : "#fbbf24",
                      background: h.sentimento_geral === "otimista" ? "#34d39915" : h.sentimento_geral === "pessimista" ? "#f8717115" : "#fbbf2415" }}>
                      {h.sentimento_geral || "—"}
                    </span>
                  </td>
                  <td style={{ padding: "0.4rem 0.5rem", fontWeight: 700, color: scoreColor(h.score_confianca) }}>{h.score_confianca || "—"}</td>
                  <td style={{ padding: "0.4rem 0.5rem", color: "var(--fg-muted)" }}>{((h.prompt_tokens || 0) + (h.completion_tokens || 0)).toLocaleString()}</td>
                  <td style={{ padding: "0.4rem 0.5rem", color: "var(--fg-muted)" }}>${(h.cost_usd || 0).toFixed(4)}</td>
                  <td style={{ padding: "0.4rem 0.5rem", color: "var(--fg-muted)" }}>{h.latency_ms ? `${(h.latency_ms / 1000).toFixed(1)}s` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {errorCount > 0 && (
        <div style={{ marginTop: "1rem", padding: "0.75rem 1rem", borderRadius: "3px", border: "1px solid rgba(248, 113, 113, 0.2)", background: "rgba(248, 113, 113, 0.05)" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", marginBottom: "0.35rem" }}>
            <AlertTriangle size={13} style={{ color: "#f87171" }} />
            <span style={{ fontSize: "0.72rem", fontWeight: 700, color: "#f87171" }}>
              {errorCount} erro{errorCount > 1 ? "s" : ""}
            </span>
          </div>
          {history.filter(h => !h.success).slice(0, 3).map((h, i) => (
            <div key={i} style={{ fontSize: "0.65rem", color: "var(--fg-muted)", marginTop: "0.2rem" }}>
              {h.report_date?.slice(5)}: {h.error_message || "Erro desconhecido"}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function RankingTable({ providers, onSelect }) {
  const [expanded, setExpanded] = useState(null);

  return (
    <div style={{ overflowX: "auto" }}>
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.78rem" }}>
        <thead>
          <tr style={{ borderBottom: "1px solid var(--border)" }}>
            {["#", "Provedor", "Modelo", "Chamadas", "Sucesso", "Score Médio", "Tokens", "Custo"].map(h => (
              <th key={h} style={{ padding: "0.6rem 0.75rem", textAlign: "left", color: "var(--fg-subtle)", fontWeight: 600, fontSize: "0.62rem", textTransform: "uppercase", letterSpacing: "0.04em", whiteSpace: "nowrap" }}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {providers.map((p, i) => {
            const isExpanded = expanded === i;
            return (
              <Fragment key={p.provider}>
                <tr
                  onClick={() => { setExpanded(isExpanded ? null : i); onSelect(p.provider); }}
                  style={{ borderBottom: isExpanded ? "none" : "1px solid var(--border)", background: i % 2 === 0 ? "transparent" : "var(--bg)", cursor: "pointer", transition: "background 0.15s" }}
                  onMouseEnter={e => { if (!isExpanded) e.currentTarget.style.background = "var(--bg-card)"; }}
                  onMouseLeave={e => { if (!isExpanded) e.currentTarget.style.background = i % 2 === 0 ? "transparent" : "var(--bg)"; }}
                >
                  <td style={{ padding: "0.6rem 0.75rem", fontWeight: 700, color: "var(--fg-subtle)" }}>{i + 1}</td>
                  <td style={{ padding: "0.6rem 0.75rem" }}>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                      <span style={{ width: 8, height: 8, borderRadius: "50%", backgroundColor: providerColor(p.provider), flexShrink: 0 }} />
                      <span style={{ fontWeight: 700, color: "var(--fg)" }}>{p.provider}</span>
                    </div>
                  </td>
                  <td style={{ padding: "0.6rem 0.75rem", color: "var(--fg-muted)", fontSize: "0.7rem" }}>{p.model}</td>
                  <td style={{ padding: "0.6rem 0.75rem", color: "var(--fg)" }}>{p.total_calls}</td>
                  <td style={{ padding: "0.6rem 0.75rem" }}>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                      <div style={{ width: 48, height: 6, borderRadius: 3, background: "var(--border)", overflow: "hidden" }}>
                        <div style={{ width: `${p.success_pct || 0}%`, height: "100%", borderRadius: 3, background: successColor(p.success_pct), transition: "width 0.3s" }} />
                      </div>
                      <span style={{ fontWeight: 700, fontSize: "0.72rem", color: successColor(p.success_pct) }}>{p.success_pct}%</span>
                    </div>
                  </td>
                  <td style={{ padding: "0.6rem 0.75rem", fontWeight: 700, color: scoreColor(p.avg_score) }}>{p.avg_score}</td>
                  <td style={{ padding: "0.6rem 0.75rem", color: "var(--fg-muted)" }}>{(p.total_tokens || 0).toLocaleString()}</td>
                  <td style={{ padding: "0.6rem 0.75rem", fontWeight: 700, color: (p.total_cost_usd || 0) > 0.05 ? "#f87171" : "var(--fg-muted)" }}>
                    ${(p.total_cost_usd || 0).toFixed(4)}
                  </td>
                </tr>
                {isExpanded && (
                  <tr>
                    <td colSpan={8} style={{ padding: "0.75rem", background: "var(--bg)", borderBottom: "1px solid var(--border)" }}>
                      <div style={{ fontSize: "0.65rem", color: "var(--fg-subtle)", marginBottom: "0.4rem" }}>
                        {p.successful} de {p.total_calls} chamadas bem-sucedidas · {(p.total_tokens || 0).toLocaleString()} tokens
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

export default function AIPerformanceModal({ onClose }) {
  useEscapeKey(onClose);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [days, setDays] = useState(30);
  const [activeProvider, setActiveProvider] = useState(null);

  const load = (d) => {
    setLoading(true);
    setError(null);
    setActiveProvider(null);
    apiClient.get(`/ai-performance?days=${d}`)
      .then(r => { setData(r); setLoading(false); })
      .catch(e => { setError(e.message); setLoading(false); });
  };

  useEffect(() => { load(days); }, []);

  const providers = data?.providers || [];
  const totalCost = providers.reduce((s, p) => s + (p.total_cost_usd || 0), 0);
  const avgSuccess = providers.length ? (providers.reduce((s, p) => s + (p.success_pct || 0), 0) / providers.length).toFixed(1) : "—";
  const bestProvider = providers.length ? providers.reduce((a, b) => (a.success_pct || 0) > (b.success_pct || 0) ? a : b) : null;

  const chartData = providers.map(p => ({
    name: p.provider,
    success_pct: p.success_pct || 0,
    avg_score: p.avg_score || 0,
    fill: providerColor(p.provider),
  }));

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
        maxWidth: "820px", maxHeight: "88vh", overflowY: "auto",
        boxShadow: "0 32px 80px rgba(0,0,0,0.5)", color: "var(--fg)",
      }}>

        {/* Header */}
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "1.5rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            <div style={{ background: "#f9731615", border: "1px solid #f9731630", borderRadius: "3px", padding: "0.5rem" }}>
              <BarChart2 size={22} style={{ color: "#f97316" }} />
            </div>
            <div>
              <div style={{ fontWeight: 900, fontSize: "1.1rem" }}>Performance das IAs</div>
              <div style={{ fontSize: "0.7rem", color: "var(--fg-subtle)" }}>
                Ranking comparativo · Últimos {days} dias
              </div>
            </div>
          </div>
          <button onClick={onClose} style={{ background: "none", border: "1px solid var(--border)", borderRadius: "3px", padding: "0.4rem 0.6rem", cursor: "pointer", color: "var(--fg-muted)" }}>
            <X size={16} />
          </button>
        </div>

        {/* Filters */}
        {!activeProvider && (
          <div style={{ display: "flex", gap: "0.5rem", marginBottom: "1.5rem", flexWrap: "wrap" }}>
            {[7, 14, 30, 60, 90].map(d => (
              <button key={d} onClick={() => { setDays(d); load(d); }}
                style={{ padding: "0.35rem 0.875rem", borderRadius: "3px", border: "1px solid var(--border)", cursor: "pointer", fontSize: "0.78rem", fontWeight: 600,
                  background: days === d ? "#f9731620" : "var(--bg)", color: days === d ? "#f97316" : "var(--fg-muted)",
                  borderColor: days === d ? "#f9731640" : "var(--border)" }}>
                {d} dias
              </button>
            ))}
          </div>
        )}

        {loading && (
          <div style={{ textAlign: "center", padding: "3rem 0" }}>
            <RefreshCw size={28} style={{ animation: "spin 1s linear infinite", color: "#f97316", margin: "0 auto 0.75rem" }} />
            <p style={{ color: "var(--fg-subtle)", fontSize: "0.875rem" }}>Carregando performance...</p>
          </div>
        )}

        {error && (
          <div style={{ textAlign: "center", padding: "2rem 0" }}>
            <p style={{ color: "#f87171", fontSize: "0.875rem", marginBottom: "0.75rem" }}>{error}</p>
            {error.includes("não disponível") && (
              <p style={{ color: "var(--fg-subtle)", fontSize: "0.75rem" }}>
                Execute a migração: <code style={{ background: "var(--bg)", padding: "0.15rem 0.4rem", borderRadius: "3px" }}>python -m scripts.migrate_ai_responses</code>
              </p>
            )}
          </div>
        )}

        {data && !loading && !activeProvider && (
          <>
            {/* Summary cards */}
            <div className="grid-stats-4" style={{ marginBottom: "1.5rem" }}>
              <StatCard icon={Activity} label="Providers" value={providers.length} />
              <StatCard icon={Zap} label="Sucesso Médio" value={`${avgSuccess}%`} color={successColor(parseFloat(avgSuccess))} />
              <StatCard icon={Target} label="Melhor" value={bestProvider?.provider || "—"} color="#34d399" />
              <StatCard icon={DollarSign} label="Custo Total" value={`$${totalCost.toFixed(4)}`} color={totalCost > 0.1 ? "#f87171" : "#34d399"} />
            </div>

            {/* Bar chart */}
            {chartData.length > 0 && (
              <div style={{ background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "4px", padding: "1rem 1rem 0.5rem", marginBottom: "1.25rem" }}>
                <div style={{ fontSize: "0.68rem", color: "var(--fg-subtle)", marginBottom: "0.5rem", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.05em" }}>
                  Taxa de Sucesso por Provider
                </div>
                <ResponsiveContainer width="100%" height={180}>
                  <BarChart data={chartData} margin={{ top: 5, right: 10, left: -15, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                    <XAxis dataKey="name" tick={{ fontSize: 9, fill: "var(--fg-subtle)" }} />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 9, fill: "var(--fg-subtle)" }} />
                    <Tooltip
                      contentStyle={{ background: "var(--bg-card)", border: "1px solid var(--border)", borderRadius: "3px", fontSize: "0.72rem" }}
                      formatter={(value, name) => [`${value}%`, name === "success_pct" ? "Sucesso" : "Score"]}
                    />
                    <Bar dataKey="success_pct" radius={[4, 4, 0, 0]} name="Sucesso">
                      {chartData.map((entry, idx) => (
                        <Cell key={idx} fill={entry.fill} fillOpacity={0.85} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}

            {/* Ranking table */}
            <div style={{ fontSize: "0.7rem", color: "var(--fg-subtle)", marginBottom: "0.75rem", fontWeight: 600 }}>
              Clique em um provider para ver o histórico detalhado
            </div>
            <RankingTable providers={providers} onSelect={setActiveProvider} />

            <p style={{ fontSize: "0.65rem", color: "var(--fg-subtle)", marginTop: "1.25rem", textAlign: "center" }}>
              Dados extraídos da tabela ai_responses · Atualizado a cada execução do pipeline
            </p>
          </>
        )}

        {data && !loading && activeProvider && (
          <ProviderDetail provider={activeProvider} days={days} onBack={() => setActiveProvider(null)} />
        )}
      </div>
      <style>{`@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }`}</style>
    </div>,
    document.body
  );
}
