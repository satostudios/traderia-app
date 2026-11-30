import { useEffect, useState } from "react";
import { apiClient } from "../../api/client";
import { Termos, Privacidade, Riscos } from "./docs";
import { useLegalInfo, getTermsStatus, acceptTerms } from "./legalApi";
import "./legal.css";

// Antes de usar o painel: aceite dos Termos e ciência da Política na versão vigente.
// O aceite fica registrado (usuário, versão e data). Versão nova = novo aceite.
export default function AcceptGate({ children }) {
  const [st, setSt] = useState({ loading: true });
  useEffect(() => {
    let alive = true;
    getTermsStatus()
      .then(s => alive && setSt({ ok: s.aceito, versoes: s.versoes }))
      // se a verificação falhar (backend antigo, rede), não trava o painel
      .catch(() => alive && setSt({ ok: true }));
    return () => { alive = false; };
  }, []);

  if (st.loading) return null;
  if (st.ok) return children;
  return <Gate versoes={st.versoes} onDone={() => setSt({ ok: true })} />;
}

function Gate({ versoes, onDone }) {
  const info = useLegalInfo();
  const [tab, setTab] = useState("termos");
  const [t, setT] = useState(false);
  const [p, setP] = useState(false);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true); setErr(null);
    try { await acceptTerms(versoes); onDone(); } catch (e) { setErr(e.message); setBusy(false); }
  };
  return (
    <div className="legal-gate">
      <div className="legal-box gate" role="dialog" aria-modal="true" aria-labelledby="gate-title">
        <div className="legal-head"><strong id="gate-title">Antes de continuar</strong></div>
        <p className="gate-lead">A TraderIA é uma ferramenta educacional: não é corretora, não pede dinheiro nem senhas de banco e não recomenda investimentos. Leia os documentos abaixo.</p>
        <div className="legal-tabs" role="tablist">
          {[["termos", "Termos de Uso"], ["privacidade", "Privacidade"], ["riscos", "Riscos"]].map(([k, l]) =>
            <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>)}
        </div>
        <div className="legal-body gate-body">
          {tab === "termos" && <Termos info={info} />}
          {tab === "privacidade" && <Privacidade info={info} />}
          {tab === "riscos" && <Riscos />}
        </div>
        <div className="gate-foot">
          <label><input type="checkbox" checked={t} onChange={e => setT(e.target.checked)} /><span>Li e aceito os <strong>Termos de Uso</strong> e o Aviso de riscos.</span></label>
          <label><input type="checkbox" checked={p} onChange={e => setP(e.target.checked)} /><span>Li a <strong>Política de Privacidade</strong> e entendi como meus dados são tratados.</span></label>
          {err && <p className="legal-err" role="alert">{err}</p>}
          <div className="gate-actions">
            <button className="legal-btn ghost" onClick={() => apiClient.logout()}>Sair</button>
            <button className="legal-btn" onClick={go} disabled={!t || !p || busy}>{busy ? "Registrando…" : "Aceitar e continuar"}</button>
          </div>
        </div>
      </div>
    </div>
  );
}
