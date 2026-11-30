import { useEffect, useState } from "react";
import { apiClient } from "../../api/client";

// Dados públicos de quem opera o site + versões dos documentos (não exige login).
export function useLegalInfo() {
  const [info, setInfo] = useState(null);
  useEffect(() => {
    let alive = true;
    fetch(`${import.meta.env.VITE_API_URL || ""}/api/v1/legal/info`)
      .then(r => (r.ok ? r.json() : null))
      .then(j => { if (alive) setInfo(j); })
      .catch(() => {});
    return () => { alive = false; };
  }, []);
  return info;
}

export const getTermsStatus = () => apiClient.get("/conta/termos");
export const acceptTerms = (versoes) => apiClient.post("/conta/termos", versoes);
export const exportMyData = () => apiClient.get("/conta/meus-dados");
export const deleteMyData = (confirmacao) => apiClient.post("/conta/meus-dados/excluir", { confirmacao });
export const DELETE_PHRASE = "EXCLUIR MEUS DADOS";
