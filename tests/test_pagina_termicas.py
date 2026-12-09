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


def test_corte_ene_preserva_registro_invalido_e_ignora_meia_hora():
    hora = pd.Timestamp("2026-10-01")
    meia = pd.Timedelta(minutes=30)
    dados = pd.DataFrame([
        [hora, "NE", "A", "ENE", 40.0],
        [hora + meia, "NE", "A", "CNF", 10.0],
        [hora, "NE", "B", "ENE", float("nan")],
        [hora + pd.Timedelta(hours=1), "NE", "A", "ENE", 40.0],
        [hora + pd.Timedelta(hours=1) + meia, "NE", "A", "CNF", 10.0],
    ], columns=[t.INSTANTE, t.SUBSISTEMA, "id_ons", "cod_razaorestricao", "val_curtailment"])
    corte = t.compactar_corte_ene(dados)
    assert pd.isna(corte[t.CORTE].iloc[0])
    assert corte[t.CORTE].iloc[1] == 20.0
    assert corte[t.INSTANTE].tolist() == [hora, hora + pd.Timedelta(hours=1)]


def test_cruzamento_preenche_apenas_chaves_ausentes():
    horas = pd.date_range("2026-10-01", periods=3, freq="h")
    base = pd.DataFrame({t.INSTANTE: horas, t.SUBSISTEMA: "NE", t.GERACAO: 20., t.FOM: 5.})
    corte = base[[t.INSTANTE, t.SUBSISTEMA]].assign(**{t.CORTE: 10.})
    cruzado = t.cruzar_horas(base, [corte.iloc[:2], corte.iloc[1:]])
    assert cruzado[t.INSTANTE].tolist() == list(horas)
    assert cruzado[t.CORTE].tolist() == [10., 20., 10.]
    corte.loc[1, t.CORTE] = float("nan")
    assert pd.isna(t.cruzar_horas(base, [corte])[t.CORTE].iloc[1])


def test_painel_despacho_distribui_energia_e_preserva_lacuna():
    import pandas as pd
    from src import pagina_termicas as t
    mes = pd.Period("2024-02", "M")
    grade = pd.date_range(mes.start_time, (mes + 1).start_time, freq="h", inclusive="left")
    base = pd.DataFrame([(h, sub, 100 * (k + 1) + h.hour) for h in grade
                         for k, sub in enumerate(t.ORDEM_MAPA)],
                        columns=(t.INSTANTE, t.SUBSISTEMA, t.GERACAO))
    totais, medias = t.preparar_visao_despacho(base, mes, mes)
    assert list(medias.index) == ["N", "NE", "S", "SE"]
    assert medias.shape == (4, 24)
    assert medias.loc["SE", 22] == 422
    assert totais.loc["N"] == pytest.approx(77.604)
    assert all(geom.is_valid and not geom.is_empty for geom in t.geometrias_subsistemas().values())
    assert len(set().union(*t.CODIGOS_UF.values())) == 27
    fig_mapa = t.figura_mapa_despacho(totais)
    assert {trace.name for trace in fig_mapa.data if trace.fill == "toself"} == set(t.ORDEM_MAPA)
    assert fig_mapa.data[-1].marker.cmax == totais.max()
    assert list(t.figura_heatmap_despacho(medias).data[0].x)[-1] == 23
    totais, medias = t.preparar_visao_despacho(base.drop(index=0), mes, mes)
    assert pd.isna(totais.loc["N"]) and pd.isna(medias.loc["N", 0])
    assert medias.loc["NE", 0] == 200


def test_mensal_termicas_empilha_todos_e_filtra_so_serie():
    mes = pd.Period("2026-10", "M")
    horas = pd.date_range(mes.start_time, periods=744, freq="h")
    horario = pd.DataFrame([(h, sub, 100.0) for h in horas for sub in t.ORDEM_MAPA],
                           columns=[t.INSTANTE, t.SUBSISTEMA, t.GERACAO])
    sin = t.figura_mensal_despacho(t.preparar_despacho_mensal(horario, mes, mes, "SIN"))
    assert sin.layout.barmode == "stack"
    assert [serie.name for serie in sin.data] == ["N", "NE", "SE", "S"]
    assert sum(serie.y[0] for serie in sin.data) == pytest.approx(297.6)
    ne = t.figura_mensal_despacho(t.preparar_despacho_mensal(horario, mes, mes, "NE"))
    assert len(ne.data) == 1 and ne.data[0].name == "NE"
    assert ne.data[0].y[0] == pytest.approx(74.4)
    incompleto = t.figura_mensal_despacho(t.preparar_despacho_mensal(horario.iloc[1:], mes, mes, "N"))
    assert pd.isna(incompleto.data[0].y[0])


def test_carregar_termicas_soma_registros_antes_das_agregacoes(monkeypatch):
    inicio, fim = pd.Period("2026-09", "M"), pd.Period("2026-10", "M")
    compacto = pd.DataFrame({"teste": [1]})
    monkeypatch.setattr(t, "ler_termicas_mes",
                        lambda m, *args: (compacto, compacto, 300 if m == inicio else 400))
    horario, ranking, registros, faltantes = t.carregar_termicas(inicio, fim, {}, "snapshot")
    assert len(horario) == len(ranking) == 2
    assert registros == 700 and not faltantes


def test_exportacao_ausencia_renovavel_zero_e_merito_invalido_em_branco(monkeypatch):
    mes = pd.Period("2025-01", "M")
    h = mes.start_time
    hs = pd.date_range(h, periods=3, freq="h")
    horario = pd.DataFrame({t.INSTANTE: hs[:2], t.SUBSISTEMA: "SE", t.GERACAO: 100.,
                            t.MERITO: [10., -1.]})
    renovavel = pd.DataFrame({t.INSTANTE: hs[1:], t.SUBSISTEMA: "SE", t.CORTE: [4., float("nan")]})
    monkeypatch.setattr(t, "ler_corte_mes", lambda *args: renovavel)
    cruzado, faltantes = t.preparar_comparacao(horario, mes, mes, ("EOL",), "teste")
    assert faltantes == []
    cortes = cruzado[[t.INSTANTE, t.SUBSISTEMA, t.CORTE]]
    excel = t.preparar_exportacao_horaria_termicas(horario, cortes, mes, mes, ("EOL",), ("SE",))
    corte = excel["Curtailment ENE (MWmed)"]
    assert corte.iloc[:2].tolist() == [0., 8.]
    assert pd.isna(corte.iloc[2])
    assert corte.iloc[3] == 0.
    assert excel["Coincidência"].iloc[0] == False
    assert excel["Coincidência"].iloc[1:4].isna().all()
    assert not t.subsistemas_completos(cruzado, pd.date_range(h, periods=744, freq="h"))
