// Indicadores calculados no navegador a partir dos fechamentos.
// Devolvem arrays do mesmo tamanho da entrada, com null onde ainda não há dados.

export function sma(values, n) {
  const out = new Array(values.length).fill(null);
  let sum = 0;
  for (let i = 0; i < values.length; i++) {
    sum += values[i];
    if (i >= n) sum -= values[i - n];
    if (i >= n - 1) out[i] = sum / n;
  }
  return out;
}

export function ema(values, n) {
  const out = new Array(values.length).fill(null);
  const k = 2 / (n + 1);
  let prev = null;
  for (let i = 0; i < values.length; i++) {
    const v = values[i];
    if (v == null) continue;
    if (prev == null) {
      // semente: média simples dos n primeiros valores válidos
      const start = values.findIndex(x => x != null);
      if (i - start + 1 < n) continue;
      prev = values.slice(i - n + 1, i + 1).reduce((a, b) => a + b, 0) / n;
    } else {
      prev = v * k + prev * (1 - k);
    }
    out[i] = prev;
  }
  return out;
}

// MACD clássico 12/26/9: DIF = EMA12 − EMA26, DEM = EMA9 do DIF, histograma = DIF − DEM
export function macd(closes, fast = 12, slow = 26, signal = 9) {
  const ef = ema(closes, fast);
  const es = ema(closes, slow);
  const dif = closes.map((_, i) => (ef[i] != null && es[i] != null ? ef[i] - es[i] : null));
  const dem = ema(dif, signal);
  const hist = dif.map((v, i) => (v != null && dem[i] != null ? v - dem[i] : null));
  return { dif, dem, hist, enough: dem.some(v => v != null) };
}

// Normaliza o histórico: aceita o formato novo do gráfico ({d,o,h,l,c,v})
// e o antigo do relatório ({Open,High,Low,Close,Volume}, sem datas).
export function toBars(index) {
  if (!index) return [];
  if (Array.isArray(index.chart) && index.chart.length) return index.chart;
  return (index.history || [])
    .filter(h => h && typeof h === "object")
    .map(h => ({ d: null, o: h.Open, h: h.High, l: h.Low, c: h.Close, v: h.Volume ?? 0 }));
}
