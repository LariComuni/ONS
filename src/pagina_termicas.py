"""Panorama térmico do ONS e cruzamento descritivo com os cortes ENE."""
import json
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.colors import sample_colorscale
from shapely.geometry import shape
from shapely.ops import unary_union
import streamlit as st

from .cobertura_mensal import competencias_snapshot, estados_fonte, validar_intervalo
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
    """Considera apenas o intervalo de 30 minutos iniciado na hora cheia."""
    dados = base[[INSTANTE, SUBSISTEMA, "id_ons", "cod_razaorestricao", "val_curtailment"]].copy()
    dados[SUBSISTEMA] = dados[SUBSISTEMA].astype("string").str.strip()
    dados = dados.loc[
        dados[SUBSISTEMA].isin(SUBSISTEMAS)
        & dados[INSTANTE].eq(dados[INSTANTE].dt.floor("h"))
    ].copy()
    dados["_valido"] = (
        np.isfinite(dados["val_curtailment"])
        & dados["id_ons"].notna()
    )
    dados[CORTE] = dados["val_curtailment"].where(
        dados["cod_razaorestricao"].eq("ENE").fillna(False), 0.0
    ).mul(0.5)
    por_ativo = dados.groupby([SUBSISTEMA, INSTANTE, "id_ons"], observed=True, dropna=False)
    energia = por_ativo[CORTE].sum(min_count=1).to_frame()
    energia["_valido"] = (
        por_ativo.size().eq(1) & por_ativo["_valido"].all()
    )
    por_hora = energia.groupby(level=[0, 1], observed=True)
    return (por_hora[CORTE].sum(min_count=1).where(por_hora["_valido"].all())
            .reset_index())


@st.cache_data(max_entries=64, show_spinner=False)
def ler_corte_mes(fonte, ano, mes, snapshot):
    # snapshot é parte da chave do cache; nunca manter a base mensal completa em cache.
    base, _ = carregar_periodo_parquet(fonte, ano, mes, mes)
    return compactar_corte_ene(base)


def cruzar_horas(termicas, renovaveis):
    """Na grade de meses publicados, ausência de registro renovável vale zero."""
    chaves = [INSTANTE, SUBSISTEMA]
    base = termicas
    colunas = []
    for i, fonte in enumerate(renovaveis):
        coluna = f"_ene_{i}"
        colunas.append(coluna)
        base = base.merge(fonte.rename(columns={CORTE: coluna}), on=chaves,
                          how="left", validate="one_to_one", indicator="_registro_renovavel")
        # Preenche somente chaves ausentes; não mascara um registro inválido.
        base[coluna] = base[coluna].where(base["_registro_renovavel"].eq("both"), 0.0)
        base = base.drop(columns="_registro_renovavel")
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


def preparar_despacho_mensal(horario, inicio, fim, selecionar):
    meses = pd.period_range(inicio, fim, freq="M")
    dados = horario.assign(mes=horario[INSTANTE].dt.to_period("M"))
    grupos = dados.groupby(["mes", SUBSISTEMA], observed=True)[GERACAO]
    mensal = (grupos.sum(min_count=1).where(grupos.count().eq(
        grupos.size().index.get_level_values("mes").days_in_month * 24
    )) / 1000).unstack(SUBSISTEMA).reindex(index=meses, columns=list(CORES_SUBSISTEMAS))
    sistemas = list(CORES_SUBSISTEMAS) if selecionar == "SIN" else [selecionar]
    mensal = mensal.loc[:, sistemas]
    mensal.index = meses.strftime("%m/%Y")
    return mensal


def figura_mensal_despacho(mensal):
    rotulos = mensal.index
    fig = go.Figure()
    for sistema in mensal.columns:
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


def gerar_excel_despacho(tabela):
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as escritor:
        tabela.to_excel(escritor, sheet_name="Dados", index=False)
        planilha = escritor.sheets["Dados"]
        planilha.freeze_panes = "A2"
        planilha.auto_filter.ref = planilha.dimensions
        for cabecalho in planilha[1]:
            planilha.column_dimensions[cabecalho.column_letter].width = max(16, len(cabecalho.value) + 3)
        if tuple(tabela.columns[:2]) == ("Data", "Hora"):
            for data, hora in planilha.iter_rows(min_row=2, max_col=2):
                data.number_format = "dd/mm/yyyy"
                hora.number_format = "hh:mm"
    return buffer.getvalue()


