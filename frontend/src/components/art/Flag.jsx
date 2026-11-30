// Bandeiras em vetor dos 12 mercados. O Windows não desenha emoji de bandeira
// (mostra "BR", "US"...), então o painel usa estes SVGs simplificados.

const FLAGS = {
  BR: (
    <>
      <rect width="30" height="20" fill="#229E45" />
      <path d="M15 2.6 27.2 10 15 17.4 2.8 10Z" fill="#F8D12E" />
      <circle cx="15" cy="10" r="4.6" fill="#2B49A3" />
      <path d="M10.6 9.1c2.9-.7 6.1-.3 8.7 1.2" stroke="#fff" strokeWidth=".9" fill="none" />
    </>
  ),
  US: (
    <>
      <rect width="30" height="20" fill="#fff" />
      {[0, 2, 4, 6, 8, 10, 12].map(i => <rect key={i} y={i * 1.54} width="30" height="1.54" fill="#B22234" />)}
      <rect width="13" height="10.8" fill="#3C3B6E" />
      {[[2, 2], [5.5, 2], [9, 2], [3.7, 4.6], [7.3, 4.6], [2, 7.2], [5.5, 7.2], [9, 7.2]].map(([x, y], i) => (
        <circle key={i} cx={x + 0.5} cy={y + 0.3} r=".55" fill="#fff" />
      ))}
    </>
  ),
  DE: (
    <>
      <rect width="30" height="6.67" fill="#111" />
      <rect y="6.67" width="30" height="6.67" fill="#DD0000" />
      <rect y="13.33" width="30" height="6.67" fill="#FFCE00" />
    </>
  ),
  GB: (
    <>
      <rect width="30" height="20" fill="#012169" />
      <path d="M0 0 30 20M30 0 0 20" stroke="#fff" strokeWidth="4" />
      <path d="M0 0 30 20M30 0 0 20" stroke="#C8102E" strokeWidth="1.6" />
      <path d="M15 0v20M0 10h30" stroke="#fff" strokeWidth="6" />
      <path d="M15 0v20M0 10h30" stroke="#C8102E" strokeWidth="3.4" />
    </>
  ),
  JP: (
    <>
      <rect width="30" height="20" fill="#fff" />
      <circle cx="15" cy="10" r="5.6" fill="#BC002D" />
    </>
  ),
  TR: (
    <>
      <rect width="30" height="20" fill="#E30A17" />
      <circle cx="11.5" cy="10" r="5" fill="#fff" />
      <circle cx="12.8" cy="10" r="4" fill="#E30A17" />
      <path d="m18.4 10 3.6-1.2-2.2 3.1V8.1l2.2 3.1Z" fill="#fff" />
    </>
  ),
  FR: (
    <>
      <rect width="10" height="20" fill="#002395" />
      <rect x="10" width="10" height="20" fill="#fff" />
      <rect x="20" width="10" height="20" fill="#ED2939" />
    </>
  ),
  HK: (
    <>
      <rect width="30" height="20" fill="#DE2910" />
      {[0, 72, 144, 216, 288].map(a => (
        <ellipse key={a} cx="15" cy="6.6" rx="1.7" ry="3.2" fill="#fff" transform={`rotate(${a} 15 10)`} />
      ))}
      <circle cx="15" cy="10" r=".8" fill="#DE2910" />
    </>
  ),
  IN: (
    <>
      <rect width="30" height="6.67" fill="#FF9933" />
      <rect y="6.67" width="30" height="6.67" fill="#fff" />
      <rect y="13.33" width="30" height="6.67" fill="#138808" />
      <circle cx="15" cy="10" r="2.5" fill="none" stroke="#000080" strokeWidth=".6" />
      <circle cx="15" cy="10" r=".55" fill="#000080" />
    </>
  ),
  CA: (
    <>
      <rect width="30" height="20" fill="#fff" />
      <rect width="7.5" height="20" fill="#D52B1E" />
      <rect x="22.5" width="7.5" height="20" fill="#D52B1E" />
      <path d="M15 4.2l1 2 1.6-.6-.5 3.1 1.9-1.4.5 1.2 1.6-.3-.8 2 .8.5-3.6 2.4.4 1.3-2.4-.4V16h-1v-2l-2.4.4.4-1.3-3.6-2.4.8-.5-.8-2 1.6.3.5-1.2 1.9 1.4-.5-3.1 1.6.6Z" fill="#D52B1E" />
    </>
  ),
  KR: (
    <>
      <rect width="30" height="20" fill="#fff" />
      <path d="M11.6 7.7a4 4 0 0 1 6.8 4.6 2 2 0 0 0-3.4-2.3 2 2 0 0 1-3.4-2.3Z" fill="#CD2E3A" />
      <path d="M11.6 7.7a2 2 0 0 0 3.4 2.3 2 2 0 0 1 3.4 2.3 4 4 0 0 1-6.8-4.6Z" fill="#0047A0" />
      <g stroke="#111" strokeWidth=".9">
        <path d="M5.6 4.6l2.2-3.1M6.4 5.2l2.2-3.1M7.2 5.8l2.2-3.1" />
        <path d="M20.6 14.2l2.2 3.1M21.4 13.6l2.2 3.1M22.2 13l2.2 3.1" />
        <path d="M20.6 5.8l2.2-3.1M21.4 6.4l2.2-3.1M22.2 7l2.2-3.1" />
        <path d="M5.6 15.4l2.2 3.1M6.4 14.8l2.2 3.1M7.2 14.2l2.2 3.1" />
      </g>
    </>
  ),
  AU: (
    <>
      <rect width="30" height="20" fill="#012169" />
      <g>
        <path d="M0 0 15 10M15 0 0 10" stroke="#fff" strokeWidth="2" />
        <path d="M0 0 15 10M15 0 0 10" stroke="#C8102E" strokeWidth=".8" />
        <path d="M7.5 0v10M0 5h15" stroke="#fff" strokeWidth="3" />
        <path d="M7.5 0v10M0 5h15" stroke="#C8102E" strokeWidth="1.7" />
      </g>
      {[[7.5, 15, 1.5], [22.5, 4, .9], [19.5, 9, .9], [25.5, 8.5, .9], [22.5, 16, .9], [24, 12, .55]].map(([x, y, r], i) => (
        <circle key={i} cx={x} cy={y} r={r} fill="#fff" />
      ))}
    </>
  ),
};

