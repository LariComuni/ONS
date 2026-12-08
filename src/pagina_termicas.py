"""Panorama térmico do ONS e cruzamento descritivo com os cortes ENE."""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.colors import sample_colorscale
from plotly.subplots import make_subplots
from shapely.geometry import shape
from shapely.ops import unary_union
import streamlit as st

from .cobertura_mensal import validar_intervalo
from .coleta_termicas import (
    CAMPO_MERITO, INSTANTE, SUBSISTEMA, SUBSISTEMAS, abrir_manifesto, ler_snapshot_mes,
)
from .leitura_parquet import INICIO_COBERTURA_UFV, carregar_periodo_parquet

REGIAO = {"N": "Norte", "NE": "Nordeste", "SE": "Sudeste/Centro-Oeste", "S": "Sul"}
GERACAO = "Geração térmica verificada"
MERITO = "Geração por mérito acima da inflexibilidade"
FOM = "Despacho fora da ordem de mérito"
CORTE = "Curtailment energético (ENE)"
CORES = {GERACAO: "#2861a2", MERITO: "#2861a2", FOM: "#16a395", CORTE: "#e26d5a"}


def compactar_termicas(dados):
    """Mantém agregados por subsistema/hora e ranking por mês, nunca a base bruta."""
    dados = dados.rename(columns={"val_verifgeracao": GERACAO, "val_despfom": FOM, CAMPO_MERITO: MERITO})
    # Não apresenta como total uma hora com um valor ausente entre as usinas publicadas.
    dados["_valido"] = np.isfinite(dados[GERACAO])
    dados["_fom_valido"] = np.isfinite(dados[FOM])
    dados["_merito_valido"] = np.isfinite(dados[MERITO]) & dados[MERITO].ge(0)
    grupos = dados.groupby([INSTANTE, SUBSISTEMA], observed=True)
    horario = grupos[[GERACAO, FOM, MERITO]].sum(min_count=1)
    horario[FOM] = horario[FOM].where(grupos["_fom_valido"].all())
    horario[MERITO] = horario[MERITO].where(grupos["_merito_valido"].all())
    horario = horario.loc[grupos["_valido"].all()].reset_index()
    ute = (dados[dados["_valido"] & dados["nom_usina"].notna()]
           .groupby([SUBSISTEMA, "_usina_id", "nom_usina"], observed=True)
           [[GERACAO]].sum(min_count=1).reset_index())
    return horario, ute


@st.cache_data(max_entries=36, show_spinner=False)
def ler_termicas_mes(competencia, snapshot, _manifesto):
    # O hash do manifesto é a chave do cache; selecionar um período não usa rede.
    dados = ler_snapshot_mes(competencia, _manifesto)
    return (*compactar_termicas(dados), len(dados))


def carregar_termicas(inicio, fim, manifesto, snapshot):
    partes, indisponiveis = [], []
    for competencia in pd.period_range(inicio, fim, freq="M"):
        try:
            partes.append(ler_termicas_mes(competencia, snapshot, manifesto))
        except (OSError, ValueError, KeyError):
            indisponiveis.append(competencia)
    if not partes:
        return pd.DataFrame(), pd.DataFrame(), 0, indisponiveis
    return (pd.concat([p[0] for p in partes], ignore_index=True),
            pd.concat([p[1] for p in partes], ignore_index=True),
            sum(p[2] for p in partes), indisponiveis)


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


CORES_SUBSISTEMAS = {"N": "#A9C9E3", "NE": "#254D78", "SE": "#328E90", "S": "#6C7EAF"}
FONTE_GRAFICOS = dict(family="Segoe UI, Arial, sans-serif", color="#334155", size=12)
EIXO_GRAFICOS = dict(showgrid=False, showline=False, fixedrange=True)
COR_TICKS = "#64748B"
HOVER_GRAFICOS = dict(bgcolor="#FFFFFF", bordercolor="#D9E2EC",
                      font=dict(color="#102D57", size=12))
FUNDO_TRANSPARENTE = "rgba(0,0,0,0)"
CONFIG_GRAFICOS = dict(displayModeBar=False, responsive=True)


