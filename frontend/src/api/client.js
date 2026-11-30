const BASE_URL = import.meta.env.VITE_API_URL || "";

const getToken = () => localStorage.getItem("traderia_token");

// nginx limita pedidos por minuto e responde 429 com uma página HTML
export const TOO_MANY = "Muitos pedidos seguidos. Aguarde alguns segundos e tente de novo.";

export const apiClient = {
  async get(endpoint) {
    const response = await fetch(`${BASE_URL}/api/v1${endpoint}`, {
      headers: {
        "Content-Type": "application/json",
        ...(getToken() ? { Authorization: `Bearer ${getToken()}` } : {}),
      },
    });

    if (response.status === 401) {
      localStorage.removeItem("traderia_token");
      window.location.reload();
      throw new Error("Sessão expirada");
    }

    if (response.status === 429) throw new Error(TOO_MANY);
    if (!response.ok) {
      const err = await response.json().catch(() => ({}));
      throw new Error(err.detail || "Erro na requisição à API");
    }

    return response.json();
  },

  async post(endpoint, body) {
    const response = await fetch(`${BASE_URL}/api/v1${endpoint}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(getToken() ? { Authorization: `Bearer ${getToken()}` } : {}),
      },
      body: JSON.stringify(body ?? {}),
    });

    if (response.status === 401) {
      localStorage.removeItem("traderia_token");
      window.location.reload();
      throw new Error("Sessão expirada");
    }

    if (response.status === 429) throw new Error(TOO_MANY);
    if (!response.ok) {
      const err = await response.json().catch(() => ({}));
      const detail = Array.isArray(err.detail) ? err.detail.map(d => d.msg).join("; ") : err.detail;
      throw new Error(detail || "Erro na requisição à API");
    }

    return response.json();
  },

  // PUT / PATCH / DELETE (carteiras). Mesmo tratamento de erro do post.
  async send(method, endpoint, body) {
    const response = await fetch(`${BASE_URL}/api/v1${endpoint}`, {
      method,
      headers: {
        "Content-Type": "application/json",
        ...(getToken() ? { Authorization: `Bearer ${getToken()}` } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (response.status === 401) {
      localStorage.removeItem("traderia_token");
      window.location.reload();
      throw new Error("Sessão expirada");
    }
    if (response.status === 429) throw new Error(TOO_MANY);
    if (!response.ok) {
      const err = await response.json().catch(() => ({}));
      const detail = Array.isArray(err.detail) ? err.detail.map(d => d.msg).join("; ") : err.detail;
      throw new Error(detail || "Erro na requisição à API");
    }
    return response.status === 204 ? null : response.json();
  },
  put(endpoint, body) { return this.send("PUT", endpoint, body); },
  patch(endpoint, body) { return this.send("PATCH", endpoint, body); },
  del(endpoint) { return this.send("DELETE", endpoint); },

  async login(username, password) {
    const response = await fetch(`${BASE_URL}/auth/token`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ username, password }),
    });

    if (!response.ok) throw new Error("Usuário ou senha incorretos");

    const data = await response.json();
    localStorage.setItem("traderia_token", data.access_token);
    return data.access_token;
  },

  logout() {
    localStorage.removeItem("traderia_token");
    window.location.reload();
  },
};
