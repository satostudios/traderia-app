import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import HistoryModal from '../HistoryModal';

const mockHistoryData = {
  history: [
    {
      date: '2026-11-27T10:19:00Z',
      pipeline_id: '20261127-101904-FRI',
      summary: {
        sentiment: 'otimista',
        score: 85.3,
      },
    },
    {
      date: '2026-11-26T10:19:00Z',
      pipeline_id: '20261126-101904-THU',
      summary: {
        sentiment: 'neutro',
        score: 55.0,
      },
    },
  ],
  count: 2,
};

const mockReportData = {
  market_data: {},
  volatility: {},
  ai_analysis: { consensus: {} },
  pipeline_id: '20261127-101904-FRI',
  generated_at: '2026-11-27T10:19:00Z',
};

vi.mock('@tanstack/react-query', async () => {
  const actual = await vi.importActual('@tanstack/react-query');
  return {
    ...actual,
    useQuery: vi.fn(),
  };
});

vi.mock('../../api/client', () => ({
  apiClient: {
    get: vi.fn(),
  },
}));

vi.mock('framer-motion', () => ({
  motion: {
    div: ({ children, ...props }) => <div {...props}>{children}</div>,
  },
}));

import { useQuery } from '@tanstack/react-query';
import { apiClient } from '../../api/client';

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

describe('HistoryModal', () => {
  const mockOnClose = vi.fn();
  const mockOnSelectDate = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('should render loading state', () => {
    useQuery.mockReturnValue({
      data: undefined,
      isLoading: true,
      isError: false,
    });

    render(
      <HistoryModal onClose={mockOnClose} onSelectDate={mockOnSelectDate} />,
      { wrapper: createWrapper() }
    );

    expect(screen.getByText('Carregando histórico...')).toBeInTheDocument();
  });

  it('should render error state', () => {
    useQuery.mockReturnValue({
      data: undefined,
      isLoading: false,
      isError: true,
    });

    render(
      <HistoryModal onClose={mockOnClose} onSelectDate={mockOnSelectDate} />,
      { wrapper: createWrapper() }
    );

    expect(screen.getByText('Erro ao carregar histórico')).toBeInTheDocument();
  });

  it('should render empty state when no data', () => {
    useQuery.mockReturnValue({
      data: { history: [], count: 0 },
      isLoading: false,
      isError: false,
    });

    render(
      <HistoryModal onClose={mockOnClose} onSelectDate={mockOnSelectDate} />,
      { wrapper: createWrapper() }
    );

    expect(screen.getByText('Nenhuma análise salva em 3 meses.')).toBeInTheDocument();
  });

  it('should render historical data correctly', () => {
    useQuery.mockReturnValue({
      data: mockHistoryData,
      isLoading: false,
      isError: false,
    });

    render(
      <HistoryModal onClose={mockOnClose} onSelectDate={mockOnSelectDate} />,
      { wrapper: createWrapper() }
    );

    expect(screen.getByText('2 dias com análise em 3 meses')).toBeInTheDocument();
    expect(screen.getByText('Otimista')).toBeInTheDocument();
    expect(screen.getByText('Neutro')).toBeInTheDocument();
    expect(screen.getByText('(85.3%)')).toBeInTheDocument();
  });

  it('should call onClose when close button is clicked', () => {
    useQuery.mockReturnValue({
      data: mockHistoryData,
      isLoading: false,
      isError: false,
    });

    render(
      <HistoryModal onClose={mockOnClose} onSelectDate={mockOnSelectDate} />,
      { wrapper: createWrapper() }
    );

    const closeButtons = screen.getAllByRole('button');
    const closeButton = closeButtons.find(btn => 
      btn.querySelector('.lucide-x') || btn.innerHTML.includes('lucide-x')
    ) || closeButtons[0];
    
    fireEvent.click(closeButton);

    expect(mockOnClose).toHaveBeenCalledTimes(1);
  });

  it('should call onSelectDate when a date is selected', async () => {
    useQuery.mockReturnValue({
      data: mockHistoryData,
      isLoading: false,
      isError: false,
    });

    apiClient.get.mockResolvedValue(mockReportData);

    render(
      <HistoryModal onClose={mockOnClose} onSelectDate={mockOnSelectDate} />,
      { wrapper: createWrapper() }
    );

    const dateButton = screen.getByText('Otimista').closest('button');
    fireEvent.click(dateButton);

    await waitFor(() => {
      expect(apiClient.get).toHaveBeenCalledWith('/history/report/date/2026-11-27');
    });

    await waitFor(() => {
      expect(mockOnSelectDate).toHaveBeenCalledWith(
        mockReportData,
        expect.stringContaining('27/11/2026')
      );
    });
  });

  it('should show error when API call fails', async () => {
    useQuery.mockReturnValue({
      data: mockHistoryData,
      isLoading: false,
      isError: false,
    });

    apiClient.get.mockRejectedValue(new Error('Erro ao carregar relatório'));

    render(
      <HistoryModal onClose={mockOnClose} onSelectDate={mockOnSelectDate} />,
      { wrapper: createWrapper() }
    );

    const dateButton = screen.getByText('Otimista').closest('button');
    fireEvent.click(dateButton);

    await waitFor(() => {
      expect(screen.getByText('Erro ao carregar relatório')).toBeInTheDocument();
    });
  });
  it('marca os dias simulados do banco reserva', () => {
    useQuery.mockReturnValue({
      data: { history: [
        { ...mockHistoryData.history[0], origem: 'real', reserva: true },
        { ...mockHistoryData.history[1], origem: 'simulado', reserva: true },
      ], count: 2 },
      isLoading: false,
      isError: false,
    });

    render(
      <HistoryModal onClose={mockOnClose} onSelectDate={mockOnSelectDate} />,
      { wrapper: createWrapper() }
    );

    expect(screen.getAllByText('Simulado')).toHaveLength(1);
    expect(screen.getByText(/1 simulados/)).toBeInTheDocument();
    expect(screen.getByText(/Inclui dias do banco reserva/)).toBeInTheDocument();
  });

  it('troca o período consultado', () => {
    useQuery.mockReturnValue({ data: mockHistoryData, isLoading: false, isError: false });

    render(
      <HistoryModal onClose={mockOnClose} onSelectDate={mockOnSelectDate} />,
      { wrapper: createWrapper() }
    );

    expect(useQuery.mock.lastCall[0].queryKey).toEqual(['history', 90]);
    fireEvent.click(screen.getByRole('button', { name: '1 ano' }));
    expect(useQuery.mock.lastCall[0].queryKey).toEqual(['history', 365]);
    expect(screen.getByRole('button', { name: '1 ano' })).toHaveAttribute('aria-pressed', 'true');
  });
});
