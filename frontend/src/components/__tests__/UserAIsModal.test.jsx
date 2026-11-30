import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import UserAIsModal from "../UserAIsModal";
import { apiClient } from "../../api/client";

vi.mock("../../api/client", () => ({ apiClient: { get: vi.fn(), post: vi.fn() } }));

const presets = {
  openrouter: { label: "OpenRouter (centenas de modelos)", default_model: "deepseek/deepseek-chat", examples: [], key_url: "https://openrouter.ai/keys" },
  anthropic: { label: "Claude (Anthropic)", default_model: "claude-sonnet-4-5", examples: [], key_url: "" },
};
const ai = { id: 1, name: "Meu Claude", provider: "anthropic", provider_label: "Claude (Anthropic)", model: "claude-sonnet-4-5", key_hint: "…1234", enabled: true, last_test_ok: true, last_error: null };

describe("UserAIsModal", () => {
  beforeEach(() => {
    apiClient.get.mockImplementation((url) => Promise.resolve(url.endsWith("/presets") ? presets : [ai]));
    apiClient.post.mockResolvedValue({ id: 2 });
  });

  it("lista as IAs mostrando só o final da chave", async () => {
    render(<UserAIsModal onClose={() => {}} />);
    expect(await screen.findByText(/Meu Claude/)).toBeInTheDocument();
    expect(screen.getByText(/chave …1234/)).toBeInTheDocument();
    expect(screen.getByText("Funcionando")).toBeInTheDocument();
  });

  it("troca o modelo sugerido ao trocar de provedor e envia o cadastro", async () => {
    render(<UserAIsModal onClose={() => {}} />);
    const model = await screen.findByLabelText("Modelo");
    await waitFor(() => expect(model.value).toBe("deepseek/deepseek-chat"));
    fireEvent.change(screen.getByLabelText("Provedor"), { target: { value: "anthropic" } });
    expect(model.value).toBe("claude-sonnet-4-5");
    fireEvent.change(screen.getByLabelText("Chave da API"), { target: { value: "sk-ant-12345678" } });
    fireEvent.click(screen.getByRole("button", { name: /Adicionar e testar/ }));
    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith("/ai-providers", expect.objectContaining({ provider: "anthropic", api_key: "sk-ant-12345678" })));
    expect(apiClient.post).toHaveBeenCalledWith("/ai-providers/2/test");
  });
});
