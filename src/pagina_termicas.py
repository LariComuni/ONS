"""Panorama térmico do ONS e cruzamento descritivo com os cortes ENE."""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.colors import sample_colorscale
from shapely.geometry import shape
from shapely.ops import unary_union
import streamlit as st

from .cobertura_mensal import validar_intervalo
from .coleta_termicas import (
    INSTANTE, SUBSISTEMA, SUBSISTEMAS, abrir_manifesto, ler_snapshot_mes,
)
from .leitura_parquet import INICIO_COBERTURA_UFV, carregar_periodo_parquet

ONS = "https://dados.ons.org.br/dataset/geracao-termica-despacho-2"
REGIAO = {"N": "Norte", "NE": "Nordeste", "SE": "Sudeste/Centro-Oeste", "S": "Sul"}
GERACAO = "Geração térmica verificada"
FOM = "Despacho fora da ordem de mérito"
CORTE = "Curtailment energético (ENE)"
CORES = {GERACAO: "#2861a2", FOM: "#16a395", CORTE: "#e26d5a"}


def compactar_termicas(dados):
    """Mantém agregados por subsistema/hora e ranking por mês, nunca a base bruta."""
    dados = dados.rename(columns={"val_verifgeracao": GERACAO, "val_despfom": FOM})
    # Não apresenta como total uma hora com um valor ausente entre as usinas publicadas.
    dados["_valido"] = np.isfinite(dados[GERACAO])
    dados["_fom_valido"] = np.isfinite(dados[FOM])
    grupos = dados.groupby([INSTANTE, SUBSISTEMA], observed=True)
    horario = grupos[[GERACAO, FOM]].sum(min_count=1)
    horario[FOM] = horario[FOM].where(grupos["_fom_valido"].all())
    horario = horario.loc[grupos["_valido"].all()].reset_index()
    ute = (dados[dados["_valido"] & dados["nom_usina"].notna()]
           .groupby([SUBSISTEMA, "_usina_id", "nom_usina"], observed=True)
           [[GERACAO]].sum(min_count=1).reset_index())
    return horario, ute


@st.cache_data(max_entries=36, show_spinner=False)
def ler_termicas_mes(competencia, snapshot, _manifesto):
    # O hash do manifesto é a chave do cache; selecionar um período não usa rede.
    return compactar_termicas(ler_snapshot_mes(competencia, _manifesto))


def carregar_termicas(inicio, fim, manifesto, snapshot):
    partes, indisponiveis = [], []
    for competencia in pd.period_range(inicio, fim, freq="M"):
        try:
            partes.append(ler_termicas_mes(competencia, snapshot, manifesto))
        except (OSError, ValueError, KeyError):
            indisponiveis.append(competencia)
    if not partes:
        return pd.DataFrame(), pd.DataFrame(), indisponiveis
    return (pd.concat([p[0] for p in partes], ignore_index=True),
            pd.concat([p[1] for p in partes], ignore_index=True),
            indisponiveis)


def compactar_corte_ene(base):
    """Exige os dois intervalos nativos por ativo antes de filtrar ENE."""
    dados = base[[INSTANTE, SUBSISTEMA, "id_ons", "cod_razaorestricao", "val_curtailment"]].copy()
    dados[SUBSISTEMA] = dados[SUBSISTEMA].astype("string").str.strip()
    dados = dados[dados[SUBSISTEMA].isin(SUBSISTEMAS)]
    dados["hora"] = dados[INSTANTE].dt.floor("h")
    dados["_valido"] = (
        dados[INSTANTE].eq(dados[INSTANTE].dt.floor("30min"))
        & np.isfinite(dados["val_curtailment"])
        & dados["id_ons"].notna()
    )
    dados[CORTE] = dados["val_curtailment"].where(
        dados["cod_razaorestricao"].eq("ENE").fillna(False), 0.0
    ).mul(0.5)
    por_ativo = dados.groupby([SUBSISTEMA, "hora", "id_ons"], observed=True, dropna=False)
    energia = por_ativo[CORTE].sum(min_count=1).to_frame()
    energia["_valido"] = (
        por_ativo.size().eq(2) & por_ativo[INSTANTE].nunique().eq(2) & por_ativo["_valido"].all()
    )
    por_hora = energia.groupby(level=[0, 1], observed=True)
    return (por_hora[CORTE].sum(min_count=1).loc[por_hora["_valido"].all()]
            .reset_index().rename(columns={"hora": INSTANTE}))


