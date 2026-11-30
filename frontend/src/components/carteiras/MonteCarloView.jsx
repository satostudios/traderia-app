import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { qopts, dec } from "./hooks";
import { brl, dt, num, pct } from "./fmt";
import { Field, Stat, Warnings } from "./ui";
import MultiLine from "./MultiLine";
import "./carteiras.css";

const STEPS = ["p10", "p25", "p50", "p75", "p90"];
const DEFAULTS = {
  modo: "padrao",
  anos: "5",
  capital: "",
  aporte_mensal: "0",
  simulacoes: "1000",
  semente: "20261130",
  retorno_anual_pct: "10",
  volatilidade_anual_pct: "20",
  meta: "",
};

// Projeção educacional: todo cálculo acontece no backend; aqui só se escolhem
// premissas, desenham as faixas e formatam os números recebidos.
export default function MonteCarloView({ portfolios, endpoint, queryPrefix = "montecarlo" }) {
  const [form, setForm] = useState(DEFAULTS);
  const [selected, setSelected] = useState(null);
  const [submitted, setSubmitted] = useState(null);

  const list = (portfolios || []).map(p => ({
    id: p.id ?? p.portfolio_id,
    nome: p.nome,
    modo: p.modo,
  }));
  const pid = list.some(p => p.id === selected) ? selected : (list[0]?.id ?? null);
  const bind = (k) => ({ value: form[k] ?? "", onChange: e => setForm(f => ({ ...f, [k]: e.target.value })) });

  const body = submitted && {
    modo: submitted.modo,
    anos: Number(submitted.anos),
    aporte_mensal: dec(submitted.aporte_mensal || "0"),
    simulacoes: Number(submitted.simulacoes),
    semente: Number(submitted.semente),
    ...(submitted.capital ? { capital: dec(submitted.capital) } : {}),
    ...(submitted.meta ? { meta: dec(submitted.meta) } : {}),
    ...(submitted.modo === "personalizado" ? {
      retorno_anual_pct: dec(submitted.retorno_anual_pct),
      volatilidade_anual_pct: dec(submitted.volatilidade_anual_pct),
    } : {}),
  };

  const q = useQuery({
    ...qopts,
    queryKey: [queryPrefix, pid, body],
    queryFn: () => endpoint(pid, body),
    enabled: !!body && pid != null,
    staleTime: 5 * 60_000,
  });

  function submit(e) {
    e.preventDefault();
    setSubmitted({ ...form });
  }

  if (!list.length) {
    return <div className="state"><h2>Nenhuma carteira ainda</h2><p>Crie uma carteira para projetar cenários.</p></div>;
  }

  const d = q.data;
  const series = (d?.linhas || []).filter(l => STEPS.includes(l.id)).map(l => ({
    id: l.id, name: l.nome, points: l.points || [],
  }));

  return (
    <div className="mc">
      <section className="panel" aria-label="Premissas da simulação">
        <div className="panel-body cw-controls mc-controls">
          <fieldset>
            <legend>Carteira</legend>
            <select className="inp" aria-label="Carteira para simular" value={pid ?? ""} onChange={e => setSelected(Number(e.target.value))}>
              {list.map(p => <option key={p.id} value={p.id}>{p.nome}{p.modo ? ` (${p.modo})` : ""}</option>)}
            </select>
          </fieldset>
          <fieldset>
            <legend>Parâmetros</legend>
            <div className="seg" role="group" aria-label="Origem dos parâmetros">
              <button type="button" aria-pressed={form.modo === "padrao"} onClick={() => setForm(f => ({ ...f, modo: "padrao" }))}>
                Tradicionais (histórico)
              </button>
              <button type="button" aria-pressed={form.modo === "personalizado"} onClick={() => setForm(f => ({ ...f, modo: "personalizado" }))}>
                Personalizados
              </button>
            </div>
          </fieldset>
          <form onSubmit={submit} className="mc-form">
            <div className="mc-grid">
              <Field label="Horizonte (anos)"><input className="inp w-xs" type="number" min="1" max="20" {...bind("anos")} /></Field>
              <Field label="Capital inicial (opcional)" hint="Em branco usa o patrimônio atual da carteira.">
                <input className="inp w-sm" inputMode="decimal" placeholder="da carteira" {...bind("capital")} />
              </Field>
              <Field label="Aporte mensal"><input className="inp w-sm" inputMode="decimal" {...bind("aporte_mensal")} /></Field>
              <Field label="Trajetórias"><input className="inp w-xs" type="number" min="100" max="2000" step="100" {...bind("simulacoes")} /></Field>
              <Field label="Semente"><input className="inp w-xs" type="number" min="0" {...bind("semente")} /></Field>
              <Field label="Meta final (opcional)"><input className="inp w-sm" inputMode="decimal" placeholder="sem meta" {...bind("meta")} /></Field>
              {form.modo === "personalizado" && (
                <>
                  <Field label="Retorno anual esperado (%)"><input className="inp w-xs" inputMode="decimal" {...bind("retorno_anual_pct")} /></Field>
                  <Field label="Volatilidade anual (%)"><input className="inp w-xs" inputMode="decimal" {...bind("volatilidade_anual_pct")} /></Field>
                </>
              )}
            </div>
            <div className="cw-meta">
              <button className="btn-primary" type="submit" disabled={q.isFetching}>{q.isFetching ? "Projetando…" : "Projetar cenários"}</button>
              {form.modo === "padrao" && <span className="footnote">O modo tradicional reamostra os retornos diários observados nesta carteira.</span>}
              {form.modo === "personalizado" && <span className="footnote">Seus números são premissas hipotéticas, não previsões.</span>}
            </div>
          </form>
        </div>
      </section>

      {q.error && <p className="state-inline err">Não foi possível simular: {q.error.message}</p>}
      {d && d.estado !== "ok" && (
        <div className="notice" role="status"><div><strong>{d.estado === "sem_historico" ? "Histórico insuficiente." : "Dados insuficientes."}</strong> {d.mensagem} {d.sugestao}</div></div>
      )}
      {d?.estado !== "ok" && !q.error && !submitted && (
        <p className="state-inline">Escolha os parâmetros e clique em <strong>Projetar cenários</strong>. Nada é salvo no banco.</p>
      )}

      {d?.estado === "ok" && (
        <>
          <div className="pstats pstats-5 mc-stats">
            <Stat label="P10 · adverso" sub="1 em 10 fica abaixo">{brl(d.estatisticas.final_p10)}</Stat>
            <Stat label="P25" sub="cenário desfavorável">{brl(d.estatisticas.final_p25)}</Stat>
            <Stat label="P50 · mediana" sub="cenário central">{brl(d.estatisticas.final_p50)}</Stat>
            <Stat label="P75" sub="cenário favorável">{brl(d.estatisticas.final_p75)}</Stat>
            <Stat label="P90 · otimista" sub="1 em 10 fica acima">{brl(d.estatisticas.final_p90)}</Stat>
          </div>

          <section className="panel">
            <div className="panel-head"><strong style={{ fontSize: 13 }}>Patrimônio projetado — faixas de percentil</strong></div>
            <div className="panel-body">
              <MultiLine series={series} height={320} title="Projeção de Monte Carlo" fmt={v => brl(v)} />
              <p className="footnote">
                Cada linha é o percentil das {d.parametros.simulacoes} trajetórias naquele mês. O aporte entra ao fim de cada mês.
              </p>
            </div>
          </section>

          <section className="panel">
            <div className="panel-head"><strong style={{ fontSize: 13 }}>Premissas e resultado</strong></div>
            <div className="panel-body mc-result">
              <dl className="kv kv-wide">
                <dt>Carteira</dt><dd>{d.carteira?.nome}</dd>
                <dt>Modo</dt><dd>{d.parametros.modo === "padrao" ? "Tradicional (histórico reamostrado)" : "Personalizado (lognormal)"}</dd>
                <dt>Método</dt><dd>{d.parametros.metodo}</dd>
                <dt>Horizonte</dt><dd>{d.parametros.anos} ano(s), até {dt(series.at(-1)?.points.at(-1)?.data)}</dd>
                <dt>Capital inicial</dt><dd>{brl(d.parametros.capital)}</dd>
                <dt>Aporte mensal</dt><dd>{brl(d.parametros.aporte_mensal)}</dd>
                <dt>Retorno anual considerado</dt><dd>{num(d.parametros.retorno_anual_pct, 2)}%</dd>
                <dt>Volatilidade anual considerada</dt><dd>{num(d.parametros.volatilidade_anual_pct, 2)}%</dd>
                <dt>Trajetórias / semente</dt><dd>{d.parametros.simulacoes} / {d.parametros.semente}</dd>
                {d.parametros.meta != null && <><dt>Meta informada</dt><dd>{brl(d.parametros.meta)}</dd></>}
                {d.estatisticas.probabilidade_meta != null && <><dt>Chance de atingir a meta</dt><dd>{pct(d.estatisticas.probabilidade_meta, 1, false)}</dd></>}
                <dt>Total aportado</dt><dd>{brl(d.estatisticas.total_aportado)}</dd>
              </dl>
              {d.periodo_historico?.n_retornos > 0 && (
                <p className="footnote">
                  Histórico usado: {d.periodo_historico.n_retornos} retornos diários, de {dt(d.periodo_historico.inicio)} a {dt(d.periodo_historico.fim)}.
                  {d.fontes?.length ? ` Fontes: ${d.fontes.join("; ")}.` : ""}
                </p>
              )}
              <Warnings items={d.avisos} />
            </div>
          </section>
        </>
      )}
    </div>
  );
}
