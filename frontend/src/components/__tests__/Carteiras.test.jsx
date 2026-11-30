import { describe, it, expect } from 'vitest';
import { render, fireEvent } from '@testing-library/react';
import MultiLine from '../carteiras/MultiLine';
import { brl, pct, pp, dt } from '../carteiras/fmt';
import { ND } from '../carteiras/Nd';
import { dec } from '../carteiras/hooks';

describe('formatação das carteiras', () => {
  it('formata moeda, percentuais e datas', () => {
    expect(brl('3300')).toMatch(/3\.300,00/);
    expect(pct('0.04')).toBe('+4,00%');
    expect(pct('-0.25')).toBe('-25,00%');
    expect(pp('-5.4')).toBe('-5,40 p.p.');
    expect(dt('2026-11-09')).toBe('09/11/2026');
    expect(brl(null)).toBeNull();
  });

  it('converte número digitado em texto decimal sem passar por float', () => {
    expect(dec('1.234,56')).toBe('1234.56');
    expect(dec('20.5')).toBe('20.5');
    expect(dec(' 26 ')).toBe('26');
  });

  it('N/D mostra o motivo', () => {
    const { getByText } = render(<ND why="período menor que 1 ano" />);
    expect(getByText(/período menor que 1 ano/)).toBeInTheDocument();
  });
});

describe('MultiLine', () => {
  const series = [
    { id: 'a', name: 'Carteira A', points: [{ data: '2026-11-09', valor: '100' }, { data: '2026-11-10', valor: '104' }] },
    { id: 'cdi', name: 'CDI (100%)', dashed: true, points: [{ data: '2026-11-09', valor: '100' }, { data: '2026-11-10', valor: '100.05' }] },
  ];

  it('mostra legenda e troca para a tabela acessível', () => {
    const { getByText, container } = render(<MultiLine series={series} title="Teste" fmt={v => String(v)} />);
    expect(getByText('Carteira A')).toBeInTheDocument();
    expect(container.querySelectorAll('path')).toHaveLength(2);
    fireEvent.click(getByText('Ver como tabela'));
    expect(container.querySelectorAll('tbody tr')).toHaveLength(2);
    expect(getByText('10/11/2026')).toBeInTheDocument();
  });

  it('avisa quando não há dados suficientes', () => {
    const { getByText } = render(<MultiLine series={[{ id: 'x', name: 'X', points: [] }]} title="Vazio" />);
    expect(getByText(/Sem dados suficientes/)).toBeInTheDocument();
  });
});
