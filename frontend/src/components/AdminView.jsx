import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../api/client";
import MultiLine from "./carteiras/MultiLine";
import MonteCarloView from "./carteiras/MonteCarloView";
import "./admin.css";

const fmtBRL = (v) => {
  if (v == null || v === "") return "—";
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  return n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
};
const fmtPct = (v) => {
  if (v == null || v === "") return "—";
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  return `${n >= 0 ? "+" : ""}${n.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`;
};

export default function AdminView() {
  const qc = useQueryClient();
  const [tab, setTab] = useState("usuarios");
  const [selectedPid, setSelectedPid] = useState(null);
  const [periodo, setPeriodo] = useState("1A");
  const users = useQuery({ queryKey: ["admin-users"], queryFn: () => apiClient.get("/admin/users") });
  const portfolios = useQuery({
    queryKey: ["admin-portfolios"],
    queryFn: () => apiClient.get("/admin/portfolios"),
    enabled: tab !== "usuarios",
  });

  const available = (portfolios.data?.carteiras || []).filter(r => r.estado === "ok");
  const pid = selectedPid && available.some(r => r.portfolio_id === selectedPid)
    ? selectedPid : available[0]?.portfolio_id;
  const comparison = useQuery({
    queryKey: ["admin-comparacao", pid, periodo],
    queryFn: () => apiClient.get(`/admin/portfolios/${pid}/comparacao?periodo=${periodo}`),
    enabled: tab === "carteiras" && !!pid,
    staleTime: 60_000,
  });

  return (
    <div className="view">
      <div className="section-head">
        <div>
          <h2 className="section-title">Administração</h2>
          <p className="section-sub">Gerencie usuários, acompanhe as carteiras em relação ao índice de referência do país e peça sugestões ao assessor de investimentos.</p>
        </div>
      </div>
      <div className="tabs" role="tablist" aria-label="Administração">
        {[["usuarios", "Usuários"], ["carteiras", "Carteiras"], ["montecarlo", "Monte Carlo"], ["assessor", "Assessor IA"]].map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className="tab" onClick={() => setTab(k)}>
            {tab === k && <span className="tab-bg" />}<span>{l}</span>
          </button>
        ))}
      </div>

      {tab === "usuarios" && <UsersPanel users={users.data || []} loading={users.isLoading} error={users.error} onChanged={() => qc.invalidateQueries({ queryKey: ["admin-users"] })} />}
      {tab === "carteiras" && (
        <>
          <PortfoliosPanel data={portfolios.data} loading={portfolios.isLoading} error={portfolios.error} />
          <ComparisonPanel
            rows={available} pid={pid} onPid={setSelectedPid} periodo={periodo} onPeriodo={setPeriodo}
            data={comparison.data} loading={comparison.isLoading} error={comparison.error} onRefresh={() => comparison.refetch()}
          />
        </>
      )}
      {tab === "montecarlo" && (
        <MonteCarloView
          portfolios={available.map(r => ({ id: r.portfolio_id, nome: r.nome, modo: r.modo, owner: r.owner }))}
          queryPrefix="montecarlo-admin"
          endpoint={(id, body) => apiClient.post(`/admin/portfolios/${id}/montecarlo`, body)}
        />
      )}
      {tab === "assessor" && (
        <AdvisorPanel
          rows={available} loading={portfolios.isLoading} error={portfolios.error}
          initialPid={pid}
        />
      )}
    </div>
  );
}

