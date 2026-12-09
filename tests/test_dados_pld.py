import csv

import pytest

from src.dados_pld import ler_csv_pld


@pytest.mark.parametrize("separador", [",", ";"])
def test_leitor_pld_aceita_os_dois_separadores(tmp_path, separador):
    caminho = tmp_path / "pld_horario_2026.csv"
    with caminho.open("w", encoding="utf-8-sig", newline="") as arquivo:
        gravar = csv.writer(arquivo, delimiter=separador, quoting=csv.QUOTE_ALL)
        gravar.writerow([
            "_id", " mes_referencia ", "SUBMERCADO", "PERIODO_COMERCIALIZACAO",
            "DIA", "HORA", "PLD_HORA", "OBS",
        ])
        gravar.writerow([1, 202611, "NORTE", 1, 1, 0, 123.45, "com vírgula, e ponto e vírgula;"])

    base = ler_csv_pld(caminho)
    assert base.loc[0, "MES_REFERENCIA"] == 202611
    assert base.loc[0, "PLD_HORA"] == pytest.approx(123.45)
    assert base.loc[0, "OBS"] == "com vírgula, e ponto e vírgula;"


def test_leitor_pld_rejeita_cabecalho_incompleto(tmp_path):
    caminho = tmp_path / "pld_horario_2026.csv"
    caminho.write_text("DIA,HORA,PLD_HORA\n1,0,123.45\n", encoding="utf-8")
    with pytest.raises(ValueError, match="cabeçalho de PLD inválido"):
        ler_csv_pld(caminho)
