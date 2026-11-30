import pandas as pd
import pytest

from src import pagina_termicas as t
from src.coleta_termicas import CAMPOS_TERMICOS, tratar_termicas


def test_termicas_por_hora_sem_somar_componentes():
    mes = pd.Period("2026-10", freq="M")
    hora = mes.start_time
    dados = pd.DataFrame([
        [hora, " NE ", 1, None, "A", 20.0, 3.0],
        [hora, "NE", None, "UTE.B", "B", 35.0, 7.0],
        [hora + pd.Timedelta(hours=1), "NE", None, "UTE.B", "B", None, 0.0],
    ], columns=CAMPOS_TERMICOS)
    agregado, _ = t.compactar_termicas(tratar_termicas(dados, mes))
    assert agregado[[t.GERACAO, t.FOM]].values.tolist() == [[55.0, 10.0]]
    antigo, _ = t.compactar_termicas(tratar_termicas(dados.drop(columns="val_despfom"), mes))
    assert antigo[t.FOM].isna().all()
    assert antigo[t.GERACAO].tolist() == [55.]
    with pytest.raises(ValueError, match="inconsistentes"):
        tratar_termicas(pd.concat([dados, dados.iloc[[0]]]), mes)


def test_corte_ene_dois_meios_periodos_mesmo_com_restricao_diferente():
    hora = pd.Timestamp("2026-10-01")
    meia = pd.Timedelta(minutes=30)
    dados = pd.DataFrame([
        [hora, "NE", "A", "ENE", 40.0],
        [hora + meia, "NE", "A", "CNF", 10.0],
        [hora, "NE", "B", "ENE", 20.0],
        [hora + pd.Timedelta(hours=1), "NE", "A", "ENE", 40.0],
        [hora + pd.Timedelta(hours=1) + meia, "NE", "A", "CNF", 10.0],
    ], columns=[t.INSTANTE, t.SUBSISTEMA, "id_ons", "cod_razaorestricao", "val_curtailment"])
    corte = t.compactar_corte_ene(dados)
    assert corte[t.CORTE].tolist() == [20.0]
    assert corte[t.INSTANTE].tolist() == [hora + pd.Timedelta(hours=1)]


def test_cruzamento_usa_intersecao_das_fontes():
    horas = pd.date_range("2026-10-01", periods=3, freq="h")
    base = pd.DataFrame({t.INSTANTE: horas, t.SUBSISTEMA: "NE", t.GERACAO: 20., t.FOM: 5.})
    corte = base[[t.INSTANTE, t.SUBSISTEMA]].assign(**{t.CORTE: 10.})
    cruzado = t.cruzar_horas(base, [corte.iloc[:2], corte.iloc[1:]])
    assert cruzado[t.INSTANTE].tolist() == [horas[1]]
    assert cruzado[t.CORTE].tolist() == [20.]
