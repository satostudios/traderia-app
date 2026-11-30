import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import BacktestModal from '../BacktestModal';
import { apiClient } from '../../api/client';

vi.mock('../../api/client', () => ({
  apiClient: {
    get: vi.fn(),
  },
}));

const mockResult = {
  summary: { total: 0, wins: 0, losses: 0, win_rate: 0, avg_return: 0 },
  by_market: {},
  computed_at: '2026-11-27T12:00:00+00:00',
};

describe('BacktestModal', () => {
  beforeEach(() => {
    apiClient.get.mockReset();
    apiClient.get.mockResolvedValue(mockResult);
  });

  it('carrega 30d/85 no mount', async () => {
    render(<BacktestModal onClose={vi.fn()} />);

    await waitFor(() => {
      expect(apiClient.get).toHaveBeenCalledWith('/backtest?days=30&min_score=85');
    });
    expect(apiClient.get).toHaveBeenCalledTimes(1);
  });

  it('não repete a requisição ao clicar no mesmo filtro', async () => {
    render(<BacktestModal onClose={vi.fn()} />);
    await waitFor(() => expect(apiClient.get).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByRole('button', { name: '30 dias' }));
    fireEvent.click(screen.getByRole('button', { name: '85%' }));

    expect(apiClient.get).toHaveBeenCalledTimes(1);
  });

  it('busca cada combinação uma vez e reusa o cache', async () => {
    render(<BacktestModal onClose={vi.fn()} />);
    await waitFor(() => expect(apiClient.get).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByRole('button', { name: '90 dias' }));
    await waitFor(() => {
      expect(apiClient.get).toHaveBeenCalledWith('/backtest?days=90&min_score=85');
    });

    fireEvent.click(screen.getByRole('button', { name: '30 dias' }));
    expect(apiClient.get).toHaveBeenCalledTimes(2);
  });

  it('oferece filtros de confiança a partir de 50%', async () => {
    render(<BacktestModal onClose={vi.fn()} />);
    await waitFor(() => expect(apiClient.get).toHaveBeenCalledTimes(1));

    for (const score of [50, 60, 70, 75, 85, 90]) {
      expect(screen.getByRole('button', { name: `${score}%` })).toBeInTheDocument();
    }
    expect(screen.getByText('Confiança IA mín.')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '50%' }));
    await waitFor(() => {
      expect(apiClient.get).toHaveBeenCalledWith('/backtest?days=30&min_score=50');
    });
  });

  it('explica vazio em termos de confiança da IA', async () => {
    render(<BacktestModal onClose={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getByText(/atingiu confiança ≥ 85%/)).toBeInTheDocument();
    });
  });
});
