import useEscapeKey from "../hooks/useEscapeKey";
import { useState, useEffect } from "react";
import { createPortal } from "react-dom";
import { X, Brain, Plus, Trash2, Zap, ExternalLink, CheckCircle2, XCircle } from "lucide-react";
import { apiClient } from "../api/client";

const input = {
  width: "100%", padding: "0.6rem 0.75rem", borderRadius: "3px",
  border: "1px solid var(--border)", background: "var(--bg)", color: "var(--fg)",
  fontSize: "0.85rem", boxSizing: "border-box",
};
const label = { fontSize: "0.68rem", fontWeight: 700, color: "var(--fg-subtle)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: "0.3rem", display: "block" };
const btn = (color) => ({
  display: "inline-flex", alignItems: "center", gap: "0.35rem",
  padding: "0.4rem 0.7rem", borderRadius: "3px", cursor: "pointer",
  border: `1px solid ${color}40`, background: `${color}12`, color, fontSize: "0.75rem", fontWeight: 700,
});

function Status({ ai }) {
  if (ai.last_test_ok === true) return <span style={{ color: "#34d399", display: "inline-flex", gap: 4, alignItems: "center" }}><CheckCircle2 size={13} /> Funcionando</span>;
  if (ai.last_test_ok === false) return <span style={{ color: "#f87171", display: "inline-flex", gap: 4, alignItems: "center" }} title={ai.last_error || ""}><XCircle size={13} /> Falhou no teste</span>;
  return <span style={{ color: "var(--fg-subtle)" }}>Ainda não testada</span>;
}

export default function UserAIsModal({ onClose }) {
  useEscapeKey(onClose);
  const [presets, setPresets] = useState(null);
  const [ais, setAis] = useState([]);
  const [form, setForm] = useState({ provider: "openrouter", model: "", api_key: "", name: "" });
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);

  const load = () => apiClient.get("/ai-providers").then(setAis).catch(e => setError(e.message));

  useEffect(() => {
    apiClient.get("/ai-providers/presets")
      .then(p => { setPresets(p); setForm(f => ({ ...f, model: p[f.provider]?.default_model || "" })); })
      .catch(e => setError(e.message));
    load();
  }, []);

  const preset = presets?.[form.provider];

  const run = async (key, fn) => {
    setBusy(key); setError(null);
    try { await fn(); await load(); } catch (e) { setError(e.message); } finally { setBusy(null); }
  };

  const add = (e) => {
    e.preventDefault();
    run("add", async () => {
      const created = await apiClient.post("/ai-providers", form);
      setForm(f => ({ ...f, api_key: "", name: "" }));
      await apiClient.post(`/ai-providers/${created.id}/test`);
    });
  };

  return createPortal(
    <div onClick={onClose} style={{
      position: "fixed", inset: 0, zIndex: 9999, background: "rgba(0,0,0,0.65)",
      display: "flex", alignItems: "center", justifyContent: "center", padding: "1rem",
    }}>
      <div onClick={e => e.stopPropagation()} style={{
        background: "var(--bg-card)", border: "1px solid var(--border)",
        borderRadius: "4px", padding: "1.25rem", width: "100%",
        maxWidth: "640px", maxHeight: "88vh", overflowY: "auto",
        boxShadow: "0 32px 80px rgba(0,0,0,0.5)", color: "var(--fg)",
      }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "1.25rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            <div style={{ background: "#3b82f615", border: "1px solid #3b82f630", borderRadius: "3px", padding: "0.5rem" }}>
              <Brain size={22} style={{ color: "#3b82f6" }} />
            </div>
            <div>
              <div style={{ fontWeight: 900, fontSize: "1.1rem" }}>Minhas IAs</div>
              <div style={{ fontSize: "0.7rem", color: "var(--fg-subtle)" }}>
                As IAs ativas entram no consenso da análise diária
              </div>
            </div>
          </div>
          <button onClick={onClose} aria-label="Fechar" style={{ background: "none", border: "1px solid var(--border)", borderRadius: "3px", padding: "0.4rem 0.6rem", cursor: "pointer", color: "var(--fg-muted)" }}>
            <X size={16} />
          </button>
        </div>

        {error && <p role="alert" style={{ color: "#f87171", fontSize: "0.8rem", margin: "0 0 1rem" }}>{error}</p>}

        {/* Lista */}
        {ais.length === 0 ? (
          <p style={{ fontSize: "0.85rem", color: "var(--fg-subtle)", marginBottom: "1.25rem" }}>
            Nenhuma IA própria ainda. Adicione uma abaixo com a sua chave de API.
          </p>
        ) : ais.map(ai => (
          <div key={ai.id} style={{ border: "1px solid var(--border)", borderRadius: "4px", padding: "0.9rem 1rem", marginBottom: "0.6rem", opacity: ai.enabled ? 1 : 0.55 }}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: "0.75rem", flexWrap: "wrap" }}>
              <div style={{ minWidth: 0 }}>
                <div style={{ fontWeight: 800, fontSize: "0.9rem" }}>{ai.name} <span style={{ fontWeight: 500, color: "var(--fg-subtle)", fontSize: "0.75rem" }}>· {ai.provider_label}</span></div>
                <div style={{ fontSize: "0.75rem", color: "var(--fg-muted)", marginTop: 2, wordBreak: "break-all" }}>{ai.model} · chave {ai.key_hint}</div>
                <div style={{ fontSize: "0.72rem", marginTop: 4 }}><Status ai={ai} />{!ai.enabled && <span style={{ color: "var(--fg-subtle)" }}> · desativada</span>}</div>
                {ai.last_test_ok === false && ai.last_error && (
                  <div style={{ fontSize: "0.68rem", color: "#f87171", marginTop: 4, wordBreak: "break-word" }}>{ai.last_error}</div>
                )}
              </div>
              <div style={{ display: "flex", gap: "0.4rem", alignItems: "flex-start", flexWrap: "wrap" }}>
                <button style={btn("#3b82f6")} disabled={!!busy} onClick={() => run(`t${ai.id}`, () => apiClient.post(`/ai-providers/${ai.id}/test`))}>
                  <Zap size={12} /> {busy === `t${ai.id}` ? "Testando…" : "Testar"}
                </button>
                <button style={btn("#a3a3a3")} disabled={!!busy} onClick={() => run(`e${ai.id}`, () => apiClient.post(`/ai-providers/${ai.id}/toggle`, { enabled: !ai.enabled }))}>
                  {ai.enabled ? "Desativar" : "Ativar"}
                </button>
                <button style={btn("#f87171")} disabled={!!busy} aria-label={`Remover ${ai.name}`}
                  onClick={() => window.confirm(`Remover "${ai.name}"? A chave salva será apagada.`) && run(`d${ai.id}`, () => apiClient.post(`/ai-providers/${ai.id}/delete`))}>
                  <Trash2 size={12} />
                </button>
              </div>
            </div>
          </div>
        ))}

        {/* Formulário */}
        <form onSubmit={add} style={{ borderTop: "1px solid var(--border)", marginTop: "1rem", paddingTop: "1.25rem", display: "grid", gap: "0.85rem" }}>
          <div style={{ fontWeight: 800, fontSize: "0.9rem" }}>Adicionar IA</div>
          <div>
            <label style={label} htmlFor="uai-provider">Provedor</label>
            <select id="uai-provider" style={input} value={form.provider}
              onChange={e => setForm(f => ({ ...f, provider: e.target.value, model: presets?.[e.target.value]?.default_model || "" }))}>
              {presets && Object.entries(presets).map(([k, p]) => <option key={k} value={k}>{p.label}</option>)}
            </select>
          </div>
          <div>
            <label style={label} htmlFor="uai-model">Modelo</label>
            <input id="uai-model" style={input} list="uai-models" required maxLength={120} value={form.model}
              onChange={e => setForm(f => ({ ...f, model: e.target.value }))} />
            <datalist id="uai-models">{preset?.examples?.map(m => <option key={m} value={m} />)}</datalist>
          </div>
          <div>
            <label style={label} htmlFor="uai-key">Chave da API</label>
            <input id="uai-key" style={input} type="password" autoComplete="off" required minLength={8} maxLength={300}
              value={form.api_key} onChange={e => setForm(f => ({ ...f, api_key: e.target.value }))} />
            {preset?.key_url && (
              <a href={preset.key_url} target="_blank" rel="noopener noreferrer" style={{ fontSize: "0.7rem", color: "#3b82f6", display: "inline-flex", gap: 4, alignItems: "center", marginTop: 4 }}>
                Onde pegar a chave <ExternalLink size={11} />
              </a>
            )}
          </div>
          <div>
            <label style={label} htmlFor="uai-name">Nome (opcional)</label>
            <input id="uai-name" style={input} maxLength={60} placeholder="Ex.: Claude do trabalho" value={form.name}
              onChange={e => setForm(f => ({ ...f, name: e.target.value }))} />
          </div>
          <p style={{ fontSize: "0.7rem", color: "var(--fg-subtle)", margin: 0 }}>
            A chave fica criptografada no servidor e nunca volta para a tela. Cada análise usa os seus créditos nesse provedor.
          </p>
          <button type="submit" disabled={!!busy || !presets} style={{ ...btn("#3b82f6"), justifyContent: "center", padding: "0.65rem" }}>
            <Plus size={14} /> {busy === "add" ? "Adicionando e testando…" : "Adicionar e testar"}
          </button>
        </form>
      </div>
    </div>,
    document.body
  );
}
