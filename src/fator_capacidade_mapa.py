"""Coleta mensal e leitura do cadastro compacto do Fator de Capacidade."""
from argparse import ArgumentParser
from datetime import datetime
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from .enriquecimento_geografico import COLUNAS_CADASTRO_FCAP, reduzir_fator_capacidade

CAMINHO_FCAP = Path(__file__).resolve().parents[1] / "data/fator_capacidade/ultimo_mes_completo.parquet"
CAMPOS_POTENCIA = ["id_ons", "din_instante", "val_capacidadeinstalada"]
CAMPOS = COLUNAS_CADASTRO_FCAP + CAMPOS_POTENCIA
URL = ("https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/fator_capacidade_2_di/"
       "FATOR_CAPACIDADE-2_{ano}_{mes:02d}.parquet")


class MesIncompleto(ValueError):
    pass


def identidade_fator_capacidade(caminho=None):
    try:
        st = Path(caminho or CAMINHO_FCAP).stat()
    except FileNotFoundError:
        return None
    return st.st_mtime_ns, st.st_size


def ultimas_capacidades(fcap):
    """Seleciona o último valor válido com identidade inequívoca."""
    campos = ["nom_usina_conjunto", *CAMPOS_POTENCIA]
    if not set(campos).issubset(fcap.columns):
        return pd.DataFrame(columns=["nome", *CAMPOS_POTENCIA])

    base = fcap[campos].copy()
    base["nome"] = base["nom_usina_conjunto"].astype("string").str.strip().str.casefold()
    base["id_ons"] = base["id_ons"].astype("string").str.strip().str.upper().replace({"": pd.NA, "-": pd.NA})
    base["din_instante"] = pd.to_datetime(base["din_instante"], errors="coerce")
    mw = "val_capacidadeinstalada"
    base[mw] = pd.to_numeric(base[mw].astype("string").str.strip().str.replace(",", ".", regex=False),
                            errors="coerce").astype("float64")
    base = base[base["nome"].notna() & base["nome"].ne("")]
    ids_por_nome = base.groupby("nome", observed=True)["id_ons"].nunique()
    base = base[~base["nome"].isin(ids_por_nome[ids_por_nome.ne(1)].index)]
    base = base[base["id_ons"].notna() & base["din_instante"].notna()
                & base[mw].ge(0) & base[mw].lt(float("inf"))]
    ultimo = base.groupby("nome", observed=True)["din_instante"].transform("max")
    ultimos = base.loc[base["din_instante"].eq(ultimo), ["nome", *CAMPOS_POTENCIA]].drop_duplicates()
    return ultimos[~ultimos["nome"].duplicated(keep=False)]


def compactar_fator_capacidade(fcap, competencia):
    """Exige as horas do mês em cada fonte, sem fixar a lista de usinas."""
    mes = pd.Period(competencia, freq="M")
    horas = pd.date_range(mes.start_time, (mes + 1).start_time, freq="h", inclusive="left")
    instante = pd.to_datetime(fcap["din_instante"], errors="coerce")
    if instante.isna().any() or not instante.isin(horas).all():
        raise MesIncompleto(f"{mes}: horários inválidos ou fora da competência.")
    tipos = fcap["nom_tipousina"].astype("string").str.strip().str.casefold()
    for tipo in ("eólica", "solar"):
        observadas = pd.DatetimeIndex(instante[tipos.eq(tipo)].unique())
        faltam = len(horas.difference(observadas))
        if faltam:
            raise MesIncompleto(f"{mes}: faltam {faltam}/{len(horas)} horas para {tipo}.")

    cadastro = reduzir_fator_capacidade(fcap)
    # Usa o mesmo universo e a mesma normalização geográfica do Mapa.
    geo = fcap[COLUNAS_CADASTRO_FCAP].copy()
    chave_geo = "nom_usina_conjunto_lc"
    geo[chave_geo] = geo["nom_usina_conjunto"].astype("string").str.strip().str.lower()
    geo = geo.loc[geo[chave_geo].notna() & geo[chave_geo].ne("")].drop_duplicates(chave_geo)
    resultado = cadastro.merge(geo[[chave_geo, "nom_usina_conjunto"]], on=chave_geo,
                                how="inner", validate="one_to_one")
    resultado["nome"] = resultado["nom_usina_conjunto"].astype("string").str.strip().str.casefold()
    resultado = resultado.merge(ultimas_capacidades(fcap), on="nome", how="left", validate="one_to_one")
    if resultado.empty or not resultado["val_capacidadeinstalada"].notna().any():
        raise ValueError("Cadastro do ONS vazio ou sem nenhuma potência instalada.")
    resultado["competencia"] = str(mes)
    return resultado[CAMPOS + ["competencia"]].sort_values("nom_usina_conjunto").reset_index(drop=True)


def ler_fator_capacidade_mapa(caminho=None):
    df = pd.read_parquet(Path(caminho or CAMINHO_FCAP))
    faltam = set(CAMPOS + ["competencia"]).difference(df.columns)
    if df.empty or faltam or df["competencia"].isna().any() or df["competencia"].nunique() != 1:
        raise ValueError("Cadastro compacto do Fator de Capacidade inválido.")
    mes = pd.Period(str(df["competencia"].iat[0]), freq="M")
    return df, mes.year, mes.month


def atualizar(caminho=None, hoje=None, entrada=None):
    """Mantém a versão anterior em qualquer falha; troca apenas após validar."""
    caminho = Path(caminho or CAMINHO_FCAP)
    hoje = hoje or datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    alvo = pd.Period(hoje, freq="M") - 1
    if caminho.exists():
        _, ano, mes = ler_fator_capacidade_mapa(caminho)
        if pd.Period(year=ano, month=mes, freq="M") >= alvo:
            return "Base já atualizada; nenhuma coleta necessária."

    if entrada:
        origem = Path(entrada)
    else:
        resposta = requests.get(URL.format(ano=alvo.year, mes=alvo.month), timeout=(10, 90))
        if resposta.status_code == 404:
            raise MesIncompleto(f"{alvo}: arquivo ainda não disponibilizado pelo ONS.")
        resposta.raise_for_status()
        origem = BytesIO(resposta.content)

    original = pd.read_parquet(origem, columns=CAMPOS + ["nom_tipousina"])
    compacto = compactar_fator_capacidade(original, alvo)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=caminho.parent, suffix=".parquet", delete=False) as arq:
        temporario = Path(arq.name)
    try:
        compacto.to_parquet(temporario, index=False, compression="zstd")
        salvo, ano, mes = ler_fator_capacidade_mapa(temporario)
        pd.testing.assert_frame_equal(salvo, compacto)
        assert (ano, mes) == (alvo.year, alvo.month)
        temporario.replace(caminho)
    finally:
        temporario.unlink(missing_ok=True)
    return f"{alvo}: {len(original):,} registros horários reduzidos a {len(compacto):,} ativos."


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--entrada", help="Parquet do ONS já baixado, para validação local.")
    parser.add_argument("--saida", type=Path, help="Caminho alternativo para testes locais.")
    args = parser.parse_args()
    try:
        print(atualizar(caminho=args.saida, entrada=args.entrada))
    except MesIncompleto as exc:
        print(f"::warning::{exc} O cadastro anterior foi mantido; a rotina tentará novamente.")


if __name__ == "__main__":
    main()
