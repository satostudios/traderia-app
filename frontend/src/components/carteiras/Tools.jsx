import { useState } from "react";
import { apiClient } from "../../api/client";
import { brl, int, num, today } from "./fmt";
import { Field } from "./ui";
import { useForm, dec } from "./hooks";

// Calculadoras. O cálculo é feito pelo mesmo motor do backend (nada é refeito aqui).
export default function Tools() {
  return (
    <div className="tools-grid">
      <AvgCalc />
      <div className="stack"><LotCalc /><EventCalc /></div>
    </div>
  );
}

function useCalc(path) {
  const [res, setRes] = useState(null);
  const [err, setErr] = useState(null);
  const run = async (body) => {
    setErr(null);
    try { setRes(await apiClient.post(path, body)); } catch (e) { setRes(null); setErr(e.message); }
  };
  return { res, err, run };
}

function AvgCalc() {
  const [ops, setOps] = useState([
    { date: today(), side: "compra", quantity: "100", price: "20", costs: "0" },
    { date: today(), side: "compra", quantity: "50", price: "26", costs: "0" },
  ]);
  const [quote, setQuote] = useState("");
  const c = useCalc("/carteiras/ferramentas/preco-medio");
  const set = (i, k, v) => setOps(o => o.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  const submit = (e) => {
    e.preventDefault();
    c.run({ operations: ops.map((o) => ({ ...o, quantity: Number(o.quantity), price: dec(o.price), costs: dec(o.costs || "0"), date: o.date })), quote: quote ? dec(quote) : null });
  };
  return (
    <form className="panel" onSubmit={submit}>
      <div className="panel-head"><strong style={{ fontSize: 13 }}>Calculadora de preço médio</strong></div>
      <div className="panel-body stack">
        <p className="fld-hint">Na ordem em que aconteceram. Custo médio ponderado com custos de compra; venda parcial não muda o preço médio.</p>
        <div className="table-scroll"><table className="mtable">
          <thead><tr><th>Data</th><th>Tipo</th><th className="r">Qtd.</th><th className="r">Preço/ação</th><th className="r">Custos</th><th></th></tr></thead>
          <tbody>{ops.map((o, i) => (
            <tr key={i}>
              <td><input type="date" className="inp" value={o.date} onChange={e => set(i, "date", e.target.value)} aria-label="Data" /></td>
              <td><select className="inp" value={o.side} onChange={e => set(i, "side", e.target.value)} aria-label="Tipo"><option value="compra">Compra</option><option value="venda">Venda</option></select></td>
              <td className="r"><input className="inp w-xs" inputMode="numeric" value={o.quantity} onChange={e => set(i, "quantity", e.target.value)} aria-label="Quantidade" /></td>
              <td className="r"><input className="inp w-sm" inputMode="decimal" value={o.price} onChange={e => set(i, "price", e.target.value)} aria-label="Preço" /></td>
              <td className="r"><input className="inp w-xs" inputMode="decimal" value={o.costs} onChange={e => set(i, "costs", e.target.value)} aria-label="Custos" /></td>
              <td><button type="button" className="btn-ghost danger" onClick={() => setOps(x => x.filter((_, j) => j !== i))}>Remover</button></td>
            </tr>
          ))}</tbody>
        </table></div>
        <div className="row-inline">
          <button type="button" className="btn-ghost" onClick={() => setOps(x => [...x, { date: today(), side: "compra", quantity: "", price: "", costs: "0" }])}>Adicionar operação</button>
          <label>Cotação atual (opcional) <input className="inp w-sm" inputMode="decimal" value={quote} onChange={e => setQuote(e.target.value)} /></label>
          <button className="btn-primary">Calcular</button>
        </div>
        {c.err && <p className="form-err" role="alert">{c.err}</p>}
        {c.res && (
          <div className="pstats pstats-3" aria-live="polite">
            <div className="pstat"><span className="pstat-label">Quantidade</span><span className="pstat-value num">{int(c.res.quantidade)}</span></div>
            <div className="pstat"><span className="pstat-label">Custo restante</span><span className="pstat-value num">{brl(c.res.custo)}</span></div>
            <div className="pstat"><span className="pstat-label">Preço médio</span><span className="pstat-value num">{c.res.preco_medio ? brl(c.res.preco_medio) : "N/D (zerada)"}</span></div>
            <div className="pstat"><span className="pstat-label">Resultado realizado</span><span className="pstat-value num">{brl(c.res.realizado)}</span></div>
            {c.res.valor_mercado && <div className="pstat"><span className="pstat-label">Valor de mercado</span><span className="pstat-value num">{brl(c.res.valor_mercado)}</span></div>}
            {c.res.nao_realizado && <div className="pstat"><span className="pstat-label">Não realizado</span><span className="pstat-value num">{brl(c.res.nao_realizado)}</span></div>}
          </div>
        )}
      </div>
    </form>
  );
}

function LotCalc() {
  const [f, , bind] = useForm({ quantity: "135", unit: "acoes", lot: "100", price: "10", costs: "0", market: "padrao" });
  const c = useCalc("/carteiras/ferramentas/lote");
  return (
    <form className="panel" onSubmit={e => { e.preventDefault(); c.run({ ...f, quantity: Number(f.quantity), lot: Number(f.lot), price: dec(f.price), costs: dec(f.costs || "0") }); }}>
      <div className="panel-head"><strong style={{ fontSize: 13 }}>Ações ↔ lotes</strong></div>
      <div className="panel-body stack">
        <div className="formbox-grid">
          <Field label="Quantidade"><input className="inp" inputMode="numeric" {...bind("quantity")} /></Field>
          <Field label="Em"><select className="inp" {...bind("unit")}><option value="acoes">ações</option><option value="lotes">lotes</option></select></Field>
          <Field label="Lote padrão" hint="costuma ser 100; confira o ativo"><input className="inp" inputMode="numeric" {...bind("lot")} /></Field>
          <Field label="Preço por ação"><input className="inp" inputMode="decimal" {...bind("price")} /></Field>
          <Field label="Custos"><input className="inp" inputMode="decimal" {...bind("costs")} /></Field>
          <Field label="Mercado"><select className="inp" {...bind("market")}><option value="padrao">Padrão</option><option value="fracionario">Fracionário</option></select></Field>
        </div>
        <div><button className="btn-primary">Converter</button></div>
        {c.err && <p className="form-err">{c.err}</p>}
        {c.res && (
          <p className="calc-preview" aria-live="polite">
            {int(c.res.acoes)} ações = {c.res.lotes} lote(s) de {c.res.lote} + {c.res.restante} ação(ões). Um lote vale {brl(c.res.valor_lote)}.
            Valor bruto {brl(c.res.valor_bruto)}; desembolso na compra {brl(c.res.desembolso_compra)}.
            {" "}{c.res.valido_no_mercado ? "Quantidade válida neste mercado." : `Não vale numa única ordem: ${c.res.mensagem}.`}
          </p>
        )}
      </div>
    </form>
  );
}

function EventCalc() {
  const [f, , bind] = useForm({ quantity: "100", avg_price: "20", new_shares: "2", old_shares: "1", lot: "100" });
  const c = useCalc("/carteiras/ferramentas/evento");
  return (
    <form className="panel" onSubmit={e => { e.preventDefault(); c.run({ quantity: Number(f.quantity), avg_price: dec(f.avg_price), new_shares: Number(f.new_shares), old_shares: Number(f.old_shares), lot: Number(f.lot) }); }}>
      <div className="panel-head"><strong style={{ fontSize: 13 }}>Desdobramento / grupamento: antes e depois</strong></div>
      <div className="panel-body stack">
        <div className="formbox-grid">
          <Field label="Quantidade"><input className="inp" inputMode="numeric" {...bind("quantity")} /></Field>
          <Field label="Preço médio"><input className="inp" inputMode="decimal" {...bind("avg_price")} /></Field>
          <Field label="Novas ações"><input className="inp" inputMode="numeric" {...bind("new_shares")} /></Field>
          <Field label="para cada (antigas)"><input className="inp" inputMode="numeric" {...bind("old_shares")} /></Field>
          <Field label="Lote padrão"><input className="inp" inputMode="numeric" {...bind("lot")} /></Field>
        </div>
        <div><button className="btn-primary">Simular evento</button></div>
        {c.err && <p className="form-err">{c.err}</p>}
        {c.res && (
          <table className="mtable" aria-live="polite">
            <thead><tr><th></th><th className="r">Quantidade</th><th className="r">Preço médio</th><th className="r">Custo total</th><th className="r">Valor de 1 lote</th></tr></thead>
            <tbody>
              <tr><td>Antes</td><td className="r num">{int(c.res.antes.quantidade)}</td><td className="r num">{brl(c.res.antes.pm)}</td><td className="r num">{brl(c.res.antes.custo)}</td><td className="r num">{brl(c.res.antes.valor_lote)}</td></tr>
              <tr><td>Depois</td><td className="r num">{int(c.res.depois.quantidade)}</td><td className="r num">{brl(c.res.depois.pm)}</td><td className="r num">{brl(c.res.depois.custo)}</td><td className="r num">{brl(c.res.depois.valor_lote)}</td></tr>
            </tbody>
            <caption className="footnote" style={{ captionSide: "bottom", textAlign: "left" }}>
              {c.res.fracao ? `Sobra uma fração de ${num(c.res.fracao.acoes, 4)} ação (custo ${brl(c.res.fracao.custo)}), tratada pela política oficial do evento. ` : ""}
              O evento não gera ganho nem perda por si só. {c.res.obs}
            </caption>
          </table>
        )}
      </div>
    </form>
  );
}
