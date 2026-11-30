// Símbolo do TraderIA: três velas subindo e a linha da IA chegando ao ponto de
// consenso. Usa as cores do tema (claro/escuro). Arquivos da marca: pasta marca/.
export default function Logo({ size = 28, tile = true, title = "TraderIA" }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" role="img" aria-label={title}>
      {tile && <rect x="1" y="1" width="62" height="62" rx="14" fill="var(--bg-raised)" stroke="var(--border)" strokeWidth="1.5" />}
      <g strokeLinecap="round">
        <line x1="18" y1="32" x2="18" y2="53" stroke="var(--fg-subtle)" strokeWidth="2.4" />
        <rect x="13" y="37" width="10" height="11" rx="1.5" fill="var(--fg-subtle)" />
        <line x1="32" y1="21" x2="32" y2="45" stroke="var(--fg-muted)" strokeWidth="2.4" />
        <rect x="27" y="26" width="10" height="13" rx="1.5" fill="var(--fg-muted)" />
        <line x1="46" y1="13" x2="46" y2="38" stroke="var(--fg)" strokeWidth="2.4" />
        <rect x="41" y="17" width="10" height="15" rx="1.5" fill="var(--fg)" />
      </g>
      <path d="M9 41 L18 32 L32 21 L46 13" fill="none" stroke="var(--accent)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="46" cy="13" r="7.6" fill="none" stroke="var(--accent)" strokeOpacity=".35" strokeWidth="1.6" />
      <circle cx="46" cy="13" r="4.2" fill="var(--accent)" />
    </svg>
  );
}
