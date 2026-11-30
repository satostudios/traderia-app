"""
Banco reserva pela linha de comando (o backend já carrega sozinho ao subir).

Uso:
    python -m backend.scripts.reserve_seed --status
    python -m backend.scripts.reserve_seed --import            # só acrescenta o que falta
    python -m backend.scripts.reserve_seed --import --force    # confere o arquivo de novo
    python -m backend.scripts.reserve_seed --rollback --yes    # remove só o que a reserva inseriu

Com Docker:
    docker compose exec backend python -m backend.scripts.reserve_seed --status
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

from backend.db.postgres import create_tables, engine
from backend.reserve import service as rs


async def _run(args) -> int:
    try:
        await create_tables()
        path = Path(args.file) if args.file else None
        if args.rollback:
            if not args.yes:
                print("Vai remover do banco os relatórios que vieram da reserva. Repita com --yes para confirmar.")
                return 2
            result = await rs.rollback()
        elif args.import_:
            result = await rs.import_reserve(path, force=args.force)
        else:
            result = await rs.status(path)
        print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
        return 0
    finally:
        await engine.dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--status", action="store_true", help="mostra o arquivo e o que já foi carregado (padrão)")
    mode.add_argument("--import", dest="import_", action="store_true", help="carrega o que falta")
    mode.add_argument("--rollback", action="store_true", help="remove o que a reserva inseriu")
    ap.add_argument("--file", help="outro arquivo de reserva (.jsonl.xz)")
    ap.add_argument("--force", action="store_true", help="com --import: confere o arquivo mesmo se já carregado")
    ap.add_argument("--yes", action="store_true", help="com --rollback: confirma a remoção")
    sys.exit(asyncio.run(_run(ap.parse_args())))


if __name__ == "__main__":
    main()
