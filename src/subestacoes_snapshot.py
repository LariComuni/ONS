"""Publica apenas a cópia mais recente e válida do cadastro do ONS."""
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile

import pandas as pd
import requests

URL_SUBESTACAO = (
    "https://ons-aws-prod-opendata.s3.amazonaws.com/"
    "dataset/subestacao/SUBESTACAO.xlsx"
)
ARQUIVO_SUBESTACOES = (
    Path(__file__).resolve().parents[1] / "data" / "subestacoes" / "SUBESTACAO.xlsx"
)
COLUNAS = {
    "id_subsistema", "nom_subsistema", "id_estado", "nom_estado",
    "nom_agente_principal", "id_subestacao", "nom_subestacao",
    "val_niveltensao", "id_estacao", "num_barra", "val_latitude", "val_longitude",
}


def validar_cadastro(conteudo):
    try:
        dados = pd.read_excel(BytesIO(conteudo), engine="openpyxl")
    except (BadZipFile, KeyError, OSError, ValueError) as erro:
        raise ValueError("O ONS não retornou um arquivo XLSX válido.") from erro
    faltantes = COLUNAS - set(dados.columns)
    if faltantes:
        raise ValueError(f"Colunas ausentes: {sorted(faltantes)}")
    lat = pd.to_numeric(dados["val_latitude"], errors="coerce")
    lon = pd.to_numeric(dados["val_longitude"], errors="coerce")
    coord = lat.between(-35, 6) & lon.between(-75, -28)
    if not coord.any() or dados.loc[coord, "id_subestacao"].nunique() < 100:
        raise ValueError("Quantidade insuficiente de subestações georreferenciadas.")
    return dados


def atualizar(destino=ARQUIVO_SUBESTACOES):
    resposta = requests.get(URL_SUBESTACAO, timeout=(10, 60))
    resposta.raise_for_status()
    conteudo = resposta.content
    novo = validar_cadastro(conteudo)
    if destino.exists():
        try:
            anterior = validar_cadastro(destino.read_bytes())
        except (ValueError, OSError):
            anterior = None
        if anterior is not None:
            if len(novo) < 0.85 * len(anterior):
                raise ValueError("Cadastro recebido perdeu mais de 15% das linhas; cópia anterior preservada.")
            if novo.equals(anterior):
                print("Cadastro sem alterações; cópia atual preservada.")
                return
    destino.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destino.parent, delete=False) as arquivo:
        temporario = Path(arquivo.name)
        try:
            arquivo.write(conteudo)
            arquivo.close()
            temporario.replace(destino)
        finally:
            temporario.unlink(missing_ok=True)
    print(f"Cadastro atualizado: {len(novo)} registros; {novo['id_subestacao'].nunique()} subestações.")


if __name__ == "__main__":
    atualizar()
