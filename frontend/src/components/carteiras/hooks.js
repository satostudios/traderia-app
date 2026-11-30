import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { TOO_MANY } from "../../api/client";

// Mutação que, ao terminar, atualiza listas, resumo e comparação.
export function useAct(fn, { onDone } = {}) {
  const qc = useQueryClient();
  const [error, setError] = useState(null);
  const m = useMutation({
    mutationFn: fn,
    onMutate: () => setError(null),
    onError: (e) => setError(e.message),
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ["carteiras"] });
      qc.invalidateQueries({ queryKey: ["resumo"] });
      qc.invalidateQueries({ queryKey: ["cmp"] });
      qc.invalidateQueries({ queryKey: ["eventos"] });
      qc.invalidateQueries({ queryKey: ["auditoria"] });
      onDone?.(data);
    },
  });
  return { run: m.mutate, busy: m.isPending, error, clear: () => setError(null) };
}

export const useForm = (init) => {
  const [f, setF] = useState(init);
  const bind = (k) => ({ value: f[k] ?? "", onChange: e => setF(s => ({ ...s, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value })) });
  return [f, setF, bind];
};

// "1.234,56" ou "1234.56" -> "1234.56" (envia texto decimal ao backend, sem float)
export const dec = (s) => {
  if (s == null) return s;
  const t = String(s).trim().replace(/\s/g, "");
  if (t.includes(",")) return t.replace(/\./g, "").replace(",", ".");
  return t;
};

// Opções das consultas das carteiras: sem recarregar ao voltar para a janela e
// com nova tentativa só quando o nginx pedir para esperar (429).
export const qopts = {
  staleTime: 30_000,
  refetchOnWindowFocus: false,
  retry: (n, err) => err?.message === TOO_MANY && n < 3,
  retryDelay: (n) => 3000 * (n + 1),
};
