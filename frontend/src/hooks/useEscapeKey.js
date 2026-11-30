import { useEffect, useRef } from "react";

// Pilha de modais abertos: Esc fecha só o de cima
// (ex.: StockDetailModal aberto sobre o BestTipsModal).
const stack = [];

function onKeyDown(e) {
  if (e.key !== "Escape" || !stack.length) return;
  e.preventDefault();
  stack[stack.length - 1].current?.();
}

export default function useEscapeKey(onClose) {
  const ref = useRef(onClose);
  ref.current = onClose;

  useEffect(() => {
    if (!stack.length) window.addEventListener("keydown", onKeyDown);
    stack.push(ref);
    return () => {
      stack.splice(stack.indexOf(ref), 1);
      if (!stack.length) window.removeEventListener("keydown", onKeyDown);
    };
  }, []);
}
