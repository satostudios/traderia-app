import { render, screen } from "@testing-library/react";
import CandleChart from "../charts/CandleChart";
import { sma, macd, toBars } from "../charts/indicators";

const bars = Array.from({ length: 40 }, (_, i) => {
  const c = 100 + Math.sin(i / 4) * 5 + i * 0.2;
  return { d: `2026-12-${String((i % 28) + 1).padStart(2, "0")}`, o: c - 0.5, h: c + 1, l: c - 1, c, v: 1000 + i };
});

test("médias móveis e MACD têm o tamanho certo e começam vazios", () => {
  const m = sma([1, 2, 3, 4], 2);
  expect(m).toEqual([null, 1.5, 2.5, 3.5]);
  const md = macd(bars.map(b => b.c));
  expect(md.enough).toBe(true);
  expect(md.dif.slice(0, 25).every(v => v == null)).toBe(true);
  expect(md.dem.at(-1)).not.toBeNull();
});

test("aceita o histórico antigo do relatório (sem datas)", () => {
  const out = toBars({ history: [{ Open: 1, High: 2, Low: 0.5, Close: 1.5, Volume: 10 }] });
  expect(out).toEqual([{ d: null, o: 1, h: 2, l: 0.5, c: 1.5, v: 10 }]);
});

test("desenha uma vela por pregão, volume e MACD", () => {
  const { container } = render(<CandleChart bars={bars} />);
  expect(container.querySelectorAll(".candle")).toHaveLength(40);
  expect(screen.getByText(/^DIF:/)).toBeInTheDocument();
  expect(container.querySelector(".price-line")).toBeNull();
});

test("modo linha troca as velas por uma linha; sem dados suficientes, avisa sobre o MACD", () => {
  const { container } = render(<CandleChart bars={bars.slice(0, 20)} mode="line" />);
  expect(container.querySelectorAll(".candle")).toHaveLength(0);
  expect(container.querySelector(".price-line")).not.toBeNull();
  expect(screen.getByText(/MACD precisa de pelo menos 35 pregões/)).toBeInTheDocument();
});
