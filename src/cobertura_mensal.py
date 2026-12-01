"""Competências fechadas com cobertura temporal comprovada nos arquivos locais."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .dados_pld import carregar_bases_pld, MAPA_COLUNAS_SUBMERCADO, preparar_pld_aberto

INICIO_UFV = pd.Period("2024-04", "M")
SUBSISTEMAS = ("N", "NE", "SE", "S")
FONTES = ("EOL", "UFV", "EVT", "TERMICAS", "PLD")
DADOS = Path(__file__).resolve().parents[1] / "data"


def grade(mes, minutos):
    return pd.date_range(mes.start_time, (mes + 1).start_time,
                         freq=f"{minutos}min", inclusive="left")


def _arquivo_completo(caminho, meta, mes, fonte):
    if not isinstance(meta, dict) or caminho.stat().st_size != meta["bytes"]:
        return False
    minutos = 30 if fonte in ("EOL", "UFV") else 60
    esperado = grade(mes, minutos)
    # Primeira triagem sem descomprimir o arquivo; a grade abaixo detecta buracos internos.
    if (pd.Timestamp(meta["min_timestamp"]) != esperado[0]
            or pd.Timestamp(meta["max_timestamp"]) != esperado[-1]):
        return False
    colunas = ["din_instante", "id_subsistema"]
    if fonte in ("EOL", "UFV"):
        colunas.extend(["val_curtailment", "val_geracao_esperada"])
    if fonte == "EOL" and str(mes) == "2025-06":
        colunas.append("id_ons")
    if fonte == "TERMICAS":
        colunas.append("val_verifgeracao")
    if fonte == "EVT":
        colunas.extend(["geracao_mwh", "energia_vertida_turbinavel_mwh"])
    pf = pq.ParquetFile(caminho)
    if pf.metadata.num_rows != meta["rows"]:
        return False
    df = pf.read(columns=colunas).to_pandas()
    idx = pd.DatetimeIndex(df["din_instante"])
    if idx.hasnans or not idx.isin(esperado).all() or df["id_subsistema"].isna().any():
        return False
    valores = [c for c in colunas if c.startswith("val_") or c.endswith("_mwh")]
    if not np.isfinite(df[valores].to_numpy(dtype=float)).all():
        return False
    # EVT e térmicas cobrem os 4 subsistemas. Nas renováveis há regiões que
    # não possuem ativos cadastrados para certas competências históricas.
    grupos = df.groupby("id_subsistema", observed=True)["din_instante"].nunique()
    exigidos = set(SUBSISTEMAS)
    if fonte == "UFV":
        exigidos = {"NE", "SE"} | set(grupos.index)
    if fonte == "EOL" and mes < pd.Period("2025-07", "M"):
        exigidos = {"N", "NE", "S"} | set(grupos.index)
        # Primeira aparição do conjunto no histórico do ONS. A exceção é
        # restrita àquele ID e ao trecho integral efetivamente publicado.
        if str(mes) == "2025-06":
            se = df[df["id_subsistema"].eq("SE")]
            if (set(se["id_ons"].unique()) == {"CJU_BASDA1"}
                    and pd.DatetimeIndex(se["din_instante"].unique()).sort_values()
                    .equals(esperado[esperado >= pd.Timestamp("2025-06-24")])):
                exigidos.remove("SE")
    return (set(grupos.index).issubset(SUBSISTEMAS)
            and all(grupos.get(s, 0) == len(esperado) for s in exigidos))


def competencias_snapshot(fonte, mes_alvo=None, raiz=DADOS):
    """Identifica meses íntegros (a data de corte do calendário é aplicada à parte)."""
    raiz = Path(raiz) / {"EVT": "evt", "TERMICAS": "termicas"}.get(fonte, "curtailment")
    try:
        manifesto = json.loads((raiz / "manifest.json").read_text())
        if manifesto["schema_version"] != 1:
            return frozenset()
        arquivos = manifesto["files"]
        if not isinstance(arquivos, dict):
            return frozenset()
    except (OSError, ValueError, KeyError, TypeError):
        return frozenset()
    meses = set()
    for chave, meta in arquivos.items():
        try:
            if fonte in ("EOL", "UFV"):
                if not chave.startswith(fonte + "/") or not chave.endswith(".parquet"):
                    continue
                nome = chave.removeprefix(fonte + "/").removesuffix(".parquet")
                relativo = chave
            else:
                nome = chave
                relativo = f"{chave}.parquet"
                if meta["path"] != relativo:
                    continue
            mes = pd.Period(nome, "M")
            if str(mes) != nome or not 2024 <= mes.year <= 2026:
                continue
            if mes_alvo is not None and mes != mes_alvo:
                continue
            if _arquivo_completo(raiz / relativo, meta, mes, fonte):
                meses.add(mes)
        except (OSError, KeyError, TypeError, ValueError, OverflowError):
            continue
    return frozenset(meses)


def competencias_pld(pasta=None):
    try:
        base, _ = carregar_bases_pld(**({"pasta_pld": pasta} if pasta is not None else {}))
        aberto = preparar_pld_aberto(base).set_index("DIN_INSTANTE")
    except (OSError, ValueError, KeyError, TypeError):
        return frozenset()
    colunas = list(MAPA_COLUNAS_SUBMERCADO.values())
    return frozenset(
        mes for mes, parte in aberto.groupby(aberto.index.to_period("M"))
        if parte.index.equals(grade(mes, 60))
        and np.isfinite(parte[colunas].to_numpy(dtype=float)).all()
    )


def competencias_pagina(hoje, fontes, cobertura):
    anterior = pd.Period(hoje, "M") - 1
    conjuntos = [cobertura.get(f, frozenset()) for f in fontes]
    return frozenset(m for m in set.intersection(*(set(c) for c in conjuntos))
                     if m <= anterior) if conjuntos else frozenset()


def validar_intervalo(meses, inicio, fim):
    if inicio > fim:
        raise ValueError("O mês inicial não pode ser posterior ao mês final.")
    if not set(pd.period_range(inicio, fim, freq="M")).issubset(meses):
        raise ValueError("Escolha um período sem meses indisponíveis entre o início e o fim.")


def estado_dados(raiz, glob):
    raiz = Path(raiz)
    return tuple((p.name, p.stat().st_size, p.stat().st_mtime_ns)
                 for p in sorted(raiz.glob(glob)) if p.is_file())


def estados_fonte(fonte, raiz=DADOS):
    pasta = Path(raiz) / {"EVT": "evt", "TERMICAS": "termicas"}.get(fonte, "curtailment")
    subpasta = pasta / fonte if fonte in ("EOL", "UFV") else pasta
    return (*estado_dados(pasta, "manifest.json"), *estado_dados(subpasta, "*.parquet"))
