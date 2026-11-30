import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import AdminView from '../AdminView';

vi.mock('@tanstack/react-query', async () => {
  const actual = await vi.importActual('@tanstack/react-query');
  return {
    ...actual,
    useQuery: vi.fn(),
    useQueryClient: vi.fn(() => ({ invalidateQueries: vi.fn() })),
    useMutation: vi.fn(),
  };
});

vi.mock('../../api/client', () => ({ apiClient: { get: vi.fn(), post: vi.fn() } }));

vi.mock('../carteiras/MultiLine', () => ({
  default: ({ series }) => <div data-testid="multiline">{series.map(s => s.name).join(' | ')}</div>,
}));

import { useMutation, useQuery } from '@tanstack/react-query';

const portfolios = {
  as_of: '2026-11-30',
  carteiras: [{
    portfolio_id: 1, owner: 'pessoa', nome: 'Carteira A', modo: 'simulada', estado: 'ok',
    patrimonio: '120', investido_liquido: '100', lucro_valor: '20', lucro_pct: '20',
    benchmark: { nome: 'Ibovespa', pais: 'Brasil', retorno_pct: '10', alpha_pct: '10' }, avisos: [],
  }],
};

const comparison = {
  estado: 'ok',
  linhas: [{ id: 'c1', nome: 'Carteira A', base100: [{ data: '2026-11-09', valor: '100' }, { data: '2026-11-10', valor: '101' }] }],
  referencias: [{ id: 'ibovespa', nome: 'Ibovespa', base100: [{ data: '2026-11-09', valor: '100' }, { data: '2026-11-10', valor: '100.5' }] }],
};

const monteCarlo = {
  estado: 'ok',
  carteira: { id: 1, nome: 'Carteira A', modo: 'simulada' },
  linhas: ['p10', 'p25', 'p50', 'p75', 'p90'].map(id => ({
    id, nome: `Percentil ${id}`, points: [{ data: '2026-12-31', valor: '1100.00' }],
  })),
  estatisticas: {
    final_p10: '900.00', final_p25: '980.00', final_p50: '1100.00', final_p75: '1250.00',
    final_p90: '1400.00', total_aportado: '1000.00', probabilidade_meta: null,
  },
  parametros: {
    modo: 'padrao', metodo: 'bootstrap de blocos de 21 dias úteis', anos: 1, simulacoes: 100,
    semente: 7, capital: '1000.00', aporte_mensal: '0.00',
    retorno_anual_pct: '5', volatilidade_anual_pct: '12', meta: null,
  },
  periodo_historico: { inicio: '2026-11-05', fim: '2026-11-27', n_retornos: 200 },
  avisos: ['Simulação hipotética educacional.'],
};

const mutate = vi.fn();

describe('AdminView — gráfico e assessor IA', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useQuery.mockImplementation(({ queryKey }) => {
      if (queryKey[0] === 'admin-users') return { data: [], isLoading: false, error: null };
      if (queryKey[0] === 'admin-portfolios') return { data: portfolios, isLoading: false, error: null };
      if (queryKey[0] === 'montecarlo-admin') return { data: monteCarlo, isLoading: false, isFetching: false, error: null, refetch: vi.fn() };
      return { data: comparison, isLoading: false, error: null, refetch: vi.fn() };
    });
    useMutation.mockReturnValue({ mutate, isPending: false, data: null, error: null, isError: false });
  });

  it('mostra a carteira e o índice no gráfico da aba Carteiras', async () => {
    render(<AdminView />);
    fireEvent.click(screen.getByRole('tab', { name: 'Carteiras' }));
    await waitFor(() => expect(screen.getByText('Evolução da carteira vs. índice')).toBeTruthy());
    expect(screen.getByTestId('multiline').textContent).toContain('Carteira A');
    expect(screen.getByTestId('multiline').textContent).toContain('Ibovespa');
    expect(useQuery).toHaveBeenCalledWith(expect.objectContaining({
      queryKey: ['admin-comparacao', 1, '1A'],
    }));
  });

  it('mostra a aba de Monte Carlo com as faixas da carteira do usuário', async () => {
    render(<AdminView />);
    fireEvent.click(screen.getByRole('tab', { name: 'Monte Carlo' }));
    await waitFor(() => expect(screen.getByText(/Patrimônio projetado/)).toBeTruthy());
    expect(screen.getByTestId('multiline').textContent).toContain('Percentil p10');
    expect(useQuery).toHaveBeenCalledWith(expect.objectContaining({
      queryKey: expect.arrayContaining(['montecarlo-admin', 1]),
    }));
  });

  it('envia perfil e mensagem ao chatbot e mantém o disclaimer', async () => {
    render(<AdminView />);
    fireEvent.click(screen.getByRole('tab', { name: 'Assessor IA' }));
    fireEvent.change(screen.getByLabelText('Perfil do investidor'), { target: { value: 'arrojado' } });
    fireEvent.change(screen.getByLabelText('Pergunta sobre investimentos'), {
      target: { value: 'Como diversificar minha carteira?' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Pedir sugestão' }));

    await waitFor(() => expect(mutate).toHaveBeenCalledTimes(1));
    expect(mutate.mock.calls[0][0]).toMatchObject({
      portfolio_id: 1, perfil: 'arrojado', mensagem: 'Como diversificar minha carteira?',
    });
    expect(screen.getByText(/Não é recomendação personalizada/)).toBeTruthy();
  });
});
