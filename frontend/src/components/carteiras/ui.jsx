import { useState } from "react";

export function Field({ label, hint, children, wide }) {
  return (
    <label className={`fld${wide ? " fld-wide" : ""}`}>
      <span className="fld-label">{label}</span>
      {children}
      {hint && <span className="fld-hint">{hint}</span>}
    </label>
  );
}

export function FormBox({ title, onSubmit, busy, error, children, submit = "Salvar", note }) {
  return (
    <form className="formbox" onSubmit={e => { e.preventDefault(); onSubmit(); }}>
      {title && <div className="formbox-title">{title}</div>}
      <div className="formbox-grid">{children}</div>
      {note && <p className="fld-hint">{note}</p>}
      {error && <p className="form-err" role="alert">{error}</p>}
      <div><button type="submit" className="btn-primary" disabled={busy}>{busy ? "Salvando…" : submit}</button></div>
    </form>
  );
}

// Botão de exclusão com confirmação em dois passos (sem window.confirm)
export function ConfirmDelete({ onConfirm, label = "Excluir", what, busy }) {
  const [ask, setAsk] = useState(false);
  if (!ask) return <button className="btn-ghost danger" onClick={() => setAsk(true)}>{label}</button>;
  return (
    <span className="confirm" role="group" aria-label="Confirmar exclusão">
      <span>{what ? `Excluir ${what}?` : "Confirmar?"}</span>
      <button className="btn-ghost danger" disabled={busy} onClick={() => { onConfirm(); setAsk(false); }}>Sim, excluir</button>
      <button className="btn-ghost" onClick={() => setAsk(false)}>Cancelar</button>
    </span>
  );
}

export function Stat({ label, children, sub }) {
  return (
    <div className="pstat">
      <span className="pstat-label">{label}</span>
      <span className="pstat-value num">{children}</span>
      {sub && <span className="pstat-sub">{sub}</span>}
    </div>
  );
}

export function Warnings({ items }) {
  if (!items?.length) return null;
  return (
    <div className="notice" role="status">
      <div>
        <strong>Atenção aos dados</strong>
        <ul className="list-dash">{items.map((w, i) => <li key={i}>{w}</li>)}</ul>
      </div>
    </div>
  );
}
