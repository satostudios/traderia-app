import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import Dashboard from '../Dashboard';

const mockDashboardData = {
  market_data: {
    sp500: { name: 'S&P 500', indices: {} },
    nasdaq: { name: 'Nasdaq', indices: {} },
    dow: { name: 'Dow Jones', indices: {} },
    dax: { name: 'DAX', indices: {} },
    ftse: { name: 'FTSE 100', indices: {} },
    ibov: { name: 'IBOV', indices: {} },
  },
  volatility: {},
  ai_analysis: {
    consensus: {
      sentimento_geral: 'otimista',
      resumo_executivo: 'Mercado em alta',
      score_confianca: 85,
      ia_agreement_pct: 75,
    },
  },
  pipeline_id: 'test-pipeline',
  generated_at: '2026-11-27T10:19:00Z',
  is_outdated: false,
};

vi.mock('@tanstack/react-query', async () => {
  const actual = await vi.importActual('@tanstack/react-query');
  return {
    ...actual,
    useQuery: vi.fn(),
    useQueryClient: vi.fn(() => ({
      invalidateQueries: vi.fn(),
    })),
  };
});

vi.mock('../../api/client', () => ({
  apiClient: {
    get: vi.fn(),
  },
}));

vi.mock('framer-motion', async () => {
  const React = await vi.importActual('react');
  // remove as props de animação e renderiza a tag pura
  const strip = ({ initial, animate, exit, transition, whileHover, whileTap, layoutId, ...rest }) => rest;
  const motion = new Proxy({}, {
    get: (_, tag) => ({ children, ...props }) => React.createElement(tag, strip(props), children),
  });
  return { motion, AnimatePresence: ({ children }) => children, MotionConfig: ({ children }) => children };
});

vi.mock('../MarketCard', async () => {
  const actual = await vi.importActual('../MarketCard');
  return {
    ...actual,
    default: ({ market }) => <div data-testid={`market-card-${market.name}`}>{market.name}</div>,
  };
});

const createWrapper = () => {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  });
  return ({ children }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
};

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../../api/client';

describe('Dashboard', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('should render loading state', () => {
    useQuery.mockReturnValue({
      data: undefined,
      isLoading: true,
      isError: false,
      error: null,
      refetch: vi.fn(),
      isFetching: false,
    });

    render(<Dashboard />, { wrapper: createWrapper() });

    expect(screen.getByText('Sincronizando com mercados globais...')).toBeInTheDocument();
  });

  it('should render error state', () => {
    useQuery.mockReturnValue({
      data: undefined,
      isLoading: false,
      isError: true,
      error: { message: 'Erro de conexão' },
      refetch: vi.fn(),
      isFetching: false,
    });

    render(<Dashboard />, { wrapper: createWrapper() });

    expect(screen.getByText('Sem conexão com o backend')).toBeInTheDocument();
    expect(screen.getByText('Erro de conexão')).toBeInTheDocument();
  });

  it('avisa quando a análise mais recente é simulada (banco reserva)', () => {
    useQuery.mockReturnValue({
      data: { ...mockDashboardData, mlops: { synthetic_backfill: { enabled: true }, reserva: { tag: 'reserva_v1' } } },
      isLoading: false, isError: false, error: null, refetch: vi.fn(), isFetching: false,
    });
    render(<Dashboard />, { wrapper: createWrapper() });
    expect(screen.getByText('Análise simulada:')).toBeInTheDocument();
  });

  it('não mostra o aviso de simulação numa análise real', () => {
    useQuery.mockReturnValue({
      data: mockDashboardData, isLoading: false, isError: false, error: null, refetch: vi.fn(), isFetching: false,
    });
    render(<Dashboard />, { wrapper: createWrapper() });
    expect(screen.queryByText('Análise simulada:')).not.toBeInTheDocument();
  });

  it('should render dashboard data correctly', () => {
    useQuery.mockReturnValue({
      data: mockDashboardData,
      isLoading: false,
      isError: false,
      error: null,
      refetch: vi.fn(),
      isFetching: false,
    });

    render(<Dashboard />, { wrapper: createWrapper() });

    expect(screen.getByText('Consenso Multi-IA')).toBeInTheDocument();
    expect(screen.getByText('Otimista')).toBeInTheDocument();
    expect(screen.getByText(/Mercado em alta/)).toBeInTheDocument();
  });

  it('aba Mercados lista cada mercado no comparativo', () => {
    useQuery.mockReturnValue({
      data: {
        ...mockDashboardData,
        market_data: { brasil: { market_key: 'brasil', name: 'Brasil', indices: { ibovespa: { current: 1, change_pct: 0.5 } } } },
        volatility: { brasil: { volatility: { annual_pct: 27.7, fear_score: 69.2, risk_level: 'alto' }, returns: { weekly: 7.2, monthly: -4.4 } } },
      },
      isLoading: false,
      isError: false,
      error: null,
      refetch: vi.fn(),
      isFetching: false,
    });

    render(<Dashboard view="mercados" />, { wrapper: createWrapper() });

    const row = screen.getByRole('row', { name: /Brasil/ });
    expect(row).toHaveTextContent('+7,2%');
    expect(row).toHaveTextContent('-4,4%');
    expect(row).toHaveTextContent('27.7%');
    expect(row).toHaveTextContent('69');
  });

  it('não mostra o aviso de última análise válida (a data fica na barra superior)', () => {
    const outdatedData = { ...mockDashboardData, is_outdated: true };
    
    useQuery.mockReturnValue({
      data: outdatedData,
      isLoading: false,
      isError: false,
      error: null,
      refetch: vi.fn(),
      isFetching: false,
    });

    render(<Dashboard />, { wrapper: createWrapper() });

    expect(screen.queryByText('Exibindo última análise válida.')).not.toBeInTheDocument();
  });
});
