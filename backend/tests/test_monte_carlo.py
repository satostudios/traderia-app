"""Motor de Monte Carlo: determinismo, faixas e validação das premissas."""
from datetime import date
from decimal import Decimal as Dec

import pytest

from backend.portfolio.montecarlo import SimulationError, simulate_monte_carlo


def _returns(n=60):
    return [(date(2026, 11, 5), Dec("0.01" if i % 2 else "-0.005")) for i in range(n)]


def test_monte_carlo_historico_e_reproduzivel():
    kwargs = dict(
        capital=Dec("1000"), aporte_mensal=Dec("100"), anos=1,
        simulacoes=200, semente=42, hoje=date(2026, 11, 9),
    )
    a = simulate_monte_carlo(_returns(), **kwargs)
    b = simulate_monte_carlo(_returns(), **kwargs)

    assert a == b
    assert a["estado"] == "ok"
    assert a["parametros"]["metodo"].startswith("bootstrap")
    assert a["periodo_historico"]["n_retornos"] == 60
    assert len(a["linhas"]) == 5
    assert all(len(l["points"]) == 12 for l in a["linhas"])
    final = {l["id"]: Dec(l["points"][-1]["valor"]) for l in a["linhas"]}
    assert final["p10"] <= final["p25"] <= final["p50"] <= final["p75"] <= final["p90"]
    assert Dec(a["estatisticas"]["total_aportado"]) == Dec("2200")
    assert all(a["estatisticas"][f"final_p{p}"] is not None for p in (10, 25, 50, 75, 90))
    assert a["estatisticas"]["probabilidade_meta"] is None


def test_monte_carlo_personalizado_sem_volatilidade():
    r = simulate_monte_carlo(
        [], modo="personalizado", capital=Dec("1000"), aporte_mensal=Dec("100"),
        retorno_anual_pct=Dec("0"), volatilidade_anual_pct=Dec("0"),
        anos=1, simulacoes=100, semente=7, meta=Dec("2200"), hoje=date(2026, 11, 9),
    )
    assert r["estado"] == "ok"
    assert r["parametros"]["metodo"].startswith("lognormal")
    # taxa zero e aporte no fim de cada mês: 1000 + 12 × 100, sem variação
    for linha in r["linhas"]:
        assert Dec(linha["points"][-1]["valor"]) == Dec("2200")
    assert Dec(r["estatisticas"]["probabilidade_meta"]) == Dec("1")
    assert r["periodo_historico"]["n_retornos"] == 0


def test_monte_carlo_rejeita_parametros_invalidos():
    with pytest.raises(SimulationError, match="histórico insuficiente"):
        simulate_monte_carlo(_returns(5), capital=Dec("1000"))
    with pytest.raises(SimulationError, match="retorno e volatilidade"):
        simulate_monte_carlo([], modo="personalizado", capital=Dec("1000"))
    with pytest.raises(SimulationError, match="trajetórias"):
        simulate_monte_carlo(_returns(), capital=Dec("1000"), simulacoes=99)
    with pytest.raises(SimulationError, match="capital"):
        simulate_monte_carlo(_returns(), capital=Dec("0"))
    with pytest.raises(SimulationError, match="meta"):
        simulate_monte_carlo(_returns(), capital=Dec("1000"), meta=Dec("0"))
