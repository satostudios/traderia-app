import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../../api/client";
import MultiLine from "./MultiLine";
import EquityTab from "./EquityTab";
import { SavingsTab, CdbTab } from "./FixedIncomeTabs";
import { brl, num, pct, dt, today, show, MODE } from "./fmt";
import { Signed, ND } from "./Nd";
import { Field, FormBox, ConfirmDelete, Stat, Warnings } from "./ui";
import { useAct, useForm, dec, qopts } from "./hooks";

export default function PortfolioDetail({ pid, onDeleted }) {
  const q = useQuery({ ...qopts, queryKey: ["resumo", pid], queryFn: () => apiClient.get(`/carteiras/${pid}/resumo`) });
  const [tab, setTab] = useState("resumo");
  const s = q.data;

  if (q.isLoading) return <p className="state-inline">Calculando a carteira (cotações e séries do Banco Central)…</p>;
  if (q.error) return <p className="state-inline err">Não foi possível carregar: {q.error.message}</p>;
  if (!s) return null;

  const registro = s.modo === "registro";
  const TABS = registro
    ? [["resumo", "Resumo"], ["acoes", "Ações"], ["poupanca", "Poupança"], ["cdb", "CDB"], ["caixa", "Aportes e retiradas"], ["historico", "Histórico"]]
    : [["resumo", "Resultado"], ["pesos", "Pesos e premissas"], ["historico", "Histórico"]];

  return (
    <div className="stack">
      <Header key={s.nome} s={s} onDeleted={onDeleted} refreshing={q.isFetching} />
      <div className="tabs" role="tablist" aria-label="Seções da carteira">
        {TABS.map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className="tab" onClick={() => setTab(k)}>
            {tab === k && <span className="tab-bg" />}<span>{l}</span>
          </button>
        ))}
      </div>
      {tab === "resumo" && (registro ? <Summary s={s} /> : <SimResult s={s} />)}
      {tab === "acoes" && <EquityTab pid={pid} s={s} />}
      {tab === "poupanca" && <SavingsTab pid={pid} s={s} />}
      {tab === "cdb" && <CdbTab pid={pid} s={s} />}
      {tab === "caixa" && <CashTab pid={pid} s={s} />}
      {tab === "pesos" && <Weights pid={pid} s={s} />}
      {tab === "historico" && <Audit pid={pid} />}
    </div>
  );
}

function Header({ s, onDeleted, refreshing }) {
  const [name, setName] = useState(s.nome);
  const [editing, setEditing] = useState(false);
  const rename = useAct(() => apiClient.patch(`/carteiras/${s.id}`, { name }), { onDone: () => setEditing(false) });
  const dup = useAct(() => apiClient.post(`/carteiras/${s.id}/duplicar`, {}));
  const del = useAct(() => apiClient.del(`/carteiras/${s.id}`), { onDone: onDeleted });
  return (
    <div className="pd-head">
      {editing ? (
        <form className="row-inline" onSubmit={e => { e.preventDefault(); rename.run(); }}>
          <input className="inp" value={name} onChange={e => setName(e.target.value)} maxLength={80} required aria-label="Nome da carteira" autoFocus />
          <button className="btn-ghost" disabled={rename.busy}>Salvar</button>
          <button type="button" className="btn-ghost" onClick={() => setEditing(false)}>Cancelar</button>
        </form>
      ) : <h2 className="pd-title">{s.nome}</h2>}
      <span className="badge" title={MODE[s.modo]?.desc}>{MODE[s.modo]?.label}</span>
      {refreshing && <span className="cell-sub">atualizando…</span>}
      <div className="row-actions" style={{ marginLeft: "auto" }}>
        {!editing && <button className="btn-ghost" onClick={() => setEditing(true)}>Renomear</button>}
        <button className="btn-ghost" onClick={dup.run} disabled={dup.busy}>Duplicar</button>
        <ConfirmDelete what={`a carteira "${s.nome}" e todos os registros`} onConfirm={del.run} busy={del.busy} />
      </div>
      {(rename.error || dup.error || del.error) && <p className="form-err">{rename.error || dup.error || del.error}</p>}
    </div>
  );
}

