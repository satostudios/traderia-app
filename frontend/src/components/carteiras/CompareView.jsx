import { Fragment, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../../api/client";
import { qopts } from "./hooks";
import MultiLine from "./MultiLine";
import { brl, num, pct, pp, dt, show, MODE, today } from "./fmt";
import { Signed, ND } from "./Nd";

const PERIODS = [["1M", "1M"], ["3M", "3M"], ["6M", "6M"], ["1A", "1 ano"], ["3A", "3 anos"], ["5A", "5 anos"], ["MAX", "Máximo"], ["custom", "Personalizado"]];
const BENCH = [["cdi", "CDI"], ["poupanca", "Poupança"], ["ibovespa", "Ibovespa"]];

const METRICS = [
  { k: "retorno", label: "Retorno acumulado", f: v => pct(v), def: "Retorno ponderado pelo tempo (desconta aportes e retiradas)." },
  { k: "anualizado", label: "Retorno anualizado", f: v => pct(v), def: "(1 + retorno)^(252/dias) − 1; só com 1 ano ou mais." },
  { k: "volatilidade", label: "Volatilidade anualizada", f: v => pct(v, 2, false), def: "Desvio padrão amostral dos retornos diários × √252." },
  { k: "max_drawdown", label: "Maior queda (drawdown)", f: v => pct(v), def: "Pior queda do índice em relação ao topo anterior." },
  { k: "sharpe", label: "Sharpe (vs. CDI)", f: v => num(v), def: "Excesso diário sobre o CDI ÷ desvio do excesso × √252." },
  { k: "excesso_pp", label: "Excesso sobre o CDI", f: v => pp(v), def: "Retorno acumulado menos o do CDI no mesmo período." },
];

export default function CompareView({ portfolios }) {
  const [picked, setIds] = useState(null);
  const [period, setPeriod] = useState("1A");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState(today());
  const [bench, setBench] = useState(["cdi"]);
  const [sim, setSim] = useState({ on: false, capital: "10000", pct: "100" });
  const [chart, setChart] = useState("base100");

  // padrão: as 3 primeiras carteiras; depois vale a escolha do usuário (só ids que ainda existem)
  const ids = (picked ?? portfolios.slice(0, 3).map(p => p.id)).filter(id => portfolios.some(p => p.id === id));

  const body = {
    ids, period, benchmarks: bench,
    ...(period === "custom" ? { start: start || null, end: end || null } : {}),
    ...(sim.on ? { cdi_sim: { capital: sim.capital, pct: sim.pct } } : {}),
  };
  const q = useQuery({
    ...qopts,
    queryKey: ["cmp", body],
    queryFn: () => apiClient.post("/carteiras/comparar", body),
    enabled: ids.length >= 1 && (period !== "custom" || !!start),
    staleTime: 60_000,
  });

  const toggle = (id) => setIds(ids.includes(id) ? ids.filter(x => x !== id) : ids.length >= 5 ? ids : [...ids, id]);
  const toggleBench = (b) => setBench(cur => cur.includes(b) ? cur.filter(x => x !== b) : [...cur, b]);

  if (!portfolios.length) {
    return <div className="state"><h2>Nenhuma carteira ainda</h2><p>Crie uma carteira na aba "Carteiras" para comparar.</p></div>;
  }

  const d = q.data;
  const lines = d?.estado === "ok" ? buildLines(d, chart) : [];

  return (
    <div className="cw">
      <section className="panel" aria-label="Filtros da comparação">
        <div className="panel-body cw-controls">
          <fieldset>
            <legend>Carteiras (até 5)</legend>
            <div className="chips">
              {portfolios.map(p => (
                <label key={p.id} className={`chip${ids.includes(p.id) ? " on" : ""}`}>
                  <input type="checkbox" checked={ids.includes(p.id)} onChange={() => toggle(p.id)}
                    disabled={!ids.includes(p.id) && ids.length >= 5} />
                  {p.nome} <span className="chip-sub">{MODE[p.modo]?.label}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset>
            <legend>Período</legend>
            <div className="seg" role="group" aria-label="Período">
              {PERIODS.map(([k, l]) => <button key={k} aria-pressed={period === k} onClick={() => setPeriod(k)}>{l}</button>)}
            </div>
            {period === "custom" && (
              <div className="row-inline">
                <label>De <input type="date" className="inp" value={start} max={end} onChange={e => setStart(e.target.value)} /></label>
                <label>Até <input type="date" className="inp" value={end} max={today()} onChange={e => setEnd(e.target.value)} /></label>
              </div>
            )}
          </fieldset>
          <fieldset>
            <legend>Referências</legend>
            <div className="row-inline">
              {BENCH.map(([k, l]) => (
                <label key={k} className="toggle"><input type="checkbox" checked={bench.includes(k)} onChange={() => toggleBench(k)} />{l}</label>
              ))}
              <label className="toggle"><input type="checkbox" checked={sim.on} onChange={e => setSim(s => ({ ...s, on: e.target.checked }))} />Simulação hipotética do CDI</label>
              {sim.on && (
                <>
                  <label>Capital <input className="inp w-sm" inputMode="decimal" value={sim.capital} onChange={e => setSim(s => ({ ...s, capital: e.target.value }))} /></label>
                  <label>% do CDI <input className="inp w-xs" inputMode="decimal" value={sim.pct} onChange={e => setSim(s => ({ ...s, pct: e.target.value }))} /></label>
                </>
              )}
            </div>
          </fieldset>
          <div className="cw-meta">
            <button className="btn-ghost" onClick={() => q.refetch()} disabled={q.isFetching}>{q.isFetching ? "Atualizando…" : "Atualizar"}</button>
            {d?.periodo && <span>Período comum: {dt(d.periodo.inicio)} a {dt(d.periodo.fim)} · {d.periodo.frequencia}</span>}
            {d?.cdi_atualizado_ate && <span>CDI publicado até {dt(d.cdi_atualizado_ate)}</span>}
          </div>
        </div>
      </section>

      {ids.length === 0 && <p className="state-inline">Escolha ao menos uma carteira.</p>}
      {q.isLoading && ids.length > 0 && <p className="state-inline">Calculando a comparação…</p>}
      {q.error && <p className="state-inline err">Não foi possível comparar: {q.error.message}</p>}
      {d && d.estado !== "ok" && (
        <div className="notice"><div><strong>Dados insuficientes.</strong> {d.mensagem}
          {(d.carteiras || []).map(c => c.avisos?.length ? <div key={c.id}>{c.nome}: {c.avisos.join(" ")}</div> : null)}</div></div>
      )}

      {d?.estado === "ok" && (
        <>
          <div className="cw-cards">
            {d.carteiras.map((c, i) => <Card key={c.id} c={c} i={i} cdi={d.cdi_periodo} />)}
            {d.cdi_periodo != null && (
              <div className="pcard ref">
                <div className="pcard-head"><strong>CDI no período</strong><span className="badge">referência</span></div>
                <div className="pcard-big num">{pct(d.cdi_periodo)}</div>
                <p className="pcard-note">Fonte: {d.fonte_cdi}. Não é posição nem saldo.</p>
              </div>
            )}
          </div>

          <section className="panel">
            <div className="panel-head">
              <strong style={{ fontSize: 13 }}>Evolução</strong>
              <div className="seg" role="group" aria-label="Tipo de gráfico" style={{ marginLeft: "auto" }}>
                <button aria-pressed={chart === "base100"} onClick={() => setChart("base100")}>Base 100</button>
                <button aria-pressed={chart === "patrimonio"} onClick={() => setChart("patrimonio")}>Patrimônio</button>
                <button aria-pressed={chart === "drawdown"} onClick={() => setChart("drawdown")}>Drawdown</button>
              </div>
            </div>
            <div className="panel-body">
              <MultiLine series={lines} zero={chart === "drawdown"} title="Evolução das carteiras"
                fmt={chart === "patrimonio" ? (v => brl(v)) : chart === "drawdown" ? (v => pct(v, 1)) : (v => num(v, 1))} />
              <p className="footnote">
                {chart === "base100" && "Todas começam em 100 na data comum; aportes e retiradas não contam como rendimento."}
                {chart === "patrimonio" && "Valor em reais, incluindo aportes. Para comparar desempenho entre tamanhos diferentes, use Base 100."}
                {chart === "drawdown" && "Queda em relação ao maior valor anterior do índice."}
              </p>
            </div>
          </section>

          <section className="panel">
            <div className="panel-head"><strong style={{ fontSize: 13 }}>Tabela comparativa</strong></div>
            <div className="panel-body table-scroll">
              <table className="mtable">
                <thead><tr><th>Indicador</th>{d.carteiras.map(c => <th key={c.id} className="r">{c.nome}</th>)}<th>Como é calculado</th></tr></thead>
                <tbody>
                  <tr><td>Patrimônio final</td>{d.carteiras.map(c => <td key={c.id} className="r num">{show(brl(c.patrimonio), "sem dado")}</td>)}<td className="def">Valores brutos.</td></tr>
                  {METRICS.map(m => (
                    <tr key={m.k}>
                      <td>{m.label}</td>
                      {d.carteiras.map(c => (
                        <td key={c.id} className="r num">{c.metricas[m.k] != null ? m.f(c.metricas[m.k]) : <ND why={c.metricas.why?.[m.k === "excesso_pp" ? "retorno" : m.k]} />}</td>
                      ))}
                      <td className="def">{m.def}</td>
                    </tr>
                  ))}
                  <tr><td>% do CDI acumulado</td>{d.carteiras.map(c => <td key={c.id} className="r num">{c.pct_cdi != null ? `${num(c.pct_cdi, 1)}%` : <ND why="CDI do período não positivo ou sem retorno" />}</td>)}<td className="def">Retorno ÷ retorno do CDI × 100. Métrica descritiva, não é taxa contratada.</td></tr>
                </tbody>
              </table>
              {d.correlacoes?.length > 0 && (
                <p className="footnote">
                  Correlação dos retornos diários: {d.correlacoes.map(c => {
                    const a = d.carteiras.find(x => x.id === c.a)?.nome, b = d.carteiras.find(x => x.id === c.b)?.nome;
                    return <span key={`${c.a}-${c.b}`}> {a} × {b}: {c.valor != null ? num(c.valor, 2) : "N/D (menos de 20 dias em comum)"};</span>;
                  })}
                </p>
              )}
            </div>
          </section>

          <details className="panel method">
            <summary>Metodologia, fontes e limitações</summary>
            <div className="panel-body">
              <dl className="kv kv-wide">
                {Object.entries(d.metodologia).map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>)}
              </dl>
              <ul className="list-dash">
                {d.referencias.filter(r => r.fonte || r.aviso).map(r => <li key={r.id}><strong>{r.nome}</strong>: {[r.fonte, r.aviso].filter(Boolean).join(" — ")}</li>)}
                {d.carteiras.flatMap(c => c.fontes.map(f => <li key={`${c.id}${f}`}>{c.nome}: {f}</li>))}
                <li>Renda fixa pela curva contratual bruta: a volatilidade baixa não significa ausência de risco de crédito ou de liquidez.</li>
                <li>Sem ranking de "melhor investimento": a comparação é descritiva e educacional.</li>
              </ul>
            </div>
          </details>
        </>
      )}
    </div>
  );
}

function Card({ c, i, cdi }) {
  const m = c.metricas;
  return (
    <div className="pcard">
      <div className="pcard-head">
        <i className="ml-dot" style={{ background: `var(--s${(i % 5) + 1})` }} />
        <strong>{c.nome}</strong><span className="badge">{MODE[c.modo]?.label}</span>
      </div>
      <div className="pcard-big num">{show(brl(c.patrimonio), "sem patrimônio")}</div>
      <dl className="kv">
        <dt>Retorno</dt><dd>{m.retorno != null ? <Signed v={m.retorno}>{pct(m.retorno)}</Signed> : <ND why={m.why?.retorno} />}</dd>
        <dt>Resultado no período</dt><dd>{c.resultado != null ? <Signed v={c.resultado}>{brl(c.resultado)}</Signed> : <ND />}</dd>
        {c.aportes_periodo != null && <><dt>Aportes no período</dt><dd>{brl(c.aportes_periodo)}</dd></>}
        <dt>Anualizado</dt><dd>{m.anualizado != null ? pct(m.anualizado) : <ND why={m.why?.anualizado} />}</dd>
        <dt>Maior queda</dt><dd>{m.max_drawdown != null ? pct(m.max_drawdown) : <ND />}</dd>
        <dt>Volatilidade</dt><dd>{m.volatilidade != null ? pct(m.volatilidade, 2, false) : <ND why={m.why?.volatilidade} />}</dd>
        <dt>Sharpe</dt><dd>{m.sharpe != null ? num(m.sharpe) : <ND why={m.why?.sharpe} />}</dd>
        <dt>vs. CDI</dt><dd>{m.excesso_pp != null ? pp(m.excesso_pp) : <ND />}{c.pct_cdi != null && cdi != null ? ` (${num(c.pct_cdi, 0)}% do CDI)` : ""}</dd>
      </dl>
      {c.avisos?.length > 0 && <ul className="pcard-warn">{c.avisos.map((a, k) => <li key={k}>{a}</li>)}</ul>}
    </div>
  );
}

const REF_COLOR = { cdi: "var(--r-cdi)", cdi_sim: "var(--r-sim)", poupanca: "var(--r-poup)", ibovespa: "var(--r-ibov)" };

function buildLines(d, chart) {
  const out = d.linhas.map(l => ({ id: l.id, name: l.nome, points: l[chart] || [] }));
  for (const r of d.referencias) {
    if (chart === "patrimonio" && r.id !== "cdi_sim") continue;
    const pts = chart === "patrimonio" ? r.patrimonio : r[chart];
    if (!pts) continue;
    out.push({ id: r.id, name: r.nome, points: pts, dashed: true, color: REF_COLOR[r.id] });
  }
  return out;
}
