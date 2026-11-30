"""
Exporta/importa todo o banco em um único JSON.

Uso:
    # exportar (padrão: backups/traderia_db_export.json)
    python -m backend.scripts.db_json_backup --export
    python -m backend.scripts.db_json_backup --export --file /caminho/backup.json

    # importar (apaga e recria os dados das tabelas do modelo)
    python -m backend.scripts.db_json_backup --import --file /caminho/backup.json
    python -m backend.scripts.db_json_backup --import --file /caminho/backup.json --yes

Observação: a importação foi validada em PostgreSQL (JSONB). O fallback SQLite
do projeto não compila colunas JSONB e não deve ser usado para esse restore.

O JSON contém metadados + todas as linhas de todas as tabelas do SQLAlchemy
Base. Valores são serializados de forma estável: datetime/date em ISO 8601,
Decimal em string (preserva precisão), JSONB como objeto/lista normal.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncSession

# Garante que todos os modelos estejam registrados no Base.metadata.
import backend.models.database  # noqa: F401
import backend.models.legal  # noqa: F401
import backend.models.portfolio  # noqa: F401
import backend.models.reserve  # noqa: F401
from backend.db.postgres import AsyncSessionLocal, DATABASE_URL, engine
from backend.models.database import Base

logger = logging.getLogger(__name__)

DEFAULT_FILE = Path("backups/traderia_db_export.json")
FORMAT_VERSION = 1


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    if isinstance(value, set):
        return sorted(value)
    raise TypeError(f"Tipo não serializável: {type(value)!r}")


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            out[key] = {"__type__": "datetime", "value": value.isoformat()}
        elif isinstance(value, date):
            out[key] = {"__type__": "date", "value": value.isoformat()}
        elif isinstance(value, Decimal):
            out[key] = {"__type__": "decimal", "value": str(value)}
        elif isinstance(value, (bytes, bytearray)):
            out[key] = {"__type__": "bytes_hex", "value": value.hex()}
        else:
            out[key] = value
    return out


def _deserialize_value(value: Any) -> Any:
    if isinstance(value, dict) and "__type__" in value:
        kind = value["__type__"]
        raw = value["value"]
        if kind == "datetime":
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        if kind == "date":
            return date.fromisoformat(raw)
        if kind == "decimal":
            return Decimal(raw)
        if kind == "bytes_hex":
            return bytes.fromhex(raw)
        raise ValueError(f"Tipo marcado desconhecido: {kind!r}")
    return value


def _deserialize_row(row: dict[str, Any]) -> dict[str, Any]:
    return {k: _deserialize_value(v) for k, v in row.items()}


def _table_order() -> list:
    # sorted_tables respeita FKs; só exporta tabelas conhecidas pelo modelo.
    return list(Base.metadata.sorted_tables)


async def export_db(file_path: Path) -> dict[str, Any]:
    file_path.parent.mkdir(parents=True, exist_ok=True)
    tables = _table_order()
    payload: dict[str, Any] = {
        "format": "traderia-db-json",
        "version": FORMAT_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "database_url_kind": DATABASE_URL.split(":", 1)[0],
        "tables": [],
    }

    total_rows = 0
    async with AsyncSessionLocal() as session:
        for table in tables:
            result = await session.execute(table.select().order_by(*table.primary_key.columns))
            rows = [dict(r._mapping) for r in result]
            serialized = [_serialize_row(r) for r in rows]
            payload["tables"].append({
                "name": table.name,
                "row_count": len(serialized),
                "columns": [c.name for c in table.columns],
                "rows": serialized,
            })
            total_rows += len(serialized)
            logger.info("Exportada tabela %-28s %6d linhas", table.name, len(serialized))

    payload["total_rows"] = total_rows
    payload["table_count"] = len(payload["tables"])

    tmp = file_path.with_suffix(file_path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, default=_json_default)
        f.write("\n")
    tmp.replace(file_path)

    size_mb = file_path.stat().st_size / (1024 * 1024)
    logger.info("Exportação concluída: %s (%.2f MB, %d tabelas, %d linhas)",
                file_path, size_mb, payload["table_count"], total_rows)
    return payload


async def _reset_sequences(session: AsyncSession, table_names: list[str]) -> None:
    dialect = session.bind.dialect.name if session.bind is not None else ""
    if dialect != "postgresql":
        return
    for table_name in table_names:
        # Ajusta sequência ligada a colunas identity/serial; ignora tabelas sem sequência.
        await session.execute(text(
            """
            DO $$
            DECLARE
              seq_name text;
              max_id bigint;
            BEGIN
              SELECT pg_get_serial_sequence(:tbl, 'id') INTO seq_name;
              IF seq_name IS NOT NULL THEN
                EXECUTE format('SELECT COALESCE(MAX(id), 0) FROM %I', :tbl) INTO max_id;
                IF max_id = 0 THEN
                  EXECUTE format('SELECT setval(%L, 1, false)', seq_name);
                ELSE
                  EXECUTE format('SELECT setval(%L, %s, true)', seq_name, max_id);
                END IF;
              END IF;
            END $$;
            """
        ), {"tbl": table_name})


async def import_db(file_path: Path, yes: bool = False) -> dict[str, Any]:
    if not file_path.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")

    with file_path.open("r", encoding="utf-8") as f:
        payload = json.load(f)

    if payload.get("format") != "traderia-db-json":
        raise ValueError("Formato inválido: esperado format='traderia-db-json'")
    if payload.get("version") != FORMAT_VERSION:
        raise ValueError(f"Versão incompatível: {payload.get('version')} != {FORMAT_VERSION}")

    tables = _table_order()
    table_by_name = {t.name: t for t in tables}
    payload_tables = payload.get("tables", [])
    unknown = [t["name"] for t in payload_tables if t["name"] not in table_by_name]
    if unknown:
        raise ValueError(f"Tabelas desconhecidas no JSON: {unknown}")

    if not yes:
        print(f"IMPORTAÇÃO DESTRUTIVA: vai apagar dados de {len(tables)} tabelas e importar {file_path}")
        print("Reexecute com --yes para confirmar.")
        return {"confirmed": False}

    # Ordem de delete inversa à FK; insert na ordem FK.
    delete_order = list(reversed(tables))
    imported_counts: dict[str, int] = {}

    async with AsyncSessionLocal() as session:
        async with session.begin():
            for table in delete_order:
                await session.execute(table.delete())
                logger.info("Limpada tabela %s", table.name)

            for entry in payload_tables:
                table = table_by_name[entry["name"]]
                rows = [_deserialize_row(r) for r in entry.get("rows", [])]
                if rows:
                    # chunk para evitar payload SQL gigante
                    chunk_size = 500
                    for i in range(0, len(rows), chunk_size):
                        await session.execute(table.insert(), rows[i:i + chunk_size])
                imported_counts[table.name] = len(rows)
                logger.info("Importada tabela %-28s %6d linhas", table.name, len(rows))

            # Ajusta sequências de IDs no Postgres.
            dialect = (await session.bind.dialect.name) if False else None
        # Reset de sequência fora do mesmo bloco para usar session.bind corretamente.
    async with AsyncSessionLocal() as session:
        async with session.begin():
            bind = await session.connection()
            if bind.dialect.name == "postgresql":
                for table in tables:
                    if "id" not in table.c:
                        continue
                    seq_sql = text("SELECT pg_get_serial_sequence(:tbl, 'id')")
                    seq_name = (await session.execute(seq_sql, {"tbl": table.name})).scalar()
                    if not seq_name:
                        continue
                    max_id = (await session.execute(text(f'SELECT COALESCE(MAX(id), 0) FROM "{table.name}"'))).scalar() or 0
                    if int(max_id) == 0:
                        await session.execute(text("SELECT setval(:seq, 1, false)"), {"seq": seq_name})
                    else:
                        await session.execute(text("SELECT setval(:seq, :val, true)"), {"seq": seq_name, "val": int(max_id)})
                    logger.info("Sequência ajustada %s -> %s", table.name, seq_name)

    total = sum(imported_counts.values())
    logger.info("Importação concluída: %d tabelas, %d linhas", len(imported_counts), total)
    return {"confirmed": True, "table_count": len(imported_counts), "total_rows": total, "rows_by_table": imported_counts}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--export", action="store_true", help="exporta o banco para JSON (padrão)")
    mode.add_argument("--import", dest="import_", action="store_true", help="importa JSON para o banco (destrutivo)")
    parser.add_argument("--file", default=str(DEFAULT_FILE), help=f"arquivo JSON (padrão: {DEFAULT_FILE})")
    parser.add_argument("--yes", action="store_true", help="confirma importação destrutiva")
    return parser


async def _run(args: argparse.Namespace) -> int:
    try:
        file_path = Path(args.file)
        if args.import_:
            result = await import_db(file_path, yes=args.yes)
            if not result.get("confirmed"):
                return 2
            return 0

        # default: export
        await export_db(file_path)
        return 0
    finally:
        await engine.dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = build_parser()
    args = parser.parse_args()
    try:
        code = asyncio.run(_run(args))
    except KeyboardInterrupt:
        code = 130
    except Exception:
        logger.exception("Falha no backup JSON do banco")
        code = 1
    sys.exit(code)


if __name__ == "__main__":
    main()