function UsersPanel({ users, loading, error, onChanged }) {
  const [form, setForm] = useState({ username: "", password: "", is_admin: false, active: true });
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  async function create(e) {
    e.preventDefault();
    setBusy(true); setMsg("");
    try {
      await apiClient.post("/admin/users", form);
      setForm({ username: "", password: "", is_admin: false, active: true });
      setMsg("Usuário criado.");
      onChanged();
    } catch (err) { setMsg(err.message); }
    finally { setBusy(false); }
  }

  return (
    <div className="admin-grid">
      <section className="panel">
        <div className="panel-head"><strong>Criar usuário</strong></div>
        <form className="admin-form" onSubmit={create}>
          <label className="field"><span>Usuário</span><input className="inp" value={form.username} onChange={e => setForm(f => ({ ...f, username: e.target.value }))} required maxLength={80} /></label>
          <label className="field"><span>Senha</span><input className="inp" type="password" value={form.password} onChange={e => setForm(f => ({ ...f, password: e.target.value }))} required minLength={4} /></label>
          <label className="check"><input type="checkbox" checked={form.is_admin} onChange={e => setForm(f => ({ ...f, is_admin: e.target.checked }))} /> Administrador</label>
          <label className="check"><input type="checkbox" checked={form.active} onChange={e => setForm(f => ({ ...f, active: e.target.checked }))} /> Ativo</label>
          {msg && <p className="form-msg">{msg}</p>}
          <button className="btn-primary" disabled={busy}>{busy ? "Criando…" : "Criar usuário"}</button>
        </form>
      </section>

      <section className="panel">
        <div className="panel-head"><strong>Usuários</strong><span className="cell-sub">{users.length}</span></div>
        {loading && <p className="state-inline">Carregando…</p>}
        {error && <p className="state-inline err">{error.message}</p>}
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Usuário</th><th>Tipo</th><th>Status</th><th>Ações</th></tr></thead>
            <tbody>
              {users.map(u => <UserRow key={u.username} user={u} onChanged={onChanged} />)}
              {!users.length && !loading && <tr><td colSpan="4" className="cell-sub">Nenhum usuário no banco.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

function UserRow({ user, onChanged }) {
  const [pw, setPw] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(fn) {
    setBusy(true); setMsg("");
    try { await fn(); onChanged(); }
    catch (e) { setMsg(e.message); }
    finally { setBusy(false); }
  }

  return (
    <tr>
      <td><strong>{user.username}</strong></td>
      <td>{user.is_admin ? "Admin" : "Usuário"}</td>
      <td>{user.active ? "Ativo" : "Inativo"}</td>
      <td>
        <div className="admin-actions">
          <input className="inp inp-sm" type="password" placeholder="Nova senha" value={pw} onChange={e => setPw(e.target.value)} minLength={4} />
          <button className="btn-ghost btn-sm" disabled={busy || pw.length < 4} onClick={() => run(async () => { await apiClient.put(`/admin/users/${encodeURIComponent(user.username)}/password`, { password: pw }); setPw(""); setMsg("Senha alterada."); })}>Senha</button>
          <button className="btn-ghost btn-sm" disabled={busy} onClick={() => run(() => apiClient.patch(`/admin/users/${encodeURIComponent(user.username)}`, { active: !user.active }))}>{user.active ? "Desativar" : "Ativar"}</button>
          <button className="btn-ghost btn-sm" disabled={busy} onClick={() => run(() => apiClient.patch(`/admin/users/${encodeURIComponent(user.username)}`, { is_admin: !user.is_admin }))}>{user.is_admin ? "Remover admin" : "Tornar admin"}</button>
          <button className="btn-ghost btn-sm danger" disabled={busy} onClick={() => { if (confirm(`Remover ${user.username}?`)) run(() => apiClient.del(`/admin/users/${encodeURIComponent(user.username)}`)); }}>Remover</button>
        </div>
        {msg && <div className="cell-sub">{msg}</div>}
      </td>
    </tr>
  );
}

function PortfoliosPanel({ data, loading, error }) {
  const rows = data?.carteiras || [];
  return (
    <section className="panel">
      <div className="panel-head">
        <strong>Carteiras de usuários</strong>
        <span className="cell-sub">{data?.as_of ? `Referência: ${data.as_of}` : ""}</span>
      </div>
      {loading && <p className="state-inline">Carregando carteiras e índices…</p>}
      {error && <p className="state-inline err">{error.message}</p>}
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Usuário</th><th>Carteira</th><th>Modo</th><th>Patrimônio</th><th>Investido líquido</th>
              <th>Lucro/Prejuízo</th><th>%</th><th>Índice país</th><th>Retorno índice</th><th>Alpha</th><th>Status</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(r => {
              const lucro = Number(r.lucro_valor);
              const cls = Number.isFinite(lucro) ? (lucro >= 0 ? "up" : "down") : "";
              return (
                <tr key={`${r.owner}-${r.portfolio_id}`}>
                  <td>{r.owner}</td>
                  <td><strong>{r.nome}</strong></td>
                  <td>{r.modo}</td>
                  <td>{fmtBRL(r.patrimonio)}</td>
                  <td>{fmtBRL(r.investido_liquido)}</td>
                  <td className={cls}>{fmtBRL(r.lucro_valor)}</td>
                  <td className={cls}>{fmtPct(r.lucro_pct)}</td>
                  <td>{r.benchmark?.nome || "—"}{r.benchmark?.pais ? ` (${r.benchmark.pais})` : ""}</td>
                  <td>{fmtPct(r.benchmark?.retorno_pct)}</td>
                  <td className={Number(r.benchmark?.alpha_pct) >= 0 ? "up" : Number(r.benchmark?.alpha_pct) < 0 ? "down" : ""}>{fmtPct(r.benchmark?.alpha_pct)}</td>
                  <td title={(r.avisos || []).join("; ") || r.erro || r.mensagem || ""}>{r.estado}{r.benchmark?.erro ? " ⚠" : ""}</td>
                </tr>
              );
            })}
            {!rows.length && !loading && <tr><td colSpan="11" className="cell-sub">Nenhuma carteira encontrada.</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="cell-sub" style={{ padding: "0.75rem 0 0" }}>
        Lucro/prejuízo = patrimônio - (aportes - retiradas). Alpha = retorno da carteira - retorno do índice no mesmo período. Índice de referência: Ibovespa (Brasil) ou S&amp;P 500 (EUA), conforme a moeda da carteira.
      </p>
    </section>
  );
}

const PERIODOS = [["1M", "1M"], ["3M", "3M"], ["6M", "6M"], ["1A", "1 ano"], ["3A", "3 anos"], ["5A", "5 anos"], ["MAX", "Máximo"]];
const PERFIS = [["conservador", "Conservador"], ["moderado", "Moderado"], ["arrojado", "Arrojado"]];
const OBJETIVOS = [["", "Não informado"], ["preservacao", "Preservação"], ["renda", "Renda"], ["crescimento", "Crescimento"]];

const fmtBase100 = (v) => Number(v).toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

function ComparisonPanel({ rows, pid, onPid, periodo, onPeriodo, data, loading, error, onRefresh }) {
  const series = useMemo(() => {
    if (!data || data.estado !== "ok") return [];
    return [
      ...(data.linhas || []).map(l => ({ id: l.id, name: l.nome, points: l.base100 || [] })),
      ...(data.referencias || []).map(r => ({ id: r.id, name: r.nome, points: r.base100 || [], dashed: true })),
    ];
  }, [data]);

  return (
    <section className="panel admin-chart" aria-label="Comparação com o índice">
      <div className="panel-head">
        <strong>Evolução da carteira vs. índice</strong>
        <span className="cell-sub">Base 100 · aportes e retiradas não contam como rendimento</span>
      </div>
      <div className="row-inline admin-chart-controls">
        <label>Carteira
          <select className="inp" value={pid || ""} onChange={e => onPid(Number(e.target.value))}>
            {rows.map(r => <option key={r.portfolio_id} value={r.portfolio_id}>{r.owner} — {r.nome}</option>)}
          </select>
        </label>
        <label>Período
          <select className="inp" value={periodo} onChange={e => onPeriodo(e.target.value)}>
            {PERIODOS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </label>
        <button className="btn-ghost" onClick={onRefresh} disabled={loading || !pid}>Atualizar</button>
      </div>
      {!rows.length && !loading && <p className="state-inline">Nenhuma carteira com dados para comparar.</p>}
      {loading && <p className="state-inline">Carregando comparação…</p>}
      {error && <p className="state-inline err">Não foi possível comparar: {error.message}</p>}
      {data && data.estado !== "ok" && <p className="state-inline">{data.mensagem || "Dados insuficientes para o período."}</p>}
      {!!series.length && (
        <MultiLine series={series} title="Carteira e índice de referência (base 100)" fmt={fmtBase100} />
      )}
      <p className="cell-sub">Linha tracejada = índice de referência do país da carteira. Índice de preço, sem proventos.</p>
    </section>
  );
}

function AdvisorPanel({ rows, loading, error, initialPid }) {
  const [form, setForm] = useState({
    portfolio_id: "", perfil: "moderado", prazo_anos: "", objetivo: "", mensagem: "",
  });
  const mutate = useMutation({ mutationFn: body => apiClient.post("/admin/chatbot", body) });
  const pid = Number(form.portfolio_id || initialPid || 0);
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));

  function submit(e) {
    e.preventDefault();
    if (!pid || !form.mensagem.trim()) return;
    mutate.mutate({
      portfolio_id: pid,
      perfil: form.perfil,
      prazo_anos: form.prazo_anos ? Number(form.prazo_anos) : null,
      objetivo: form.objetivo || null,
      mensagem: form.mensagem.trim(),
    });
  }

  const d = mutate.data;
  return (
    <div className="admin-grid advisor-grid">
      <section className="panel">
        <div className="panel-head"><strong>Perfil e pergunta</strong></div>
        <form className="admin-form" onSubmit={submit}>
          <label className="field">Carteira
            <select className="inp" value={form.portfolio_id || initialPid || ""} onChange={e => set("portfolio_id", e.target.value)}>
              {rows.map(r => <option key={r.portfolio_id} value={r.portfolio_id}>{r.owner} — {r.nome}</option>)}
            </select>
          </label>
          <label className="field">Perfil do investidor
            <select className="inp" value={form.perfil} onChange={e => set("perfil", e.target.value)}>
              {PERFIS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </label>
          <div className="row-inline">
            <label className="field">Prazo (anos)
              <input className="inp w-sm" type="number" min="1" max="40" value={form.prazo_anos}
                onChange={e => set("prazo_anos", e.target.value)} placeholder="Opcional" />
            </label>
            <label className="field">Objetivo
              <select className="inp" value={form.objetivo} onChange={e => set("objetivo", e.target.value)}>
                {OBJETIVOS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </label>
          </div>
          <label className="field">Pergunta sobre investimentos
            <textarea className="inp admin-chat-input" rows="4" maxLength={1000} value={form.mensagem}
              onChange={e => set("mensagem", e.target.value)}
              placeholder="Ex.: Como diversificar esta carteira para um perfil moderado?" required minLength={3} />
          </label>
          <button className="btn-primary" disabled={mutate.isPending || !pid}>{mutate.isPending ? "Analisando…" : "Pedir sugestão"}</button>
          {loading && <p className="form-msg">Carregando carteiras…</p>}
          {error && <p className="state-inline err">{error.message}</p>}
        </form>
      </section>

      <section className="panel" aria-live="polite">
        <div className="panel-head">
          <strong>Sugestão do assessor</strong>
          {d?.origem_ia && <span className="cell-sub">{d.bloqueado ? "bloqueado" : `via ${d.origem_ia}`}</span>}
        </div>
        {!d && !mutate.isError && <p className="cell-sub admin-chat-empty">Escolha a carteira, informe o perfil e faça uma pergunta sobre investimentos legais.</p>}
        {mutate.isPending && <p className="state-inline">Consultando a IA…</p>}
        {mutate.isError && <p className="state-inline err">{mutate.error.message}</p>}
        {d && (
          <div className="admin-chat-answer">
            <p>{d.resposta}</p>
            {(d.avisos || []).map((a, i) => <p key={i} className="cell-sub">• {a}</p>)}
          </div>
        )}
        <p className="cell-sub admin-chat-note">
          Apenas investimentos legais. O perfil é informado por você a cada solicitação: não é inferido nem gravado.
          Conversas não são armazenadas. Não é recomendação personalizada; consulte um profissional habilitado pela CVM/ANBIMA.
        </p>
      </section>
    </div>
  );
}
