import { render, fireEvent } from "@testing-library/react";
import { vi } from "vitest";
import useEscapeKey from "../../hooks/useEscapeKey";

function Modal({ onClose }) {
  useEscapeKey(onClose);
  return null;
}

test("Esc fecha só o modal de cima", () => {
  const closeBottom = vi.fn();
  const closeTop = vi.fn();
  const { rerender } = render(<><Modal onClose={closeBottom} /><Modal onClose={closeTop} /></>);

  fireEvent.keyDown(window, { key: "Escape" });
  expect(closeTop).toHaveBeenCalledTimes(1);
  expect(closeBottom).not.toHaveBeenCalled();

  // fecha o de cima → Esc passa a fechar o de baixo
  rerender(<><Modal onClose={closeBottom} /></>);
  fireEvent.keyDown(window, { key: "Escape" });
  expect(closeBottom).toHaveBeenCalledTimes(1);
});

test("outras teclas não fecham", () => {
  const close = vi.fn();
  render(<Modal onClose={close} />);
  fireEvent.keyDown(window, { key: "Enter" });
  expect(close).not.toHaveBeenCalled();
});
