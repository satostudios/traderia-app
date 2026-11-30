// Números do período, calculados a partir dos mesmos pregões do gráfico.
export function periodStats(bars) {
  const c = bars.map(b => b.c);
  const n = c.length;
  const ret = c.map((v, i) => (i && c[i - 1] ? (v / c[i - 1] - 1) * 100 : null));
  let peak = -Infinity;
  const dd = c.map(v => { peak = Math.max(peak, v); return (v / peak - 1) * 100; });
  const vol = c.map((_, i) => {
    if (i < 20) return null;
    const w = ret.slice(i - 19, i + 1);
    const m = w.reduce((a, b) => a + b, 0) / w.length;
    const sd = Math.sqrt(w.reduce((a, b) => a + (b - m) ** 2, 0) / (w.length - 1));
    return sd * Math.sqrt(252);
  });
  const valid = ret.filter(v => v != null);
  const best = valid.length ? Math.max(...valid) : null;
  const worst = valid.length ? Math.min(...valid) : null;
  return {
    ret, dd, vol,
    total: n > 1 ? (c[n - 1] / c[0] - 1) * 100 : null,
    maxDD: dd.length ? Math.min(...dd) : null,
    best, worst,
    bestDay: best != null ? bars[ret.indexOf(best)]?.d : null,
    worstDay: worst != null ? bars[ret.indexOf(worst)]?.d : null,
    upShare: valid.length ? (valid.filter(v => v > 0).length / valid.length) * 100 : null,
    volNow: vol[n - 1],
  };
}
