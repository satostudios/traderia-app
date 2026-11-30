"""
Completa o índice de medo, o nível e a cor de risco dos dias simulados já gravados.

O gerador antigo de dias simulados calculava esses campos, mas os gravava fora do
bloco "volatility" (onde a tela lê), e a coluna "Medo" aparecia vazia. Este
script recalcula a partir da volatilidade anual gravada, com a mesma regra da
análise real, e grava no lugar certo. Só mexe em dias marcados como simulados.

Uso:
    python -m backend.scripts.fix_synthetic_volatility            # só mostra o que mudaria
    python -m backend.scripts.fix_synthetic_volatility --apply    # grava

Com Docker:
    docker compose exec backend python -m backend.scripts.fix_synthetic_volatility --apply
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import sys

from sqlalchemy import select

from backend.db.postgres import AsyncSessionLocal, engine
from backend.models.database import DailyReport
from backend.reserve.service import fix_synthetic_volatility


async def run(apply: bool) -> dict:
    async with AsyncSessionLocal() as s:
        ids = list((await s.execute(select(DailyReport.id).order_by(DailyReport.id))).scalars())
    reports = markets = 0
    for rid in ids:
        async with AsyncSessionLocal() as s, s.begin():
            row = await s.get(DailyReport, rid)
            rj = copy.deepcopy(row.report_json)
            n = fix_synthetic_volatility(rj)
            if not n:
                continue
            reports += 1
            markets += n
            if apply:
                row.report_json = rj        # objeto novo: o SQLAlchemy grava a mudança
    return {"aplicado": apply, "relatorios_corrigidos": reports, "mercados_corrigidos": markets}


async def _main(apply: bool) -> int:
    try:
        print(json.dumps(await run(apply), ensure_ascii=False))
        return 0
    finally:
        await engine.dispose()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="grava as correções (sem isto, só mostra)")
    sys.exit(asyncio.run(_main(ap.parse_args().apply)))


if __name__ == "__main__":
    main()
