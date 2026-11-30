"""Panorama térmico do ONS e cruzamento descritivo com os cortes ENE."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import numpy as np
import pandas as pd
import plotly.express as px
import pyarrow.parquet as pq
import requests
import streamlit as st

from .leitura_parquet import INICIO_COBERTURA_UFV, carregar_periodo_parquet

ONS = "https://dados.ons.org.br/dataset/geracao-termica-despacho-2"
PREFIXO = ("https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/"
           "geracao_termica_despacho_2_ho/GERACAO_TERMICA_DESPACHO-2_")
INSTANTE = "din_instante"
SUBSISTEMA = "id_subsistema"
SUBSISTEMAS = ["N", "NE", "SE", "S"]
REGIAO = {"N": "Norte", "NE": "Nordeste", "SE": "Sudeste/Centro-Oeste", "S": "Sul"}
GERACAO = "Geração térmica verificada"
FOM = "Despacho fora da ordem de mérito"
CORTE = "Curtailment energético (ENE)"
CORES = {GERACAO: "#2861a2", FOM: "#16a395", CORTE: "#e26d5a"}
CAMPOS_TERMICOS = [INSTANTE, SUBSISTEMA, "cod_usinaplanejamento", "ceg", "nom_usina",
                   "val_verifgeracao", "val_despfom"]


def compactar_termicas(dados, periodo):
    """Mantém agregados por subsistema/hora e ranking por mês, nunca a base bruta."""
    dados = dados.copy()
    if "val_despfom" not in dados:
        dados["val_despfom"] = np.nan
    dados = dados[CAMPOS_TERMICOS]
    dados[INSTANTE] = pd.to_datetime(dados[INSTANTE], errors="raise")
    dados[SUBSISTEMA] = dados[SUBSISTEMA].astype("string").str.strip()
    dados["nom_usina"] = dados["nom_usina"].astype("string").str.strip().replace("", pd.NA)
    # O ONS publicou algumas usinas sem código de planejamento, mas com CEG.
    ceg = dados["ceg"].astype("string").str.strip().str.upper().replace({"": pd.NA, "-": pd.NA})
    codigo = dados["cod_usinaplanejamento"].astype("string").str.strip().str.replace(r"\.0$", "", regex=True)
    dados["_usina_id"] = ("ONS:" + codigo.replace("", pd.NA)).fillna("CEG:" + ceg)
    dados["_usina_id"] = dados["_usina_id"].fillna("NOME:" + dados["nom_usina"].str.upper())
    if (dados.empty or dados[INSTANTE].isna().any()
            or not dados[INSTANTE].eq(dados[INSTANTE].dt.floor("h")).all()
            or not dados[INSTANTE].dt.to_period("M").eq(periodo).all()
            or not dados[SUBSISTEMA].isin(SUBSISTEMAS).all()
            or dados["_usina_id"].isna().any()
            or dados.duplicated([INSTANTE, SUBSISTEMA, "_usina_id"]).any()):
        raise ValueError("datas, usinas ou chaves horárias inconsistentes")
    dados = dados.rename(columns={"val_verifgeracao": GERACAO, "val_despfom": FOM})
    for coluna in (GERACAO, FOM):
        dados[coluna] = pd.to_numeric(dados[coluna], errors="coerce")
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


@st.cache_data(ttl=6 * 3600, max_entries=36, show_spinner=False)
def ler_termicas_mes(ano, mes):
    periodo = pd.Period(year=ano, month=mes, freq="M")
    url = f"{PREFIXO}{ano}_{mes:02d}.parquet"
    with requests.get(url, timeout=(5, 15)) as resposta:
        resposta.raise_for_status()
        arquivo = pq.ParquetFile(BytesIO(resposta.content))
        colunas = [c for c in CAMPOS_TERMICOS if c != "val_despfom" or c in arquivo.schema.names]
        dados = arquivo.read(columns=colunas).to_pandas()
    return compactar_termicas(dados, periodo)


def carregar_termicas(inicio, fim):
    meses = list(pd.period_range(inicio, fim, freq="M"))

    def ler(mes):
        try:
            return ler_termicas_mes(mes.year, mes.month), None
        except (requests.RequestException, OSError, ValueError, KeyError):
            return None, mes

    with ThreadPoolExecutor(max_workers=4) as executor:
        resultados = list(executor.map(ler, meses))
    partes = [dados for dados, _ in resultados if dados is not None]
    indisponiveis = [erro for _, erro in resultados if erro is not None]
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


def panorama(horario, usinas, inicio, fim):
    selecionar = st.selectbox("Subsistema", ["SIN", *SUBSISTEMAS], key="term_panorama_sistema",
                              format_func=lambda s: REGIAO.get(s, s))
    colunas = [GERACAO, FOM]
    base = (somar_sin(horario, colunas) if selecionar == "SIN"
            else horario[horario[SUBSISTEMA].eq(selecionar)])
    if base.empty:
        st.info("Sem horas válidas para o recorte térmico selecionado.")
        return
    esperadas = int(((fim + 1).start_time - inicio.start_time) / pd.Timedelta(hours=1))
    kpis = st.columns(3)
    kpis[0].metric("Geração térmica verificada", f"{numero(base[GERACAO].sum() / 1000)} GWh")
    fom = base[FOM].sum(min_count=1)
    kpis[1].metric("Despacho fora da ordem de mérito",
                   f"{numero(fom / 1000)} GWh" if pd.notna(fom) else "Sem dados")
    kpis[2].metric("Horas com dados térmicos", f"{numero(len(base), 0)} / {numero(esperadas, 0)}")
    st.caption(f"Dados de {base[INSTANTE].min():%d/%m/%Y %H:%M} a "
               f"{base[INSTANTE].max():%d/%m/%Y %H:%M}.")
    st.caption("O despacho fora do mérito (val_despfom) é uma ordem do ONS, "
               "não geração medida. Exclui inflexibilidade fora do mérito e exportação. "
               f"Campo disponível em {numero(base[FOM].notna().sum(), 0)} de {numero(len(base), 0)} horas.")
    mensal = (base.assign(Mês=base[INSTANTE].dt.to_period("M"))
              .groupby("Mês")[colunas].sum(min_count=1) / 1000)
    mensal = mensal.reindex(pd.period_range(inicio, fim, freq="M"))
    mensal.index = mensal.index.strftime("%m/%Y")
    with st.container(border=True):
        st.subheader("Evolução mensal da geração")
        exibir_grafico(mensal.rename_axis("Mês").reset_index(), "Mês", colunas, "GWh", "Mês", "bar")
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


def comparacao(horario, inicio, fim, snapshot):
    col1, col2 = st.columns(2)
    selecionar = col1.selectbox("Subsistema", SUBSISTEMAS, index=1,
                               key="term_compara_sistema", format_func=REGIAO.get)
    fontes = col2.selectbox("Fonte do curtailment", [("EOL", "UFV"), ("EOL",), ("UFV",)],
                           format_func=lambda f: {"EOL": "Eólica", "UFV": "Solar",
                                                 "EOL+UFV": "Eólica e solar"}["+".join(f)],
                           key="term_compara_fonte")
    if "UFV" in fontes and (inicio.year, inicio.month) < INICIO_COBERTURA_UFV:
        st.info("O ONS só registra o curtailment solar a partir de abril/2024. "
                "Meses anteriores não entram quando a seleção inclui Solar.")
    with st.spinner("Cruzando as horas do ONS e dos Parquets de curtailment…"):
        cruzado, faltantes = preparar_comparacao(horario, inicio, fim, fontes, snapshot)
    if faltantes:
        st.warning("Sem Parquet renovável válido em: " + ", ".join(m.strftime("%m/%Y") for m in faltantes))
    base = cruzado[cruzado[SUBSISTEMA].eq(selecionar)]
    if base.empty:
        st.info("Não há horas em comum com dados válidos para esse recorte.")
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
                    if horas_fom_com_corte else "Sem horas comparáveis"))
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
        detalhe = detalhe.set_index("Hora")[colunas].reindex(range(24)).rename_axis("Hora").reset_index()
        exibir_grafico(detalhe, "Hora", colunas, "MW médios na hora", "Hora do dia")


def renderizar_pagina_termicas(ultimo_ano, ultimo_mes, snapshot):
    with st.container(key="pagina_termicas"):
        st.title("Térmicas")
        st.caption("Geração das usinas térmicas acompanhadas pelo ONS. "
                   f"Fonte: [Geração Térmica por Motivo de Despacho]({ONS}).")
        anos = list(range(2024, min(ultimo_ano, 2026) + 1))
        ano_default = anos[-1]
        mes_default = ultimo_mes if ano_default == ultimo_ano else 12
        meses = lambda ano: range(1, (ultimo_mes if ano == ultimo_ano else 12) + 1)
        nomes = ("Janeiro Fevereiro Março Abril Maio Junho Julho Agosto Setembro Outubro Novembro Dezembro").split()
        fmt = lambda m: f"{m:02d} - {nomes[m - 1]}"
        with st.container(border=True):
            a, b, c, d, e = st.columns([0.9, 1.4, 0.9, 1.4, 0.8], vertical_alignment="bottom")
            ai = a.selectbox("Ano inicial", anos, index=len(anos)-1, key="term_ano_i")
            mi = b.selectbox("Mês inicial", meses(ai), index=min(mes_default, len(meses(ai)))-1,
                             format_func=fmt, key="term_mes_i")
            af = c.selectbox("Ano final", anos, index=len(anos)-1, key="term_ano_f")
            mf = d.selectbox("Mês final", meses(af), index=len(meses(af))-1, format_func=fmt, key="term_mes_f")
            if e.button("Aplicar", type="primary", width="stretch", key="term_aplicar"):
                inicio = pd.Period(year=ai, month=mi, freq="M")
                fim = pd.Period(year=af, month=mf, freq="M")
                if inicio > fim:
                    st.warning("O mês inicial não pode ser posterior ao mês final.")
                else:
                    with st.spinner("Carregando o histórico térmico mensal do ONS…"):
                        horario, usinas, faltantes = carregar_termicas(inicio, fim)
                    st.session_state["term_resultado"] = (inicio, fim, horario, usinas, faltantes)
        if "term_resultado" not in st.session_state:
            st.info("Selecione um período e clique em Aplicar.")
            return
        inicio, fim, horario, usinas, faltantes = st.session_state["term_resultado"]
        st.caption(f"Período aplicado: **{inicio:%m/%Y} a {fim:%m/%Y}**")
        if faltantes:
            st.warning("Dados térmicos indisponíveis em: "
                       + ", ".join(m.strftime("%m/%Y") for m in faltantes)
                       + ". Esses meses não foram tratados como zero.")
        if horario.empty:
            st.info("Nenhuma hora térmica válida no período. Confira a disponibilidade no ONS e tente novamente.")
            return
        visao = st.segmented_control("Visão", ["Panorama térmico", "Curtailment × térmicas"],
                                     default="Panorama térmico", required=True, key="term_visao")
        if visao == "Panorama térmico":
            panorama(horario, usinas, inicio, fim)
        else:
            comparacao(horario, inicio, fim, snapshot)
