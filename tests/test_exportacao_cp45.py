from datetime import datetime, time
from io import BytesIO

import pandas as pd
import pytest
from openpyxl import load_workbook

from src import exportacao_cp45 as exportacao
from src.analise_cp45 import CENARIOS_CP45
from src.dados_pld import preparar_pld_aberto


@pytest.fixture
def recorte():
    horas = pd.to_datetime([
        "2025-12-31 23:00", "2026-01-01 00:00", "2026-06-30 23:00", "2026-07-01 00:00",
    ])
    base = pd.DataFrame({
        "din_instante": [horas[1], horas[0], horas[0], horas[2], horas[3]],
        "ativo": ["Solar A", "Solar A", "=Outro ativo", "Solar A", "Solar A"],
        "subsistema": ["SE", "SE", "NE", "SE", "SE"],
        "fonte": ["UFV", "UFV", "UFV", "UFV", "UFV"],
        "geracao_esperada_mwh": [0, 100, 300, 100, 200],
    })
    for i, cenario in enumerate(CENARIOS_CP45.values()):
        base[cenario["coluna_curtailment"]] = [0, 10 + i, 90 + i, 0, 0]
    pld = preparar_pld_aberto(pd.DataFrame([
        (hora, sub, (100 + i if h == 0 else 100))
        for h, hora in enumerate(horas[:3])
        for i, sub in enumerate(["SUDESTE", "SUL", "NORDESTE", "NORTE"] if h < 2 else ["NORTE"])
    ], columns=["DIN_INSTANTE", "SUBMERCADO", "PLD_HORA"]))
    return base, pld


def test_excel_cp45_tem_uma_linha_por_ativo_e_hora_e_cenarios_lado_a_lado(recorte):
    wb = load_workbook(BytesIO(exportacao.gerar_excel_horario_cp45(*recorte)))
    assert wb.sheetnames == ["Resultados horários", "Premissas"]
    folha = wb["Resultados horários"]
    cabecalho, outro, solar, zero, parcial, faltante = list(folha.values)
    assert folha.auto_filter.ref == "A1:Z6"
    assert folha.freeze_panes == "E2"
    assert cabecalho == (
        "Semestre", "Dia", "Hora", "Ativo/Usina", "Subsistema", "Fonte", "Descolamento PLD",
        "Curtailment Atual (MWh)", "Geração Esperada (MWh)", "Corte Atual (%)",
        *(rotulo for c in ("1A", "1B", "2A", "2B", "3A", "3B", "4A", "4B")
          for rotulo in (f"Corte {c} (%)", f"Curtailment {c} (MWh)")),
    )
    assert outro[:10] == ("H2/2025", datetime(2025, 12, 31), time(23), "=Outro ativo", "NE", "UFV", "Sim", 90, 300, .3)
    assert folha["D2"].data_type == "s"
    assert solar[:10] == ("H2/2025", datetime(2025, 12, 31), time(23), "Solar A", "SE", "UFV", "Sim", 10, 100, .1)
    for i in range(1, 9):
        corte, mwh = solar[8+2*i:10+2*i]
        assert mwh == 10 + i
        assert corte == pytest.approx(mwh / 100)
    assert zero[0] == parcial[0] == "H1/2026"
    assert faltante[0] == "H2/2026"
    assert zero[6] == "Não" and zero[9] is None and zero[10] is None
    assert parcial[6] == faltante[6] == "Sem dados"
    assert folha["J2"].number_format == "0.00%"
    assert folha["K2"].number_format == "0.00%"
    for planilha in wb.worksheets:
        assert all(celula.font.bold for celula in planilha[1])
        assert all(celula.fill.patternType is None for linha in planilha for celula in linha)
        assert not planilha["A2"].font.bold
    premissas = list(wb["Premissas"].values)
    assert premissas[0] == ("Cenário", "Pool de rateio", "Sub-cenário", "Regra da taxa de corte")
    assert [linha[2].split()[0] for linha in premissas[1:10]] == list(CENARIOS_CP45)
    assert "EVT positivo" in premissas[2][3]
    assert "ausência de PLD completo" in premissas[3][3]


def test_excel_cp45_nao_fabrica_horas():
    with pytest.raises(ValueError, match="não tem resultados"):
        exportacao.gerar_excel_horario_cp45(pd.DataFrame(), pd.DataFrame())


def test_excel_cp45_rejeita_chave_duplicada(recorte):
    base, pld = recorte
    with pytest.raises(ValueError, match="linhas horárias repetidas"):
        exportacao.gerar_excel_horario_cp45(pd.concat([base, base.iloc[[0]]]), pld)


def test_excel_cp45_rejeita_acima_do_limite(recorte, monkeypatch):
    monkeypatch.setattr(exportacao, "LIMITE_LINHAS_CP45", 4)
    with pytest.raises(ValueError, match="limite de linhas"):
        exportacao.gerar_excel_horario_cp45(*recorte)
