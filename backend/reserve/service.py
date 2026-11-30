"""
Banco reserva: análises de mercado passadas que vêm junto com o código.

Ao subir o backend, o arquivo `backend/data/reserva/traderia_reserva_v1.jsonl.xz`
é carregado no banco para que o Histórico, os Best Tips e o desempenho das IAs
tenham meses de dados desde o primeiro acesso.

Regras:
- só acrescenta: nunca apaga nem substitui análises que já estão no banco;
- se um dia já tem análise feita por este servidor, o dia da reserva é pulado
  (a análise local sempre vale mais);
- cada relatório carregado leva `mlops.reserva` com a origem ("simulado" ou "real"),
  e a tela mostra essa marca;
- a tabela `reserve_imports` guarda o que entrou, para não carregar de novo e
  para desfazer só isso (`python -m backend.scripts.reserve_seed --rollback`).
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import logging
import lzma
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from backend.models.database import AIResponse, BacktestSnapshot, BestTip, DailyReport
from backend.models.reserve import ReserveImport

log = logging.getLogger(__name__)

FORMAT = "traderia-reserva"
VERSION = 1
TAG = "reserva_v1"
DEFAULT_FILE = Path(__file__).resolve().parents[1] / "data" / "reserva" / "traderia_reserva_v1.jsonl.xz"

_lock = asyncio.Lock()
_session_factory = None


def session_factory():
    global _session_factory
    if _session_factory is None:
        from backend.db.postgres import AsyncSessionLocal
        _session_factory = AsyncSessionLocal
    return _session_factory


def set_session_factory(f):
    """Usado pelos testes (SQLite em memória)."""
    global _session_factory
    _session_factory = f


# ── Arquivo ──────────────────────────────────────────────────────────────────

def reserve_path() -> Path:
    from backend.config import settings
    return Path(settings.reserve_file) if settings.reserve_file else DEFAULT_FILE


def _open(path: Path):
    if path.suffix == ".xz":
        return lzma.open(path, "rt", encoding="utf-8")
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8")
    return path.open("r", encoding="utf-8")


def read_header(path: Path) -> dict:
    with _open(path) as f:
        header = json.loads(f.readline())
    if header.get("format") != FORMAT or header.get("version") != VERSION:
        raise ValueError(f"Arquivo do banco reserva em formato desconhecido: {path.name}")
    return header


def iter_bundles(path: Path) -> Iterator[dict]:
    """Um relatório por vez (com as respostas das IAs e os Best Tips dele)."""
    with _open(path) as f:
        f.readline()
        for line in f:
            if line.strip():
                yield json.loads(line)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _value(v: Any) -> Any:
    if isinstance(v, dict) and "__type__" in v:
        kind, raw = v["__type__"], v["value"]
        if kind == "datetime":
            return _aware(datetime.fromisoformat(raw))
        if kind == "date":
            return date.fromisoformat(raw)
        if kind == "decimal":
            return Decimal(raw)
        if kind == "bytes_hex":
            return bytes.fromhex(raw)
        raise ValueError(f"Tipo marcado desconhecido: {kind!r}")
    return v


def _row(d: dict) -> dict:
    return {k: _value(v) for k, v in d.items()}


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _cols(model) -> set[str]:
    return {c.name for c in model.__table__.columns} - {"id", "report_id"}


# ── Marcas no relatório ──────────────────────────────────────────────────────

def report_origin(report_json: dict | None) -> str:
    """'simulado' para os dias gerados pelo backfill sintético; 'real' para os demais."""
    mlops = (report_json or {}).get("mlops") or {}
    if (mlops.get("synthetic_backfill") or {}).get("enabled"):
        return "simulado"
    return "real"


def reserve_mark(report_json: dict | None) -> dict | None:
    return ((report_json or {}).get("mlops") or {}).get("reserva")


RISK_KEYS = ("fear_score", "risk_level", "risk_color")


def fix_synthetic_volatility(report_json: dict | None) -> int:
    """Completa índice de medo, nível e cor de risco dos dias simulados.

    O gerador antigo gravava esses campos fora do bloco "volatility" (e com cores
    em texto), então a tela mostrava "—". Calcula de novo a partir da volatilidade
    anual já gravada, com a mesma regra da análise real, e põe no lugar certo.
    Retorna quantos mercados foram corrigidos. Não mexe em dias reais.
    """
    if report_origin(report_json) != "simulado":
        return 0
    from backend.analytics.volatility import risk_fields
    fixed = 0
    for entry in (report_json.get("volatility") or {}).values():
        inner = entry.get("volatility") if isinstance(entry, dict) else None
        if not isinstance(inner, dict) or "fear_score" in inner or inner.get("annual_pct") is None:
            continue
        inner.update(risk_fields(inner["annual_pct"]))
        for key in RISK_KEYS:
            entry.pop(key, None)
        fixed += 1
    return fixed


# ── Operações ────────────────────────────────────────────────────────────────

async def status(path: Path | None = None) -> dict:
    path = path or reserve_path()
    out: dict[str, Any] = {"tag": TAG, "arquivo": str(path), "arquivo_existe": path.exists()}
    if path.exists():
        h = read_header(path)
        out.update(periodo=h.get("periodo"), contagem=h.get("contagem"))
    async with session_factory()() as s:
        imp = await s.get(ReserveImport, TAG)
    if imp:
        summary = dict(imp.summary or {})
        summary.pop("pipeline_ids", None)
        out["carregado"] = {"em": _aware(imp.imported_at).isoformat(), **summary}
    else:
        out["carregado"] = None
    return out


async def import_reserve(path: Path | None = None, force: bool = False) -> dict:
    """Carrega no banco o que falta do arquivo reserva. Idempotente."""
    path = path or reserve_path()
    async with _lock:
        header = read_header(path)
        sha = file_sha256(path)
        maker = session_factory()

        async with maker() as s:
            previous = await s.get(ReserveImport, TAG)
            if previous and previous.file_sha256 == sha and not force:
                return {"status": "ja_carregado", "inseridos": 0}
            existing = (await s.execute(select(DailyReport.pipeline_id, DailyReport.report_date))).all()

        manifest = set(header.get("pipeline_ids") or [])
        present = {pid for pid, _ in existing}
        # dias com análise feita por este servidor (fora da reserva): a local vale mais
        local_days = {_aware(d).date() for pid, d in existing if pid not in manifest}

        ai_cols, tip_cols = _cols(AIResponse), _cols(BestTip)
        inserted: list[str] = []
        skipped_present = skipped_local = 0
        loaded_at = datetime.now(UTC)

        for bundle in iter_bundles(path):
            rep = _row(bundle["report"])
            pid = rep["pipeline_id"]
            if pid in present:
                skipped_present += 1
                continue
            report_date = _aware(rep["report_date"])
            if report_date.date() in local_days:
                skipped_local += 1
                continue

            report_json = rep["report_json"]
            fix_synthetic_volatility(report_json)
            mlops = dict(report_json.get("mlops") or {})
            mlops["reserva"] = {"tag": TAG, "origem": report_origin(report_json),
                                "carregado_em": loaded_at.isoformat()}
            report_json["mlops"] = mlops
            try:
                async with maker() as s, s.begin():
                    dr = DailyReport(
                        pipeline_id=pid,
                        report_date=report_date,
                        generated_at=_aware(rep["generated_at"]),
                        report_json=report_json,
                        elapsed_sec=float(rep.get("elapsed_sec") or 0.0),
                    )
                    s.add(dr)
                    await s.flush()
                    for a in bundle.get("ai_responses", []):
                        row = {k: v for k, v in _row(a).items() if k in ai_cols}
                        row["report_date"] = _aware(row["report_date"])
                        s.add(AIResponse(report_id=dr.id, **row))
                    for t in bundle.get("best_tips", []):
                        row = {k: v for k, v in _row(t).items() if k in tip_cols}
                        row["report_date"] = _aware(row["report_date"])
                        s.add(BestTip(report_id=dr.id, **row))
            except IntegrityError:
                # outro processo gravou o mesmo pipeline_id no meio do caminho
                skipped_present += 1
                continue
            present.add(pid)
            inserted.append(pid)

        async with maker() as s, s.begin():
            if inserted:
                # o backtest é cache: recalcula já incluindo as recomendações carregadas
                await s.execute(delete(BacktestSnapshot))
            all_ids = sorted(set((previous.summary or {}).get("pipeline_ids", []) if previous else []) | set(inserted))
            summary = {
                "inseridos": len(all_ids),
                "inseridos_agora": len(inserted),
                "ja_existiam": skipped_present,
                "pulados_dia_com_analise_local": skipped_local,
                "periodo": header.get("periodo"),
                "pipeline_ids": all_ids,
            }
            if previous:
                previous.file_sha256, previous.imported_at, previous.summary = sha, loaded_at, summary
            else:
                s.add(ReserveImport(tag=TAG, file_sha256=sha, imported_at=loaded_at, summary=summary))

        log.info("Banco reserva: %d relatórios inseridos agora, %d já existiam, %d dias pulados (análise local).",
                 len(inserted), skipped_present, skipped_local)
        out = dict(summary)
        out.pop("pipeline_ids")
        return {"status": "carregado", **out}


async def rollback() -> dict:
    """Remove só o que o banco reserva inseriu (relatórios, respostas das IAs e Best Tips)."""
    async with _lock:
        async with session_factory()() as s, s.begin():
            imp = await s.get(ReserveImport, TAG)
            if not imp:
                return {"removidos": 0}
            pids = list((imp.summary or {}).get("pipeline_ids", []))
            removed = 0
            for i in range(0, len(pids), 500):
                chunk = pids[i:i + 500]
                ids = list((await s.execute(select(DailyReport.id).where(DailyReport.pipeline_id.in_(chunk)))).scalars())
                if not ids:
                    continue
                await s.execute(delete(BestTip).where(BestTip.report_id.in_(ids)))
                await s.execute(delete(AIResponse).where(AIResponse.report_id.in_(ids)))
                await s.execute(delete(DailyReport).where(DailyReport.id.in_(ids)))
                removed += len(ids)
            await s.execute(delete(BacktestSnapshot))
            await s.delete(imp)
        log.info("Banco reserva removido: %d relatórios.", removed)
        return {"removidos": removed}


async def autoload() -> None:
    """Chamado ao subir o backend. Falhas só geram aviso no log."""
    from backend.config import settings
    if not settings.reserve_autoload:
        return
    path = reserve_path()
    if not path.exists():
        log.info("Banco reserva: arquivo %s não encontrado; nada a carregar.", path)
        return
    try:
        result = await import_reserve(path)
        if result["status"] == "carregado":
            log.info("Banco reserva pronto: %s", {k: v for k, v in result.items() if k != "periodo"})
    except Exception as e:  # nunca derruba a API por causa da reserva
        log.warning("Banco reserva não carregado: %s", e)
