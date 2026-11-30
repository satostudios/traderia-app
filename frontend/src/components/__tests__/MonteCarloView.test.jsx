import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';

vi.mock('@tanstack/react-query', async () => {
  const actual = await vi.importActual('@tanstack/react-query');
  return {
    ...actual,
    useQuery: vi.fn(),
    useQueryClient: vi.fn(() => ({ invalidateQueries: vi.fn() })),
    useMutation: vi.fn(() => ({ mutate: vi.fn(), isPending: false, error: null })),
  };
});
vi.mock('../../api/client', () => ({ apiClient: { get: vi.fn(), post: vi.fn() } }));
vi.mock('../carteiras/MultiLine', () => ({
  default: ({ series }) => <div data-testid="mc-multiline">{series.map(s => s.name).join(' | ')}</div>,
}));

import { useQuery } from '@tanstack/react-query';
import MonteCarloView from '../carteiras/MonteCarloView';
import CarteirasView from '../carteiras/CarteirasView';

const portfolios = [{ id: 1, nome: 'Carteira A', modo: 'registro' }];
const linhas = ['p10', 'p25', 'p50', 'p75', 'p90'].map(id => ({
  id, nome: `Percentil ${id}`, points: [{ data: '2026-12-31', valor: '1100.00' }],
}));
const projection = {
  estado: 'ok',
  carteira: { id: 1, nome: 'Carteira A', modo: 'registro' },
  linhas,
  estatisticas: {
    final_p10: '900.00', final_p25: '980.00', final_p50: '1100.00', final_p75: '1250.00',
    final_p90: '1400.00', total_aportado: '2200.00', probabilidade_meta: '0.62',
  },
  parametros: {
    modo: 'personalizado', metodo: 'lognormal (movimento browniano geométrico)', anos: 1,
    simulacoes: 100, semente: 7, capital: '1000.00', aporte_mensal: '100.00',
    retorno_anual_pct: '10', volatilidade_anual_pct: '20', meta: '2000.00',
  },
  periodo_historico: { inicio: null, fim: null, n_retornos: 0 },
  avisos: ['Simulação hipotética educacional: não é produto, contrato, previsão ou recomendação de investimento.'],
  fontes: [],
};

describe('Monte Carlo nas carteiras', () => {
  let capture;

  beforeEach(() => {
    vi.clearAllMocks();
    useQuery.mockImplementation((options) => {
      capture = options;
      if (options.queryKey?.[0] === 'carteiras') {
        return { data: portfolios, isLoading: false, error: null, refetch: vi.fn() };
      }
      if (options.queryKey?.[0] === 'resumo') {
        return { data: null, isLoading: false, error: null, refetch: vi.fn() };
      }
      return { data: projection, isLoading: false, isFetching: false, error: null, refetch: vi.fn() };
    });
  });

  it('permite definir parâmetros e mostra as faixas no gráfico', async () => {
    const endpoint = vi.fn(async () => projection);
    render(<MonteCarloView portfolios={portfolios} endpoint={endpoint} queryPrefix="mc-test" />);

    fireEvent.click(screen.getByRole('button', { name: 'Personalizados' }));
    fireEvent.change(screen.getByLabelText('Retorno anual esperado (%)'), { target: { value: '10' } });
    fireEvent.change(screen.getByLabelText('Volatilidade anual (%)'), { target: { value: '20' } });
    fireEvent.change(screen.getByLabelText('Meta final (opcional)'), { target: { value: '2000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Projetar cenários' }));

    await waitFor(() => expect(capture.queryKey[2]).toMatchObject({
      modo: 'personalizado', retorno_anual_pct: '10', volatilidade_anual_pct: '20', meta: '2000',
    }));
    await capture.queryFn();
    expect(endpoint).toHaveBeenCalledWith(1, expect.objectContaining({
      modo: 'personalizado', retorno_anual_pct: '10', volatilidade_anual_pct: '20',
    }));
    expect(screen.getByTestId('mc-multiline').textContent).toContain('Percentil p10');
    expect(screen.getByText(/não é produto, contrato, previsão/)).toBeTruthy();
    expect(screen.getByText(/Chance de atingir a meta/)).toBeTruthy();
    expect(screen.getByText(/62,0%/)).toBeTruthy();
  });

  it('abre a aba Monte Carlo dentro de Carteiras', () => {
    render(<CarteirasView />);
    fireEvent.click(screen.getByRole('tab', { name: 'Monte Carlo' }));
    expect(screen.getByRole('combobox', { name: 'Carteira para simular' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Tradicionais (histórico)' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Personalizados' })).toBeInTheDocument();
  });
});
