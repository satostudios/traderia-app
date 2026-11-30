"""
Gera o arquivo do banco reserva a partir de um backup completo do banco
(formato `traderia-db-json`, criado por `backend.scripts.db_json_backup --export`).

Só leva dados de mercado: relatórios diários, respostas das IAs e Best Tips.
Usuários, carteiras, aceites de termos, histórico de alterações e chaves de IA
ficam de fora.

Formato de saída (JSON Lines comprimido com xz):
    linha 1: cabeçalho (versão, origem, período, contagens e a lista de pipeline_ids)
    demais:  um relatório por linha, já com as respostas das IAs e os Best Tips dele

Assim o backend lê o cabeçalho sem abrir o resto e importa um relatório por vez,
sem carregar dezenas de MB na memória.

Uso:
    python -m backend.scripts.build_reserve_dataset --source backups/traderia_db_export.json
    python -m backend.scripts.build_reserve_dataset --source export.json --out backend/data/reserva/traderia_reserva_v1.jsonl.xz
"""
from __future__ import annotations

import argparse
import hashlib
import json
import lzma
from collections import defaultdict
from pathlib import Path

FORMAT = "traderia-reserva"
VERSION = 1
TAG = "reserva_v1"
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "data" / "reserva" / "traderia_reserva_v1.jsonl.xz"
KEEP = ("daily_reports", "ai_responses", "best_tips")


def _value(v):
    return v["value"] if isinstance(v, dict) and "__type__" in v else v


def is_synthetic(report_json: dict) -> bool:
    return bool(((report_json.get("mlops") or {}).get("synthetic_backfill") or {}).get("enabled"))


def build(source: Path, out: Path) -> dict:
    raw = source.read_bytes()
    payload = json.loads(raw)
    if payload.get("format") != "traderia-db-json" or payload.get("version") != 1:
        raise ValueError("Esperado um backup no formato traderia-db-json versão 1.")
    tables = {t["name"]: t for t in payload["tables"]}
    missing = [n for n in KEEP if n not in tables]
    if missing:
        raise ValueError(f"Tabelas ausentes no backup: {missing}")

    reports = sorted(tables["daily_reports"]["rows"],
                     key=lambda r: (_value(r["report_date"]), _value(r["generated_at"]), r["pipeline_id"]))
    by_report_ai: dict[int, list] = defaultdict(list)
    seen_ai: set[tuple] = set()
    for row in tables["ai_responses"]["rows"]:
        key = (row["pipeline_id"], row["provider"])
        if key in seen_ai:
            continue
        seen_ai.add(key)
        by_report_ai[row["report_id"]].append({k: v for k, v in row.items() if k not in ("id", "report_id")})
    by_report_tips: dict[int, list] = defaultdict(list)
    for row in tables["best_tips"]["rows"]:
        by_report_tips[row["report_id"]].append({k: v for k, v in row.items() if k not in ("id", "report_id")})

    dates = [_value(r["report_date"])[:10] for r in reports]
    header = {
        "format": FORMAT, "version": VERSION, "tag": TAG,
        "descricao": "Banco reserva de análises de mercado: relatórios diários, respostas das IAs e Best Tips. "
                     "Os dias marcados em mlops.synthetic_backfill são simulados; os demais vieram de execuções reais.",
        "origem": {"arquivo": source.name, "formato": payload["format"], "exportado_em": payload.get("exported_at"),
                   "sha256": hashlib.sha256(raw).hexdigest(),
                   "tabelas_omitidas": sorted(n for n in tables if n not in KEEP)},
        "periodo": {"inicio": min(dates), "fim": max(dates)} if dates else None,
        "contagem": {
            "relatorios": len(reports),
            "simulados": sum(is_synthetic(r["report_json"]) for r in reports),
            "reais": sum(not is_synthetic(r["report_json"]) for r in reports),
            "respostas_ia": sum(len(v) for v in by_report_ai.values()),
            "best_tips": sum(len(v) for v in by_report_tips.values()),
        },
        "pipeline_ids": [r["pipeline_id"] for r in reports],
    }
    lines = [json.dumps(header, ensure_ascii=False, separators=(",", ":"))]
    from backend.reserve.service import fix_synthetic_volatility
    for r in reports:
        fix_synthetic_volatility(r["report_json"])
        bundle = {
            "report": {k: v for k, v in r.items() if k != "id"},
            "ai_responses": by_report_ai.get(r["id"], []),
            "best_tips": by_report_tips.get(r["id"], []),
        }
        lines.append(json.dumps(bundle, ensure_ascii=False, separators=(",", ":")))
    data = ("\n".join(lines) + "\n").encode("utf-8")

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_bytes(lzma.compress(data, preset=9 | lzma.PRESET_EXTREME))
    tmp.replace(out)
    return {"arquivo": str(out), "mb": round(out.stat().st_size / 1e6, 2),
            "periodo": header["periodo"], "contagem": header["contagem"]}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, help="backup completo (traderia-db-json)")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help=f"arquivo de saída (padrão: {DEFAULT_OUT})")
    args = ap.parse_args()
    print(json.dumps(build(Path(args.source), Path(args.out)), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
