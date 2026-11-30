import { useState } from "react";
import { createPortal } from "react-dom";
import { X, Download, Trash2 } from "lucide-react";
import useEscapeKey from "../../hooks/useEscapeKey";
import { Termos, Privacidade, Riscos } from "./docs";
import { useLegalInfo, exportMyData, deleteMyData, DELETE_PHRASE } from "./legalApi";
import "./legal.css";

// Documentos legais + "Meus dados" (direitos do titular, LGPD art. 18).
export default function LegalModal({ onClose, initial = "termos", authed = false }) {
  useEscapeKey(onClose);
  const info = useLegalInfo();
  const [tab, setTab] = useState(initial);
  const TABS = [["termos", "Termos de Uso"], ["privacidade", "Privacidade"], ["riscos", "Riscos"], ...(authed ? [["dados", "Meus dados"]] : [])];
  return createPortal(
    <div className="legal-overlay" onClick={onClose}>
      <div className="legal-box" role="dialog" aria-modal="true" aria-label="Privacidade e termos" onClick={e => e.stopPropagation()}>
        <div className="legal-head">
          <strong>Privacidade e termos</strong>
          <button className="icon-btn legal-close" onClick={onClose} aria-label="Fechar"><X size={16} /></button>
        </div>
        <div className="legal-tabs" role="tablist">
          {TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>)}
        </div>
        <div className="legal-body">
          {tab === "termos" && <Termos info={info} />}
          {tab === "privacidade" && <Privacidade info={info} />}
          {tab === "riscos" && <Riscos />}
          {tab === "dados" && <MyData info={info} />}
        </div>
      </div>
    </div>,
    document.body,
  );
}

function MyData({ info }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [err, setErr] = useState(null);
  const [phrase, setPhrase] = useState("");

  const download = async () => {
    setBusy(true); setErr(null); setMsg(null);
    try {
      const data = await exportMyData();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `traderia-meus-dados-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setMsg("Cópia gerada. O arquivo foi salvo pelo seu navegador.");
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  };

  const erase = async () => {
    setBusy(true); setErr(null); setMsg(null);
    try {
      const r = await deleteMyData(phrase);
      const n = r.apagado || {};
      setMsg(`Dados apagados: ${n.carteiras ?? 0} carteira(s), ${n.ativos ?? 0} ativo(s), ${n.eventos ?? 0} evento(s), ${n.historico ?? 0} registro(s) de histórico${n.ias != null ? `, ${n.ias} IA(s)` : ""}. ${r.mantido} Você vai sair em seguida.`);
      setPhrase("");
      setTimeout(() => { localStorage.removeItem("traderia_token"); window.location.reload(); }, 5000);
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  };

  return (
    <article className="legal-doc">
      <h3>Meus dados</h3>
      <p>Seus direitos de titular (LGPD art. 18), direto por aqui, sem precisar pedir para ninguém.</p>

      <h4>Baixar uma cópia</h4>
      <p>Gera um arquivo JSON com tudo o que está ligado à sua conta: carteiras e registros, ativos e eventos cadastrados, histórico de alterações, aceites dos termos e as IAs cadastradas (sem a chave).</p>
      <button className="legal-btn" onClick={download} disabled={busy}><Download size={14} /> Baixar meus dados</button>

      <h4>Corrigir</h4>
      <p>Operações, aportes, poupança e CDB podem ser corrigidos ou excluídos na própria tela de Carteiras. As IAs, em Minhas IAs.</p>

      <h4>Excluir todos os meus dados</h4>
      <p>Apaga carteiras, registros, ativos, eventos, histórico, aceites e IAs cadastradas. <strong>Não dá para desfazer.</strong> Ficam só os registros de acesso do servidor (IP, data e hora), pelo prazo legal de 6 meses.
        A conta de acesso em si é criada pelo operador: para removê-la, escreva para {info?.email ? <a href={`mailto:${info.email}`}>{info.email}</a> : <span className="legal-missing">contato não informado</span>}.</p>
      <label className="legal-confirm">
        Para confirmar, digite <code>{DELETE_PHRASE}</code>
        <input value={phrase} onChange={e => setPhrase(e.target.value)} autoComplete="off" aria-label="Frase de confirmação" />
      </label>
      <button className="legal-btn danger" onClick={erase} disabled={busy || phrase.trim().toUpperCase() !== DELETE_PHRASE}>
        <Trash2 size={14} /> Excluir meus dados
      </button>

      {msg && <p className="legal-ok" role="status">{msg}</p>}
      {err && <p className="legal-err" role="alert">{err}</p>}
    </article>
  );
}
