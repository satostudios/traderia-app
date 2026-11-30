import { useState } from "react";
import { apiClient } from "../../api/client";
import { brl, num, dt, today } from "./fmt";
import { ND } from "./Nd";
import { Field, FormBox, ConfirmDelete } from "./ui";
import { useAct, useForm, dec } from "./hooks";

export function SavingsTab({ pid, s }) {
  const [f, setF, bind] = useForm({ label: "", institution: "", withdraw_policy: "mais_recente" });
  const add = useAct(() => apiClient.post(`/carteiras/${pid}/poupancas`, { ...f, institution: f.institution || null }),
    { onDone: () => setF({ label: "", institution: "", withdraw_policy: "mais_recente" }) });
  const del = useAct((id) => apiClient.del(`/carteiras/${pid}/poupancas/${id}`));
  const list = s.poupancas || [];
  return (
    <div className="stack">
      {list.map(a => (
        <section key={a.id} className="panel">
          <div className="panel-head">
            <strong style={{ fontSize: 13 }}>{a.rotulo}</strong>
            {a.instituicao && <span className="cell-sub">{a.instituicao}</span>}
            <span className="badge">depósitos de pessoa física, regime atual</span>
            <span style={{ marginLeft: "auto" }}><ConfirmDelete what={`a poupança "${a.rotulo}" e os movimentos`} onConfirm={() => del.run(a.id)} /></span>
          </div>
          <div className="panel-body stack">
            <div className="pstats pstats-5">
              <div className="pstat"><span className="pstat-label">Saldo</span><span className="pstat-value num">{brl(a.saldo)}</span>{a.cobertura === "parcial" && <span className="pstat-sub">parcial</span>}</div>
              <div className="pstat"><span className="pstat-label">Rendimentos creditados</span><span className="pstat-value num">{brl(a.rendimentos)}</span></div>
              <div className="pstat"><span className="pstat-label">Aportes</span><span className="pstat-value num">{brl(a.aportes)}</span></div>
              <div className="pstat"><span className="pstat-label">Resgates</span><span className="pstat-value num">{brl(a.resgates)}</span></div>
              <div className="pstat"><span className="pstat-label">Próximo aniversário</span><span className="pstat-value num">{a.proximo_aniversario ? dt(a.proximo_aniversario) : <ND why="sem saldo" />}</span></div>
            </div>
            {a.cobertura === "parcial" && (
              <p className="form-err">Taxa oficial ausente para as datas-base {a.datas_base_sem_taxa.map(dt).join(", ")}: o saldo considera só os ciclos com taxa publicada.</p>
            )}
            <SavingsMovements pid={pid} acc={a} />
          </div>
        </section>
      ))}
      <FormBox title="Nova poupança" onSubmit={add.run} busy={add.busy} error={add.error} submit="Criar poupança"
        note="Rendimento creditado em cada aniversário com a taxa oficial do Banco Central (série 195). Saque antes do aniversário perde o rendimento do ciclo sobre o valor sacado.">
        <Field label="Nome"><input className="inp" {...bind("label")} required maxLength={80} placeholder="Poupança" /></Field>
        <Field label="Instituição" hint="opcional"><input className="inp" {...bind("institution")} maxLength={80} /></Field>
        <Field label="Resgates saem de" hint="premissa: varia entre bancos">
          <select className="inp" {...bind("withdraw_policy")}><option value="mais_recente">depósito mais recente</option><option value="mais_antigo">depósito mais antigo</option></select>
        </Field>
      </FormBox>
      {del.error && <p className="form-err">{del.error}</p>}
    </div>
  );
}

