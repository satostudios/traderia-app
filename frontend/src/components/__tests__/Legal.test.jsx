import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { Termos, Privacidade } from '../legal/docs';

vi.mock('../../api/client', () => ({
  apiClient: { get: vi.fn(), post: vi.fn(), logout: vi.fn() },
}));
import { apiClient } from '../../api/client';
import AcceptGate from '../legal/AcceptGate';

const VERS = { termos: '2026-11-29', privacidade: '2026-11-29' };

beforeEach(() => {
  vi.clearAllMocks();
  globalThis.fetch = vi.fn(() => Promise.resolve({ ok: true, json: () => Promise.resolve({ versoes: VERS, retencao_historico_dias: 1825 }) }));
});

describe('documentos legais', () => {
  it('mostra "não informado" quando o operador não configurou os dados', () => {
    render(<Termos info={{ versoes: VERS }} />);
    expect(screen.getByText('operador não informado')).toBeInTheDocument();
    expect(screen.getByText(/Nunca pedimos/)).toBeInTheDocument();
  });

  it('usa os dados do operador quando existem', () => {
    render(<Privacidade info={{ controlador: 'Operador Exemplo', email: 'contato@exemplo.test', versoes: VERS }} />);
    expect(screen.getAllByText('Operador Exemplo').length).toBeGreaterThan(0);
    expect(screen.getByText(/não são enviados a nenhuma IA/)).toBeInTheDocument();
  });
});

describe('AcceptGate', () => {
  it('libera o painel quando os termos já foram aceitos', async () => {
    apiClient.get.mockResolvedValue({ aceito: true, versoes: VERS });
    render(<AcceptGate><p>painel</p></AcceptGate>);
    expect(await screen.findByText('painel')).toBeInTheDocument();
  });

  it('exige os dois aceites e registra a versão vigente', async () => {
    apiClient.get.mockResolvedValue({ aceito: false, versoes: VERS });
    apiClient.post.mockResolvedValue({ aceito: true });
    render(<AcceptGate><p>painel</p></AcceptGate>);
    const btn = await screen.findByText('Aceitar e continuar');
    expect(btn).toBeDisabled();
    const boxes = screen.getAllByRole('checkbox');
    fireEvent.click(boxes[0]);
    expect(btn).toBeDisabled();
    fireEvent.click(boxes[1]);
    fireEvent.click(btn);
    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith('/conta/termos', VERS));
    expect(await screen.findByText('painel')).toBeInTheDocument();
  });
});
