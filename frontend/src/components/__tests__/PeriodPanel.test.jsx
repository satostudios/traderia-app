import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/react';
import PeriodPanel from '../charts/PeriodPanel';
import { periodStats } from '../charts/periodStats';

const mk = (closes) => closes.map((c, i) => ({ d: `2026-12-${String(i + 1).padStart(2, '0')}`, o: c, h: c, l: c, c, v: 0 }));

describe('periodStats', () => {
  it('calcula retorno, maior queda desde o topo e melhor/pior dia', () => {
    const s = periodStats(mk([100, 120, 90, 110]));
    expect(s.total).toBeCloseTo(10);
    expect(s.maxDD).toBeCloseTo(-25);       // 120 -> 90
    expect(s.best).toBeCloseTo(22.22, 1);   // 90 -> 110
    expect(s.bestDay).toBe('2026-12-04');
    expect(s.worst).toBeCloseTo(-25);
    expect(s.worstDay).toBe('2026-12-03');
    expect(s.upShare).toBeCloseTo(66.67, 1);
    expect(s.volNow).toBeNull();            // menos de 20 pregões
  });
});

describe('PeriodPanel', () => {
  it('mostra os números e os quatro mini gráficos', () => {
    const bars = mk(Array.from({ length: 30 }, (_, i) => 100 + i));
    const { getByText, container } = render(
      <PeriodPanel bars={bars} label="Ibovespa" compare={{ label: 'S&P 500', bars }} />
    );
    expect(getByText('Análise do período')).toBeInTheDocument();
    expect(container.querySelectorAll('.mini')).toHaveLength(4);
    expect(getByText('+29,00%')).toBeInTheDocument();
  });

  it('não aparece com poucos pregões', () => {
    const { container } = render(<PeriodPanel bars={mk([1, 2])} label="X" />);
    expect(container.firstChild).toBeNull();
  });
});