function SavingsMovements({ pid, acc }) {
  const [f, setF, bind] = useForm({ date: today(), kind: "aporte", amount: "", anniversary_day: "" });
  const add = useAct(() => apiClient.post(`/carteiras/${pid}/poupancas/${acc.id}/movimentos`, {
    date: f.date, kind: f.kind, amount: dec(f.amount), anniversary_day: f.anniversary_day ? Number(f.anniversary_day) : null,
  }), { onDone: () => setF(x => ({ ...x, amount: "", anniversary_day: "" })) });
  const del = useAct((id) => apiClient.del(`/carteiras/${pid}/poupancas/${acc.id}/movimentos/${id}`));
  return (
    <>
      {acc.movimentos.length > 0 && (
        <table className="mtable">
          <thead><tr><th>Data</th><th>Tipo</th><th className="r">Valor</th><th>Aniversário</th><th></th></tr></thead>
          <tbody>{acc.movimentos.map(m => (
            <tr key={m.id}><td>{dt(m.date)}</td><td>{m.kind === "aporte" ? "Aporte" : "Resgate"}</td><td className="r num">{brl(m.amount)}</td>
              <td>{m.anniversary_day ? `dia ${m.anniversary_day} (saldo importado)` : m.kind === "aporte" ? `dia ${Number(m.date.slice(8, 10)) > 28 ? 1 : Number(m.date.slice(8, 10))}` : "—"}</td>
              <td className="row-actions"><ConfirmDelete what="o movimento" onConfirm={() => del.run(m.id)} /></td></tr>
          ))}</tbody>
        </table>
      )}
      <FormBox onSubmit={add.run} busy={add.busy} error={add.error || del.error} submit="Registrar movimento">
        <Field label="Data"><input type="date" className="inp" {...bind("date")} required /></Field>
        <Field label="Tipo"><select className="inp" {...bind("kind")}><option value="aporte">Aporte</option><option value="resgate">Resgate</option></select></Field>
        <Field label="Valor (R$)"><input className="inp" inputMode="decimal" {...bind("amount")} required /></Field>
        {f.kind === "aporte" && <Field label="Dia de aniversário" hint="só para saldo importado (1–28)"><input className="inp w-xs" inputMode="numeric" {...bind("anniversary_day")} /></Field>}
      </FormBox>
    </>
  );
}

