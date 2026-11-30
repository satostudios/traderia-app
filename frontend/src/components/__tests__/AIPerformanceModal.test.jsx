import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import AIPerformanceModal from '../AIPerformanceModal';

const mockPerformanceData = {
  days: 30,
  providers: [
    { provider: "claude", total_calls: 30, successful: 28, success_pct: 93.3, avg_score: 82.5, total_tokens: 150000, total_cost_usd: 0.45 },
    { provider: "groq", total_calls: 30, successful: 22, success_pct: 73.3, avg_score: 71.2, total_tokens: 95000, total_cost_usd: 0.0 },
  ],
  count: 2,
};

const mockProviderHistory = {
  provider: "claude",
  history: [
    { report_date: "2026-11-25", model: "claude-sonnet-4", success: true, sentimento_geral: "otimista", score_confianca: 85, prompt_tokens: 1800, completion_tokens: 650, cost_usd: 0.012, latency_ms: 2500 },
  ],
  count: 1,
};

vi.mock('../../api/client', () => ({
  apiClient: { get: vi.fn() },
}));

vi.mock('framer-motion', () => ({
  motion: {
    div: ({ children, ...props }) => <div {...props}>{children}</div>,
    button: ({ children, ...props }) => <button {...props}>{children}</button>,
  },
}));

vi.mock('recharts', () => ({
  ResponsiveContainer: ({ children }) => <div>{children}</div>,
  BarChart: ({ children }) => <div>{children}</div>,
  Bar: () => null,
  XAxis: () => null,
  YAxis: () => null,
  Tooltip: () => null,
  Cell: () => null,
  LineChart: ({ children }) => <div>{children}</div>,
  Line: () => null,
  CartesianGrid: () => null,
}));

import { apiClient } from '../../api/client';

beforeEach(() => {
  vi.clearAllMocks();
  apiClient.get.mockResolvedValue(mockPerformanceData);
});

function renderModal(onClose = vi.fn()) {
  return render(<AIPerformanceModal onClose={onClose} />);
}

describe('AIPerformanceModal', () => {
  it('shows loading state initially', () => {
    renderModal();
    expect(screen.getByText('Carregando performance...')).toBeTruthy();
  });

  it('renders performance data after loading', async () => {
    renderModal();
    await waitFor(() => {
      expect(screen.getAllByText('claude').length).toBeGreaterThanOrEqual(1);
    });
    expect(screen.getByText('groq')).toBeTruthy();
  });

  it('calls apiClient with correct endpoint', async () => {
    renderModal();
    await waitFor(() => {
      expect(apiClient.get).toHaveBeenCalledWith('/ai-performance?days=30');
    });
  });

  it('calls onClose when X button clicked', async () => {
    const onClose = vi.fn();
    renderModal(onClose);
    await waitFor(() => {
      expect(screen.getAllByText('claude').length).toBeGreaterThanOrEqual(1);
    });
    const closeBtn = screen.getByRole('button', { name: '' });
    fireEvent.click(closeBtn);
    expect(onClose).toHaveBeenCalled();
  });

  it('shows error state on API failure', async () => {
    apiClient.get.mockRejectedValue(new Error('Network error'));
    renderModal();
    await waitFor(() => {
      expect(screen.getByText('Network error')).toBeTruthy();
    });
  });

  it('switches to provider detail on click', async () => {
    apiClient.get.mockResolvedValueOnce(mockPerformanceData);
    apiClient.get.mockResolvedValueOnce(mockProviderHistory);
    renderModal();
    await waitFor(() => {
      expect(screen.getAllByText('claude').length).toBeGreaterThanOrEqual(1);
    });
    const rows = screen.getAllByText('claude');
    fireEvent.click(rows[rows.length - 1]);
    await waitFor(() => {
      expect(screen.getByText('Voltar ao ranking')).toBeTruthy();
    });
    expect(apiClient.get).toHaveBeenCalledWith('/ai-responses/provider/claude?days=30');
  });
});
