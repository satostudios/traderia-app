// Ilustrações em vetor para estados vazios: traço fino, cores do tema.
// Cada uma diz visualmente o que falta, ao lado de um texto curto.

const S = { fill: "none", stroke: "var(--fg-subtle)", strokeWidth: 1.4, strokeLinecap: "round", strokeLinejoin: "round" };
const A = { ...S, stroke: "var(--accent)" };

const ART = {
  // gráfico sem pontos acima da linha de corte: "nenhum sinal passou no filtro"
  semSinais: (
    <>
      <path d="M10 70h100" {...S} />
      <path d="M10 70V12" {...S} />
      <path d="M10 34h100" {...A} strokeDasharray="4 4" />
      <path d="M16 62l14-6 12 4 14-10 12 5 14-8 12 3 12-4" {...S} />
      {[30, 56, 82].map(x => <circle key={x} cx={x} cy={x === 56 ? 50 : x === 30 ? 56 : 51} r="2.4" fill="var(--bg-card)" {...S} />)}
      <text x="112" y="31" fontSize="8" fill="var(--accent)" textAnchor="end">mín.</text>
    </>
  ),
  // calendário com poucos dias marcados
  calendario: (
    <>
      <rect x="22" y="14" width="76" height="58" rx="4" {...S} />
      <path d="M22 28h76M40 8v12M80 8v12" {...S} />
      {[0, 1, 2, 3, 4].flatMap(c => [0, 1, 2].map(r => (
        <rect key={`${c}-${r}`} x={30 + c * 13} y={36 + r * 11} width="7" height="6" rx="1"
          {...(c === 3 && r === 1 ? A : S)} fill={c === 3 && r === 1 ? "color-mix(in srgb, var(--accent) 25%, transparent)" : "none"} />
      )))}
    </>
  ),
  // cesta vazia de ativos
  semAtivos: (
    <>
      <path d="M24 30h72l-8 40H32Z" {...S} />
      <path d="M44 30l10-16M76 30L66 14" {...S} />
      <path d="M46 46v12M60 46v12M74 46v12" {...S} strokeDasharray="2 4" />
      <path d="M86 18l6-6M92 22h8M84 12V4" {...A} />
    </>
  ),
  // radar sem alvos
  radar: (
    <>
      <circle cx="60" cy="42" r="30" {...S} />
      <circle cx="60" cy="42" r="18" {...S} />
      <circle cx="60" cy="42" r="6" {...S} />
      <path d="M60 42l21-21" {...A} />
      <path d="M60 12v60M30 42h60" {...S} strokeDasharray="2 4" />
    </>
  ),
};

export default function EmptyArt({ kind = "semSinais", title, children }) {
  return (
    <div className="empty-art">
      <svg width="120" height="80" viewBox="0 0 120 80" aria-hidden>{ART[kind]}</svg>
      {title && <p className="empty-title">{title}</p>}
      {children && <p className="empty-sub">{children}</p>}
    </div>
  );
}