const CLASSES = [["acoes", "Ações"], ["poupanca", "Poupança"], ["cdb", "CDB"], ["caixa", "Caixa"]];

function Summary({ s }) {
  if (s.estado === "vazia") return <p className="state-inline">{s.mensagem}</p>;
  const comp = s.composicao || {};
  const total = Number(s.patrimonio || 0);
  const m = s.metricas || {};
  return (
    <div className="stack">
      <div className="pstats">
        <Stat label="Patrimônio" sub={`em ${dt(s.data)}`}>{show(brl(s.patrimonio), "sem cotação")}</Stat>
        <Stat label="Capital aportado" sub={Number(s.aporte_automatico) > 0 ? `inclui ${brl(s.aporte_automatico)} automático` : null}>{brl(s.aportes)}</Stat>
        <Stat label="Retiradas">{brl(s.retiradas)}</Stat>
        <Stat label="Resultado realizado"><Signed v={s.realizado}>{brl(s.realizado)}</Signed></Stat>
        <Stat label="Não realizado (ações)"><Signed v={s.nao_realizado}>{brl(s.nao_realizado)}</Signed></Stat>
        <Stat label="Proventos recebidos">{brl(s.proventos)}</Stat>
      </div>
      <Warnings items={s.avisos} />
      <section className="panel">
        <div className="panel-head"><strong style={{ fontSize: 13 }}>Composição por classe</strong></div>
        <div className="panel-body">
          {total > 0 && (
            <div className="compbar" role="img" aria-label="Composição por classe">
              {CLASSES.map(([k], i) => Number(comp[k]) > 0 && <span key={k} style={{ width: `${(Number(comp[k]) / total) * 100}%`, background: `var(--s${i + 1})` }} />)}
            </div>
          )}
          <table className="mtable">
            <thead><tr><th>Classe</th><th className="r">Valor</th><th className="r">Peso</th><th>Como é valorizado</th></tr></thead>
            <tbody>
              {CLASSES.map(([k, l], i) => (
                <tr key={k}><td><i className="ml-dot" style={{ background: `var(--s${i + 1})` }} />{l}</td>
                  <td className="r num">{brl(comp[k])}</td><td className="r num">{total > 0 ? `${num((Number(comp[k]) / total) * 100, 1)}%` : "—"}</td>
                  <td className="def">{{ acoes: "quantidade × fechamento do provedor", poupanca: "saldo com rendimentos já creditados", cdb: "curva contratual bruta", caixa: "aportes, vendas e proventos ainda não aplicados" }[k]}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="panel">
        <div className="panel-head"><strong style={{ fontSize: 13 }}>Desempenho desde o início</strong></div>
        <div className="panel-body pstats">
          <Stat label="Retorno (TWR)">{m.retorno != null ? pct(m.retorno) : <ND why={m.why?.retorno} />}</Stat>
          <Stat label="Anualizado">{m.anualizado != null ? pct(m.anualizado) : <ND why={m.why?.anualizado} />}</Stat>
          <Stat label="Volatilidade">{m.volatilidade != null ? pct(m.volatilidade, 2, false) : <ND why={m.why?.volatilidade} />}</Stat>
          <Stat label="Maior queda">{m.max_drawdown != null ? pct(m.max_drawdown) : <ND />}</Stat>
          <Stat label="Sharpe (vs. CDI)">{m.sharpe != null ? num(m.sharpe) : <ND why={m.why?.sharpe} />}</Stat>
        </div>
      </section>
      <p className="footnote">Fontes: {[...new Set(s.fontes || [])].join(" · ") || "—"}. Registros informados por você; cotações e taxas oficiais buscadas automaticamente. Sem recomendação de compra ou venda.</p>
    </div>
  );
}

function CashTab({ pid, s }) {
  const [f, setF, bind] = useForm({ date: today(), kind: "aporte", amount: "", notes: "" });
  const add = useAct(() => apiClient.post(`/carteiras/${pid}/fluxos`, { ...f, amount: dec(f.amount), notes: f.notes || null }),
    { onDone: () => setF(x => ({ ...x, amount: "", notes: "" })) });
  const del = useAct((id) => apiClient.del(`/carteiras/${pid}/fluxos/${id}`));
  return (
    <div className="stack">
      <FormBox title="Aporte ou retirada" onSubmit={add.run} busy={add.busy} error={add.error || del.error} submit="Registrar"
        note="Aportes e retiradas são dinheiro que entra ou sai da carteira. Compras, vendas e aplicações são movimentos internos e não contam aqui. Se uma compra não tiver aporte suficiente antes, o sistema cria um aporte automático para não inventar retorno.">
        <Field label="Data"><input type="date" className="inp" {...bind("date")} required /></Field>
        <Field label="Tipo"><select className="inp" {...bind("kind")}><option value="aporte">Aporte</option><option value="retirada">Retirada</option></select></Field>
        <Field label="Valor (R$)"><input className="inp" inputMode="decimal" {...bind("amount")} required /></Field>
        <Field label="Observação" wide><input className="inp" {...bind("notes")} maxLength={300} /></Field>
      </FormBox>
      <div className="pstats pstats-3">
        <Stat label="Aportes registrados">{brl((s.fluxos || []).filter(x => x.kind === "aporte").reduce((a, x) => a + Number(x.amount), 0))}</Stat>
        <Stat label="Aporte automático">{brl(s.aporte_automatico)}</Stat>
        <Stat label="Caixa hoje">{brl(s.composicao?.caixa)}</Stat>
      </div>
      {(s.fluxos || []).length > 0 && (
        <table className="mtable">
          <thead><tr><th>Data</th><th>Tipo</th><th className="r">Valor</th><th>Observação</th><th></th></tr></thead>
          <tbody>{s.fluxos.map(x => (
            <tr key={x.id}><td>{dt(x.date)}</td><td>{x.kind === "aporte" ? "Aporte" : "Retirada"}</td><td className="r num">{brl(x.amount)}</td><td>{x.notes}</td>
              <td className="row-actions"><ConfirmDelete what="o lançamento" onConfirm={() => del.run(x.id)} /></td></tr>
          ))}</tbody>
        </table>
      )}
    </div>
  );
}

function Audit({ pid }) {
  const q = useQuery({ ...qopts, queryKey: ["auditoria", pid], queryFn: () => apiClient.get(`/carteiras/${pid}/auditoria`) });
  const ACT = { criar: "Criou", alterar: "Alterou", excluir: "Excluiu" };
  if (!q.data?.length) return <p className="state-inline">Sem alterações registradas.</p>;
  return (
    <div className="table-scroll">
      <table className="mtable">
        <thead><tr><th>Quando</th><th>Ação</th><th>O quê</th><th>Antes → depois</th></tr></thead>
        <tbody>{q.data.map(a => (
          <tr key={a.id}>
            <td>{new Date(a.at).toLocaleString("pt-BR")}</td><td>{ACT[a.action] || a.action}</td><td>{a.entity.replace("_", " ")}</td>
            <td className="cell-wrap audit-diff">{diff(a.before, a.after)}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function diff(before, after) {
  if (before && after) {
    const keys = Object.keys(after).filter(k => !["updated_at", "created_at"].includes(k) && JSON.stringify(before[k]) !== JSON.stringify(after[k]));
    return keys.length ? keys.map(k => `${k}: ${fmtv(before[k])} → ${fmtv(after[k])}`).join("; ") : "sem mudança de valores";
  }
  const o = after || before;
  if (!o) return "";
  return ["date", "kind", "side", "quantity", "price", "amount", "name", "issuer", "principal", "external_id"].filter(k => o[k] != null).map(k => `${k}: ${fmtv(o[k])}`).join("; ");
}
const fmtv = (v) => (v == null ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v));

// ── carteira simulada ───────────────────────────────────────────────────────

function SimResult({ s }) {
  if (s.estado !== "ok") return <p className="state-inline">{s.mensagem} Abra "Pesos e premissas".</p>;
  const sim = s.simulacao, m = s.metricas || {};
  return (
    <div className="stack">
      {!sim.negociavel && <div className="notice"><div><strong>Modo teórico:</strong> quantidades fracionárias, não negociáveis na B3. Use só para estudo.</div></div>}
      <div className="pstats">
        <Stat label="Patrimônio simulado">{brl(sim.patrimonio)}</Stat>
        <Stat label="Início efetivo" sub="primeira data com dados de todos os ativos">{dt(sim.inicio)}</Stat>
        <Stat label="Caixa que sobrou" sub="quantidades inteiras">{brl(sim.caixa_residual)}</Stat>
        <Stat label="Retorno">{m.retorno != null ? pct(m.retorno) : <ND why={m.why?.retorno} />}</Stat>
        <Stat label="Maior queda">{m.max_drawdown != null ? pct(m.max_drawdown) : <ND />}</Stat>
        <Stat label="Volatilidade">{m.volatilidade != null ? pct(m.volatilidade, 2, false) : <ND why={m.why?.volatilidade} />}</Stat>
      </div>
      <Warnings items={s.avisos} />
      <section className="panel">
        <div className="panel-head"><strong style={{ fontSize: 13 }}>Patrimônio simulado</strong>
          <span className="cell-sub">{sim.serie === "tr" ? "retorno total (proventos reinvestidos, teórico)" : "série de preço (sem proventos)"}</span></div>
        <div className="panel-body"><MultiLine series={[{ id: "sim", name: s.nome, points: sim.valores }]} fmt={v => brl(v)} title="Patrimônio simulado" /></div>
      </section>
      <table className="mtable">
        <thead><tr><th>Ativo</th><th className="r">Quantidade / cotas</th></tr></thead>
        <tbody>{Object.entries(sim.quantidades).map(([k, v]) => <tr key={k}><td>{k.replace("acao:", "").replace("cdb_pos:", "CDB % do CDI ").replace("cdb_pre:", "CDB pré ")}</td><td className="r num">{num(v, k.startsWith("acao:") && sim.negociavel ? 0 : 4)}</td></tr>)}</tbody>
      </table>
      <p className="footnote">Simulação educacional: compra na data inicial e mantém (sem aportes nem rebalanceamento). Ações pelo preço ajustado por desdobramentos; renda fixa pela curva hipotética. Não representa posição real.</p>
    </div>
  );
}

function Weights({ pid, s }) {
  const cfg = s.config || {};
  const [rows, setRows] = useState(() => (s.pesos || []).map(p => ({ kind: p.kind, ticker: p.ticker || "", rate: p.rate ? String(Number(p.rate)) : "", weight: String(Number(p.weight)) })));
  const [prem, setPrem] = useState({ start_date: s.data_inicial || "", capital: String(cfg.capital ?? "10000"), modo_quantidade: cfg.modo_quantidade || "inteiro", serie: cfg.serie || "preco" });
  const total = rows.reduce((a, r) => a + Number(dec(r.weight) || 0), 0);
  const saveP = useAct(() => apiClient.patch(`/carteiras/${pid}`, { start_date: prem.start_date || null, settings: { capital: dec(prem.capital), modo_quantidade: prem.modo_quantidade, serie: prem.serie } }));
  const saveW = useAct(() => apiClient.put(`/carteiras/${pid}/pesos`, { items: rows.map(r => ({ kind: r.kind, ticker: r.kind === "acao" ? r.ticker.trim().toUpperCase() : null, rate: ["cdb_pre", "cdb_pos"].includes(r.kind) ? dec(r.rate) : null, weight: dec(r.weight) })) }));
  const set = (i, k, v) => setRows(rs => rs.map((r, j) => (j === i ? { ...r, [k]: v } : r)));

  return (
    <div className="stack">
      <FormBox title="Premissas" onSubmit={saveP.run} busy={saveP.busy} error={saveP.error} submit="Salvar premissas">
        <Field label="Data inicial"><input type="date" className="inp" value={prem.start_date} max={today()} onChange={e => setPrem({ ...prem, start_date: e.target.value })} required /></Field>
        <Field label="Capital inicial (R$)"><input className="inp" inputMode="decimal" value={prem.capital} onChange={e => setPrem({ ...prem, capital: e.target.value })} required /></Field>
        <Field label="Quantidades de ações"><select className="inp" value={prem.modo_quantidade} onChange={e => setPrem({ ...prem, modo_quantidade: e.target.value })}>
          <option value="inteiro">Inteiras (sobra vai para o caixa)</option><option value="teorico">Teóricas fracionadas (não negociável)</option></select></Field>
        <Field label="Série das ações"><select className="inp" value={prem.serie} onChange={e => setPrem({ ...prem, serie: e.target.value })}>
          <option value="preco">Preço (sem proventos)</option><option value="retorno_total">Retorno total (proventos reinvestidos)</option></select></Field>
      </FormBox>

      <form className="formbox" onSubmit={e => { e.preventDefault(); saveW.run(); }}>
        <div className="formbox-title">Pesos <span className={`cell-sub ${Math.abs(total - 100) > 0.0001 ? "down" : "up"}`}>soma: {num(total, 2)}% {Math.abs(total - 100) > 0.0001 ? "(precisa dar 100%)" : "✓"}</span></div>
        <div className="table-scroll"><table className="mtable fit">
          <thead><tr><th>Tipo</th><th>Ticker / taxa</th><th className="r">Peso (%)</th><th></th></tr></thead>
          <tbody>{rows.map((r, i) => (
            <tr key={i}>
              <td><select className="inp" value={r.kind} onChange={e => set(i, "kind", e.target.value)} aria-label="Tipo">
                <option value="acao">Ação</option><option value="cdb_pos">CDB % do CDI</option><option value="cdb_pre">CDB prefixado</option><option value="poupanca">Poupança</option><option value="caixa">Caixa (não rende)</option></select></td>
              <td>{r.kind === "acao" ? <input className="inp" value={r.ticker} onChange={e => set(i, "ticker", e.target.value)} placeholder="PETR4" aria-label="Ticker" required />
                : ["cdb_pos", "cdb_pre"].includes(r.kind) ? <input className="inp w-sm" value={r.rate} onChange={e => set(i, "rate", e.target.value)} placeholder={r.kind === "cdb_pos" ? "% do CDI" : "% a.a."} aria-label="Taxa" required />
                : <span className="cell-sub">—</span>}</td>
              <td className="r"><input className="inp w-xs" inputMode="decimal" value={r.weight} onChange={e => set(i, "weight", e.target.value)} aria-label="Peso" required /></td>
              <td><button type="button" className="btn-ghost danger" onClick={() => setRows(rs => rs.filter((_, j) => j !== i))}>Remover</button></td>
            </tr>
          ))}</tbody>
        </table></div>
        <div className="row-inline">
          <button type="button" className="btn-ghost" onClick={() => setRows(rs => [...rs, { kind: "acao", ticker: "", rate: "", weight: "0" }])}>Adicionar ativo</button>
          <button type="submit" className="btn-primary" disabled={saveW.busy}>{saveW.busy ? "Salvando…" : "Salvar pesos"}</button>
        </div>
        {saveW.error && <p className="form-err" role="alert">{saveW.error}</p>}
      </form>
    </div>
  );
}
