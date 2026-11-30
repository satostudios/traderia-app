import { createElement } from "react";
import { ND } from "./Nd";

// Formatação das carteiras. Os números chegam do backend como texto decimal;
// aqui só se formata para exibir (nenhum cálculo financeiro no navegador).

const nf = (d) => ({ minimumFractionDigits: d, maximumFractionDigits: d });

export const brl = (v) => (v == null || v === "" ? null : Number(v).toLocaleString("pt-BR", { style: "currency", currency: "BRL" }));
export const num = (v, d = 2) => (v == null || v === "" ? null : Number(v).toLocaleString("pt-BR", nf(d)));
export const int = (v) => (v == null ? null : Number(v).toLocaleString("pt-BR"));

// fração (0.0123) -> "+1,23%"
export const pct = (v, d = 2, sign = true) => {
  if (v == null || v === "") return null;
  const x = Number(v) * 100;
  return `${sign && x > 0 ? "+" : ""}${x.toLocaleString("pt-BR", nf(d))}%`;
};
// já em % (12.5) -> "12,50%"
export const pctRaw = (v, d = 2) => (v == null ? null : `${Number(v).toLocaleString("pt-BR", nf(d))}%`);
export const pp = (v, d = 2) => {
  if (v == null) return null;
  const x = Number(v);
  return `${x > 0 ? "+" : ""}${x.toLocaleString("pt-BR", nf(d))} p.p.`;
};
export const dt = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : null);
export const dshort = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}` : "");
export const today = () => new Date().toISOString().slice(0, 10);

export const tone = (v) => (v == null ? "" : Number(v) > 0 ? "up" : Number(v) < 0 ? "down" : "");

export const MODE = {
  registro: { label: "Registro", desc: "Acompanha o que você registrou: operações, aportes, poupança e CDB." },
  simulada: { label: "Simulada", desc: "Capital e pesos hipotéticos, comprados na data inicial e mantidos (buy and hold)." },
};

// valor ou N/D com motivo
export const show = (value, why) => (value == null ? createElement(ND, { why }) : value);
