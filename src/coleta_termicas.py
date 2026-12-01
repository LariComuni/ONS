"""Contrato do snapshot térmico mensal; sem dependência de Streamlit ou rede."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ_TERMICAS = Path(__file__).resolve().parents[1] / "data" / "termicas"
ANO_INICIAL = 2024
ANO_FINAL = 2026

PREFIXO = ("https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/"
           "geracao_termica_despacho_2_ho/GERACAO_TERMICA_DESPACHO-2_")
INSTANTE = "din_instante"
SUBSISTEMA = "id_subsistema"
SUBSISTEMAS = ["N", "NE", "SE", "S"]
CAMPOS_TERMICOS = [INSTANTE, SUBSISTEMA, "cod_usinaplanejamento", "ceg", "nom_usina",
                   "val_verifgeracao", "val_despfom"]
CAMPO_MERITO = "val_verifordemdemeritoacimadainflex"
CAMPOS_OPCIONAIS = ("val_despfom", CAMPO_MERITO)
COLUNAS_LEGADAS = [*CAMPOS_TERMICOS, "_usina_id"]
COLUNAS_SNAPSHOT = [*COLUNAS_LEGADAS, CAMPO_MERITO]


def tratar_termicas(dados, periodo):
    """Padroniza registros de usina/hora sem imputar dados ausentes."""
    dados = dados.copy()
    for coluna in CAMPOS_OPCIONAIS:
        if coluna not in dados:
            dados[coluna] = np.nan
    dados = dados[[*CAMPOS_TERMICOS, CAMPO_MERITO]].copy()
    dados[INSTANTE] = pd.to_datetime(dados[INSTANTE], errors="raise")
    dados[SUBSISTEMA] = dados[SUBSISTEMA].astype("string").str.strip()
    dados["nom_usina"] = dados["nom_usina"].astype("string").str.strip().replace("", pd.NA)
    # O ONS publicou algumas usinas sem código de planejamento, mas com CEG.
    ceg = dados["ceg"].astype("string").str.strip().str.upper().replace({"": pd.NA, "-": pd.NA})
    codigo = dados["cod_usinaplanejamento"].astype("string").str.strip().str.replace(r"\.0$", "", regex=True)
    dados["_usina_id"] = ("ONS:" + codigo.replace("", pd.NA)).fillna("CEG:" + ceg)
    dados["_usina_id"] = dados["_usina_id"].fillna("NOME:" + dados["nom_usina"].str.upper())
    if (dados.empty or dados[INSTANTE].isna().any()
            or not dados[INSTANTE].eq(dados[INSTANTE].dt.floor("h")).all()
            or not dados[INSTANTE].dt.to_period("M").eq(periodo).all()
            or not dados[SUBSISTEMA].isin(SUBSISTEMAS).all()
            or dados["_usina_id"].isna().any()
            or dados.duplicated([INSTANTE, SUBSISTEMA, "_usina_id"]).any()):
        raise ValueError("datas, usinas ou chaves horárias inconsistentes")

    for coluna in ("val_verifgeracao", *CAMPOS_OPCIONAIS):
        original = dados[coluna]
        numero = pd.to_numeric(original, errors="coerce").astype("float64")
        # Campos vazios continuam nulos; textos inesperados e infinitos não passam.
        preenchido = original.notna() & original.astype("string").str.strip().ne("").fillna(False)
        if (preenchido & ~np.isfinite(numero)).any():
            raise ValueError(f"Valor inválido em {coluna}")
        if coluna == CAMPO_MERITO and (numero < 0).any():
            raise ValueError(f"Valor negativo em {coluna}")
        dados[coluna] = numero
    if not dados["val_verifgeracao"].notna().any():
        raise ValueError("Arquivo sem nenhum registro de geração verificada")
    return dados[COLUNAS_SNAPSHOT].sort_values([INSTANTE, SUBSISTEMA, "_usina_id"],
                                              ignore_index=True)


def sha256(payload):
    return hashlib.sha256(payload).hexdigest()


def abrir_manifesto(raiz=None):
    raiz = Path(raiz) if raiz is not None else RAIZ_TERMICAS
    raw = (raiz / "manifest.json").read_bytes()
    manifesto = json.loads(raw)
    if (not isinstance(manifesto, dict) or manifesto.get("schema_version") != 1
            or manifesto.get("dataset") != "TERMICAS"
            or manifesto.get("interval_minutes") != 60
            or not isinstance(manifesto.get("files"), dict)):
        raise ValueError("Manifesto térmico fora do contrato")
    return manifesto, sha256(raw)


def ler_snapshot_mes(competencia, manifesto, raiz=None):
    raiz = Path(raiz) if raiz is not None else RAIZ_TERMICAS
    chave = str(competencia)
    meta = manifesto["files"].get(chave)
    if not meta:
        raise FileNotFoundError(f"Parquet térmico de {chave} ainda não publicado")
    esperado = f"{chave}.parquet"
    if meta["path"] != esperado:
        raise ValueError(f"Caminho divergente no manifesto térmico: {chave}")
    from io import BytesIO

    payload = (raiz / esperado).read_bytes()
    if len(payload) != meta["bytes"] or sha256(payload) != meta["sha256"]:
        raise ValueError(f"Arquivo térmico divergente do manifesto: {chave}")
    dados = pd.read_parquet(BytesIO(payload), engine="pyarrow")
    if (list(dados.columns) not in (COLUNAS_LEGADAS, COLUNAS_SNAPSHOT) or len(dados) != meta["rows"]
            or dados.empty or not dados[INSTANTE].dt.to_period("M").eq(competencia).all()):
        raise ValueError(f"Conteúdo térmico fora do contrato: {chave}")
    # Snapshots anteriores continuam usáveis no Panorama, sem estimar mérito.
    if CAMPO_MERITO not in dados:
        dados[CAMPO_MERITO] = np.nan
    return dados