def baixar_dados_despacho(tabela, inicio, fim, nome, estilo, ajuda):
    # As chaves dos contêineres reutilizam o estilo de download da aba Subsistemas.
    with st.container(key=estilo, width="content"):
        st.download_button(
            label="Baixar", data=gerar_excel_despacho(tabela),
            file_name=f"SINmulator_{nome}_{inicio}_{fim}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            help=ajuda, on_click="ignore", key=f"term_baixar_{estilo}",
        )


def painel_despacho(horario, inicio, fim):
    totais, medias = preparar_visao_despacho(horario, inicio, fim)
    with st.container(key="linha_despacho_termicas"):
        st.html("""
            <style>
            .st-key-linha_despacho_termicas { container-type: inline-size; }
            .st-key-linha_despacho_termicas :is(.st-key-card_mensal_termicas, .st-key-card_mapa_termicas) {
                height: clamp(384px, calc(27.67cqw + 50px), 530px) !important;
                flex: 0 0 auto !important;
                box-sizing: border-box;
            }
            .st-key-linha_despacho_termicas :is(.st-key-term_mensal_grafico, .st-key-term_mapa_grafico) {
                flex: 1 1 0px;
                min-height: 0;
            }
            </style>
        """)
        col_evolucao, col_mapa = st.columns([2, 1], gap="medium")
        with col_evolucao, st.container(border=True, key="card_mensal_termicas"):
            titulo, filtro, download = st.columns([2.8, 1.2, 0.32], vertical_alignment="center")
            titulo.html('<div class="titulo-card-grafico">Evolução mensal do despacho térmico</div>')
            selecionar = filtro.selectbox("Subsistema", ["SIN", *CORES_SUBSISTEMAS],
                                          key="term_panorama_sistema", label_visibility="collapsed",
                                          format_func=lambda s: "Todos (SIN)" if s == "SIN" else s)
            mensal = preparar_despacho_mensal(horario, inicio, fim, selecionar)
            tabela = mensal.rename_axis("Mês").reset_index().melt(
                id_vars="Mês", var_name="Subsistema", value_name="Despacho (GWh)",
            )
            with download:
                baixar_dados_despacho(tabela, inicio, fim, f"despacho_termico_mensal_{selecionar}",
                                      "download_mensal", "Baixar os dados da evolução mensal")
            st.plotly_chart(figura_mensal_despacho(mensal),
                            width="stretch", height="stretch", config=CONFIG_GRAFICOS,
                            key="term_mensal_grafico")
        with col_mapa, st.container(border=True, key="card_mapa_termicas"):
            with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
                st.html('<div class="titulo-card-grafico">Despacho por subsistema</div>', width="content")
                tabela = totais.rename_axis("Subsistema").reset_index(name="Despacho (GWh)")
                baixar_dados_despacho(tabela, inicio, fim, "despacho_termico_por_subsistema",
                                      "download_corte", "Baixar os dados do mapa de despacho")
            st.plotly_chart(figura_mapa_despacho(totais), width="stretch", height="stretch",
                            config=CONFIG_GRAFICOS, key="term_mapa_grafico")
    with st.container(border=True, key="card_perfil_termicas"):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            st.html('<div class="titulo-card-grafico">Perfil horário do despacho por subsistema</div>',
                    width="content")
            tabela = medias.T.rename_axis("Hora do dia").reset_index().melt(
                id_vars="Hora do dia", var_name="Subsistema", value_name="Despacho médio (MW)",
            )
            baixar_dados_despacho(tabela, inicio, fim, "perfil_horario_despacho_termico",
                                  "download_heatmap", "Baixar os dados do perfil horário de despacho")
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
        with st.container(border=True, key="card_ranking_termicas"):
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
        try:
            cortes = [ler_corte_mes(f, mes.year, mes.month, snapshot) for f in fontes]
            horas = pd.date_range(mes.start_time, (mes + 1).start_time, freq="h", inclusive="left")
            grade = pd.MultiIndex.from_product([horas, ORDEM_MAPA], names=chaves).to_frame(index=False)
            base = grade.merge(calor, on=chaves, how="left", validate="one_to_one")
            partes.append(cruzar_horas(base, cortes))
        except (OSError, ValueError, KeyError):
            faltantes.append(mes)
    vazio = horario.iloc[:0].assign(**{CORTE: pd.Series(dtype="float64")})
    return (pd.concat(partes, ignore_index=True) if partes else vazio), faltantes


FONTES_CURTAILMENT_TERMICAS = {("EOL",): "Eólica", ("UFV",): "Solar fotovoltaica"}


