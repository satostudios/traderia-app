import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../../api/client";
import MultiLine from "./MultiLine";
import { brl, num, pct, dt, today } from "./fmt";
import { Field } from "./ui";
import { dec, qopts } from "./hooks";

const minusYears = (iso, n) => { const d = new Date(iso); d.setFullYear(d.getFullYear() - n); return d.toISOString().slice(0, 10); };

// CDI: série oficial (referência) e simulação hipotética, sempre separadas de saldo real.
export default function CdiView() {
  const [start, setStart] = useState(minusYears(today(), 1));
  const [end, setEnd] = useState(today());
  const [capital, setCapital] = useState("10000");
  const [pctCdi, setPctCdi] = useState("100");
  const params = `inicio=${start}&fim=${end}&pct=${encodeURIComponent(dec(pctCdi) || "100")}&capital=${encodeURIComponent(dec(capital) || "10000")}`;
  const q = useQuery({ ...qopts, queryKey: ["cdi", params], queryFn: () => apiClient.get(`/carteiras/series/cdi?${params}`), enabled: !!start && !!end && start < end });
  const d = q.data;
  const last = d?.serie?.[d.serie.length - 1];
  return (
    <div className="stack">
      <section className="panel">
        <div className="panel-body formbox-grid">
          <Field label="De"><input type="date" className="inp" value={start} max={end} onChange={e => setStart(e.target.value)} /></Field>
          <Field label="Até"><input type="date" className="inp" value={end} max={today()} onChange={e => setEnd(e.target.value)} /></Field>
          <Field label="Capital da simulação (R$)"><input className="inp" inputMode="decimal" value={capital} onChange={e => setCapital(e.target.value)} /></Field>
          <Field label="% do CDI"><input className="inp" inputMode="decimal" value={pctCdi} onChange={e => setPctCdi(e.target.value)} /></Field>
        </div>
      </section>
      {q.isLoading && <p className="state-inline">Buscando a Taxa DI no Banco Central…</p>}
      {q.error && <p className="state-inline err">{q.error.message}</p>}
      {d && (
        <>
          {d.erro && <div className="notice"><div>{d.erro}</div></div>}
          <div className="pstats">
            <div className="pstat"><span className="pstat-label">CDI acumulado no período</span><span className="pstat-value num">{pct(d.acumulado)}</span></div>
            <div className="pstat"><span className="pstat-label">Última taxa diária</span><span className="pstat-value num">{last ? `${num(last.valor, 6)}% a.d.` : "—"}</span><span className="pstat-sub">{last ? dt(last.data) : ""}</span></div>
            <div className="pstat"><span className="pstat-label">Equivalente anual da última taxa</span><span className="pstat-value num">{last ? pct(Math.pow(1 + Number(last.valor) / 100, 252) - 1) : "—"}</span><span className="pstat-sub">(1 + taxa)^252 − 1</span></div>
            {d.simulacao && <div className="pstat hypo"><span className="pstat-label">Simulação hipotética: {num(d.simulacao.pct, 0)}% do CDI</span><span className="pstat-value num">{brl(d.simulacao.final)}</span><span className="pstat-sub">a partir de {brl(d.simulacao.capital)}</span></div>}
          </div>
          <section className="panel">
            <div className="panel-head"><strong style={{ fontSize: 13 }}>CDI acumulado (base 100)</strong><span className="cell-sub">{d.fonte} · {d.unidade}</span></div>
            <div className="panel-body"><MultiLine series={[{ id: "cdi", name: "CDI 100% (referência)", points: d.indice || [] }]} fmt={v => num(v, 2)} title="CDI acumulado" /></div>
          </section>
          {d.simulacao && (
            <section className="panel hypo-panel">
              <div className="panel-head"><strong style={{ fontSize: 13 }}>Simulação hipotética</strong><span className="badge">não é saldo real</span></div>
              <div className="panel-body">
                <MultiLine series={[{ id: "sim", name: `${num(d.simulacao.pct, 0)}% do CDI`, points: d.simulacao.valores, color: "var(--r-sim)" }]} fmt={v => brl(v)} title="Simulação hipotética" />
                <p className="footnote">{d.simulacao.aviso} CDI é uma taxa de referência entre bancos, não um produto que se compra; ele não entra no patrimônio das carteiras.</p>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