@st.cache_data(max_entries=64, show_spinner=False)
def ler_corte_mes(fonte, ano, mes, snapshot):
    # snapshot é parte da chave do cache; nunca manter a base mensal completa em cache.
    base, _ = carregar_periodo_parquet(fonte, ano, mes, mes)
    return compactar_corte_ene(base)


def cruzar_horas(termicas, renovaveis):
    """Só cruza horas em que a térmica e todas as fontes escolhidas têm dados."""
    chaves = [INSTANTE, SUBSISTEMA]
    base = termicas
    colunas = []
    for i, fonte in enumerate(renovaveis):
        coluna = f"_ene_{i}"
        colunas.append(coluna)
        base = base.merge(fonte.rename(columns={CORTE: coluna}), on=chaves,
                          how="inner", validate="one_to_one")
    return base.assign(**{CORTE: base[colunas].sum(axis=1, min_count=len(colunas))}).drop(columns=colunas)


def somar_sin(dados, valores):
    """No total SIN, exige cobertura simultânea dos quatro subsistemas."""
    grupos = dados.groupby(INSTANTE, observed=True)
    return grupos[valores].sum(min_count=4).loc[grupos[SUBSISTEMA].nunique().eq(4)].reset_index()


def exibir_grafico(dados, x, valores, unidade, tabela, tipo="line"):
    longos = dados.melt(id_vars=[x], value_vars=valores, var_name="Série", value_name=unidade)
    grafico = px.bar if tipo == "bar" else px.line
    fig = grafico(longos, x=x, y=unidade, color="Série",
                  color_discrete_map=CORES, labels={x: tabela}, height=350,
                  **({"barmode": "group"} if tipo == "bar" else {"markers": True}))
    fig.update_layout(legend_title_text="", margin=dict(l=10, r=10, t=15, b=10))
    if x == "Hora":
        fig.update_xaxes(dtick=2, range=[-0.3, 23.3])
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def numero(valor, casas=1):
    return f"{valor:,.{casas}f}".translate(str.maketrans(",.", ".,"))


ORDEM_MAPA = ("N", "NE", "S", "SE")
ESCALA_TERMICA = [[0, "#eef5fb"], [0.24, "#b8d6ef"], [0.55, "#5795cb"], [1, "#123e70"]]
CODIGOS_UF = {
    # Referência esquemática por UF, não fronteira elétrica ou cobertura municipal.
    "N": {"13", "14", "15", "16", "17", "21"},
    "NE": {"22", "23", "24", "25", "26", "27", "28", "29"},
    "SE": {"11", "12", "31", "32", "33", "35", "50", "51", "52", "53"},
    "S": {"41", "42", "43"},
}
MALHA_ESTADOS = Path(__file__).resolve().parents[1] / "assets" / "geo" / "estados_brasil.geojson"
CENTROS_MAPA = {"N": (-58.6, -4), "NE": (-40.3, -9), "S": (-52.0, -28.4), "SE": (-49.5, -16)}


@lru_cache(maxsize=1)
def geometrias_subsistemas():
    features = json.loads(MALHA_ESTADOS.read_text(encoding="utf-8"))["features"]
    estados = {}
    for feature in features:
        uf = str(feature["properties"]["cod_uf"])
        geom = shape(feature["geometry"]).buffer(0)
        estados.setdefault(uf, []).append(geom)
    return {
        sistema: unary_union([g for uf in codigos for g in estados[uf]]).simplify(
            0.11, preserve_topology=True)
        for sistema, codigos in CODIGOS_UF.items()
    }


def preparar_visao_despacho(horario, inicio, fim):
    """GWh acumulados e médias na mesma hora de cada dia; nunca imputa ausências."""
    grade = pd.date_range(inicio.start_time, (fim + 1).start_time, freq="h", inclusive="left")
    por_hora = (horario.pivot(index=INSTANTE, columns=SUBSISTEMA, values=GERACAO)
                .reindex(index=grade, columns=ORDEM_MAPA))
    cobertura = por_hora.notna()
    totais = (por_hora.sum(min_count=len(grade)) / 1000).reindex(ORDEM_MAPA)
    medias = por_hora.groupby(por_hora.index.hour).mean().reindex(range(24))
    completas = cobertura.groupby(cobertura.index.hour).all().reindex(range(24))
    return totais, medias.where(completas).T


