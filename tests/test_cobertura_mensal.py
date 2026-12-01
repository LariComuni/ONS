from datetime import date
import json

import pandas as pd
import pytest

from scripts.planejar_fechamento_mensal import planejar
from src import cobertura_mensal as c


def mes(valor):
    return pd.Period(valor, "M")


def fixture_evt(raiz, *, lacuna=False, faixa_atual=False):
    p = raiz / "evt"
    p.mkdir(exist_ok=True)
    competencia = mes("2026-11")
    horas = c.grade(competencia, 60)
    df = pd.DataFrame((h, s, 1.0, 0.0) for h in horas for s in c.SUBSISTEMAS)
    df.columns = ("din_instante", "id_subsistema", "geracao_mwh", "energia_vertida_turbinavel_mwh")
    if lacuna:
        df = df.drop(index=377)
    if faixa_atual:
        df = df.iloc[:-4]
    path = p / f"{competencia}.parquet"
    df.to_parquet(path)
    meta = {"path": path.name, "bytes": path.stat().st_size, "rows": len(df),
            "min_timestamp": str(df.din_instante.min()), "max_timestamp": str(df.din_instante.max())}
    (p / "manifest.json").write_text(json.dumps({"schema_version": 1, "files": {str(competencia): meta}}))


def test_grade_e_calendario():
    fev = mes("2024-02")
    assert len(c.grade(fev, 30)) == 1392
    assert len(c.grade(fev, 60)) == 696
    bases = {"EOL": {fev}, "UFV": {fev}, "PLD": set()}
    assert c.competencias_pagina(date(2024, 2, 29), ("EOL", "UFV"), bases) == set()
    assert c.competencias_pagina(date(2024, 3, 1), ("EOL", "UFV"), bases) == {fev}
    assert c.competencias_pagina(date(2024, 3, 1), ("EOL", "PLD"), bases) == set()


def test_lacuna_entre_extremos():
    with pytest.raises(ValueError, match="meses indisponíveis"):
        c.validar_intervalo({mes("2026-09"), mes("2026-11")}, mes("2026-09"), mes("2026-11"))


@pytest.mark.parametrize("lacuna,parcial,esperado", [(False, False, True), (True, False, False), (False, True, False)])
def test_evt_exige_todas_as_horas_por_subsistema(tmp_path, lacuna, parcial, esperado):
    fixture_evt(tmp_path, lacuna=lacuna, faixa_atual=parcial)
    assert (mes("2026-11") in c.competencias_snapshot("EVT", raiz=tmp_path)) is esperado
    assert planejar(date(2026, 12, 1), ("EVT",), primeira=True, raiz=tmp_path) == "2026-11"
    assert planejar(date(2026, 12, 2), ("EVT",), primeira=False, raiz=tmp_path) == (None if esperado else "2026-11")


def test_virada_e_escopo(tmp_path):
    assert planejar(date(2027, 1, 1), ("EVT",), primeira=True, raiz=tmp_path) == "2026-12"
    assert planejar(date(2027, 2, 1), ("EVT",), primeira=True, raiz=tmp_path) is None


def test_pld_exige_quatro_precos_por_hora(tmp_path):
    competencia = mes("2026-11")
    linhas = [(202611, regiao, i + 1, hora.day, hora.hour, 57.31)
              for i, hora in enumerate(c.grade(competencia, 60))
              for regiao in c.MAPA_COLUNAS_SUBMERCADO]
    df = pd.DataFrame(linhas, columns=("MES_REFERENCIA", "SUBMERCADO",
                      "PERIODO_COMERCIALIZACAO", "DIA", "HORA", "PLD_HORA"))
    path = tmp_path / "pld_horario_2026.csv"
    df.to_csv(path, sep=";", index=False)
    assert c.competencias_pld(tmp_path) == {competencia}
    df.iloc[:-1].to_csv(path, sep=";", index=False)
    assert c.competencias_pld(tmp_path) == set()