def selecionar_fonte_ene(coluna):
    return coluna.selectbox(
        "Tipo de fonte", list(FONTES_CURTAILMENT_TERMICAS),
        format_func=FONTES_CURTAILMENT_TERMICAS.__getitem__,
        key="term_fonte_ene_individual",
        help="O período precisa estar completo na base térmica e na fonte renovável selecionada.",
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


def merito_valido(base):
    return np.isfinite(base[MERITO]) & base[MERITO].ge(0)


def subsistemas_completos(cruzado, esperado):
    """Exige a grade comum completa; o KPI pode descartar horas de mérito inválido."""
    completos = {}
    for sistema in ORDEM_MAPA:
        base = cruzado.loc[cruzado[SUBSISTEMA].eq(sistema)]
        horas = pd.DatetimeIndex(base[INSTANTE]).sort_values()
        if (len(esperado) and horas.equals(esperado)
                and np.isfinite(base[GERACAO]).all()
                and np.isfinite(base[CORTE]).all() and merito_valido(base).any()):
            completos[sistema] = base
    return completos


def exibir_coincidencia_subsistemas(completos):
    st.caption("Horas em que houve corte ENE e geração térmica verificada por ordem de mérito "
               "acima da inflexibilidade (MWmed > 0), no mesmo subsistema.")
    cards = []
    for sistema, base in completos.items():
        valido = merito_valido(base)
        excluidas = int((~valido).sum())
        base = base.loc[valido]
        nota = (f"<br>Horas excluídas por mérito inválido: {numero(excluidas, 0)}."
                if excluidas else "")
        com_corte = base[CORTE].gt(0)
        total = int(com_corte.sum())
        if not total:
            cards.append(card_coincidencia(
                sistema, "0 h", "Sem horas válidas com corte ENE; percentual não se aplica." + nota))
            continue
        concomitantes = base.loc[com_corte & base[MERITO].gt(0)]
        n = len(concomitantes)
        horas_corte = "horas válidas com corte ENE" if excluidas else "horas com corte ENE"
        detalhe = f"{numero(100 * n / total)}% de {numero(total, 0)} {horas_corte}{nota}"
        volumes = (
            '<div class="kpi-subsistema-detalhe kpi-termicas-volumes">'
            f'Corte ENE: {numero(concomitantes[CORTE].sum())} MWh<br>'
            f'Acima da inflexibilidade: {numero(concomitantes[MERITO].sum())} MWh</div>'
        )
        cards.append(card_coincidencia(sistema, f"{numero(n, 0)} h", detalhe, volumes))
    st.html(
        """
        <style>
        .kpis-subsistemas.kpis-termicas {width: 100%; margin: 0; grid-template-columns: repeat(auto-fit, minmax(min(100%, 235px), 1fr));}
        .kpis-termicas .kpi-subsistema-icone {font-size: .9rem; font-weight: 750;}
        .kpis-termicas .kpi-subsistema-conteudo {overflow-wrap: anywhere;}
        .kpis-termicas .kpi-termicas-volumes {margin-top: .45rem;}
        @media (max-width: 480px) {
            .kpis-subsistemas.kpis-termicas {grid-template-columns: minmax(0, 1fr);}
        }
        </style>
        """ + '<div class="kpis-subsistemas kpis-termicas">' + "".join(cards) + "</div>"
    )


def preparar_exportacao_horaria_termicas(horario, cortes, inicio, fim, fontes, sistemas):
    """Mantém a grade horária e distingue falta de dados de ausência de coincidência."""
    chaves = [INSTANTE, SUBSISTEMA]
    horas = pd.date_range(inicio.start_time, (fim + 1).start_time, freq="h", inclusive="left")
    grade = pd.MultiIndex.from_product([horas, sistemas], names=chaves).to_frame(index=False)
    tabela = (grade.merge(horario[chaves + [GERACAO, MERITO]], on=chaves, how="left",
                          validate="one_to_one")
                   .merge(cortes, on=chaves, how="left", validate="one_to_one"))
    valido = merito_valido(tabela) & np.isfinite(tabela[CORTE])
    tabela["Coincidência"] = (tabela[MERITO].gt(0) & tabela[CORTE].gt(0)).astype("boolean").where(valido)
    tabela[MERITO] = tabela[MERITO].where(merito_valido(tabela))
    # O cruzamento guarda MWh de meia hora; a exportação mostra a potência média desse intervalo.
    tabela[CORTE] = tabela[CORTE].where(np.isfinite(tabela[CORTE])).div(0.5)
    tabela.insert(2, "Fonte renovável", FONTES_CURTAILMENT_TERMICAS[fontes])
    instantes = tabela.pop(INSTANTE)
    tabela.insert(0, "Data", instantes.dt.date)
    tabela.insert(1, "Hora", instantes.dt.hour / 24)  # Horário nativo do Excel: fração do dia.
    return tabela.rename(columns={
        SUBSISTEMA: "Subsistema",
        GERACAO: "val_verifgeracao (MWmed)",
        MERITO: "val_verifordemdemeritoacimadainflex (MWmed)",
        CORTE: "Curtailment ENE (MWmed)",
    })


def exibir_download_horario_termicas(horario, cortes, inicio, fim, fontes):
    # Compartilha o layout e a folha de estilos da exportação de Subsistemas.
    with st.container(border=True, key="card_exportacao_subsistemas"):
        texto, filtro, botao = st.columns([4.6, 2.3, 1.2], vertical_alignment="center")
        texto.html(f"""
            <div class="cabecalho-exportacao-subsistemas">
                <div class="titulo-card-grafico">Exportação detalhada</div>
                <div class="subtitulo-exportacao-subsistemas">
                    {inicio:%m/%Y} a {fim:%m/%Y} · {FONTES_CURTAILMENT_TERMICAS[fontes]}.<br>
                    Uma linha por hora (Brasília) e subsistema. Corte ENE em MWmed, apenas no intervalo das :00.
                    Sem registro renovável: corte zero. Coincidência em branco quando a hora não é avaliável.
                </div>
            </div>
        """)
        selecionados = filtro.multiselect("Subsistemas", ORDEM_MAPA, default=list(ORDEM_MAPA),
                                          key="term_export_subsistemas")
        if not selecionados:
            return
        sistemas = tuple(s for s in ORDEM_MAPA if s in selecionados)

        chave = (inicio, fim, fontes, sistemas, "data-hora-mwmed-v4")
        arquivo = st.session_state.get("term_arquivo_horario")
        if arquivo is not None and arquivo[0] != chave:
            st.session_state.pop("term_arquivo_horario", None)
            arquivo = None
        with botao:
            if st.button("Preparar Excel", key="term_preparar_detalhado"):
                with st.spinner("Preparando a base horária..."):
                    dados = preparar_exportacao_horaria_termicas(horario, cortes, inicio, fim, fontes, sistemas)
                    arquivo = (chave, gerar_excel_despacho(dados))
                    st.session_state["term_arquivo_horario"] = arquivo
            if arquivo is not None:
                with st.container(key="download_detalhado", width="content"):
                    st.download_button(
                        "Baixar Excel", data=arquivo[1],
                        file_name=f"SINmulator_termicas_horario_{fontes[0]}_{inicio}_{fim}_{'-'.join(sistemas)}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        help="Baixar a base horária em Excel", on_click="ignore", key="term_baixar_detalhado",
                    )


def exibir_premissas_termicas():
    with st.container(key="premissas_termicas"), st.expander("Premissas e variáveis da análise"):
        st.html("""
            <style>
            .st-key-premissas_termicas [data-testid="stMarkdownContainer"] :is(p, li, th, td) {
                font-size: 0.8125rem;
            }
            </style>
        """)
        st.markdown(
            """
**Panorama térmico**

- A base do ONS *Geração Térmica por Motivo de Despacho* traz registros horários por usina. A evolução mensal e o mapa somam a geração verificada em GWh; o heatmap mostra a média em MW para cada hora do dia. O ranking das 10 usinas usa os registros válidos disponíveis por usina.
- O filtro oferece apenas períodos completos e sem lacunas na base térmica e na base renovável escolhida (eólica ou solar). A cobertura solar do ONS começa em abril/2024.

**Curtailment x Térmicas**

- **Janela de comparação:** mesma hora, no horário de Brasília, e mesmo subsistema (N, NE, SE/CO ou S). A geração térmica por mérito acima da inflexibilidade é dada em MW médios da hora inteira. O horário do registro não representa uma medição pontual às `:00` nem informa quanto se gerou em cada meia-hora.
- **Corte renovável considerado:** entram apenas os registros de eólica ou solar com início às `:00`. Cada corte `ENE` é multiplicado por 0,5 hora para obter a energia desse intervalo em MWh. O registro das `:30` não entra na comparação. Em meses completos, se não houver registro renovável às `:00` no subsistema, o cálculo assume corte ENE zero. Registro inválido não vira zero.
- **Coincidência:** há corte ENE positivo no registro das `:00` e geração térmica média positiva por mérito acima da inflexibilidade na hora correspondente. Um corte apenas às 9h30 não conta; um corte às 9h conta se o mérito térmico médio das 9h às 10h for positivo. Isso não identifica em qual meia-hora a térmica gerou. O percentual divide as horas coincidentes pelas horas válidas com corte ENE no registro das `:00`. Os volumes dos KPIs somam apenas as horas coincidentes.
- **KPIs:** os meses precisam estar completos nas duas bases e o subsistema precisa ter geração térmica verificada em todas as horas do período. Uma hora com mérito nulo, negativo ou não finito é excluída do total de coincidências e do denominador, sem virar zero nem apagar o restante do período. Se nenhuma hora válida tiver corte ENE, o KPI mostra 0 h e o percentual não se aplica.
- Coincidência não prova que a geração térmica causou o corte ou que poderia ter sido substituída.

**Variáveis utilizadas**

| Campo | Uso |
| --- | --- |
| `val_verifgeracao` | Geração térmica verificada (MWmed), usada no panorama. |
| `val_verifordemdemeritoacimadainflex` | Geração térmica verificada classificada por ordem de mérito, sem a parcela inflexível (MWmed), usada na comparação com ENE. |
| `val_curtailment` | Corte de geração renovável calculado pelo SINmulator a partir dos dados do ONS (MWmed por intervalo de 30 minutos). |
| `cod_razaorestricao` | Motivo da restrição. Apenas `ENE` (energética) entra na comparação. |
| `din_instante` e `id_subsistema` | Data/hora e subsistema usados para alinhar as duas bases. |
| `id_ons` | Identificador do ativo renovável, usado para verificar se há um único registro das `:00` por hora. |
| `cod_usinaplanejamento`, `ceg` e `nom_usina` | Identificação da usina térmica no ranking; usa-se o código de planejamento, com CEG ou nome como alternativa. |

A variável `val_despfom` (despacho fora da ordem de mérito) não entra na comparação com ENE.
"""
        )


@st.cache_data(max_entries=8, show_spinner=False)
def meses_renovaveis_completos(fonte, estado_arquivos):
    # O estado dos arquivos invalida o cache quando o snapshot muda.
    return competencias_snapshot(fonte)


def finais_contiguos(competencias, inicio):
    finais = []
    mes = inicio
    while mes in competencias:
        finais.append(mes)
        mes += 1
    return finais


def renderizar_pagina_termicas(competencias, snapshot):
    try:
        manifesto, snapshot_termico = abrir_manifesto()
    except (OSError, ValueError):
        st.warning("Não foi possível ler a base térmica publicada.")
        return
    identidade = (snapshot_termico, snapshot, "ene-sem-registro-zero-v1")
    if st.session_state.get("_snapshot_termicas") != identidade:
        st.session_state.pop("term_resultado", None)
        st.session_state["_snapshot_termicas"] = identidade
    nomes = ("Janeiro Fevereiro Março Abril Maio Junho Julho Agosto Setembro Outubro Novembro Dezembro").split()
    fmt = lambda m: f"{m:02d} - {nomes[m - 1]}"
    with st.container(border=True, key="filtros_termicas"):
        a, b, c, d, fonte, e = st.columns(
            [0.8, 1.3, 0.8, 1.3, 1.9, 1.0], vertical_alignment="bottom",
        )
        fontes = selecionar_fonte_ene(fonte)
        codigo = fontes[0]
        renovaveis = meses_renovaveis_completos(codigo, estados_fonte(codigo)) if competencias else frozenset()
        meses_comuns = set(competencias) & renovaveis
        if codigo == "UFV":
            meses_comuns = {m for m in meses_comuns if (m.year, m.month) >= INICIO_COBERTURA_UFV}
        status = st.empty()
        if meses_comuns:
            anos = sorted({m.year for m in meses_comuns})
            ai = a.selectbox("Ano inicial", anos, index=len(anos)-1, key=f"term_ano_i_{codigo}_{anos}")
            meses_i = sorted(m.month for m in meses_comuns if m.year == ai)
            mi = b.selectbox("Mês inicial", meses_i, index=len(meses_i)-1,
                             format_func=fmt, key=f"term_mes_i_{codigo}_{ai}_{meses_i}")
            inicio = pd.Period(year=ai, month=mi, freq="M")
            finais = finais_contiguos(meses_comuns, inicio)
            anos_f = sorted({m.year for m in finais})
            af = c.selectbox("Ano final", anos_f, key=f"term_ano_f_{codigo}_{anos_f}")
            meses_f = [m.month for m in finais if m.year == af]
            mf = d.selectbox("Mês final", meses_f, index=len(meses_f)-1,
                             format_func=fmt, key=f"term_mes_f_{codigo}_{af}_{meses_f}")
            fim = pd.Period(year=af, month=mf, freq="M")
        else:
            for coluna, rotulo in zip((a, b, c, d), ("Ano inicial", "Mês inicial", "Ano final", "Mês final")):
                coluna.selectbox(rotulo, [], disabled=True)
            status.info("Nenhum mês disponível em comum para a fonte selecionada.")
        aplicar = e.button("Aplicar", type="primary", width="stretch", key="term_aplicar",
                            disabled=not meses_comuns)

    resultado = st.session_state.get("term_resultado")
    if resultado is not None and (
        len(resultado) != 8 or resultado[5] != fontes
        or not set(pd.period_range(resultado[0], resultado[1], freq="M")).issubset(meses_comuns)
    ):
        st.session_state.pop("term_resultado", None)
        resultado = None

    if aplicar and meses_comuns:
        st.session_state.pop("term_arquivo_horario", None)
        st.session_state.pop("term_resultado", None)
        resultado = None
        validar_intervalo(meses_comuns, inicio, fim)
        with status.container(), st.spinner(
            f"Coletando e processando os dados de {inicio:%m/%Y} a {fim:%m/%Y}. "
            "A primeira execução pode levar alguns minutos."
        ):
            horario, usinas, registros, faltantes = carregar_termicas(inicio, fim, manifesto, snapshot_termico)
            completos = {}
            cortes = horario[[INSTANTE, SUBSISTEMA]].iloc[:0].assign(**{CORTE: pd.Series(dtype="float64")})
            if not faltantes and not horario.empty:
                cruzado, faltantes = preparar_comparacao(horario, inicio, fim, fontes, snapshot)
                if not faltantes:
                    cortes = cruzado[[INSTANTE, SUBSISTEMA, CORTE]]
                    esperado = pd.date_range(inicio.start_time, (fim + 1).start_time, freq="h", inclusive="left")
                    completos = subsistemas_completos(cruzado, esperado)
        if faltantes:
            status.error("Não foi possível ler todas as bases do período. Tente novamente após a atualização dos dados.")
        elif horario.empty:
            status.info("Não há dados térmicos para o período selecionado.")
        else:
            resultado = (inicio, fim, horario, usinas, registros, fontes, completos, cortes)
            st.session_state["term_resultado"] = resultado

    if resultado is not None:
        inicio, fim, horario, usinas, registros, fontes, completos, cortes = resultado
        status.html(
            '<div class="resumo-subsistemas-filtros">'
            '<span class="resumo-subsistemas-indicador">●</span><span>'
            f'Foram processados <strong>{numero(registros, 0)} registros</strong> no período de '
            f'<strong>{inicio:%m/%Y}</strong> a <strong>{fim:%m/%Y}</strong>, '
            'para a fonte <strong>térmica</strong>.</span></div>'
        )

    st.html('<div class="cabecalho-cp45"><h1>Térmicas</h1></div>')
    with st.container(key="pagina_termicas"):
        st.html("""
            <style>
            /* Mesmo contorno dos cards de gráfico e tabela da aba Subsistemas. */
            .st-key-pagina_termicas :is(.st-key-card_mensal_termicas, .st-key-card_mapa_termicas,
                                      .st-key-card_perfil_termicas, .st-key-card_ranking_termicas) {
                border: 1px solid #e2e8f0;
                border-radius: 13px;
                box-shadow: 0 6px 18px rgba(15, 42, 70, 0.08);
            }
            .st-key-pagina_termicas :is(.st-key-card_mensal_termicas, .st-key-card_mapa_termicas,
                                      .st-key-card_perfil_termicas, .st-key-card_ranking_termicas)
            div[data-testid="stVerticalBlockBorderWrapper"] {
                border: 0;
                box-shadow: none;
            }
            </style>
        """)
        if resultado is not None:
            st.subheader("Curtailment x Térmicas")
            if completos:
                exibir_coincidencia_subsistemas(completos)
            else:
                st.info("Não há subsistemas com cobertura comparável para todo o período.")
            st.subheader("Panorama do despacho térmico")
            panorama(horario, usinas, inicio, fim)
            exibir_download_horario_termicas(horario, cortes, inicio, fim, fontes)
        exibir_premissas_termicas()