def figura_mapa_despacho(totais):
    fig = go.Figure()
    limite = max(0, float(totais.max())) if totais.notna().any() else 0
    teto_legenda = limite or 1
    for sistema, geom in geometrias_subsistemas().items():
        valor = totais[sistema]
        cor = (sample_colorscale(ESCALA_TERMICA, [float(np.clip(valor / teto_legenda, 0, 1))])[0]
               if pd.notna(valor) else "#e2e8f0")
        poligonos = geom.geoms if geom.geom_type == "MultiPolygon" else [geom]
        x, y = [], []
        for poligono in poligonos:
            lon, lat = poligono.exterior.coords.xy
            x.extend([*lon, None])
            y.extend([*lat, None])
        texto = f"{REGIAO[sistema]} ({sistema})<br>{numero(valor)} GWh" if pd.notna(valor) else f"{sistema}<br>Sem dados"
        fig.add_trace(go.Scatter(x=x, y=y, mode="lines", fill="toself", fillcolor=cor,
                                 line=dict(color="white", width=1.1), name=sistema,
                                 text=texto, hoverinfo="text", hoveron="fills",
                                 showlegend=False))
    for sistema in ORDEM_MAPA:
        lon, lat = CENTROS_MAPA[sistema]
        valor = totais[sistema]
        texto = f"{REGIAO[sistema]} ({sistema})<br>{numero(valor)} GWh" if pd.notna(valor) else f"{sistema}<br>Sem dados"
        fig.add_trace(go.Scatter(x=[lon], y=[lat], mode="text", text=[sistema],
                                 textfont=dict(size=14, color="white" if pd.notna(valor)
                                               and valor / teto_legenda > 0.57 else "#172f49"),
                                 hovertext=[texto], hoverinfo="text", showlegend=False))
    if limite:
        # Uma única escala para os quatro polígonos, sem mapas-base externos.
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", hoverinfo="skip",
                                 showlegend=False, marker=dict(
            color=[0], colorscale=ESCALA_TERMICA, cmin=0, cmax=limite, showscale=True,
            colorbar=dict(title="GWh", thickness=11, len=0.74, x=1.0))))
    fig.update_xaxes(visible=False, fixedrange=True, range=[-75, -33])
    fig.update_yaxes(visible=False, fixedrange=True, range=[-35, 6],
                     scaleanchor="x", scaleratio=1)
    fig.update_layout(height=298, margin=dict(l=2, r=5, t=5, b=5),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    return fig


def figura_heatmap_despacho(medias):
    horas = [f"{h:02d}h" for h in range(24)]
    fig = go.Figure(go.Heatmap(
        x=horas, y=list(ORDEM_MAPA), z=medias.reindex(ORDEM_MAPA).to_numpy(),
        colorscale=ESCALA_TERMICA, zmin=0, hoverongaps=False, xgap=2, ygap=2,
        colorbar=dict(title="MW", thickness=13),
        hovertemplate="Subsistema %{y} · %{x}<br>%{z:,.1f} MW médios<extra></extra>",
    ))
    fig.update_xaxes(title="Hora do dia (Brasília)", tickmode="array", tickvals=horas[::2],
                     ticktext=horas[::2], fixedrange=True)
    fig.update_yaxes(title=None, autorange="reversed", fixedrange=True)
    fig.update_layout(height=225, margin=dict(l=14, r=14, t=8, b=46), separators=",.",
                      plot_bgcolor="#f2f4f6")
    return fig


def painel_despacho(horario, base, inicio, fim, selecionar):
    totais, medias = preparar_visao_despacho(horario, inicio, fim)
    mensal = (base.groupby(base[INSTANTE].dt.to_period("M"))[GERACAO].sum(min_count=1)
              .reindex(pd.period_range(inicio, fim, freq="M")) / 1000)
    rotulo = "SIN" if selecionar == "SIN" else REGIAO[selecionar]
    col_evolucao, col_mapa = st.columns([2, 1], gap="medium")
    with col_evolucao:
        with st.container(border=True):
            st.subheader("Evolução mensal do despacho térmico")
            st.caption(f"{rotulo} · Geração verificada pelo ONS (GWh)")
            meses = mensal.index.to_timestamp()
            fig = go.Figure(go.Bar(x=meses, y=mensal.to_numpy(), marker_color=CORES[GERACAO],
                                   hovertemplate="%{x|%m/%Y}<br>%{y:,.1f} GWh<extra></extra>"))
            fig.update_xaxes(tickformat="%m/%Y", title=None, tickangle=-30,
                             nticks=min(12, max(1, len(meses))))
            fig.update_yaxes(title="GWh", rangemode="tozero")
            fig.update_layout(height=298, margin=dict(l=10, r=10, t=8, b=16), separators=",.",
                              bargap=0.30)
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    with col_mapa:
        with st.container(border=True):
            st.subheader("Despacho por subsistema")
            st.caption("Total do período (GWh) · Mapa esquemático por UF")
            st.plotly_chart(figura_mapa_despacho(totais), width="stretch",
                            config={"displayModeBar": False})
    with st.container(border=True):
        st.subheader("Perfil horário do despacho por subsistema")
        st.caption("Média da geração verificada (MW) para cada hora do dia, considerando todos os dias do período.")
        st.plotly_chart(figura_heatmap_despacho(medias), width="stretch",
                        config={"displayModeBar": False})



def panorama(horario, usinas, inicio, fim):
    selecionar = st.selectbox("Subsistema", ["SIN", *SUBSISTEMAS], key="term_panorama_sistema",
                              format_func=lambda s: REGIAO.get(s, s))
    colunas = [GERACAO, FOM]
    base = (somar_sin(horario, colunas) if selecionar == "SIN"
            else horario[horario[SUBSISTEMA].eq(selecionar)])
    if base.empty:
        st.info("Sem horas válidas para o recorte térmico selecionado.")
        return
    painel_despacho(horario, base, inicio, fim, selecionar)
    esperadas = int(((fim + 1).start_time - inicio.start_time) / pd.Timedelta(hours=1))
    kpis = st.columns(3)
    kpis[0].metric("Geração térmica verificada", f"{numero(base[GERACAO].sum() / 1000)} GWh")
    fom = base[FOM].sum() if base[FOM].notna().all() else np.nan
    kpis[1].metric("Despacho fora da ordem de mérito",
                   f"{numero(fom / 1000)} GWh" if pd.notna(fom) else "Sem dados")
    kpis[2].metric("Horas com dados térmicos", f"{numero(len(base), 0)} / {numero(esperadas, 0)}")
    st.caption(f"Dados de {base[INSTANTE].min():%d/%m/%Y %H:%M} a "
               f"{base[INSTANTE].max():%d/%m/%Y %H:%M}.")
    st.caption("O despacho fora do mérito (val_despfom) é uma ordem do ONS, "
               "não geração medida. Exclui inflexibilidade fora do mérito e exportação. "
               f"Campo disponível em {numero(base[FOM].notna().sum(), 0)} de {numero(len(base), 0)} horas.")
    meses = base[INSTANTE].dt.to_period("M")
    mensal_fom = base.groupby(meses)[FOM].sum(min_count=1).where(base[FOM].notna().groupby(meses).all())
    if mensal_fom.notna().any():
        serie_fom = (mensal_fom.reindex(pd.period_range(inicio, fim, freq="M")) / 1000).rename(FOM)
        serie_fom.index = serie_fom.index.strftime("%m/%Y")
        with st.container(border=True):
            st.subheader("Evolução mensal do despacho fora da ordem de mérito")
            st.caption("Somente meses com o campo publicado em todas as horas do recorte.")
            exibir_grafico(serie_fom.rename_axis("Mês").reset_index(), "Mês", [FOM],
                          "GWh", "Mês", "bar")
    if selecionar != "SIN":
        usinas = usinas[usinas[SUBSISTEMA].eq(selecionar)]
    # Ranking por usina no recorte: uma usina não deve repetir se o nome mudou.
    if not usinas.empty:
        ranking = (usinas.groupby([SUBSISTEMA, "_usina_id"], observed=True)
                   .agg(Usina=("nom_usina", "last"), energia=(GERACAO, "sum"))
                   .nlargest(10, "energia").reset_index())
        ranking["Geração (GWh)"] = ranking.pop("energia") / 1000
        with st.container(border=True):
            st.subheader("10 usinas com maior geração registrada")
            st.caption("Ranking usa os registros verificados disponíveis por usina.")
            st.dataframe(ranking[["Usina", SUBSISTEMA, "Geração (GWh)"]]
                         .rename(columns={SUBSISTEMA: "Subsistema"}),
                         column_config={"Geração (GWh)": st.column_config.NumberColumn(format="%.2f")},
                         hide_index=True, width="stretch")


def preparar_comparacao(horario, inicio, fim, fontes, snapshot):
    chaves = [INSTANTE, SUBSISTEMA]
    partes, faltantes = [], []
    competencias = horario[INSTANTE].dt.to_period("M")
    for mes in pd.period_range(inicio, fim, freq="M"):
        if "UFV" in fontes and (mes.year, mes.month) < INICIO_COBERTURA_UFV:
            continue
        calor = horario[competencias.eq(mes)]
        if calor.empty:
            continue
        try:
            cortes = [ler_corte_mes(f, mes.year, mes.month, snapshot) for f in fontes]
            partes.append(cruzar_horas(calor, cortes))
        except (OSError, ValueError, KeyError):
            faltantes.append(mes)
    vazio = pd.DataFrame(columns=chaves + [GERACAO, FOM, CORTE])
    return (pd.concat(partes, ignore_index=True) if partes else vazio), faltantes


def filtros_comparacao():
    col1, col2 = st.columns(2)
    selecionar = col1.selectbox("Subsistema", SUBSISTEMAS, index=1,
                               key="term_compara_sistema", format_func=REGIAO.get)
    fontes = col2.selectbox("Fonte do curtailment", [("EOL", "UFV"), ("EOL",), ("UFV",)],
                           format_func=lambda f: {"EOL": "Eólica", "UFV": "Solar",
                                                 "EOL+UFV": "Eólica e solar"}["+".join(f)],
                           key="term_compara_fonte")
    return selecionar, fontes


def comparacao(horario, inicio, fim, snapshot, selecionar, fontes):
    if "UFV" in fontes and (inicio.year, inicio.month) < INICIO_COBERTURA_UFV:
        st.info("Selecione um período a partir de abril/2024 para comparar com solar.")
        return
    with st.spinner("Cruzando as horas do ONS e dos Parquets de curtailment…"):
        cruzado, faltantes = preparar_comparacao(horario, inicio, fim, fontes, snapshot)
    base = cruzado[cruzado[SUBSISTEMA].eq(selecionar)]
    esperado = pd.date_range(inicio.start_time, (fim + 1).start_time, freq="h", inclusive="left")
    if faltantes or not pd.DatetimeIndex(base[INSTANTE]).sort_values().equals(esperado):
        st.info("Não há cobertura completa para esta combinação de período, fonte e subsistema.")
        return
    n = len(base)
    st.caption(f"Horas em comum de {base[INSTANTE].min():%d/%m/%Y %H:%M} a "
               f"{base[INSTANTE].max():%d/%m/%Y %H:%M}.")
    com_corte = base[CORTE].gt(0)
    coincide = com_corte & base[FOM].gt(0)
    kpis = st.columns(3)
    esperadas = int(((fim + 1).start_time - inicio.start_time) / pd.Timedelta(hours=1))
    kpis[0].metric("Horas comparáveis", f"{numero(n, 0)} / {numero(esperadas, 0)}")
    kpis[1].metric("Horas com corte ENE", numero(int(com_corte.sum()), 0))
    horas_fom_com_corte = int((com_corte & base[FOM].notna()).sum())
    kpis[2].metric("Corte ENE com despacho fora do mérito",
                   (f"{numero(int(coincide.sum()), 0)} / {numero(horas_fom_com_corte, 0)} h"
                    if horas_fom_com_corte and horas_fom_com_corte == int(com_corte.sum())
                    else "Sem cobertura completa"))
    if horas_fom_com_corte:
        st.caption("O denominador considera somente as horas com corte ENE nas quais o ONS "
                   "publicou o campo de despacho fora do mérito.")
    st.caption("A sobreposição é temporal. Não indica que a térmica causou o corte nem que sua "
               "geração poderia ser substituída; despacho fora do mérito não é estimativa de redução disponível.")
    colunas = [GERACAO, FOM, CORTE]
    colunas_perfil = colunas if base[FOM].notna().all() else [GERACAO, CORTE]
    perfil = (base.assign(Hora=base[INSTANTE].dt.hour).groupby("Hora")[colunas_perfil].mean()
              .reindex(range(24)).rename_axis("Hora").reset_index())
    with st.container(border=True):
        st.subheader("Perfil médio por hora do dia")
        st.caption("Médias nas mesmas horas válidas para todas as séries. "
                   "O corte soma os dois intervalos de 30 minutos em MWh; "
                   "na média horária do gráfico, apresenta-se a potência equivalente em MW.")
        if FOM not in colunas_perfil:
            st.caption("O despacho fora do mérito não aparece no perfil porque não cobre todo o recorte comparado.")
        exibir_grafico(perfil, "Hora", colunas_perfil, "MW médios", "Hora do dia")
    with st.container(border=True):
        st.subheader("Série horária do dia")
        dias = sorted(base[INSTANTE].dt.date.unique())
        dia = st.selectbox("Dia com dados em comum", dias, index=len(dias) - 1,
                           format_func=lambda d: d.strftime("%d/%m/%Y"), key="term_dia")
        detalhe = base[base[INSTANTE].dt.date.eq(dia)].assign(Hora=lambda d: d[INSTANTE].dt.hour)
        colunas_dia = colunas if detalhe[FOM].notna().all() else [GERACAO, CORTE]
        detalhe = detalhe.set_index("Hora")[colunas_dia].reindex(range(24)).rename_axis("Hora").reset_index()
        exibir_grafico(detalhe, "Hora", colunas_dia, "MW médios na hora", "Hora do dia")


def renderizar_pagina_termicas(competencias, snapshot):
    try:
        manifesto, snapshot_termico = abrir_manifesto()
    except (OSError, ValueError):
        st.warning("Snapshot térmico ainda não disponível ou inválido. Confira a coleta no GitHub Actions.")
        return
    if st.session_state.get("_snapshot_termicas") != snapshot_termico:
        st.session_state.pop("term_resultado", None)
        st.session_state["_snapshot_termicas"] = snapshot_termico
    if not manifesto["files"]:
        st.info("Nenhum mês térmico publicado ainda. Execute a coleta no GitHub Actions.")
        return
    if not competencias:
        st.info("Não há meses completos disponíveis para esta análise.")
    else:
        anos = sorted({m.year for m in competencias})
        meses = lambda ano: sorted(m.month for m in competencias if m.year == ano)
        nomes = ("Janeiro Fevereiro Março Abril Maio Junho Julho Agosto Setembro Outubro Novembro Dezembro").split()
        fmt = lambda m: f"{m:02d} - {nomes[m - 1]}"
        with st.container(border=True, key="filtros_termicas"):
            a, b, c, d, e = st.columns([0.8, 1.3, 0.8, 1.3, 1.0], vertical_alignment="bottom")
            ai = a.selectbox("Ano inicial", anos, index=len(anos)-1, key="term_ano_i")
            mi = b.selectbox("Mês inicial", meses(ai), index=len(meses(ai))-1,
                             format_func=fmt, key="term_mes_i")
            af = c.selectbox("Ano final", anos, index=len(anos)-1, key="term_ano_f")
            mf = d.selectbox("Mês final", meses(af), index=len(meses(af))-1, format_func=fmt, key="term_mes_f")
            aplicar = e.button("Aplicar", type="primary", width="stretch", key="term_aplicar")
            status = st.empty()
        if aplicar:
            with status.container():
                inicio = pd.Period(year=ai, month=mi, freq="M")
                fim = pd.Period(year=af, month=mf, freq="M")
                try:
                    validar_intervalo(competencias, inicio, fim)
                except ValueError as erro:
                    st.warning(str(erro))
                else:
                    st.session_state.pop("term_resultado", None)
                    with st.spinner("Lendo os Parquets térmicos publicados…"):
                        horario, usinas, faltantes = carregar_termicas(inicio, fim, manifesto, snapshot_termico)
                    if faltantes:
                        st.info("Não há cobertura completa para o período selecionado.")
                    else:
                        st.session_state["term_resultado"] = (inicio, fim, horario, usinas)

    st.html('<div class="cabecalho-cp45"><h1>Térmicas</h1></div>')

    with st.container(key="pagina_termicas"):
        st.caption("Geração das usinas térmicas acompanhadas pelo ONS. "
                   f"Fonte: [Geração Térmica por Motivo de Despacho]({ONS}).")
        visao = st.segmented_control("Visão", ["Panorama térmico", "Curtailment × térmicas"],
                                     default="Panorama térmico", required=True, key="term_visao")
        selecionar, fontes = filtros_comparacao() if visao != "Panorama térmico" else (None, None)
        if "term_resultado" not in st.session_state:
            return
        resultado = st.session_state["term_resultado"]
        if len(resultado) != 4:
            st.session_state.pop("term_resultado", None)
            return
        inicio, fim, horario, usinas = resultado
        try:
            validar_intervalo(competencias, inicio, fim)
        except ValueError:
            st.session_state.pop("term_resultado", None)
            return
        st.caption(f"Período aplicado: **{inicio:%m/%Y} a {fim:%m/%Y}**")
        if horario.empty:
            st.info("Nenhuma hora térmica válida no período. Confira o snapshot da coleta no GitHub Actions.")
            return
        if visao == "Panorama térmico":
            panorama(horario, usinas, inicio, fim)
        else:
            comparacao(horario, inicio, fim, snapshot, selecionar, fontes)