def figura_mensal_despacho(horario, inicio, fim, selecionar):
    meses = pd.period_range(inicio, fim, freq="M")
    dados = horario.assign(mes=horario[INSTANTE].dt.to_period("M"))
    grupos = dados.groupby(["mes", SUBSISTEMA], observed=True)[GERACAO]
    mensal = (grupos.sum(min_count=1).where(grupos.count().eq(
        grupos.size().index.get_level_values("mes").days_in_month * 24
    )) / 1000).unstack(SUBSISTEMA).reindex(index=meses, columns=list(CORES_SUBSISTEMAS))
    sistemas = list(CORES_SUBSISTEMAS) if selecionar == "SIN" else [selecionar]
    rotulos = meses.strftime("%m/%Y")
    fig = go.Figure()
    for sistema in sistemas:
        fig.add_bar(x=rotulos, y=mensal[sistema].tolist(), name=sistema,
                    marker=dict(color=CORES_SUBSISTEMAS[sistema], line=dict(color="white", width=0.7)),
                    hovertemplate=(f"<b>{sistema}</b><br>Mês: %{{x}}"
                                   "<br>Despacho verificado: %{y:,.2f} GWh<extra></extra>"))
    fig.update_layout(barmode="stack", bargap=0.25, height=325, separators=",.",
                      margin=dict(l=10, r=10, t=52, b=10),
                      paper_bgcolor=FUNDO_TRANSPARENTE, plot_bgcolor=FUNDO_TRANSPARENTE,
                      font=FONTE_GRAFICOS, hoverlabel=HOVER_GRAFICOS, showlegend=True,
                      legend=dict(orientation="h", yanchor="bottom", y=1.02,
                                  xanchor="center", x=0.5, font=dict(size=13)))
    passo = max(1, (len(rotulos) + 11) // 12)
    ticks = list(rotulos[::passo])
    if ticks[-1] != rotulos[-1]:
        ticks.append(rotulos[-1])
    fig.update_xaxes(title=None, categoryorder="array", categoryarray=list(rotulos),
                     tickmode="array", tickvals=ticks,
                     tickfont=dict(size=11, color=COR_TICKS), **EIXO_GRAFICOS)
    fig.update_yaxes(title=dict(text="Despacho (GWh)", font=dict(size=11, color="#475569")),
                     gridcolor="rgba(148, 163, 184, 0.20)", griddash="dot",
                     zeroline=False, showline=False, fixedrange=True,
                     tickfont=dict(size=10, color=COR_TICKS), tickformat=",.0f")
    return fig


def figura_heatmap_despacho(medias):
    fig = go.Figure(go.Heatmap(
        x=list(range(24)), y=list(ORDEM_MAPA), z=medias.reindex(ORDEM_MAPA).to_numpy(),
        coloraxis="coloraxis", hoverongaps=False, xgap=3, ygap=5,
        hovertemplate=("<b>%{y}</b><br>Hora: %{x}:00"
                       "<br>Despacho médio: %{z:,.2f} MW<extra></extra>"),
    ))
    fig.update_xaxes(title=dict(text="Hora do dia", font=dict(size=11, color="#475569")),
                     tickmode="linear", dtick=1, side="bottom",
                     tickfont=dict(size=10, color=COR_TICKS), **EIXO_GRAFICOS)
    fig.update_yaxes(title=None, autorange="reversed",
                     tickfont=dict(size=13, color="#334155"), **EIXO_GRAFICOS)
    fig.update_layout(height=300, margin=dict(l=5, r=25, t=20, b=25), separators=",.",
                      paper_bgcolor=FUNDO_TRANSPARENTE, plot_bgcolor=FUNDO_TRANSPARENTE,
                      font=FONTE_GRAFICOS, hoverlabel=HOVER_GRAFICOS,
                      coloraxis=dict(colorscale=ESCALA_TERMICA, cmin=0,
                                     colorbar=dict(title=dict(text="MW médio", side="right"),
                                                   thickness=13, len=0.78, x=1.01,
                                                   tickfont=dict(size=10, color=COR_TICKS))))
    return fig


def painel_despacho(horario, inicio, fim):
    totais, medias = preparar_visao_despacho(horario, inicio, fim)
    col_evolucao, col_mapa = st.columns([2, 1], gap="medium")
    with col_evolucao, st.container(border=True, key="card_mensal_termicas"):
        titulo, filtro = st.columns([2.8, 1.2], vertical_alignment="center")
        titulo.html('<div class="titulo-card-grafico">Evolução mensal do despacho térmico</div>')
        selecionar = filtro.selectbox("Subsistema", ["SIN", *CORES_SUBSISTEMAS],
                                      key="term_panorama_sistema", label_visibility="collapsed",
                                      format_func=lambda s: "Todos (SIN)" if s == "SIN" else s)
        st.plotly_chart(figura_mensal_despacho(horario, inicio, fim, selecionar),
                        width="stretch", config=CONFIG_GRAFICOS, key="term_mensal_grafico")
    with col_mapa, st.container(border=True, key="card_mapa_termicas"):
        st.html('<div class="titulo-card-grafico">Despacho por subsistema</div>')
        st.plotly_chart(figura_mapa_despacho(totais), width="stretch",
                        config=CONFIG_GRAFICOS, key="term_mapa_grafico")
    with st.container(border=True, key="card_perfil_termicas"):
        st.html('<div class="titulo-card-grafico">Perfil horário do despacho por subsistema</div>')
        st.plotly_chart(figura_heatmap_despacho(medias), width="stretch",
                        config=CONFIG_GRAFICOS, key="term_perfil_grafico")


def panorama(horario, usinas, inicio, fim):
    painel_despacho(horario, inicio, fim)
    base = somar_sin(horario, [GERACAO, FOM])
    if base.empty:
        st.info("Sem horas válidas em comum entre os quatro subsistemas.")
        return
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
    vazio = pd.DataFrame(columns=chaves + [MERITO, FOM, CORTE])
    return (pd.concat(partes, ignore_index=True) if partes else vazio), faltantes


def selecionar_fonte_ene(coluna):
    return coluna.selectbox(
        "Tipo de fonte", [("EOL", "UFV"), ("EOL",), ("UFV",)],
        format_func=lambda f: {"EOL": "Eólica", "UFV": "Solar fotovoltaica",
                               "EOL+UFV": "Eólica e solar fotovoltaica"}["+".join(f)],
        key="term_compara_fonte",
        help="A fonte selecionada se aplica aos KPIs e ao detalhamento do corte ENE.",
    )


def card_coincidencia(sistema, valor, detalhe, volumes=""):
    """Usa o mesmo componente visual de KPI da aba Subsistemas."""
    cor = {"N": "mes", "NE": "subsistema", "S": "tipo", "SE": "corte"}[sistema]
    return (
        '<article class="kpi-subsistema-card">'
        f'<div class="kpi-subsistema-icone kpi-icone-{cor}">'
        f'<span aria-hidden="true">{sistema}</span></div>'
        '<div class="kpi-subsistema-conteudo">'
        f'<div class="kpi-subsistema-titulo">{REGIAO[sistema]}</div>'
        f'<div class="kpi-subsistema-valor">{valor}</div>'
        f'<div class="kpi-subsistema-detalhe">{detalhe}</div>'
        f'{volumes}</div></article>'
    )


def exibir_coincidencia_subsistemas(cruzado, esperado, faltantes):
    st.subheader("Coincidência entre corte ENE e geração por mérito acima da inflexibilidade")
    st.caption("Horas em que houve corte ENE e geração térmica verificada por ordem de mérito "
               "acima da inflexibilidade (MWmed > 0), no mesmo subsistema.")
    cards = []
    for sistema in ORDEM_MAPA:
        base = cruzado.loc[cruzado[SUBSISTEMA].eq(sistema)]
        horas = pd.DatetimeIndex(base[INSTANTE]).sort_values()
        if faltantes or not horas.equals(esperado):
            cards.append(card_coincidencia(sistema, "—", "Sem cobertura completa"))
            continue
        if base[MERITO].isna().any():
            cards.append(card_coincidencia(
                sistema, "—", "Sem cobertura completa de mérito acima da inflexibilidade"))
            continue
        com_corte = base[CORTE].gt(0)
        total = int(com_corte.sum())
        if not total:
            cards.append(card_coincidencia(
                sistema, "0 h", "Sem horas com corte ENE; percentual não se aplica."))
            continue
        concomitantes = base.loc[com_corte & base[MERITO].gt(0)]
        n = len(concomitantes)
        detalhe = f"{numero(100 * n / total)}% de {numero(total, 0)} horas com corte ENE"
        volumes = (
            '<div class="kpi-subsistema-detalhe kpi-termicas-volumes">'
            f'Corte ENE: {numero(concomitantes[CORTE].sum())} MWh<br>'
            f'Acima da inflexibilidade: {numero(concomitantes[MERITO].sum())} MWh</div>'
        )
        cards.append(card_coincidencia(sistema, f"{numero(n, 0)} h", detalhe, volumes))
    st.html(
        """
        <style>
        .kpis-subsistemas.kpis-termicas {width: 100%; margin: 0;}
        .kpis-termicas .kpi-subsistema-icone {font-size: .9rem; font-weight: 750;}
        .kpis-termicas .kpi-subsistema-conteudo {overflow-wrap: anywhere;}
        .kpis-termicas .kpi-termicas-volumes {margin-top: .45rem;}
        @media (max-width: 480px) {
            .kpis-subsistemas.kpis-termicas {grid-template-columns: minmax(0, 1fr);}
        }
        </style>
        """ + '<div class="kpis-subsistemas kpis-termicas">' + "".join(cards) + "</div>"
    )
    st.caption("Os volumes são das horas de coincidência. Isso não indica que a geração térmica "
               "causou o corte nem que poderia ter sido substituída.")


def dia_maior_corte_ene(base):
    """Escolhe pelo volume total de ENE (em empate, prefere o dia mais recente)."""
    por_dia = base.groupby(base[INSTANTE].dt.date, sort=True)[CORTE].sum(min_count=1)
    return por_dia.iloc[::-1].idxmax()


def figura_linha_tempo_ene(detalhe):
    """Um eixo de horas compartilhado, com uma escala de MWh para cada série."""
    horas = pd.Index(range(24), name="Hora")
    dados = detalhe.set_index(detalhe[INSTANTE].dt.hour).reindex(horas)
    figura = make_subplots(
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.15,
        subplot_titles=("Curtailment energético (ENE)",
                        "Geração térmica por mérito acima da inflexibilidade"),
    )
    for linha, serie in enumerate((CORTE, MERITO), start=1):
        trace = go.Bar if serie == CORTE else go.Scatter
        estilo = ({"marker_color": CORES[serie], "width": 0.68} if serie == CORTE else
                  {"mode": "lines+markers", "line": {"color": CORES[serie], "width": 2.5},
                   "marker": {"size": 5}, "connectgaps": False})
        figura.add_trace(trace(
            x=horas.tolist(), y=dados[serie].tolist(), name=serie,
            hovertemplate="%{y:,.1f} MWh<extra>" + serie + "</extra>", **estilo,
        ), row=linha, col=1)

    # Ambas as séries usam o mesmo eixo para sincronizar o hover, além do zoom.
    figura.update_traces(xaxis="x2")

    # A faixa cobre exatamente a hora coincidente; une horas consecutivas.
    simultaneas = (dados[CORTE].gt(0) & dados[MERITO].gt(0)).to_numpy()
    limites = np.flatnonzero(np.diff(np.r_[False, simultaneas, False]))
    for inicio, fim in zip(limites[::2], limites[1::2]):
        figura.add_vrect(
            x0=float(inicio - 0.5), x1=float(fim - 0.5), row="all", col=1, exclude_empty_subplots=False,
            fillcolor="#F5C35B", opacity=0.30, line_width=0, layer="below",
        )

    # Mesma margem e intervalo, sem sugerir que as escalas verticais são iguais.
    figura.update_yaxes(title_text="MWh", rangemode="tozero", tickformat=",.0f")
    figura.update_xaxes(
        range=[-0.5, 23.5], tickvals=list(range(24)),
        ticktext=[f"{h:02d}h" for h in range(24)], tickangle=0,
    )
    figura.update_xaxes(title_text="Horário de Brasília", row=2, col=1)
    figura.update_annotations(x=0, xanchor="left", font_size=14)
    figura.update_layout(
        height=480, margin=dict(l=52, r=14, t=34, b=50), showlegend=False,
        hovermode="x unified", hoversubplots="axis", separators=",.",
    )
    return figura


def exibir_linha_tempo_ene(base, selecionar, fontes):
    with st.container(border=True):
        st.subheader("Linha do tempo: corte ENE × geração térmica")
        dias = sorted(base[INSTANTE].dt.date.unique())
        escopo = (dias[0], dias[-1], selecionar, fontes)
        if st.session_state.get("_term_escopo_linha_tempo") != escopo:
            st.session_state.pop("term_dia_linha_tempo", None)
            st.session_state["_term_escopo_linha_tempo"] = escopo
        dia = st.selectbox("Dia da comparação", dias, index=dias.index(dia_maior_corte_ene(base)),
                           format_func=lambda d: d.strftime("%d/%m/%Y"), key="term_dia_linha_tempo")
        detalhe = base[base[INSTANTE].dt.date.eq(dia)]
        coincidentes = int((detalhe[CORTE].gt(0) & detalhe[MERITO].gt(0)).sum())
        st.caption(
            f"Faixas amarelas: {coincidentes} de 24 horas com corte ENE e geração térmica "
            "por mérito acima da inflexibilidade. Os gráficos têm escalas verticais independentes."
        )
        st.plotly_chart(figura_linha_tempo_ene(detalhe), width="stretch",
                        config={"displayModeBar": False})


def detalhar_coincidencia(cruzado, esperado, faltantes, fontes):
    if cruzado.empty:
        return
    selecionar = st.selectbox(
        "Subsistema do detalhamento ENE", SUBSISTEMAS, index=1,
        key="term_compara_sistema", format_func=REGIAO.get,
    )
    base = cruzado.loc[cruzado[SUBSISTEMA].eq(selecionar)]
    if (faltantes or not pd.DatetimeIndex(base[INSTANTE]).sort_values().equals(esperado)
            or base[MERITO].isna().any()):
        st.info("Não há cobertura completa para detalhar esta combinação de período, fonte e subsistema.")
        return
    exibir_linha_tempo_ene(base, selecionar, fontes)
    colunas = [MERITO, CORTE]
    perfil = (base.assign(Hora=base[INSTANTE].dt.hour).groupby("Hora")[colunas].mean()
              .reindex(range(24)).rename_axis("Hora").reset_index())
    with st.container(border=True):
        st.subheader("Perfil médio por hora do dia")
        st.caption("Médias nas mesmas horas válidas para todas as séries. "
                   "O corte soma os dois intervalos de 30 minutos em MWh; "
                   "na média horária do gráfico, apresenta-se a potência equivalente em MW.")
        exibir_grafico(perfil, "Hora", colunas, "MW médios", "Hora do dia")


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
            a, b, c, d, fonte, e = st.columns(
                [0.8, 1.3, 0.8, 1.3, 1.9, 1.0], vertical_alignment="bottom",
            )
            ai = a.selectbox("Ano inicial", anos, index=len(anos)-1, key="term_ano_i")
            mi = b.selectbox("Mês inicial", meses(ai), index=len(meses(ai))-1,
                             format_func=fmt, key="term_mes_i")
            af = c.selectbox("Ano final", anos, index=len(anos)-1, key="term_ano_f")
            mf = d.selectbox("Mês final", meses(af), index=len(meses(af))-1, format_func=fmt, key="term_mes_f")
            fontes = selecionar_fonte_ene(fonte)
            aplicar = e.button("Aplicar", type="primary", width="stretch", key="term_aplicar")
            status = st.empty()
        if aplicar:
            st.session_state.pop("term_resultado", None)
            inicio = pd.Period(year=ai, month=mi, freq="M")
            fim = pd.Period(year=af, month=mf, freq="M")
            try:
                validar_intervalo(competencias, inicio, fim)
            except ValueError as erro:
                status.warning(str(erro))
            else:
                with status.container():
                    with st.spinner(
                        f"Coletando e processando os dados de {inicio:%m/%Y} a {fim:%m/%Y}. "
                        "A primeira execução pode levar alguns minutos."
                    ):
                        horario, usinas, registros, faltantes = carregar_termicas(
                            inicio, fim, manifesto, snapshot_termico)
                if faltantes:
                    status.info("Não há cobertura completa para o período selecionado.")
                elif horario.empty:
                    status.info("Nenhuma hora térmica válida no período. Confira o snapshot no GitHub Actions.")
                else:
                    st.session_state["term_resultado"] = (inicio, fim, horario, usinas, registros, fontes)

        resultado = st.session_state.get("term_resultado")
        if resultado is not None:
            if len(resultado) != 6 or any(
                mes not in competencias for mes in pd.period_range(resultado[0], resultado[1], freq="M")
            ):
                st.session_state.pop("term_resultado", None)
            else:
                inicio, fim, _, _, registros, _ = resultado
                status.html(
                    '<div class="resumo-subsistemas-filtros">'
                    '<span class="resumo-subsistemas-indicador">●</span><span>'
                    f'Foram processados <strong>{numero(registros, 0)} registros</strong> no período de '
                    f'<strong>{inicio:%m/%Y}</strong> a <strong>{fim:%m/%Y}</strong>, '
                    'para a fonte <strong>térmica</strong>.</span></div>'
                )

    st.html('<div class="cabecalho-cp45"><h1>Térmicas</h1></div>')

    with st.container(key="pagina_termicas"):
        if not competencias or "term_resultado" not in st.session_state:
            return
        inicio, fim, horario, usinas, _, fontes = st.session_state["term_resultado"]
        if "UFV" in fontes and (inicio.year, inicio.month) < INICIO_COBERTURA_UFV:
            st.info("A comparação com solar começa em abril/2024. "
                    "Os gráficos de despacho térmico mantêm o período selecionado.")
        with st.spinner("Cruzando os dados horários do ONS para os KPIs de coincidência…"):
            cruzado, faltantes = preparar_comparacao(horario, inicio, fim, fontes, snapshot)
        esperado = pd.date_range(inicio.start_time, (fim + 1).start_time, freq="h", inclusive="left")
        exibir_coincidencia_subsistemas(cruzado, esperado, faltantes)
        panorama(horario, usinas, inicio, fim)
        detalhar_coincidencia(cruzado, esperado, faltantes, fontes)
