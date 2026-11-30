import { motion } from "framer-motion";
import { DollarSign, Lightbulb, AlertTriangle, TrendingUp, ChevronRight } from "lucide-react";

const PROVIDER_COLORS = {
  claude: "#d97706", mistral: "#6366f1", gemini: "#4285f4",
  groq: "#f97316", deepseek: "#06b6d4",
};

export default function AICostPanel({ mlops }) {
  if (!mlops || !mlops.costs) return null;

  const { costs, improvements } = mlops;
  const { by_provider, total_cost_usd, total_tokens, total_calls } = costs;
  const providers = Object.entries(by_provider || {});

  if (providers.length === 0) return null;

  const costColor = total_cost_usd > 0.05 ? "#f87171" : total_cost_usd > 0.02 ? "#fbbf24" : "#34d399";

  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      className="relative border rounded overflow-hidden"
      style={{ backgroundColor: "var(--bg-card)", borderColor: "var(--border)" }}
    >
      <div className="relative" style={{ padding: "0.75rem 1rem" }}>
        <div className="section-head">
          <div>
            <h2 className="section-title">Custos das IAs</h2>
            <p className="section-sub">Tokens e custo por provedor nesta análise</p>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.875rem" }}>
            <thead>
              <tr style={{ borderBottom: "1px solid var(--border)" }}>
                <th style={{ textAlign: "left", padding: "0.75rem 1rem", color: "var(--fg-subtle)", fontWeight: 600, fontSize: "0.75rem", textTransform: "uppercase", letterSpacing: "0.05em" }}>Provedor</th>
                <th style={{ textAlign: "left", padding: "0.75rem 1rem", color: "var(--fg-subtle)", fontWeight: 600, fontSize: "0.75rem", textTransform: "uppercase", letterSpacing: "0.05em" }}>Modelo</th>
                <th style={{ textAlign: "right", padding: "0.75rem 1rem", color: "var(--fg-subtle)", fontWeight: 600, fontSize: "0.75rem", textTransform: "uppercase", letterSpacing: "0.05em" }}>Calls</th>
                <th style={{ textAlign: "right", padding: "0.75rem 1rem", color: "var(--fg-subtle)", fontWeight: 600, fontSize: "0.75rem", textTransform: "uppercase", letterSpacing: "0.05em" }}>Prompt</th>
                <th style={{ textAlign: "right", padding: "0.75rem 1rem", color: "var(--fg-subtle)", fontWeight: 600, fontSize: "0.75rem", textTransform: "uppercase", letterSpacing: "0.05em" }}>Completion</th>
                <th style={{ textAlign: "right", padding: "0.75rem 1rem", color: "var(--fg-subtle)", fontWeight: 600, fontSize: "0.75rem", textTransform: "uppercase", letterSpacing: "0.05em" }}>Total Tokens</th>
                <th style={{ textAlign: "right", padding: "0.75rem 1rem", color: "var(--fg-subtle)", fontWeight: 600, fontSize: "0.75rem", textTransform: "uppercase", letterSpacing: "0.05em" }}>Custo (USD)</th>
              </tr>
            </thead>
            <tbody>
              {providers.map(([name, data]) => (
                <tr key={name} style={{ borderBottom: "1px solid var(--border)" }}>
                  <td style={{ padding: "0.75rem 1rem" }}>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                      <span style={{
                        display: "inline-block", width: 8, height: 8, borderRadius: "50%",
                        backgroundColor: PROVIDER_COLORS[name] || "#888",
                        flexShrink: 0,
                      }} />
                      <span style={{ fontWeight: 600, color: "var(--fg)" }}>{name}</span>
                    </div>
                  </td>
                  <td style={{ padding: "0.75rem 1rem", color: "var(--fg-muted)", fontSize: "0.8rem" }}>{data.model}</td>
                  <td style={{ padding: "0.75rem 1rem", textAlign: "right", color: "var(--fg)" }}>{data.calls}</td>
                  <td style={{ padding: "0.75rem 1rem", textAlign: "right", color: "var(--fg)" }}>{data.prompt_tokens?.toLocaleString()}</td>
                  <td style={{ padding: "0.75rem 1rem", textAlign: "right", color: "var(--fg)" }}>{data.completion_tokens?.toLocaleString()}</td>
                  <td style={{ padding: "0.75rem 1rem", textAlign: "right", fontWeight: 600, color: "var(--fg)" }}>{data.total_tokens?.toLocaleString()}</td>
                  <td style={{ padding: "0.75rem 1rem", textAlign: "right", fontWeight: 700, color: costColor }}>
                    ${data.cost_usd?.toFixed(6)}
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <td colSpan={5} style={{ padding: "1rem 1rem 0.5rem", textAlign: "right", fontWeight: 700, color: "var(--fg)", fontSize: "0.9rem" }}>
                  Total
                </td>
                <td style={{ padding: "1rem 1rem 0.5rem", textAlign: "right", fontWeight: 700, color: "var(--fg)", fontSize: "0.9rem" }}>
                  {total_tokens?.toLocaleString()}
                </td>
                <td style={{ padding: "1rem 1rem 0.5rem", textAlign: "right", fontWeight: 800, fontSize: "1rem", color: costColor }}>
                  ${total_cost_usd?.toFixed(6)}
                </td>
              </tr>
              <tr>
                <td colSpan={7} style={{ padding: "0.25rem 1rem 0", textAlign: "right", color: "var(--fg-subtle)", fontSize: "0.75rem" }}>
                  {total_calls} chamada{total_calls !== 1 ? "s" : ""} · Preços por milhão de tokens (MTok)
                </td>
              </tr>
            </tfoot>
          </table>
        </div>

        {improvements?.recommendations?.length > 0 && (
          <div style={{ marginTop: "1.5rem", padding: "1rem 1.25rem", borderRadius: "4px", border: "1px solid rgba(251, 191, 36, 0.2)", background: "rgba(251, 191, 36, 0.05)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.75rem" }}>
              <Lightbulb size={15} style={{ color: "#fbbf24", flexShrink: 0 }} />
              <span style={{ fontWeight: 700, fontSize: "0.8rem", color: "#fbbf24" }}>Recomendações de Otimização</span>
            </div>
            <ul style={{ margin: 0, padding: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "0.5rem" }}>
              {improvements.recommendations.map((rec, i) => (
                <li key={i} style={{ display: "flex", alignItems: "flex-start", gap: "0.5rem", fontSize: "0.8rem", color: "var(--fg-muted)" }}>
                  <ChevronRight size={13} style={{ color: "#fbbf24", flexShrink: 0, marginTop: 2 }} />
                  {rec}
                </li>
              ))}
            </ul>
          </div>
        )}

        {improvements?.issues?.length > 0 && (
          <div style={{ marginTop: "0.75rem", padding: "1rem 1.25rem", borderRadius: "4px", border: "1px solid rgba(248, 113, 113, 0.2)", background: "rgba(248, 113, 113, 0.05)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.75rem" }}>
              <AlertTriangle size={15} style={{ color: "#f87171", flexShrink: 0 }} />
              <span style={{ fontWeight: 700, fontSize: "0.8rem", color: "#f87171" }}>Alertas</span>
            </div>
            <ul style={{ margin: 0, padding: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "0.5rem" }}>
              {improvements.issues.map((issue, i) => (
                <li key={i} style={{ display: "flex", alignItems: "flex-start", gap: "0.5rem", fontSize: "0.8rem", color: "var(--fg-muted)" }}>
                  <span style={{ color: "#f87171", flexShrink: 0, fontWeight: 700 }}>!</span>
                  {issue}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </motion.div>
  );
}
