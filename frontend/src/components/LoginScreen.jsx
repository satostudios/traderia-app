import { useState, lazy, Suspense } from "react";
import { LogIn } from "lucide-react";
import Logo from "./art/Logo";
import { apiClient } from "../api/client";

const LegalModal = lazy(() => import("./legal/LegalModal"));

export default function LoginScreen({ onLogin }) {
  const [legal, setLegal] = useState(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError]       = useState("");
  const [loading, setLoading]   = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setLoading(true); setError("");
    try {
      await apiClient.login(username, password);
      onLogin();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div style={{
      minHeight: "100vh", display: "flex", alignItems: "center",
      justifyContent: "center", background: "var(--bg)", padding: "1rem",
    }}>
      <div style={{
        width: "100%", maxWidth: 380,
        background: "var(--bg-card)", border: "1px solid var(--border)",
        borderRadius: "4px", padding: "2.5rem",
        boxShadow: "0 24px 64px rgba(0,0,0,0.3)",
      }}>
        {/* Logo */}
        <div style={{ textAlign: "center", marginBottom: "2rem" }}>
          <div style={{ display: "inline-flex", marginBottom: "1rem" }}>
            <Logo size={56} />
          </div>
          <h1 style={{ margin: 0, fontWeight: 600, fontSize: "1.5rem", letterSpacing: "-0.02em", color: "var(--fg)" }}>
            TraderIA
          </h1>
          <p style={{ margin: "0.25rem 0 0", fontSize: "0.8rem", color: "var(--fg-subtle)" }}>
            12 bolsas, várias IAs
          </p>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit}>
          <div style={{ marginBottom: "1rem" }}>
            <label style={{ display: "block", fontSize: "0.75rem", fontWeight: 600, color: "var(--fg-subtle)", marginBottom: "0.4rem" }}>
              Usuário
            </label>
            <input
              type="text" value={username} onChange={e => setUsername(e.target.value)}
              required autoFocus
              style={{
                width: "100%", padding: "0.65rem 0.9rem", borderRadius: "3px",
                border: "1px solid var(--border)", background: "var(--bg)",
                color: "var(--fg)", fontSize: "0.9rem", outline: "none",
                boxSizing: "border-box",
              }}
            />
          </div>

          <div style={{ marginBottom: "1.5rem" }}>
            <label style={{ display: "block", fontSize: "0.75rem", fontWeight: 600, color: "var(--fg-subtle)", marginBottom: "0.4rem" }}>
              Senha
            </label>
            <input
              type="password" value={password} onChange={e => setPassword(e.target.value)}
              required
              style={{
                width: "100%", padding: "0.65rem 0.9rem", borderRadius: "3px",
                border: "1px solid var(--border)", background: "var(--bg)",
                color: "var(--fg)", fontSize: "0.9rem", outline: "none",
                boxSizing: "border-box",
              }}
            />
          </div>

          {error && (
            <p style={{ color: "var(--down)", fontSize: "0.8rem", marginBottom: "1rem", textAlign: "center" }}>
              {error}
            </p>
          )}

          <button type="submit" disabled={loading} style={{
            width: "100%", padding: "0.75rem", borderRadius: "3px",
            background: "var(--accent)", color: "var(--bg)", fontWeight: 600,
            fontSize: "0.9rem", border: "none", cursor: loading ? "not-allowed" : "pointer",
            opacity: loading ? 0.7 : 1, display: "flex", alignItems: "center",
            justifyContent: "center", gap: "0.5rem",
          }}>
            <LogIn size={16} />
            {loading ? "Entrando..." : "Entrar"}
          </button>
        </form>
        <p className="login-legal">
          Ao entrar, você concorda com os <button type="button" onClick={() => setLegal("termos")}>Termos de Uso</button> e
          declara ter lido a <button type="button" onClick={() => setLegal("privacidade")}>Política de Privacidade</button>.
          Ferramenta educacional: não é recomendação de investimento e nunca pedimos dinheiro ou senhas de banco.
        </p>
        {legal && (
          <Suspense fallback={null}>
            <LegalModal key={legal} initial={legal} onClose={() => setLegal(null)} />
          </Suspense>
        )}
      </div>
    </div>
  );
}