export function CdbTab({ pid, s }) {
  const [f, setF, bind] = useForm({ issuer: "", label: "", date: today(), principal: "", rate_type: "pos_cdi", rate: "100", maturity: "", grace_until: "", liquidity: "vencimento", day_count: "du252" });
  const add = useAct(() => apiClient.post(`/carteiras/${pid}/cdbs`, {
    ...f, principal: dec(f.principal), rate: dec(f.rate), label: f.label || null, grace_until: f.grace_until || null,
  }), { onDone: () => setF(x => ({ ...x, principal: "", label: "" })) });
  const del = useAct((id) => apiClient.del(`/carteiras/${pid}/cdbs/${id}`));
  const list = s.cdbs || [];
  return (
    <div className="stack">
      {list.length > 0 && (
        <div className="table-scroll">
          <table className="mtable">
            <thead><tr><th>Emissor</th><th>Aplicação</th><th className="r">Principal</th><th>Taxa</th><th>Vencimento</th><th>Liquidez</th>
              <th className="r">Saldo bruto</th><th className="r">Rendimento</th><th>Situação</th><th></th></tr></thead>
            <tbody>{list.map(c => (
              <tr key={c.id}>
                <td><strong>{c.issuer}</strong>{c.label && <div className="cell-sub">{c.label}</div>}</td>
                <td>{dt(c.date)}</td><td className="r num">{brl(c.principal)}</td>
                <td>{c.rate_type === "pre" ? `${num(c.rate)}% a.a. pré` : `${num(c.rate)}% do CDI`}<div className="cell-sub">base {c.day_count === "du252" ? "252 d.u." : c.day_count === "dc365" ? "365 corridos" : "360 corridos"}</div></td>
                <td>{dt(c.maturity)}{c.grace_until && <div className="cell-sub">carência até {dt(c.grace_until)}</div>}</td>
                <td>{c.liquidity === "diaria" ? "Diária" : "No vencimento"}</td>
                <td className="r num">{c.erro ? <ND why={c.erro} /> : brl(c.saldo_bruto)}{c.cobertura === "parcial" && <div className="cell-sub">CDI até {dt(c.calculado_ate)}</div>}</td>
                <td className="r num">{brl(c.rendimento)}</td>
                <td>{c.situacao === "vencido" ? "Vencido (valor foi ao caixa)" : "Ativo"}</td>
                <td className="row-actions"><Redeem pid={pid} c={c} /><ConfirmDelete what="o CDB" onConfirm={() => del.run(c.id)} /></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <p className="footnote">Valores BRUTOS pela curva do contrato (sem IR/IOF). Não é preço de venda antecipada. CDB pós usa a Taxa DI diária oficial (Banco Central, série 12): fator = Π(1 + % × DI do dia).</p>
      {del.error && <p className="form-err">{del.error}</p>}
      <FormBox title="Nova aplicação em CDB" onSubmit={add.run} busy={add.busy} error={add.error} submit="Registrar CDB"
        note="Cada aplicação é um contrato separado. Duas aplicações com taxas ou vencimentos diferentes não se juntam.">
        <Field label="Emissor"><input className="inp" {...bind("issuer")} required maxLength={80} /></Field>
        <Field label="Rótulo" hint="opcional"><input className="inp" {...bind("label")} maxLength={80} /></Field>
        <Field label="Data da aplicação"><input type="date" className="inp" {...bind("date")} required /></Field>
        <Field label="Principal (R$)"><input className="inp" inputMode="decimal" {...bind("principal")} required /></Field>
        <Field label="Tipo de taxa"><select className="inp" {...bind("rate_type")}><option value="pos_cdi">% do CDI (pós)</option><option value="pre">Prefixado (% a.a.)</option></select></Field>
        <Field label={f.rate_type === "pre" ? "Taxa (% ao ano)" : "Percentual do CDI"}><input className="inp" inputMode="decimal" {...bind("rate")} required /></Field>
        <Field label="Vencimento"><input type="date" className="inp" {...bind("maturity")} required /></Field>
        <Field label="Carência até" hint="opcional"><input type="date" className="inp" {...bind("grace_until")} /></Field>
        <Field label="Liquidez"><select className="inp" {...bind("liquidity")}><option value="vencimento">No vencimento</option><option value="diaria">Diária</option></select></Field>
        {f.rate_type === "pre" && <Field label="Base de dias"><select className="inp" {...bind("day_count")}><option value="du252">252 dias úteis</option><option value="dc365">365 corridos</option><option value="dc360">360 corridos</option></select></Field>}
      </FormBox>
    </div>
  );
}

function Redeem({ pid, c }) {
  const [open, setOpen] = useState(false);
  const [f, setF, bind] = useForm({ date: today(), amount: "" });
  const act = useAct(() => apiClient.post(`/carteiras/${pid}/cdbs/${c.id}/resgates`, { date: f.date, amount: dec(f.amount) }),
    { onDone: () => { setOpen(false); setF({ date: today(), amount: "" }); } });
  if (c.situacao === "vencido") return null;
  if (!open) return <button className="btn-ghost" onClick={() => setOpen(true)}>Resgatar</button>;
  return (
    <form className="row-inline" onSubmit={e => { e.preventDefault(); act.run(); }}>
      <input type="date" className="inp" {...bind("date")} aria-label="Data do resgate" required />
      <input className="inp w-sm" inputMode="decimal" {...bind("amount")} aria-label="Valor do resgate" placeholder="valor" required />
      <button className="btn-ghost" disabled={act.busy}>OK</button>
      <button type="button" className="btn-ghost" onClick={() => setOpen(false)}>Cancelar</button>
      {act.error && <span className="form-err">{act.error}</span>}
    </form>
  );
}
