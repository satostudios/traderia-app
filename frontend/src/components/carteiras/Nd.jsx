const tone = (v) => (v == null ? "" : Number(v) > 0 ? "up" : Number(v) < 0 ? "down" : "");

// Sinal escrito além da cor (não depender só de verde/vermelho)
export function Signed({ v, children }) {
  const t = tone(v);
  return <span className={`num ${t}`}>{t === "up" ? "▲ " : t === "down" ? "▼ " : ""}{children}</span>;
}

// N/D com o motivo visível
export function ND({ why }) {
  return (
    <span className="nd">
      N/D{why && <span className="nd-why"> · {why}</span>}
    </span>
  );
}
