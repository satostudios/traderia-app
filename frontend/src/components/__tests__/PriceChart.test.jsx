import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/react';
import PriceChart from '../PriceChart';

// O mini gráfico é um SVG próprio: linha + área com degradê nas pontas
// e uma micro cruz no último pregão.
describe('PriceChart', () => {
  it('should render null if history is empty', () => {
    const { container } = render(<PriceChart history={[]} />);
    expect(container.firstChild).toBeNull();
  });

  it('should render the line and the cross with numeric history', () => {
    const { container } = render(<PriceChart history={[100, 110, 105, 120]} />);
    expect(container.querySelector('.spark-line')).toBeInTheDocument();
    expect(container.querySelectorAll('.spark-cross line')).toHaveLength(2);
    expect(container.querySelector('mask')).toBeInTheDocument();
  });

  it('should render correctly with object-based history (OHLCV)', () => {
    const history = [
      { Close: 100, High: 105, Low: 95, Open: 98 },
      { Close: 110, High: 115, Low: 108, Open: 100 },
      { Close: 105, High: 112, Low: 104, Open: 110 },
      { Close: 120, High: 125, Low: 118, Open: 105 },
    ];
    const { container } = render(<PriceChart history={history} />);
    const d = container.querySelector('.spark-line').getAttribute('d');
    expect(d.split('L')).toHaveLength(4);
  });
});
