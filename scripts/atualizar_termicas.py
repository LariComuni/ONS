"""Publica um Parquet térmico por mês e um manifesto verificável."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import pandas as pd
import pyarrow.parquet as pq
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import coleta_termicas as t


class MesIndisponivel(RuntimeError):
    pass


def competencia(valor):
    try:
        mes = pd.Period(valor, freq="M")
        if str(mes) == valor and t.ANO_INICIAL <= mes.year <= t.ANO_FINAL:
            return mes
    except (TypeError, ValueError):
        pass
    raise argparse.ArgumentTypeError("Use YYYY-MM, entre 2024 e 2026.")


def recentes(atual, n=3):
    if n < 1:
        raise ValueError("Informe pelo menos um mês fechado")
    inicio = max(atual - n, pd.Period(f"{t.ANO_INICIAL}-01", "M"))
    fim = min(atual, pd.Period(f"{t.ANO_FINAL}-12", "M"))
    return list(pd.period_range(inicio, fim, freq="M"))


def baixar(session, mes):
    url = f"{t.PREFIXO}{mes.year}_{mes.month:02d}.parquet"
    with session.get(url, timeout=(10, 45)) as resposta:
        if resposta.status_code == 404:
            raise MesIndisponivel(f"Parquet de {mes} ainda não publicado")
        resposta.raise_for_status()
        return resposta.content, {"source_url": url, "last_modified": resposta.headers.get("Last-Modified")}


def tratar(payload, mes):
    arquivo = pq.ParquetFile(BytesIO(payload))
    colunas = [c for c in (*t.CAMPOS_TERMICOS, t.CAMPO_MERITO)
               if c not in t.CAMPOS_OPCIONAIS or c in arquivo.schema.names]
    bruto = arquivo.read(columns=colunas).to_pandas()
    return t.tratar_termicas(bruto, mes), "val_despfom" in colunas


def executar(output, meses, atual, loader=baixar):
    meses = sorted(set(meses))
    if not meses:
        return None
    if any(not t.ANO_INICIAL <= m.year <= t.ANO_FINAL or m > atual for m in meses):
        raise ValueError("Competência térmica fora do escopo ou no futuro")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    manifest_path = output / "manifest.json"
    old = t.abrir_manifesto(output)[0] if manifest_path.exists() else {}
    entries = dict(old.get("files", {}))
    for chave, meta in entries.items():
        competencia(chave)
        esperado = f"{chave}.parquet"
        if meta["path"] != esperado or t.sha256((output / esperado).read_bytes()) != meta["sha256"]:
            raise ValueError(f"Snapshot anterior corrompido: {chave}")
    if {p.name for p in output.glob("*.parquet")} != {f"{m}.parquet" for m in entries}:
        raise ValueError("O diretório contém Parquets sem manifesto")
    method = t.sha256((ROOT / "src/coleta_termicas.py").read_bytes() + Path(__file__).read_bytes())
    ausente = []
    with TemporaryDirectory(dir=output, prefix=".termicas-stage-") as tmp, requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=Retry(
            total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET"])))
        stage = Path(tmp)
        for mes in meses:
            chave = str(mes)
            print(f"Térmicas {chave}", flush=True)
            try:
                payload, origem = loader(session, mes)
            except MesIndisponivel:
                if mes != atual or chave in entries:
                    raise
                ausente.append(chave)
                print(f"{chave} ainda não publicado pelo ONS; não preenchido com zero", flush=True)
                continue
            digest = t.sha256(payload)
            anterior = entries.get(chave, {})
            if anterior.get("source_sha256") == digest and anterior.get("treatment_sha256") == method:
                entries[chave] = {**anterior, "month_in_progress": mes == atual}
                continue
            dados, tem_fom = tratar(payload, mes)
            destino = stage / f"{chave}.parquet"
            dados.to_parquet(destino, engine="pyarrow", compression="zstd", index=False)
            pd.testing.assert_frame_equal(dados, pd.read_parquet(destino, engine="pyarrow"))
            if destino.stat().st_size >= 95 * 1024 ** 2:
                raise ValueError(f"Parquet térmico muito grande: {chave}")
            hora = dados[t.INSTANTE]
            horas_sub = dados.groupby(t.SUBSISTEMA)[t.INSTANTE].nunique()
            entries[chave] = {**origem, "path": destino.name, "rows": len(dados),
                              "bytes": destino.stat().st_size, "sha256": t.sha256(destino.read_bytes()),
                              "source_sha256": digest, "source_bytes": len(payload),
                              "treatment_sha256": method, "month_in_progress": mes == atual,
                              "min_timestamp": hora.min().isoformat(), "max_timestamp": hora.max().isoformat(),
                              "hours_by_subsystem": {str(s): int(n) for s, n in horas_sub.items()},
                              "has_out_of_merit_dispatch": tem_fom,
                              "null_verified_merit_above_inflexibility": int(dados[t.CAMPO_MERITO].isna().sum()),
                              "negative_verified_merit_above_inflexibility": int(dados[t.CAMPO_MERITO].lt(0).sum()),
                              "null_verified_generation": int(dados["val_verifgeracao"].isna().sum()),
                              "null_out_of_merit_dispatch": int(dados["val_despfom"].isna().sum())}
        manifesto = {"schema_version": 1, "dataset": "TERMICAS", "interval_minutes": 60,
                     "allowed_years": list(range(t.ANO_INICIAL, t.ANO_FINAL + 1)),
                     "files": dict(sorted(entries.items())),
                     "unavailable_current_month": ausente}
        if manifesto == {k: v for k, v in old.items() if k != "updated_at"}:
            print("Snapshot térmico sem alterações.", flush=True)
            return old
        manifesto["updated_at"] = datetime.now(timezone.utc).isoformat()
        novo = stage / "manifest.json"
        novo.write_text(json.dumps(manifesto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        # Nenhum arquivo publicado até que todas as competências tenham sido validadas.
        for candidato in sorted(stage.glob("*.parquet")):
            os.replace(candidato, output / candidato.name)
        os.replace(novo, manifest_path)
    return manifesto


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inicio", type=competencia)
    parser.add_argument("--fim", type=competencia)
    parser.add_argument("--meses-fechados", type=int, default=3)
    parser.add_argument("--output", type=Path, default=t.RAIZ_TERMICAS)
    args = parser.parse_args()
    if bool(args.inicio is not None) != bool(args.fim is not None):
        parser.error("Informe início e fim juntos.")
    if args.inicio is not None and args.inicio > args.fim:
        parser.error("O mês inicial deve ser anterior ou igual ao final.")
    atual = pd.Period(datetime.now(ZoneInfo("America/Sao_Paulo")).date(), "M")
    meses = list(pd.period_range(args.inicio, args.fim)) if args.inicio is not None else recentes(atual, args.meses_fechados)
    if not meses:
        print("Nenhuma competência dentro de 2024–2026 para atualizar.")
        return
    executar(args.output, meses, atual)


if __name__ == "__main__":
    main()
