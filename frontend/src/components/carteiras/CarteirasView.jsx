import { useState } from "react";
import "./carteiras.css";
import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../../api/client";
import CompareView from "./CompareView";
import PortfolioDetail from "./PortfolioDetail";
import Tools from "./Tools";
import CdiView from "./CdiView";
import MonteCarloView from "./MonteCarloView";
import { MODE, today } from "./fmt";
import { Field } from "./ui";
import { useAct, qopts } from "./hooks";

// Carteiras comparativas: registro, simulação e comparação educacional.
// Sem ordens, sem custódia, sem recomendação.
export default function CarteirasView() {
  const [tab, setTab] = useState("carteiras");
  const [sel, setSel] = useState(null);
  const list = useQuery({ ...qopts, queryKey: ["carteiras"], queryFn: () => apiClient.get("/carteiras") });
  const ports = list.data || [];
  // seleção derivada: se a escolhida sumiu (excluída), cai na primeira
  const current = ports.some(p => p.id === sel) ? sel : (ports[0]?.id ?? null);

  return (
    <div className="view">
      <div className="section-head">
        <div>
          <h2 className="section-title">Carteiras</h2>
          <p className="section-sub">Registre ações, poupança e CDB, simule pesos e compare com o CDI. Ferramenta educacional: não executa ordens nem recomenda investimentos.</p>
        </div>
      </div>
      <div className="tabs" role="tablist" aria-label="Carteiras">
        {[["carteiras", "Minhas carteiras"], ["comparar", "Comparar"], ["montecarlo", "Monte Carlo"], ["cdi", "CDI"], ["ferramentas", "Calculadoras"]].map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className="tab" onClick={() => setTab(k)}>
            {tab === k && <span className="tab-bg" />}<span>{l}</span>
          </button>
        ))}
      </div>

      {list.error && <p className="state-inline err">Não foi possível carregar as carteiras: {list.error.message}</p>}
      {tab === "carteiras" && (
        <div className="cw-layout">
          <aside className="panel cw-list" aria-label="Lista de carteiras">
            <div className="panel-head"><strong style={{ fontSize: 13 }}>Carteiras</strong><span className="cell-sub">{ports.length}</span></div>
            <ul>
              {ports.map(p => (
                <li key={p.id}>
                  <button className={`cw-item${current === p.id ? " on" : ""}`} onClick={() => setSel(p.id)} aria-current={current === p.id ? "true" : undefined}>
                    <span>{p.nome}</span><span className="badge">{MODE[p.modo]?.label}</span>
                  </button>
                </li>
              ))}
              {!ports.length && !list.isLoading && <li className="cell-sub" style={{ padding: "0.5rem 0.75rem" }}>Nenhuma ainda.</li>}
            </ul>
            <NewPortfolio onCreated={(p) => setSel(p.id)} />
          </aside>
          <div className="cw-main">
            {current != null ? <PortfolioDetail key={current} pid={current} onDeleted={() => setSel(null)} />
              : <div className="state"><h2>Crie sua primeira carteira</h2><p>Escolha "Registro" para acompanhar o que você tem, ou "Simulada" para testar pesos.</p></div>}
          </div>
        </div>
      )}
      {tab === "comparar" && <CompareView portfolios={ports} />}
      {tab === "montecarlo" && (
        <MonteCarloView
          portfolios={ports}
          queryPrefix="montecarlo-user"
          endpoint={(id, body) => apiClient.post(`/carteiras/${id}/montecarlo`, body)}
        />
      )}
      {tab === "cdi" && <CdiView />}
      {tab === "ferramentas" && <Tools />}
    </div>
  );
}

function NewPortfolio({ onCreated }) {
  const [name, setName] = useState("");
  const [mode, setMode] = useState("registro");
  const act = useAct(() => apiClient.post("/carteiras", {
    name, mode, ...(mode === "simulada" ? { start_date: `${Number(today().slice(0, 4)) - 1}${today().slice(4)}`, settings: { capital: "10000" } } : {}),
  }), { onDone: (p) => { setName(""); onCreated(p); } });
  return (
    <form className="cw-new" onSubmit={e => { e.preventDefault(); act.run(); }}>
      <Field label="Nova carteira"><input className="inp" value={name} onChange={e => setName(e.target.value)} placeholder="Nome" maxLength={80} required /></Field>
      <fieldset className="cw-modes">
        <legend className="sr-only">Modo</legend>
        {Object.entries(MODE).map(([k, m]) => (
          <label key={k} className={`cw-mode${mode === k ? " on" : ""}`}>
            <input type="radio" name="modo" value={k} checked={mode === k} onChange={() => setMode(k)} />
            <span><strong>{m.label}</strong><span className="cell-sub">{m.desc}</span></span>
          </label>
        ))}
      </fieldset>
      {act.error && <p className="form-err">{act.error}</p>}
      <button className="btn-primary" disabled={act.busy}>{act.busy ? "Criando…" : "Criar carteira"}</button>
    </form>
  );
}
