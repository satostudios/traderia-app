import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../../api/client";
import { brl, num, int, dt, today, show } from "./fmt";
import { Signed, ND } from "./Nd";
import { Field, FormBox, ConfirmDelete } from "./ui";
import { useAct, useForm, dec, qopts } from "./hooks";

// Aba Ações de uma carteira de registro: posições, operações, eventos, proventos.
export default function EquityTab({ pid, s }) {
  const [sub, setSub] = useState("posicoes");
  return (
    <div className="stack">
      <div className="seg" role="group" aria-label="Seções de ações">
        {[["posicoes", "Posições"], ["operacoes", "Compras e vendas"], ["eventos", "Desdobramentos e grupamentos"], ["proventos", "Proventos"]].map(([k, l]) =>
          <button key={k} aria-pressed={sub === k} onClick={() => setSub(k)}>{l}</button>)}
      </div>
      {sub === "posicoes" && <Positions s={s} pid={pid} />}
      {sub === "operacoes" && <Trades pid={pid} s={s} />}
      {sub === "eventos" && <Events s={s} />}
      {sub === "proventos" && <Incomes pid={pid} s={s} />}
    </div>
  );
}

function Positions({ s, pid }) {
  const pos = s.posicoes || [];
  if (!pos.length) return <p className="state-inline">Nenhuma ação registrada. Use "Compras e vendas" para registrar a primeira operação.</p>;
  return (
    <>
      <div className="table-scroll">
        <table className="mtable">
          <thead><tr>
            <th>Ativo</th><th className="r">Qtd.</th><th className="r">Lotes + resto</th><th className="r">Custo</th><th className="r">Preço médio</th>
            <th className="r">Cotação</th><th className="r">Valor de mercado</th><th className="r">Não realizado</th><th className="r">Realizado</th><th className="r">Proventos</th>
          </tr></thead>
          <tbody>
            {pos.map(p => (
              <tr key={p.instrument_id}>
                <td><strong>{p.ticker}</strong>{p.nome && <div className="cell-sub">{p.nome}</div>}</td>
                <td className="r num">{int(p.quantidade)}</td>
                <td className="r num" title={`Lote padrão ${p.lote} (${p.lote_origem})`}>{p.lotes} × {p.lote} + {p.restante}</td>
                <td className="r num">{brl(p.custo)}</td>
                <td className="r num">{p.preco_medio != null ? brl(p.preco_medio) : <ND why="posição zerada" />}</td>
                <td className="r num">{p.cotacao != null ? <>{brl(p.cotacao)}<div className="cell-sub">{dt(p.cotacao_data)}</div></> : <ND why="sem cotação" />}</td>
                <td className="r num">{show(brl(p.valor_mercado), "sem cotação")}</td>
                <td className="r">{p.nao_realizado != null ? <Signed v={p.nao_realizado}>{brl(p.nao_realizado)}</Signed> : "—"}</td>
                <td className="r"><Signed v={p.realizado}>{brl(p.realizado)}</Signed></td>
                <td className="r num">{brl(p.proventos)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pos.map(p => (
        <PositionNotes key={p.instrument_id} p={p} pid={pid} />
      ))}
      <p className="footnote">Preço médio = custo ponderado por quantidade, com custos de compra. Venda parcial não muda o preço médio.
        Cotação: fechamento não ajustado do provedor (com atraso). Lote padrão: {pos.some(p => p.lote_origem === "premissa") ? "100 como premissa (o provedor não informa o lote); ajuste em Desdobramentos e grupamentos se for diferente." : "informado no cadastro."}
        Resultado gerencial, não é apuração de imposto.</p>
    </>
  );
}

function PositionNotes({ p, pid }) {
  const pend = p.fracoes_pendentes.filter(f => f.situacao === "pendente");
  if (!p.eventos_provedor.length && !pend.length && !p.eventos_ignorados.length) return null;
  return (
    <div className="notice">
      <div>
        <strong>{p.ticker}</strong>
        <ul className="list-dash">
          {p.eventos_provedor.map(e => (
            <li key={e.data}>O provedor indica um evento em {dt(e.data)} (fator {num(e.fator, 4)}) que não está registrado.
              Confira no comunicado oficial e registre em "Desdobramentos e grupamentos". Bonificações ainda não são suportadas: até lá, a quantidade pode estar diferente da real.</li>
          ))}
          {pend.map(f => <FractionRow key={f.evento} f={f} pid={pid} />)}
          {p.eventos_ignorados.map(e => <li key={e.id}>Evento {e.id} não aplicado: {e.motivo}.</li>)}
        </ul>
      </div>
    </div>
  );
}

function FractionRow({ f, pid }) {
  const evs = useQuery({ ...qopts, queryKey: ["eventos"], queryFn: () => apiClient.get("/carteiras/eventos") });
  const ev = (evs.data || []).find(e => e.id_externo === f.evento);
  const [form, , bind] = useForm({ date: today(), amount: "" });
  const act = useAct(() => apiClient.post(`/carteiras/${pid}/liquidacoes`, { corporate_action_id: ev.id, date: form.date, amount: dec(form.amount) }));
  return (
    <li>
      Fração pendente do evento {f.evento}: {num(f.acoes, 4)} ação, custo {brl(f.custo)} (fora do patrimônio até a liquidação).
      {ev && (
        <form className="row-inline" onSubmit={e => { e.preventDefault(); act.run(); }}>
          <label>Liquidada em <input type="date" className="inp" {...bind("date")} required /></label>
          <label>Crédito recebido <input className="inp w-sm" inputMode="decimal" {...bind("amount")} required /></label>
          <button className="btn-ghost" disabled={act.busy}>Registrar liquidação</button>
          {act.error && <span className="form-err">{act.error}</span>}
        </form>
      )}
    </li>
  );
}

function Trades({ pid, s }) {
  const [f, setF, bind] = useForm({ ticker: "", date: today(), side: "compra", quantity: "", unit: "acoes", price: "", costs: "0", market: "padrao", notes: "" });
  const act = useAct(() => apiClient.post(`/carteiras/${pid}/operacoes`, {
    ticker: f.ticker.trim().toUpperCase(), date: f.date, side: f.side, quantity: Number(f.quantity), unit: f.unit,
    price: dec(f.price), costs: dec(f.costs || "0"), market: f.market, notes: f.notes || null,
  }), { onDone: () => setF(x => ({ ...x, quantity: "", price: "", costs: "0", notes: "" })) });

  const known = (s.posicoes || []).find(p => p.ticker === f.ticker.trim().toUpperCase().replace(/F$/, ""));
  const lot = known?.lote || 100;
  const shares = f.unit === "lotes" ? Number(f.quantity || 0) * lot : Number(f.quantity || 0);
  const price = Number(dec(f.price) || 0), costs = Number(dec(f.costs) || 0);
  const total = shares * price + (f.side === "compra" ? costs : -costs);

  return (
    <div className="stack">
      <FormBox title="Registrar compra ou venda" onSubmit={act.run} busy={act.busy} error={act.error} submit="Registrar operação"
        note="Informe o preço POR AÇÃO, não o valor total. Para o mercado fracionário (ex.: PETR4F) o sistema junta tudo no mesmo ativo.">
        <Field label="Ticker"><input className="inp" {...bind("ticker")} placeholder="PETR4" required maxLength={16} /></Field>
        <Field label="Data"><input type="date" className="inp" {...bind("date")} max={today()} required /></Field>
        <Field label="Tipo"><select className="inp" {...bind("side")}><option value="compra">Compra</option><option value="venda">Venda</option></select></Field>
        <Field label="Quantidade"><input className="inp" inputMode="numeric" {...bind("quantity")} required /></Field>
        <Field label="Em"><select className="inp" {...bind("unit")}><option value="acoes">ações</option><option value="lotes">lotes</option></select></Field>
        <Field label="Mercado"><select className="inp" {...bind("market")}><option value="padrao">Padrão (lote)</option><option value="fracionario">Fracionário</option></select></Field>
        <Field label="Preço por ação (R$)"><input className="inp" inputMode="decimal" {...bind("price")} required /></Field>
        <Field label="Custos (R$)" hint="corretagem, taxas"><input className="inp" inputMode="decimal" {...bind("costs")} /></Field>
        <Field label="Observação" wide><input className="inp" {...bind("notes")} maxLength={500} /></Field>
        {shares > 0 && price > 0 && (
          <div className="calc-preview fld-wide" aria-live="polite">
            {int(shares)} ações{f.unit === "lotes" ? ` (${f.quantity} lote(s) de ${lot})` : ""} × {brl(price)} {f.side === "compra" ? "+" : "−"} custos {brl(costs)} = <strong>{brl(total)}</strong>
            {" · "}{Math.floor(shares / lot)} lote(s) + {shares % lot} ação(ões) com lote {lot}{known ? "" : " (premissa)"}
          </div>
        )}
      </FormBox>
      <TradeHistory pid={pid} ops={s.operacoes || []} />
    </div>
  );
}

function TradeHistory({ pid, ops }) {
  const [edit, setEdit] = useState(null);
  const del = useAct((id) => apiClient.del(`/carteiras/${pid}/operacoes/${id}`));
  const save = useAct(() => apiClient.patch(`/carteiras/${pid}/operacoes/${edit.id}`, {
    date: edit.data, quantity: Number(edit.quantidade), price: dec(edit.preco), costs: dec(edit.custos),
  }), { onDone: () => setEdit(null) });
  if (!ops.length) return null;
  return (
    <section>
      <h3 className="side-title">Histórico de operações</h3>
      {(del.error || save.error) && <p className="form-err" role="alert">{del.error || save.error}</p>}
      <div className="table-scroll">
        <table className="mtable">
          <thead><tr><th>Data</th><th>Ativo</th><th>Tipo</th><th>Mercado</th><th className="r">Qtd.</th><th className="r">Preço</th><th className="r">Custos</th><th className="r">Total</th><th></th></tr></thead>
          <tbody>
            {[...ops].reverse().map(o => edit?.id === o.id ? (
              <tr key={o.id}>
                <td><input type="date" className="inp" value={edit.data} onChange={e => setEdit({ ...edit, data: e.target.value })} /></td>
                <td>{o.ticker_negociado}</td><td>{o.tipo}</td><td>{o.mercado}</td>
                <td className="r"><input className="inp w-xs" value={edit.quantidade} onChange={e => setEdit({ ...edit, quantidade: e.target.value })} /></td>
                <td className="r"><input className="inp w-sm" value={edit.preco} onChange={e => setEdit({ ...edit, preco: e.target.value })} /></td>
                <td className="r"><input className="inp w-xs" value={edit.custos} onChange={e => setEdit({ ...edit, custos: e.target.value })} /></td>
                <td></td>
                <td className="row-actions"><button className="btn-ghost" onClick={save.run} disabled={save.busy}>Salvar</button><button className="btn-ghost" onClick={() => setEdit(null)}>Cancelar</button></td>
              </tr>
            ) : (
              <tr key={o.id}>
                <td>{dt(o.data)}</td><td>{o.ticker_negociado}{o.ticker_negociado !== o.ticker && <span className="cell-sub"> → {o.ticker}</span>}</td>
                <td>{o.tipo === "compra" ? "Compra" : "Venda"}</td><td>{o.mercado === "padrao" ? "Padrão" : "Fracionário"}</td>
                <td className="r num">{int(o.quantidade)}</td><td className="r num">{brl(o.preco)}</td><td className="r num">{brl(o.custos)}</td>
                <td className="r num">{brl(o.total)}</td>
                <td className="row-actions">
                  <button className="btn-ghost" onClick={() => setEdit({ ...o })}>Corrigir</button>
                  <ConfirmDelete what="esta operação" busy={del.busy} onConfirm={() => del.run(o.id)} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="footnote">Corrigir ou excluir recalcula o histórico. O sistema recusa mudanças que deixariam uma venda sem ações suficientes. Tudo fica registrado no Histórico.</p>
    </section>
  );
}

function Events({ s }) {
  const evs = useQuery({ ...qopts, queryKey: ["eventos"], queryFn: () => apiClient.get("/carteiras/eventos") });
  const [f, setF, bind] = useForm({ ticker: "", kind: "desdobramento", date: today(), new_shares: "2", old_shares: "1", external_id: "", source: "", status: "a_confirmar", fraction_policy: "" });
  const add = useAct(() => apiClient.post("/carteiras/eventos", {
    ...f, ticker: f.ticker.trim().toUpperCase(), new_shares: Number(f.new_shares), old_shares: Number(f.old_shares),
    external_id: f.external_id || null, fraction_policy: f.fraction_policy || null,
  }), { onDone: () => setF(x => ({ ...x, external_id: "", source: "" })) });
  const confirm = useAct((id) => apiClient.patch(`/carteiras/eventos/${id}`, { status: "confirmado" }));
  const del = useAct((id) => apiClient.del(`/carteiras/eventos/${id}`));

  const pos = (s.posicoes || []).find(p => p.ticker === f.ticker.trim().toUpperCase());
  const prev = useQuery({
    ...qopts,
    queryKey: ["prev-evento", pos?.quantidade, pos?.preco_medio, f.new_shares, f.old_shares, pos?.lote],
    queryFn: () => apiClient.post("/carteiras/ferramentas/evento", { quantity: pos.quantidade, avg_price: pos.preco_medio, new_shares: Number(f.new_shares), old_shares: Number(f.old_shares), lot: pos.lote }),
    enabled: !!pos && pos.quantidade > 0 && Number(f.new_shares) > 0 && Number(f.old_shares) > 0,
  });

  return (
    <div className="stack">
      <FormBox title="Registrar desdobramento ou grupamento" onSubmit={add.run} busy={add.busy} error={add.error} submit="Registrar evento"
        note="Use o comunicado oficial da empresa/B3. O evento só muda as posições depois de confirmado. O lote padrão NÃO muda com o evento.">
        <Field label="Ticker"><input className="inp" {...bind("ticker")} required /></Field>
        <Field label="Tipo"><select className="inp" {...bind("kind")}><option value="desdobramento">Desdobramento</option><option value="grupamento">Grupamento</option></select></Field>
        <Field label="Data efetiva (ex)"><input type="date" className="inp" {...bind("date")} required /></Field>
        <Field label="Novas ações"><input className="inp" inputMode="numeric" {...bind("new_shares")} required /></Field>
        <Field label="para cada (antigas)"><input className="inp" inputMode="numeric" {...bind("old_shares")} required /></Field>
        <Field label="Identificador" hint="nº do comunicado (evita duplicar)"><input className="inp" {...bind("external_id")} /></Field>
        <Field label="Fonte" wide><input className="inp" {...bind("source")} placeholder="ex.: Fato relevante da empresa" required minLength={3} /></Field>
        <Field label="Frações" wide hint="política oficial (leilão, complementação...)"><input className="inp" {...bind("fraction_policy")} /></Field>
        <Field label="Situação"><select className="inp" {...bind("status")}><option value="a_confirmar">A confirmar</option><option value="confirmado">Confirmado</option></select></Field>
        {prev.data && (
          <div className="calc-preview fld-wide">
            Antes: {int(prev.data.antes.quantidade)} ações a {brl(prev.data.antes.pm)} (lote vale {brl(prev.data.antes.valor_lote)}) →
            Depois: {int(prev.data.depois.quantidade)} ações a {brl(prev.data.depois.pm)} (lote vale {brl(prev.data.depois.valor_lote)}). Custo total {brl(prev.data.depois.custo)}.
            {prev.data.fracao && <> Fração de {num(prev.data.fracao.acoes, 4)} ação fica pendente (custo {brl(prev.data.fracao.custo)}).</>}
          </div>
        )}
      </FormBox>
      {(confirm.error || del.error) && <p className="form-err" role="alert">{confirm.error || del.error}</p>}
      {evs.data?.length > 0 && (
        <div className="table-scroll">
          <table className="mtable">
            <thead><tr><th>Ativo</th><th>Tipo</th><th>Data</th><th>Fator</th><th>Identificador</th><th>Fonte</th><th>Situação</th><th></th></tr></thead>
            <tbody>
              {evs.data.map(e => (
                <tr key={e.id}>
                  <td>{e.ticker}</td><td>{e.tipo}</td><td>{dt(e.data)}</td><td className="num">{e.novas}:{e.antigas}</td>
                  <td>{e.id_externo}</td><td className="cell-wrap">{e.fonte}</td>
                  <td>{e.situacao === "confirmado" ? "Confirmado" : "A confirmar"}</td>
                  <td className="row-actions">
                    {e.situacao !== "confirmado" && <button className="btn-ghost" onClick={() => confirm.run(e.id)}>Confirmar</button>}
                    <ConfirmDelete what="o evento" onConfirm={() => del.run(e.id)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Incomes({ pid, s }) {
  const [f, setF, bind] = useForm({ ticker: "", kind: "dividendo", record_date: today(), pay_date: today(), per_share: "", eligible_qty: "", net_amount: "", source: "" });
  const add = useAct(() => apiClient.post(`/carteiras/${pid}/proventos`, {
    ticker: f.ticker.trim().toUpperCase(), kind: f.kind, record_date: f.record_date, pay_date: f.pay_date, per_share: dec(f.per_share),
    eligible_qty: f.eligible_qty ? Number(f.eligible_qty) : null, net_amount: f.net_amount ? dec(f.net_amount) : null, source: f.source || null,
  }), { onDone: () => setF(x => ({ ...x, per_share: "", eligible_qty: "", net_amount: "" })) });
  const del = useAct((id) => apiClient.del(`/carteiras/${pid}/proventos/${id}`));
  const list = s.proventos_lista || [];
  const suggestions = (s.posicoes || []).filter(p => p.proventos_provedor?.length);
  return (
    <div className="stack">
      <FormBox title="Registrar dividendo ou JCP" onSubmit={add.run} busy={add.busy} error={add.error} submit="Registrar provento"
        note="Proventos entram no caixa na data de pagamento e não reduzem o preço médio. Sem a quantidade, usa a posição ao fim da data-com.">
        <Field label="Ticker"><input className="inp" {...bind("ticker")} required /></Field>
        <Field label="Tipo"><select className="inp" {...bind("kind")}><option value="dividendo">Dividendo</option><option value="jcp">JCP</option></select></Field>
        <Field label="Data-com"><input type="date" className="inp" {...bind("record_date")} required /></Field>
        <Field label="Pagamento"><input type="date" className="inp" {...bind("pay_date")} required /></Field>
        <Field label="Valor por ação (R$)"><input className="inp" inputMode="decimal" {...bind("per_share")} required /></Field>
        <Field label="Qtd. elegível" hint="opcional"><input className="inp" inputMode="numeric" {...bind("eligible_qty")} /></Field>
        <Field label="Valor líquido recebido" hint="opcional; JCP tem IR retido"><input className="inp" inputMode="decimal" {...bind("net_amount")} /></Field>
        <Field label="Fonte" wide><input className="inp" {...bind("source")} placeholder="aviso aos acionistas, extrato..." /></Field>
      </FormBox>
      {del.error && <p className="form-err">{del.error}</p>}
      {list.length > 0 && (
        <div className="table-scroll"><table className="mtable">
          <thead><tr><th>Ativo</th><th>Tipo</th><th>Data-com</th><th>Pagamento</th><th className="r">Por ação</th><th className="r">Líquido</th><th>Fonte</th><th></th></tr></thead>
          <tbody>{list.map(i => (
            <tr key={i.id}><td>{i.ticker}</td><td>{i.kind === "jcp" ? "JCP" : "Dividendo"}</td><td>{dt(i.record_date)}</td><td>{dt(i.pay_date)}</td>
              <td className="r num">{brl(i.per_share)}</td><td className="r num">{i.net_amount != null ? brl(i.net_amount) : "bruto"}</td><td>{i.source}</td>
              <td className="row-actions"><ConfirmDelete what="o provento" onConfirm={() => del.run(i.id)} /></td></tr>
          ))}</tbody>
        </table></div>
      )}
      {suggestions.length > 0 && (
        <details className="method">
          <summary>Proventos que o provedor de cotações informa (não registrados automaticamente)</summary>
          <ul className="list-dash">{suggestions.map(p => <li key={p.ticker}><strong>{p.ticker}</strong>: {p.proventos_provedor.map(x => `${dt(x.data)} ${brl(x.valor_por_acao)}`).join(" · ")}</li>)}</ul>
          <p className="footnote">O provedor não separa dividendo de JCP nem informa a data de pagamento. Confira no aviso aos acionistas antes de registrar.</p>
        </details>
      )}
    </div>
  );
}