const BY_MARKET = {
  brasil: "BR", eua: "US", alemanha: "DE", inglaterra: "GB", japao: "JP", turquia: "TR",
  franca: "FR", hongkong: "HK", india: "IN", canada: "CA", coreia: "KR", australia: "AU",
};

// Converte o emoji de bandeira (letras regionais) em código: 🇧🇷 -> "BR"
const fromEmoji = (s) => {
  const cps = [...(s || "")].map(c => c.codePointAt(0)).filter(cp => cp >= 0x1f1e6 && cp <= 0x1f1ff);
  return cps.length === 2 ? String.fromCharCode(...cps.map(cp => cp - 0x1f1e6 + 65)) : null;
};

export default function Flag({ market, code, emoji, size = 22, title }) {
  const c = code || BY_MARKET[market] || fromEmoji(emoji);
  const art = FLAGS[c];
  const h = Math.round((size * 2) / 3);
  if (!art) {
    return <span className="flag-fallback" style={{ width: size, height: h }} aria-hidden>{c || "—"}</span>;
  }
  return (
    <svg className="flag-svg" width={size} height={h} viewBox="0 0 30 20" role={title ? "img" : undefined}
      aria-label={title} aria-hidden={title ? undefined : true}>
      <clipPath id={`fc-${c}`}><rect width="30" height="20" rx="2" /></clipPath>
      <g clipPath={`url(#fc-${c})`}>{art}</g>
      <rect width="30" height="20" rx="2" fill="none" stroke="rgba(255,255,255,.18)" strokeWidth=".8" />
    </svg>
  );
}
