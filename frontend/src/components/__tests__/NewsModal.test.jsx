import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import NewsModal from '../NewsModal';

vi.mock('../../api/client', () => ({ apiClient: { get: vi.fn() } }));
import { apiClient } from '../../api/client';

const dayNews = {
  market: 'brasil',
  summary: 'Resumo daquele dia',
  articles: [
    { title: 'Copom mantém a Selic', source: 'Valor', url: 'https://valor.globo.com/x' },
    { title: 'Manchete simulada', source: 'Folha', url: 'https://sintetico.traderia.local/noticias/brasil/2026-11-09/abc' },
  ],
};

describe('NewsModal no modo histórico', () => {
  beforeEach(() => vi.clearAllMocks());

  it('mostra as notícias do dia sem buscar as de hoje', () => {
    render(<NewsModal market="brasil" label="Brasil" flag="BR" preload={dayNews} dateLabel="09/11/2026" onClose={() => {}} />);
    expect(apiClient.get).not.toHaveBeenCalled();
    expect(screen.getByText('Notícias de 09/11/2026')).toBeInTheDocument();
    expect(screen.getByText('Resumo daquele dia')).toBeInTheDocument();
    expect(screen.getByText('Copom mantém a Selic').closest('a')).toHaveAttribute('href', 'https://valor.globo.com/x');
    // endereço .local dos dias simulados não vira link quebrado
    expect(screen.getByText('Manchete simulada').closest('a')).not.toHaveAttribute('href');
  });

  it('avisa quando o dia não tem notícias daquele mercado', () => {
    render(<NewsModal market="coreia" label="Coreia" flag="KR" preload={null} dateLabel="09/11/2026" onClose={() => {}} />);
    expect(apiClient.get).not.toHaveBeenCalled();
    expect(screen.getByText('Não há notícias deste mercado nessa data.')).toBeInTheDocument();
  });

  it('sem preload continua buscando as notícias de hoje', () => {
    apiClient.get.mockReturnValue(new Promise(() => {}));
    render(<NewsModal market="brasil" label="Brasil" flag="BR" onClose={() => {}} />);
    expect(apiClient.get).toHaveBeenCalledWith('/news/brasil');
  });
});
