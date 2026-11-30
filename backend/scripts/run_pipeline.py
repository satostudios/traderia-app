"""Executa o pipeline diário manualmente e aguarda a precomputação dos backtests.

Uso (dentro do container):
    docker compose exec backend python -m backend.scripts.run_pipeline

Por que não `asyncio.run(run_daily_pipeline())`? O pipeline agenda a
precomputação de backtests com `asyncio.create_task`. Em um processo avulso, o
`asyncio.run()` retorna assim que o pipeline termina e encerra o event loop,
cancelando essa task — daí a mensagem "Backtest precompute cancelado". Este
entrypoint pede ao pipeline para aguardar os backtests e sai com código != 0
em caso de falha.
"""

import asyncio
import logging
import sys

from backend.pipeline import PIPELINE_LOCK, run_daily_pipeline


async def main() -> int:
    if PIPELINE_LOCK.locked():
        print("Pipeline já está em execução — abortando.", file=sys.stderr)
        return 1

    async with PIPELINE_LOCK:
        report = await run_daily_pipeline(background_backtests=False)

    print(
        f"Pipeline {report['pipeline_id']} concluído em "
        f"{report['elapsed_seconds']}s."
    )
    return 0


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    raise SystemExit(asyncio.run(main()))
