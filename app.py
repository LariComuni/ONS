"""
Aplicação Streamlit para visualização de curtailment.

Regras das bases:
- dados EOL e UFV: período escolhido pelo usuário;
- fator de capacidade: última competência mensal completa;
- subestações: cadastro mais atual disponível;
- linhas de transmissão: cadastro mais atual disponível.
"""
from datetime import date, datetime
from pathlib import Path
from io import BytesIO
import re
import unicodedata

import pandas as pd
import plotly.express as px
import matplotlib.pyplot as plt
import streamlit as st
import streamlit.components.v1 as components
import base64

from src.mapa import (
    carregar_malha_ufs,
    criar_mapa_inicial,
    criar_mapa_interativo,
)
from src.coleta_auxiliares import carregar_subestacoes
from src.fator_capacidade_mapa import identidade_fator_capacidade
from src.subestacoes_mapa import preparar_subestacoes_mapa
from src.pipeline import preparar_dados_aplicacao
from src.processamento_mensal_portfolio import carregar_portfolio_mensal, preparar_cp45_mensal
from src.analise_subsistemas import (
    calcular_kpis_curtailment,
    preparar_curtailment_mensal_subsistemas,
    preparar_download_curtailment_mensal,
    preparar_perfil_horario_curtailment,
    preparar_download_perfil_horario,
    preparar_corte_subsistema_tipo,  
    preparar_resumo_subsistemas,
    preparar_exportacao_subsistemas
)
from src.analise_ativos_elera import (
    ATIVOS_ELERA,
    obter_opcoes_ativos_elera,
    calcular_kpis_ativos_elera,
    preparar_curtailment_mensal_ativos_elera,
    preparar_geracao_esperada_mensal_ativos_elera,
    preparar_participacao_curtailment_ativos_elera,
    preparar_participacao_geracao_ativos_elera,
    preparar_analise_individual_ativo_elera,
    preparar_exportacao_detalhada_ativos_elera,
)
from src.periodo_evt_cp45 import DadosEVTIndisponiveis
from src.leitura_evt_parquet import identidade_snapshot_evt
from src.dados_pld import (
    carregar_bases_pld,
    preparar_pld_aberto,
)
from src.analise_cp45 import (
    obter_opcoes_filtros_cp45,
    preparar_analise_individual_cp45,
    preparar_analise_fonte_cp45,
)
from src.exportacao_cp45 import LIMITE_LINHAS_CP45, gerar_excel_grafico_cp45, gerar_excel_horario_cp45
from src.graficos_cp45 import (
    grafico_curtailment_cenarios_cp45,
    grafico_corte_cenarios_cp45,
    grafico_mensal_cenario_cp45,
)
# ============================================================
# CONFIGURAÇÃO
# ============================================================

st.set_page_config(
    page_title="SINmulator",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
        header[data-testid="stHeader"] {
            display: none;
        }

        .block-container {
            max-width: 100%;
            padding-top: 0 !important;
            padding-right: 0 !important;
            padding-bottom: 0 !important;
            padding-left: 0 !important;
        }

        /* Barra superior */

        .sin-navbar {
            display: flex;
            align-items: center;
            justify-content: space-between;

            width: 100vw;
            min-height: 64px;

            margin: 0;
            padding: 0.65rem 2rem;

            background-color: #071f3d;
            box-sizing: border-box;
            box-shadow: 0 2px 8px rgba(7, 31, 61, 0.2);
        }

        .sin-navbar-marca {
            display: flex;
            align-items: center;
            gap: 0.65rem;
        }

        .sin-navbar-icone {
            display: inline-flex;
            align-items: center;
            justify-content: center;

            width: 30px;
            height: 30px;

            color: #ffffff;
            font-family: Arial, sans-serif;
            font-size: 1.65rem;
            font-weight: 700;
            line-height: 1;
        }

        .sin-navbar-nome {
            color: #ffffff;
            font-family:
                "Trebuchet MS",
                "Segoe UI",
                sans-serif;
            font-size: 1.55rem;
            font-weight: 800;
            letter-spacing: -0.025rem;
            line-height: 1;
        }

        .sin-navbar-menu {
            display: flex;
            align-items: center;
            gap: 0.9rem;
        }
        
        .sin-navbar-item {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 0.55rem;
        
            min-width: 112px;
            height: 42px;
            padding: 0 1rem;
            
            box-sizing: border-box;
        
            color: rgba(255, 255, 255, 0.78) !important;
            background-color: transparent;
        
            border: 1px solid transparent;
            border-radius: 8px;
        
            font-family:
                "Segoe UI",
                sans-serif;
            font-size: 0.9rem;
            font-weight: 600;
            line-height: 1;
        
            text-decoration: none !important;
        
            cursor: pointer;
        
            transition:
                color 0.15s ease,
                background-color 0.15s ease,
                border-color 0.15s ease;
        }
        
        .sin-navbar-item:hover {
            color: #ffffff !important;
            background-color: rgba(255, 255, 255, 0.08);
        
            text-decoration: none !important;
        }
        
        .sin-navbar-item:focus,
        .sin-navbar-item:active,
        .sin-navbar-item:visited {
            text-decoration: none !important;
        }
        
        .sin-navbar-item-ativo {
            color: #ffffff !important;
            background-color: #204777;
        
            border-color: rgba(255, 255, 255, 0.08);
        
            text-decoration: none !important;
        
            box-shadow:
                inset 0 0 0 1px
                rgba(255, 255, 255, 0.04);
        }
        
        .sin-navbar-item-icone {
            display: inline-flex;
            align-items: center;
            justify-content: center;
        
            color: inherit;
            font-size: 1rem;
            line-height: 1;
        }

        .sin-navbar-item-elera {
            min-width: 138px;
            gap: 0.45rem;
        }
        
        .sin-navbar-logo-elera {
            display: inline-flex;
            align-items: center;
            justify-content: center;
        
            flex: 0 0 20px;
        
            width: 20px;
            height: 20px;
        
            overflow: hidden;
        
            background-color: #ffffff;
        
            border: 1px solid rgba(255, 255, 255, 0.35);
            border-radius: 50%;
        
            box-sizing: border-box;
        }
        
        .sin-navbar-logo-elera img {
            display: block;
        
            width: 18px;
            height: 18px;
        
            margin: 0;
            padding: 0;
        
            object-fit: contain;
            object-position: center;
        
            border: 0;
            border-radius: 50%;
        }
        
        .sin-navbar-logo-elera-fallback {
            color: #f97316;
            font-family:
                "Segoe UI Symbol",
                Arial,
                sans-serif;
            font-size: 1.1rem;
            line-height: 1;
        }

        /* A quinta opção do menu continua acessível em telas estreitas. */
.sin-navbar-menu {
    min-width: 0;
    overflow-x: auto;
    padding: 0.15rem 0;
}
.sin-navbar-menu .sin-navbar-item {
    flex-shrink: 0;
}
.st-key-pagina_termicas {
    width: min(1500px, calc(100vw - 3rem));
    margin: 1rem auto 2rem;
}

/* Barra suspensa de filtros */

        .st-key-filtros_mapa {
            position: relative;
            z-index: 50;

            width: min(1120px, calc(100vw - 3rem));

            margin-top: 14px;
            margin-right: auto;
            margin-bottom: 0;
            margin-left: auto;

            padding: 0.55rem 0.75rem 0.7rem;

            background-color: rgba(255, 255, 255, 0.97);
            backdrop-filter: blur(12px);

            border: 1px solid rgba(203, 213, 225, 0.95);
            border-radius: 13px;

            box-shadow:
                0 10px 28px rgba(15, 23, 42, 0.2);

            box-sizing: border-box;
        }

        .st-key-filtros_mapa
        div[data-testid="stVerticalBlockBorderWrapper"] {
            padding: 0;
            background: transparent;
            border: 0;
            box-shadow: none;
        }

        .st-key-filtros_mapa
        div[data-testid="stSelectbox"] {
            min-width: 0;
        }

        .st-key-filtros_mapa
        div[data-testid="stSelectbox"] label {
            color: #334155;
            font-size: 0.78rem;
            font-weight: 600;
        }

        .st-key-filtros_mapa
        div[data-testid="stButton"] button {
            min-height: 40px;
            border-radius: 9px;
            font-weight: 600;
        }

        .st-key-filtros_mapa
        div[data-testid="stStatusWidget"],
        .st-key-filtros_mapa
        div[data-testid="stSpinner"] {
            margin-top: 0.45rem;
            margin-bottom: 0;
        }
        
        .st-key-filtros_mapa
        div[data-testid="stSpinner"] p {
            color: #475569;
            font-size: 0.82rem;
        }

        .resumo-filtros {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 0.5rem;
        
            margin-top: 0.45rem;
            padding-top: 0.55rem;
        
            color: #64748b;
            border-top: 1px solid #e2e8f0;
        
            font-size: 0.79rem;
            line-height: 1.4;
            text-align: left;
        }
        
        .resumo-filtros strong {
            color: #334155;
            font-weight: 600;
        }
        
        .resumo-filtros-icone {
            flex: 0 0 auto;
            color: #22a06b;
            font-size: 0.55rem;
        }

        /* Área do mapa */

        .st-key-area_mapa {
            position: relative;
            z-index: 1;

            width: 100vw;
            left: 50%;
            margin-left: -50vw;

            padding: 0;
            overflow: hidden;
        }

        .st-key-area_mapa
        div[data-testid="stVerticalBlock"] {
            gap: 0;
        }

        .st-key-area_mapa iframe {
            display: block;
            width: 100% !important;
            margin: 0;
            padding: 0;
            border: 0;
        }

        /* Premissas e variáveis: mesmo formato compacto da aba Térmicas. */
        .st-key-premissas_pagina {
            width: min(1500px, calc(100vw - 3rem));
            margin: 1rem auto 2rem;
        }

        .st-key-premissas_pagina [data-testid="stMarkdownContainer"] :is(p, li, th, td, code) {
            font-size: 0.8125rem;
        }

        /* Filtros da página Subsistemas */

        .st-key-filtros_subsistemas {
            position: relative;
            z-index: 10;
        
            width: min(1120px, calc(100vw - 3rem));
        
            margin-top: 14px;
            margin-right: auto;
            margin-bottom: 1.25rem;
            margin-left: auto;
        
            padding: 0.55rem 0.75rem 0.7rem;
        
            background-color: rgba(255, 255, 255, 0.97);
            backdrop-filter: blur(12px);
        
            border: 1px solid rgba(203, 213, 225, 0.95);
            border-radius: 13px;
        
            box-shadow:
                0 10px 28px rgba(15, 23, 42, 0.14);
        
            box-sizing: border-box;
        }
        
        .st-key-filtros_subsistemas
        div[data-testid="stVerticalBlockBorderWrapper"] {
            padding: 0;
            background: transparent;
            border: 0;
            box-shadow: none;
        }
        
        .st-key-filtros_subsistemas
        div[data-testid="stSelectbox"] {
            min-width: 0;
        }
        
        .st-key-filtros_subsistemas
        div[data-testid="stSelectbox"] label {
            color: #334155;
            font-size: 0.78rem;
            font-weight: 600;
        }
        
        .st-key-filtros_subsistemas
        div[data-testid="stButton"] button {
            min-height: 40px;
            border-radius: 9px;
            font-weight: 600;
        }

        /* Filtros da página Ativos Elera */

        .st-key-filtros_ativos_elera {
            position: relative;
            z-index: 10;
        
            width: min(1120px, calc(100vw - 3rem));
        
            margin-top: 14px;
            margin-right: auto;
            margin-bottom: 1.25rem;
            margin-left: auto;
        
            padding: 0.55rem 0.75rem 0.7rem;
        
            background-color: rgba(255, 255, 255, 0.97);
            backdrop-filter: blur(12px);
        
            border: 1px solid rgba(203, 213, 225, 0.95);
            border-radius: 13px;
        
            box-shadow:
                0 10px 28px rgba(15, 23, 42, 0.14);
        
            box-sizing: border-box;
        }
        
        .st-key-filtros_ativos_elera
        div[data-testid="stVerticalBlockBorderWrapper"] {
            padding: 0;
        
            background: transparent;
        
            border: 0;
            box-shadow: none;
        }
        
        .st-key-filtros_ativos_elera
        div[data-testid="stSelectbox"] {
            min-width: 0;
        }
        
        .st-key-filtros_ativos_elera
        div[data-testid="stSelectbox"] label {
            color: #334155;
            font-size: 0.78rem;
            font-weight: 600;
        }
        
        .st-key-filtros_ativos_elera
        div[data-testid="stButton"] button {
            min-height: 40px;
        
            border-radius: 9px;
        
            font-weight: 600;
        }
        
        /* Filtros de período da CP45 e de Térmicas */
        :is(.st-key-filtros_cp45, .st-key-filtros_termicas) {
            position: relative;
            z-index: 10;
        
            width: min(1120px, calc(100vw - 3rem));
        
            margin-top: 14px;
            margin-right: auto;
            margin-bottom: 1.25rem;
            margin-left: auto;
        
            padding: 0.55rem 0.75rem 0.7rem;
        
            background-color: rgba(255,255,255,0.97);
            backdrop-filter: blur(12px);
        
            border: 1px solid rgba(203,213,225,0.95);
            border-radius: 13px;
        
            box-shadow:
                0 10px 28px rgba(15,23,42,0.14);
        
            box-sizing: border-box;
        }
        
        :is(.st-key-filtros_cp45, .st-key-filtros_termicas)
        div[data-testid="stVerticalBlockBorderWrapper"] {
            padding: 0;
            background: transparent;
            border: 0;
            box-shadow: none;
        }
        
        :is(.st-key-filtros_cp45, .st-key-filtros_termicas)
        div[data-testid="stSelectbox"] label {
            color: #334155;
            font-size: 0.78rem;
            font-weight: 600;
        }
        
        :is(.st-key-filtros_cp45, .st-key-filtros_termicas)
        div[data-testid="stButton"] button {
            min-height: 40px;
            border-radius: 9px;
            font-weight: 600;
        }
        
        /* Spinner apenas da aba Subsistemas */

        .st-key-filtros_subsistemas
        div[data-testid="stStatusWidget"],
        .st-key-filtros_subsistemas
        div[data-testid="stSpinner"] {
            margin-top: 0.45rem;
            margin-bottom: 0;
        }
        
        .st-key-filtros_subsistemas
        div[data-testid="stSpinner"] p {
            color: #475569;
        }

        :is(.st-key-filtros_subsistemas, .st-key-filtros_cp45, .st-key-filtros_termicas)
        div[data-testid="stSpinner"] p {
            font-size: 0.82rem;
        }

        /* Spinner apenas da aba Ativos Elera */

        .st-key-filtros_ativos_elera
        div[data-testid="stStatusWidget"],
        .st-key-filtros_ativos_elera
        div[data-testid="stSpinner"] {
            margin-top: 0.45rem;
            margin-bottom: 0;
        }
        
        .st-key-filtros_ativos_elera
        div[data-testid="stSpinner"] p {
            color: #475569;
            font-size: 0.82rem;
        }

        /* resumo subsistemas */

        .resumo-subsistemas-filtros {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 0.5rem;
        
            margin-top: 0.45rem;
            padding-top: 0.5rem;
        
            color: #64748b;
            border-top: 1px solid #e2e8f0;
        
            font-size: 0.79rem;
            line-height: 1.4;
            text-align: center;
        }
        
        .resumo-subsistemas-filtros strong {
            color: #334155;
            font-weight: 600;
        }
        
        .resumo-subsistemas-indicador {
            flex: 0 0 auto;
        
            color: #22a06b;
            font-size: 0.55rem;
        }
        
        /* Títulos das páginas: mesma referência visual de Ativos Elera. */
        :is(.cabecalho-subsistemas, .cabecalho-ativos-elera, .cabecalho-cp45) {
            width: min(1500px, calc(100vw - 3rem));
            margin: 0.35rem auto 0.85rem;
        }

        :is(.cabecalho-subsistemas, .cabecalho-ativos-elera, .cabecalho-cp45) h1 {
            margin: 0 0 0.25rem;
            padding: 0;
            font-family: inherit;
            color: #0f2948;
            font-size: 1.65rem;
            font-weight: 700;
            line-height: 1.2;
            text-align: left;
        }

        /* Seletor de usina CP45*/
        .st-key-seletor_usina_cp45 {
            width: min(1500px, calc(100vw - 3rem));
        
            margin-right: auto;
            margin-left: auto;
            margin-bottom: 0.85rem;
        }
        
        /* KPIS */
        .kpis-subsistemas {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 1rem;
        
            width: min(1500px, calc(100vw - 3rem));
        
            margin-top: 1rem;
            margin-right: auto;
            margin-bottom: 1.25rem;
            margin-left: auto;
        }
        
        .kpi-subsistema-card {
            display: flex;
            align-items: center;
            gap: 0.85rem;
        
            min-width: 0;
            min-height: 86px;
        
            padding: 0.85rem 1rem;
        
            background:
                linear-gradient(
                    135deg,
                    #ffffff 0%,
                    #fbfdff 100%
                );
        
            border: 1px solid #e5edf5;
            border-radius: 13px;
        
            box-shadow:
                0 6px 18px rgba(15, 42, 70, 0.08);
        
            box-sizing: border-box;
        }
        
        .kpi-subsistema-icone {
            display: inline-flex;
            align-items: center;
            justify-content: center;
        
            flex: 0 0 auto;
        
            width: 48px;
            height: 48px;
        
            border-radius: 50%;
        }
        
        .kpi-subsistema-simbolo {
            display: inline-flex;
            align-items: center;
            justify-content: center;
        
            width: 100%;
            height: 100%;
        
            color: currentColor;
            font-family:
                "Segoe UI Symbol",
                Arial,
                sans-serif;
            font-size: 1.55rem;
            font-weight: 700;
            line-height: 1;
        
            user-select: none;
        }
        
        .kpi-icone-corte {
            color: #05aaa4;
            background-color: #ddf8f6;
        }
        
        .kpi-icone-subsistema {
            color: #ef476f;
            background-color: #ffe8ed;
        }
        
        .kpi-icone-tipo {
            color: #7959da;
            background-color: #eee9ff;
        }
        
        .kpi-icone-mes {
            color: #2979e8;
            background-color: #e4f0ff;
        }
        
        .kpi-subsistema-conteudo {
            min-width: 0;
        }
        
        .kpi-subsistema-titulo {
            margin-bottom: 0.25rem;
        
            color: #53667c;
            font-size: 0.82rem;
            font-weight: 650;
            line-height: 1.2;
        }
        
        .kpi-subsistema-valor {
            overflow: hidden;
        
            color: #102d57;
            font-size: 1.22rem;
            font-weight: 750;
            line-height: 1.2;
        
            text-overflow: ellipsis;
            white-space: nowrap;
        }
        
        .kpi-subsistema-detalhe {
            margin-top: 0.22rem;
        
            color: #7c8ca0;
            font-size: 0.75rem;
            line-height: 1.3;
        }
        
        .kpi-subsistema-card {
            min-height: 96px;
            padding: 0.95rem 1.05rem;
        }

        /* KPIs ativos elera */
        
        .kpis-ativos-elera {
            display: grid;
            grid-template-columns:
                repeat(4, minmax(0, 1fr));
            gap: 1rem;
        
            width: min(1500px, calc(100vw - 3rem));
        
            margin-top: 1rem;
            margin-right: auto;
            margin-bottom: 1.25rem;
            margin-left: auto;
        }
        
        .kpi-elera-card {
            display: flex;
            align-items: center;
            gap: 0.85rem;
        
            min-width: 0;
            min-height: 96px;
        
            padding: 0.95rem 1.05rem;
        
            background:
                linear-gradient(
                    135deg,
                    #ffffff 0%,
                    #fbfdff 100%
                );
        
            border: 1px solid #e5edf5;
            border-radius: 13px;
        
            box-shadow:
                0 6px 18px rgba(15, 42, 70, 0.08);
        
            box-sizing: border-box;
        }
        
        .kpi-elera-icone {
            display: inline-flex;
            align-items: center;
            justify-content: center;
        
            flex: 0 0 auto;
        
            width: 48px;
            height: 48px;
        
            border-radius: 50%;
        }
        
        .kpi-elera-simbolo {
            display: inline-flex;
            align-items: center;
            justify-content: center;
        
            width: 100%;
            height: 100%;
        
            color: currentColor;
        
            font-family:
                "Segoe UI Symbol",
                Arial,
                sans-serif;
            font-size: 1.55rem;
            font-weight: 700;
            line-height: 1;
        
            user-select: none;
        }
        
        .kpi-elera-conteudo {
            min-width: 0;
        }
        
        .kpi-elera-titulo {
            margin-bottom: 0.25rem;
        
            color: #53667c;
            font-size: 0.82rem;
            font-weight: 650;
            line-height: 1.2;
        }
        
        .kpi-elera-valor {
            overflow: hidden;
        
            color: #102d57;
            font-size: 1.22rem;
            font-weight: 750;
            line-height: 1.2;
        
            text-overflow: ellipsis;
            white-space: nowrap;
        }
        
        .kpi-elera-detalhe {
            margin-top: 0.22rem;
        
            color: #7c8ca0;
            font-size: 0.75rem;
            line-height: 1.3;
        }
        
        /* Geração esperada */
        
        .kpi-elera-icone-geracao {
            color: #2979e8;
            background-color: #e4f0ff;
        }
        
        /* Curtailment */
        
        .kpi-elera-icone-curtailment {
            color: #d97706;
            background-color: #fff3d6;
        }
        
        /* Corte médio */
        
        .kpi-elera-icone-corte {
            color: #05aaa4;
            background-color: #ddf8f6;
        }
        
        /* Usina mais cortada */
        
        .kpi-elera-icone-usina {
            color: #ef476f;
            background-color: #ffe8ed;
        }

        /* KPIs CP45 */
        
        .kpis-cp45 {
            display: grid;
        
            grid-template-columns:
                repeat(4, minmax(0, 1fr));
        
            gap: 1rem;
        
            width: min(1500px, calc(100vw - 3rem));
        
            margin-top: 1rem;
            margin-right: auto;
            margin-bottom: 1.25rem;
            margin-left: auto;
        }
        .kpi-cp45-card {
            display: flex;
            align-items: center;
            gap: 0.85rem;
        
            min-width: 0;
            min-height: 96px;
        
            padding: 0.95rem 1.05rem;
        
            background:
                linear-gradient(
                    135deg,
                    #ffffff 0%,
                    #fbfdff 100%
                );
        
            border: 1px solid #e5edf5;
            border-radius: 13px;
        
            box-shadow:
                0 6px 18px rgba(15, 42, 70, 0.08);
        
            box-sizing: border-box;
        }
        
        .kpi-cp45-icone {
            display: inline-flex;
            align-items: center;
            justify-content: center;
        
            flex: 0 0 auto;
        
            width: 48px;
            height: 48px;
        
            border-radius: 50%;
        }
        
        .kpi-cp45-simbolo {
            display: inline-flex;
            align-items: center;
            justify-content: center;
        
            width: 100%;
            height: 100%;
        
            color: currentColor;
        
            font-family:
                "Segoe UI Symbol",
                Arial,
                sans-serif;
        
            font-size: 1.55rem;
            font-weight: 700;
            line-height: 1;
        
            user-select: none;
        }
        
        .kpi-cp45-conteudo {
            min-width: 0;
        }
        
        .kpi-cp45-titulo {
            margin-bottom: 0.25rem;
        
            color: #53667c;
        
            font-size: 0.82rem;
            font-weight: 650;
            line-height: 1.2;
        }
        
        .kpi-cp45-valor {
            overflow: hidden;
        
            color: #102d57;
        
            font-size: 1.22rem;
            font-weight: 750;
            line-height: 1.2;
        
            text-overflow: ellipsis;
            white-space: nowrap;
        }
        
        .kpi-cp45-detalhe {
            margin-top: 0.22rem;
        
            color: #7c8ca0;
        
            font-size: 0.75rem;
            line-height: 1.3;
        }
        /* Geração esperada */

        .kpi-cp45-icone-geracao {
            color: #2979e8;
            background-color: #e4f0ff;
        }
        
        /* Curtailment */
        
        .kpi-cp45-icone-curtailment {
            color: #e05454;
            background-color: #ffe9e9;
        }
        
        /* Melhor cenário */
        
        .kpi-cp45-icone-cenario {
            color: #7959da;
            background-color: #eee9ff;
        }
        
        /* Redução potencial */
        
        .kpi-cp45-icone-reducao {
            color: #05aaa4;
            background-color: #ddf8f6;
        }
        
        /* GRÁFICO CURT */

        .cabecalho-card-grafico {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 0.75rem;
        
            width: 100%;
            min-height: 38px;
            margin: 0;
            padding: 0;
        }
        
        .titulo-card-grafico,
        .st-key-pagina_termicas .st-key-card_ranking_termicas [data-testid="stHeading"] h3 {
            display: flex;
            align-items: center;
        
            min-height: 38px;
            margin: 0;
            padding: 0;
        
            color: #102d57;
            font-size: 1.15rem;
            font-weight: 750;
            line-height: 1.2;
        }

        /* graficos ativos elera portfólio */
        
        .st-key-graficos_portfolio_elera {
            width: min(1500px, calc(100vw - 3rem));
        
            margin-top: 0.75rem;
            margin-right: auto;
            margin-bottom: 1.5rem;
            margin-left: auto;
        }
        
        .st-key-card_mensal_elera,
        .st-key-card_participacao_elera {
            width: 100%;
            min-height: 405px;
        
            margin: 0;
        
            padding: 0.75rem 0.85rem 0.45rem;
        
            background-color: #ffffff;
        
            border: 1px solid #e2e8f0;
            border-radius: 13px;
        
            box-shadow:
                0 6px 18px rgba(15, 42, 70, 0.08);
        
            box-sizing: border-box;
        }
        
        .st-key-card_mensal_elera
        div[data-testid="stVerticalBlockBorderWrapper"],
        .st-key-card_participacao_elera
        div[data-testid="stVerticalBlockBorderWrapper"] {
            border: 0;
            box-shadow: none;
        }

        /* Seletor de métrica dentro do card mensal ativos elera */

        .st-key-card_mensal_elera
        div[data-testid="stSegmentedControl"] {
            display: flex;
            justify-content: flex-end;
        
            width: 100%;
        }
        
        .st-key-card_mensal_elera
        div[data-testid="stSegmentedControl"] > div {
            width: auto;
        }
        
        .st-key-card_mensal_elera
        div[data-testid="stSegmentedControl"] button {
            min-height: 34px;
        
            padding: 0.35rem 0.65rem;
        
            font-size: 0.78rem;
            line-height: 1;
            white-space: nowrap;
        }
        /* Subtítulos de seção: mesma hierarquia de Análise por ativo. */
        
        .titulo-secao-elera {
            width: min(1500px, calc(100vw - 3rem));
            margin-inline: auto;
        }

        .titulo-secao-elera,
        .st-key-pagina_termicas [data-testid="stHeading"] h3:not(.st-key-card_ranking_termicas *) {
            margin-block: 0 0.65rem;
            padding: 0;
            color: #0f2948;
            font-family: inherit;
            font-size: 1.15rem;
            font-weight: 700;
            line-height: 1.2;
            letter-spacing: normal;
            text-align: left;
        }

        .st-key-seletor_ativo_elera,
        .st-key-analise_individual_elera {
            width: min(1500px, calc(100vw - 3rem));
        
            margin-right: auto;
            margin-left: auto;
        }
        
        .st-key-seletor_ativo_elera {
            margin-bottom: 0.85rem;
        }
        
        .st-key-analise_individual_elera {
            margin-bottom: 1.5rem;
        }
        
        /* Seletor visual dos ativos */
        
        .st-key-seletor_ativo_elera
        div[data-testid="stPills"] {
            width: 100%;
        }
        
        .st-key-seletor_ativo_elera
        div[data-testid="stPills"] > div {
            display: flex;
            flex-wrap: wrap;
            gap: 0.5rem;
        
            width: 100%;
        }
        
        .st-key-seletor_ativo_elera
        div[data-testid="stPills"] button {
            min-height: 38px;
        
            padding: 0.45rem 0.8rem;
        
            color: #475569;
            background-color: #ffffff;
        
            border: 1px solid #dbe3ec;
            border-radius: 999px;
        
            font-size: 0.8rem;
            font-weight: 600;
        
            box-shadow:
                0 2px 6px rgba(15, 42, 70, 0.05);
        }
        
        /* Cards da análise individual */
        
        .st-key-card_grafico_ativo_elera,
        .st-key-card_resumo_ativo_elera {
            width: 100%;
            min-height: 450px;
        
            margin: 0;
            padding: 0.8rem 0.9rem;
        
            background-color: #ffffff;
        
            border: 1px solid #e2e8f0;
            border-radius: 13px;
        
            box-shadow:
                0 6px 18px rgba(15, 42, 70, 0.08);
        
            box-sizing: border-box;
        }
        
        .st-key-card_grafico_ativo_elera
        div[data-testid="stVerticalBlockBorderWrapper"],
        .st-key-card_resumo_ativo_elera
        div[data-testid="stVerticalBlockBorderWrapper"] {
            height: 100%;
        
            border: 0;
            box-shadow: none;
        }

        /* Seletores do gráfico individual */

        .st-key-card_grafico_ativo_elera
        div[data-testid="stSegmentedControl"] {
            display: flex;
            justify-content: flex-end;
        
            width: 100%;
        }
        
        .st-key-card_grafico_ativo_elera
        div[data-testid="stSegmentedControl"] > div {
            width: auto;
        }
        
        .st-key-card_grafico_ativo_elera
        div[data-testid="stSegmentedControl"] button {
            min-height: 34px;
        
            padding: 0.35rem 0.55rem;
        
            font-size: 0.75rem;
            line-height: 1;
            white-space: nowrap;
        }
        
        /* Conteúdo do card de resumo */
        
        .resumo-ativo-elera {
            display: flex;
            flex-direction: column;
        
            padding: 0.35rem 0.25rem 0;
        
            box-sizing: border-box;
        }
        .titulo-composicao-circular {
            margin-top: auto;
            margin-bottom: 0.15rem;
            padding-top: 0.75rem;
        
            color: #102d57;
            font-size: 0.85rem;
            font-weight: 700;
            line-height: 1.2;
        }
        /* Cabeçalho compacto do ativo */

        .resumo-ativo-cabecalho-compacto {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 0.75rem;
        
            width: 100%;
        
            padding: 0.15rem 0 0.7rem;
        
            border-bottom: 1px solid #e2e8f0;
        
            box-sizing: border-box;
        }
        
        .resumo-ativo-identificacao {
            display: flex;
            align-items: center;
            gap: 0.55rem;
        
            min-width: 0;
        }
        
        .resumo-ativo-nome-compacto {
            overflow: hidden;
        
            color: #102d57;
            font-size: 1.1rem;
            font-weight: 750;
            line-height: 1.2;
        
            text-overflow: ellipsis;
            white-space: nowrap;
        }

        .resumo-ativo-selos {
            display: flex;
            align-items: center;
            justify-content: flex-end;
            gap: 0.45rem;
        
            flex: 0 0 auto;
        }
        
        .resumo-ativo-selo {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 0.3rem;
        
            padding: 0.35rem 0.55rem;
        
            border: 1px solid transparent;
            border-radius: 999px;
        
            font-size: 0.72rem;
            font-weight: 650;
            line-height: 1;
            white-space: nowrap;
        }
        
        .resumo-ativo-selo-solar {
            color: #d97706;
            background-color: #fff6dc;
        
            border-color: #fde7a9;
        }
        
        .resumo-ativo-selo-eolica {
            color: #2f78ad;
            background-color: #eaf4fb;
        
            border-color: #d2e7f5;
        }
        
        .resumo-ativo-selo-local {
            color: #40668c;
            background-color: #f5f8fb;
        
            border-color: #dfe7ef;
        }
        
        .resumo-ativo-selo-icone {
            display: inline-flex;
            align-items: center;
            justify-content: center;
        
            font-family:
                "Segoe UI Symbol",
                Arial,
                sans-serif;
            font-size: 0.8rem;
            line-height: 1;
        }
        
        /* KPIs internos do ativo */
        
        .resumo-ativo-kpis {
            display: grid;
            grid-template-columns:
                repeat(3, minmax(0, 1fr));
            align-items: stretch;
            gap: 0.6rem;
        
            width: 100%;
        
            margin-top: 0.65rem;
            margin-bottom: 0.25rem;
        }
        .resumo-ativo-kpi {
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
        
            min-width: 0;
            min-height: 82px;
        
            padding: 0.75rem 0.65rem;
        
            text-align: center;
        
            background-color: #f8fafc;
        
            border: 1px solid #e5edf5;
            border-radius: 9px;
        
            box-sizing: border-box;
        }
        
        .resumo-ativo-kpi span,
        .resumo-ativo-kpi small {
            display: block;
        
            width: 100%;
        
            color: #7c8ca0;
        
            font-size: 0.7rem;
            line-height: 1.3;
            text-align: center;
        }
        
        .resumo-ativo-kpi strong {
            display: block;
        
            width: 100%;
        
            margin-top: 0.28rem;
        
            overflow: hidden;
        
            color: #102d57;
        
            font-size: 1rem;
            font-weight: 750;
            line-height: 1.2;
            text-align: center;
        
            text-overflow: ellipsis;
            white-space: nowrap;
        }
        
        .resumo-ativo-kpi small {
            margin-top: 0.18rem;
        }
        
        /* Composição dos cortes */
        
        .composicao-cortes-titulo {
            margin-bottom: 0.55rem;
        
            color: #102d57;
            font-size: 0.85rem;
            font-weight: 700;
            line-height: 1.2;
        }
        
        .barra-composicao-cortes {
            display: flex;
        
            width: 100%;
            height: 34px;
        
            overflow: hidden;
        
            background-color: #e2e8f0;
        
            border-radius: 8px;
        }
        
        .segmento-composicao {
            display: flex;
            align-items: center;
            justify-content: center;
        
            min-width: 0;
            overflow: hidden;
        
            color: #ffffff;
        
            font-size: 0.74rem;
            font-weight: 750;
            line-height: 1;
            white-space: nowrap;
        }
        
        .segmento-ene {
            background-color: #2f70c9;
        }
        
        .segmento-rel {
            background-color: #24aaa6;
        }
        
        .segmento-cnf {
            background-color: #ff6666;
        }
        
        /* Legenda da composição */
        
        .legenda-composicao-cortes {
            display: grid;
            grid-template-columns:
                repeat(3, minmax(0, 1fr));
            gap: 0.85rem;
        
            margin-top: 0.9rem;
        }
        
       .item-composicao {
            display: flex;
            align-items: flex-start;
            justify-content: flex-start;
            gap: 0.45rem;
        
            min-width: 0;
        }
        
        .bolinha-composicao {
            display: inline-block;
            flex: 0 0 10px;
        
            width: 10px;
            min-width: 10px;
            max-width: 10px;
        
            height: 10px;
            min-height: 10px;
            max-height: 10px;
        
            margin-top: 0.18rem;
        
            border-radius: 50%;
        
            box-sizing: border-box;
        }
        
        .bolinha-composicao.ene {
            background-color: #2f70c9;
        }
        
        .bolinha-composicao.rel {
            background-color: #24aaa6;
        }
        
        .bolinha-composicao.cnf {
            background-color: #ff6666;
        }
        
        .item-composicao strong,
        .item-composicao div > span {
            display: block;
        }
        
        .item-composicao strong {
            color: #334155;
            font-size: 0.72rem;
            line-height: 1.2;
        }
        
        .item-composicao div > span {
            margin-top: 0.1rem;
        
            color: #7c8ca0;
            font-size: 0.68rem;
            line-height: 1.2;
        }

        /* Exportação detalhada dos ativos Elera */

        .st-key-card_exportacao_ativos_elera {
            width: min(1500px, calc(100vw - 3rem));
        
            margin-top: 0;
            margin-right: auto;
            margin-bottom: 2rem;
            margin-left: auto;
        
            padding: 0.85rem 0.95rem;
        
            background-color: #ffffff;
        
            border: 1px solid #e2e8f0;
            border-radius: 13px;
        
            box-shadow:
                0 6px 18px rgba(15, 42, 70, 0.08);
        
            box-sizing: border-box;
        }
        
        .st-key-card_exportacao_ativos_elera
        div[data-testid="stVerticalBlockBorderWrapper"] {
            border: 0;
            box-shadow: none;
        }
        
        .cabecalho-exportacao-elera {
            display: flex;
            flex-direction: column;
            justify-content: center;
        
            min-height: 46px;
        }
        
        .subtitulo-exportacao-elera {
            margin-top: 0.25rem;
        
            color: #64748b;
            font-size: 0.76rem;
            line-height: 1.35;
        }
        
        .st-key-card_exportacao_ativos_elera
        div[data-testid="stSelectbox"] label {
            color: #53667c;
            font-size: 0.76rem;
            font-weight: 600;
        }

        /* Gráfico CP45 */
        .st-key-card_comparacao_cp45 {
            width: min(1500px, calc(100vw - 3rem));
        
            margin-right: auto;
            margin-left: auto;
            margin-bottom: 1rem;
        
            padding: 0.8rem 0.9rem;
        
            background-color: #ffffff;
        
            border: 1px solid #e2e8f0;
            border-radius: 13px;
        
            box-shadow:
                0 6px 18px rgba(15, 42, 70, 0.08);
        }
        .st-key-card_mensal_cp45 {
            width: min(1500px, calc(100vw - 3rem));
        
            margin-right: auto;
            margin-left: auto;
            margin-bottom: 1rem;
        
            padding: 0.8rem 0.9rem;
        
            background-color: #ffffff;
        
            border: 1px solid #e2e8f0;
            border-radius: 13px;
        
            box-shadow:
                0 6px 18px rgba(15, 42, 70, 0.08);
        }
        /* Tabela CP45 */
        .st-key-card_tabela_cp45 {
            width: min(1500px, calc(100vw - 3rem));
        
            margin-right: auto;
            margin-left: auto;
            margin-bottom: 1rem;
        }
        /* Contorno dos cards CP45, no padrão dos gráficos de Subsistemas. */
        :is(.st-key-seletor_usina_cp45, .st-key-card_comparacao_cp45,
            .st-key-card_mensal_cp45, .st-key-card_tabela_cp45) {
            border: 1px solid #e2e8f0;
            border-radius: 13px;
            box-shadow: 0 6px 18px rgba(15, 42, 70, 0.08);
        }
        :is(.st-key-seletor_usina_cp45, .st-key-card_comparacao_cp45,
            .st-key-card_mensal_cp45, .st-key-card_tabela_cp45)
        div[data-testid="stVerticalBlockBorderWrapper"] {
            border: 0;
            box-shadow: none;
        }

        /* botões de download*/
        .st-key-download_mensal,
        .st-key-download_heatmap,
        .st-key-download_corte,
        .st-key-download_resumo,
        .st-key-download_detalhado,
        .st-key-download_portfolio_elera,
        .st-key-download_ativo_elera,
        .st-key-download_detalhado_elera,
        [class*="st-key-download_cp45"] {
            display: flex;
            align-items: center;
            justify-content: flex-end;
            width: 100%;
        }
        
        .st-key-download_mensal
        div[data-testid="stDownloadButton"],
        .st-key-download_heatmap
        div[data-testid="stDownloadButton"],
        .st-key-download_corte
        div[data-testid="stDownloadButton"],
        .st-key-download_resumo
        div[data-testid="stDownloadButton"],
        .st-key-download_detalhado
        div[data-testid="stDownloadButton"],
        .st-key-download_portfolio_elera
        div[data-testid="stDownloadButton"],
        .st-key-download_ativo_elera
        div[data-testid="stDownloadButton"],
        .st-key-download_detalhado_elera
        div[data-testid="stDownloadButton"],
        [class*="st-key-download_cp45"]
        div[data-testid="stDownloadButton"] {
            display: flex;
            align-items: center;
            justify-content: flex-end;
            width: 100%;
        }
        
        .st-key-download_mensal
        div[data-testid="stDownloadButton"] button,
        .st-key-download_heatmap
        div[data-testid="stDownloadButton"] button,
        .st-key-download_corte
        div[data-testid="stDownloadButton"] button,
        .st-key-download_resumo
        div[data-testid="stDownloadButton"] button,
        .st-key-download_detalhado
        div[data-testid="stDownloadButton"] button,
        .st-key-download_portfolio_elera
        div[data-testid="stDownloadButton"] button,
        .st-key-download_ativo_elera
        div[data-testid="stDownloadButton"] button,
        .st-key-download_detalhado_elera
        div[data-testid="stDownloadButton"] button,
        [class*="st-key-download_cp45"]
        div[data-testid="stDownloadButton"] button {
            position: relative;
        
            display: inline-flex;
            align-items: center;
            justify-content: center;
        
            width: 42px;
            min-width: 42px;
            max-width: 42px;
        
            height: 42px;
            min-height: 42px;
            max-height: 42px;
        
            padding: 0 !important;
        
            color: #ffffff !important;
            background-color: #7aaaf0 !important;
        
            border: 0 !important;
            border-radius: 50% !important;
        
            overflow: hidden;
        
            box-shadow:
                0 4px 9px rgba(45, 94, 157, 0.28);
        
            cursor: pointer;
        
            transition:
                background-color 0.15s ease,
                box-shadow 0.15s ease,
                transform 0.15s ease;
        }
        
        .st-key-download_mensal
        div[data-testid="stDownloadButton"] button:hover,
        .st-key-download_heatmap
        div[data-testid="stDownloadButton"] button:hover,
        .st-key-download_corte
        div[data-testid="stDownloadButton"] button:hover,
        .st-key-download_resumo
        div[data-testid="stDownloadButton"] button:hover,
        .st-key-download_detalhado
        div[data-testid="stDownloadButton"] button:hover,
        .st-key-download_portfolio_elera
        div[data-testid="stDownloadButton"] button:hover,
        .st-key-download_ativo_elera
        div[data-testid="stDownloadButton"] button:hover,
        .st-key-download_detalhado_elera
        div[data-testid="stDownloadButton"] button:hover,
        [class*="st-key-download_cp45"]
        div[data-testid="stDownloadButton"] button:hover {
            background-color: #6b9de8 !important;
        
            border: 0 !important;
        
            box-shadow:
                0 6px 13px rgba(45, 94, 157, 0.34);
        
            transform: translateY(-1px);
        }
        
        .st-key-download_mensal
        div[data-testid="stDownloadButton"] button:active,
        .st-key-download_heatmap
        div[data-testid="stDownloadButton"] button:active,
        .st-key-download_corte
        div[data-testid="stDownloadButton"] button:active,
        .st-key-download_resumo
        div[data-testid="stDownloadButton"] button:active,
        .st-key-download_detalhado
        div[data-testid="stDownloadButton"] button:active,
        .st-key-download_portfolio_elera
        div[data-testid="stDownloadButton"] button:active,
        .st-key-download_ativo_elera
        div[data-testid="stDownloadButton"] button:active,
        .st-key-download_detalhado_elera
        div[data-testid="stDownloadButton"] button:active,
        [class*="st-key-download_cp45"]
        div[data-testid="stDownloadButton"] button:active {
            background-color: #5d8ed7 !important;
            transform: translateY(0);
        }
        
        .st-key-download_mensal
        div[data-testid="stDownloadButton"] button:focus-visible,
        .st-key-download_heatmap
        div[data-testid="stDownloadButton"] button:focus-visible, 
        .st-key-download_corte
        div[data-testid="stDownloadButton"] button:focus-visible,
        .st-key-download_resumo
        div[data-testid="stDownloadButton"] button:focus-visible,
        .st-key-download_detalhado
        div[data-testid="stDownloadButton"] button:focus-visible,
        .st-key-download_portfolio_elera
        div[data-testid="stDownloadButton"] button:focus-visible,
        .st-key-download_ativo_elera
        div[data-testid="stDownloadButton"] button:focus-visible,
        .st-key-download_detalhado_elera
        div[data-testid="stDownloadButton"] button:focus-visible,
        [class*="st-key-download_cp45"]
        div[data-testid="stDownloadButton"] button:focus-visible {
            outline: 3px solid rgba(122, 170, 240, 0.35);
            outline-offset: 2px;
        }
        
        /* Esconde o conteúdo original do botão. */
        
        .st-key-download_mensal
        div[data-testid="stDownloadButton"] button p,
        .st-key-download_mensal
        div[data-testid="stDownloadButton"] button span,
        .st-key-download_heatmap
        div[data-testid="stDownloadButton"] button p,
        .st-key-download_heatmap
        div[data-testid="stDownloadButton"] button span, 
        .st-key-download_corte
        div[data-testid="stDownloadButton"] button p,
        .st-key-download_corte
        div[data-testid="stDownloadButton"] button span,
        .st-key-download_resumo
        div[data-testid="stDownloadButton"] button p,
        .st-key-download_resumo
        div[data-testid="stDownloadButton"] button span,
        .st-key-download_detalhado
        div[data-testid="stDownloadButton"] button p,
        .st-key-download_detalhado
        div[data-testid="stDownloadButton"] button span,
        .st-key-download_portfolio_elera
        div[data-testid="stDownloadButton"] button p,
        .st-key-download_portfolio_elera
        div[data-testid="stDownloadButton"] button span,
        .st-key-download_ativo_elera
        div[data-testid="stDownloadButton"] button p,
        .st-key-download_ativo_elera
        div[data-testid="stDownloadButton"] button span,
        .st-key-download_detalhado_elera
        div[data-testid="stDownloadButton"] button p,
        .st-key-download_detalhado_elera
        div[data-testid="stDownloadButton"] button span,
        [class*="st-key-download_cp45"]
        div[data-testid="stDownloadButton"] button p,
        [class*="st-key-download_cp45"]
        div[data-testid="stDownloadButton"] button span {
            visibility: hidden;
        
            width: 0;
            height: 0;
        
            margin: 0;
            padding: 0;
        }
        
        /* Ícone branco de download. */
        
        .st-key-download_mensal
        div[data-testid="stDownloadButton"] button::before,
        .st-key-download_heatmap
        div[data-testid="stDownloadButton"] button::before,
        .st-key-download_corte
        div[data-testid="stDownloadButton"] button::before,
        .st-key-download_resumo
        div[data-testid="stDownloadButton"] button::before,
        .st-key-download_detalhado
        div[data-testid="stDownloadButton"] button::before,
        .st-key-download_portfolio_elera
        div[data-testid="stDownloadButton"] button::before,
        .st-key-download_ativo_elera
        div[data-testid="stDownloadButton"] button::before,
        .st-key-download_detalhado_elera
        div[data-testid="stDownloadButton"] button::before,
        [class*="st-key-download_cp45"]
        div[data-testid="stDownloadButton"] button::before {
            content: "";
        
            position: absolute;
            z-index: 2;
        
            top: 9px;
            left: 9px;
        
            width: 24px;
            height: 24px;
        
            background-color: #ffffff;
        
            -webkit-mask-image:
                url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath fill='black' d='M10.4 3h3.2v10.1l3.75-3.75 2.25 2.25L12 19.2 4.4 11.6l2.25-2.25 3.75 3.75V3zM5 20h14v3H5z'/%3E%3C/svg%3E");
        
            mask-image:
                url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath fill='black' d='M10.4 3h3.2v10.1l3.75-3.75 2.25 2.25L12 19.2 4.4 11.6l2.25-2.25 3.75 3.75V3zM5 20h14v3H5z'/%3E%3C/svg%3E");
        
            -webkit-mask-repeat: no-repeat;
            mask-repeat: no-repeat;
        
            -webkit-mask-position: center;
            mask-position: center;
        
            -webkit-mask-size: contain;
            mask-size: contain;
        
            pointer-events: none;
        }
        
        /* Formata o ícone Material. */
        
        .selo-tipo-curtailment {
            display: inline-flex;
            align-items: center;
            justify-content: center;
        
            flex: 0 0 auto;
        
            padding: 0.3rem 0.55rem;
        
            color: #2f6690;
            background-color: #edf5fb;
        
            border: 1px solid #d4e5f2;
            border-radius: 999px;
        
            font-size: 0.7rem;
            font-weight: 650;
            line-height: 1;
            white-space: nowrap;
        }

        .st-key-graficos_subsistemas {
            width: min(1500px, calc(100vw - 3rem));
        
            margin-top: 0;
            margin-right: auto;
            margin-bottom: 1.5rem;
            margin-left: auto;
        }
        
        .st-key-linha_superior_graficos,
        .st-key-linha_inferior_graficos {
            width: 100%;
            margin: 0;
            padding: 0;
        }
        
        .st-key-linha_inferior_graficos {
            margin-top: 1rem;
        }
        
        .st-key-card_grafico_mensal,
        .st-key-card_grafico_participacao {
            min-height: 390px;
        
            padding: 0.75rem 0.85rem 0.4rem;
        
            background-color: #ffffff;
        
            border: 1px solid #e2e8f0;
            border-radius: 13px;
        
            box-shadow:
                0 6px 18px rgba(15, 42, 70, 0.08);
        }
        
        .st-key-card_grafico_mensal
        div[data-testid="stVerticalBlockBorderWrapper"],
        .st-key-card_grafico_participacao
        div[data-testid="stVerticalBlockBorderWrapper"] {
            border: 0;
            box-shadow: none;
        }

        .st-key-card_grafico_mensal
        div[data-testid="stSelectbox"] {
            width: 100%;
            max-width: 190px;
            margin-left: auto;
        }
        
        .st-key-card_grafico_mensal
        div[data-baseweb="select"] {
            min-height: 38px;
        }
        
        .st-key-card_grafico_mensal
        div[data-baseweb="select"] > div {
            min-height: 38px;
            font-size: 0.82rem;
        }

        .st-key-card_heatmap_subsistemas {
            width: 100%;
            
            margin: 0;
            padding: 0.75rem 0.85rem 0.45rem;
        
            background-color: #ffffff;
        
            border: 1px solid #e2e8f0;
            border-radius: 13px;
        
            box-shadow:
                0 6px 18px rgba(15, 42, 70, 0.08);
        
            box-sizing: border-box;
        }
        
        .st-key-card_heatmap_subsistemas
        div[data-testid="stVerticalBlockBorderWrapper"] {
            border: 0;
            box-shadow: none;
        }
        
        .st-key-card_heatmap_subsistemas
        div[data-testid="stSelectbox"] {
            width: 100%;
            max-width: 190px;
            margin-left: auto;
        }

        .st-key-card_corte_subsistema {
            width: 100%;
            min-height: 100%;
        
            margin: 0;
            padding: 0.75rem 0.85rem 0.45rem;
        
            background-color: #ffffff;
        
            border: 1px solid #e2e8f0;
            border-radius: 13px;
        
            box-shadow:
                0 6px 18px rgba(15, 42, 70, 0.08);
        
            box-sizing: border-box;
        }
        
        .st-key-card_corte_subsistema
        div[data-testid="stVerticalBlockBorderWrapper"] {
            height: 100%;
        
            border: 0;
            box-shadow: none;
        }

        .st-key-card_tabela_subsistemas {
            width: min(1500px, calc(100vw - 3rem));
        
            margin-top: 0;
            margin-right: auto;
            margin-bottom: 1.75rem;
            margin-left: auto;
        
            padding: 0.85rem 0.95rem 1rem;
        
            background-color: #ffffff;
        
            border: 1px solid #e2e8f0;
            border-radius: 13px;
        
            box-shadow:
                0 6px 18px rgba(15, 42, 70, 0.08);
        
            box-sizing: border-box;
        }

        .tabela-resumo-wrapper {
            width: 100%;
            margin-top: 0.8rem;
        
            overflow-x: auto;
        
            border: 1px solid #e2e8f0;
            border-radius: 9px;
        }
        
        .tabela-resumo-subsistemas {
            width: 100%;
        
            border-collapse: collapse;
            border-spacing: 0;
        
            color: #334155;
            background-color: #ffffff;
        
            font-family:
                "Segoe UI",
                Arial,
                sans-serif;
            font-size: 0.82rem;
        }
        
        .tabela-resumo-subsistemas th {
            padding: 0.7rem 0.75rem;
        
            color: #64748b;
            background-color: #f8fafc;
        
            border-right: 1px solid #e2e8f0;
            border-bottom: 1px solid #dbe3ec;
        
            font-size: 0.76rem;
            font-weight: 600;
            text-align: left;
            white-space: nowrap;
        }
        
        .tabela-resumo-subsistemas th:last-child {
            border-right: 0;
        }
        
        .tabela-resumo-subsistemas td {
            padding: 0.72rem 0.75rem;
        
            border-right: 1px solid #edf1f5;
            border-bottom: 1px solid #edf1f5;
        
            vertical-align: middle;
            white-space: nowrap;
        }
        
        .tabela-resumo-subsistemas td:last-child {
            border-right: 0;
        }
        
        .tabela-resumo-subsistemas
        tbody tr:last-child td {
            border-bottom: 0;
        }
        
        .tabela-resumo-subsistemas
        tbody tr:hover {
            background-color: #f8fbfe;
        }
        
        .subsistema-tabela {
            display: inline-flex;
            align-items: center;
            gap: 0.55rem;
        
            color: #263b53;
            font-weight: 600;
        }
        
        .subsistema-cor {
            display: inline-block;
            flex: 0 0 auto;
        
            width: 11px;
            height: 11px;
        
            border: 1px solid rgba(15, 42, 70, 0.08);
            border-radius: 50%;
        
            box-shadow:
                0 1px 3px rgba(15, 42, 70, 0.12);
        }
        
        .numero-tabela {
            font-variant-numeric: tabular-nums;
        }
                
        .grafico-placeholder {
            display: flex;
            align-items: center;
            justify-content: center;
        
            min-height: 350px;
        
            color: #94a3b8;
            font-size: 0.82rem;
            text-align: center;
        }

        /* card de tabela completa download */

        .st-key-card_exportacao_subsistemas,
        .st-key-card_exportacao_cp45 {
            width: min(1500px, calc(100vw - 3rem));
        
            margin-top: 0;
            margin-right: auto;
            margin-bottom: 2rem;
            margin-left: auto;
        
            padding: 0.85rem 0.95rem;
        
            background-color: #ffffff;
        
            border: 1px solid #e2e8f0;
            border-radius: 13px;
        
            box-shadow:
                0 6px 18px rgba(15, 42, 70, 0.08);
        
            box-sizing: border-box;
        }
        
        .st-key-card_exportacao_subsistemas
        div[data-testid="stVerticalBlockBorderWrapper"],
        .st-key-card_exportacao_cp45
        div[data-testid="stVerticalBlockBorderWrapper"] {
            border: 0;
            box-shadow: none;
        }
        
        .cabecalho-exportacao-subsistemas {
            display: flex;
            flex-direction: column;
            justify-content: center;
        
            min-height: 46px;
        }
        
        .subtitulo-exportacao-subsistemas {
            margin-top: 0.25rem;
        
            color: #64748b;
            font-size: 0.76rem;
            line-height: 1.35;
        }
        
        .st-key-card_exportacao_subsistemas
        div[data-testid="stSelectbox"] label {
            color: #53667c;
            font-size: 0.76rem;
            font-weight: 600;
        }
        
        @media (max-width: 900px) {
            .sin-navbar {
                min-height: 56px;
                padding: 0.55rem 1rem;
            }

            .sin-navbar-nome {
                font-size: 1.3rem;
            }

            .sin-navbar-item {
                min-width: auto;
                height: 38px;
                padding: 0 0.75rem;
            }
            
            .sin-navbar-item-elera {
                min-width: auto;
            }
            .kpis-subsistemas {
                grid-template-columns:
                    repeat(2, minmax(0, 1fr));
            }
            /* KPIs Ativos Elera */

            .kpis-ativos-elera {
                grid-template-columns:
                    repeat(2, minmax(0, 1fr));
            }
            /* KPIs CP45*/

            .kpis-cp45{
                grid-template-columns:
                    repeat(2, minmax(0, 1fr));
            }
        
            /* Cards de gráficos da aba Subsistemas */
        
            .st-key-card_grafico_mensal,
            .st-key-card_grafico_participacao {
                min-height: auto;
            }
        
            /* Área dos gráficos Ativos Elera */
        
            .st-key-graficos_portfolio_elera {
                width: calc(100vw - 1rem);
            }
        
            .st-key-card_mensal_elera,
            .st-key-card_participacao_elera {
                min-height: auto;
            }
            
            /* Análise individual dos ativos Elera */

            .titulo-secao-elera,
            .st-key-seletor_ativo_elera,
            .st-key-analise_individual_elera,
            .st-key-pagina_termicas {
                width: calc(100vw - 1rem);
            }
            
            .st-key-card_grafico_ativo_elera,
            .st-key-card_resumo_ativo_elera {
                min-height: auto;
            }
            
            .resumo-ativo-kpis {
                grid-template-columns:
                    repeat(3, minmax(0, 1fr));
            }
            .st-key-card_exportacao_ativos_elera {
                width: calc(100vw - 1rem);
            }
        }
    </style>
    """,
    unsafe_allow_html=True,
)


ANO_MINIMO = 2024

TIMEOUT_PIPELINE = 180

RAIZ_PROJETO = (
    Path(__file__)
    .resolve()
    .parent
)

CAMINHO_UFS = (
    RAIZ_PROJETO
    / "assets"
    / "geo"
    / "estados_brasil.geojson"
)

ALTURA_MAPA = 860
LARGURA_MAPA = 1400

NOMES_MESES = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Março",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}

OPCOES_FONTES = {
    "Eólica e solar fotovoltaica": (
        "EOL",
        "UFV",
    ),
    "Eólica": (
        "EOL",
    ),
    "Solar fotovoltaica": (
        "UFV",
    ),
}

ROTULOS_FONTES_RESUMIDOS = {
    "Eólica e solar fotovoltaica": "Eólica e solar",
    "Eólica": "Eólica",
    "Solar fotovoltaica": "Solar fotovoltaica",
}

TIPOS_CURTAILMENT = {
    "Todos": "TODOS",
    "Energético": "ENE",
    "Elétrico": "REL",
    "Confiabilidade": "CNF",
}

GRANULARIDADES_EXPORTACAO = {
    "Dia e hora": "DIA_HORA",
    "Mês e hora": "MES_HORA",
    "Ano e hora": "ANO_HORA",
    "Dia": "DIA",
    "Mês": "MES",
    "Ano": "ANO",
}

CAMINHO_LOGO_ELERA = (
    Path(__file__).resolve().parent
    / "assets"
    / "logo_elera.png")

# ============================================================
# FUNÇÕES
# ============================================================

def obter_ultima_competencia_completa(
    data_referencia=None,
):
    """
    Retorna o ano e o mês da última competência mensal
    completa.

    Parâmetros
    ----------
    data_referencia : datetime.date, opcional
        Data usada no cálculo. Quando não informada,
        utiliza a data atual.

    Retorno
    -------
    tuple
        Ano e mês da última competência completa.
    """

    if data_referencia is None:
        data_referencia = date.today()

    if data_referencia.month == 1:
        return (
            data_referencia.year - 1,
            12,
        )

    return (
        data_referencia.year,
        data_referencia.month - 1,
    )


def obter_meses_disponiveis(ano, ultimo_ano_completo, ultimo_mes_completo):
    return sorted(p.month for p in competencias_disponiveis if p.year == ano)


def obter_anos_disponiveis():
    return sorted({p.year for p in competencias_disponiveis})


def formatar_mes(
    mes,
):
    """
    Formata o mês para exibição na interface.
    """

    return (
        f"{mes:02d} - "
        f"{NOMES_MESES[mes]}"
    )


def formatar_competencia(
    ano,
    mes,
):
    """
    Formata uma competência no padrão MM/AAAA.
    """

    return f"{mes:02d}/{ano}"

def formatar_numero_brasileiro(
    valor,
    casas_decimais=1,
):
    """
    Formata um número usando separadores no padrão brasileiro.

    Exemplos
    --------
    21976.8 -> 21.976,8
    19.423  -> 19,42
    """

    if pd.isna(
        valor
    ):
        return "—"

    valor_formatado = (f"{valor:,.{casas_decimais}f}")

    return (valor_formatado.replace(",","X").replace(".",",").replace("X","."))

def validar_periodo_interface(
    ano_inicial,
    mes_inicial,
    ano_final,
    mes_final,
    ultimo_ano_completo,
    ultimo_mes_completo,
):
    """
    Valida um período que pode abranger mais de um ano.
    """

    inicio = pd.Period(year=ano_inicial, month=mes_inicial, freq="M")
    fim = pd.Period(year=ano_final, month=mes_final, freq="M")
    validar_intervalo(competencias_disponiveis, inicio, fim)


from src.cobertura_mensal import (
    competencias_pagina, competencias_pld, competencias_snapshot, estado_dados,
    estados_fonte, validar_intervalo,
)
from src.dados_pld import PASTA_PLD


@st.cache_data(show_spinner=False, max_entries=20)
def cobertura_fonte_cache(fonte, estado):
    return competencias_pld() if fonte == "PLD" else competencias_snapshot(fonte)


from src.leitura_parquet import INICIO_COBERTURA_UFV, identidade_snapshot


def exibir_cobertura_solar(filtros, *, cp45=False, fonte_resultado=None):
    """Avisa sobre a seleção aplicada; retorna se há dados para analisá-la."""
    if not cp45 and "UFV" not in filtros["fontes"]:
        return True
    inicio = filtros["ano_inicial"], filtros["mes_inicial"]
    fim = filtros["ano_final"], filtros["mes_final"]
    if inicio >= INICIO_COBERTURA_UFV:
        return True
    if fim < INICIO_COBERTURA_UFV and (cp45 or "EOL" not in filtros["fontes"]):
        if cp45:
            st.info(
                "A CP45 precisa de cobertura solar para comparar todos os cenários. "
                "O ONS não tem dados solares antes de abril/2024. "
                "Selecione um período que inclua abril/2024 ou um mês posterior."
            )
        else:
            st.info(
                "Sem dados solares no período selecionado. A base do ONS começa em abril/2024. "
                "Selecione um período a partir de abril/2024 ou escolha Eólica."
            )
        return False
    inicio_excluido = formatar_competencia(*inicio)
    fim_excluido = formatar_competencia(*min(fim, (2024, 3)))
    meses_excluidos = (
        inicio_excluido if inicio_excluido == fim_excluido
        else f"{inicio_excluido} a {fim_excluido}"
    )
    if cp45 and fonte_resultado == "EOL":
        st.info(
            f"Em {meses_excluidos}, há dados eólicos, mas não há cobertura solar. "
            "Nesses meses, os cenários combinados não incluem dados solares."
        )
    else:
        aviso = (
            f"Sem cobertura solar em {meses_excluidos}. A base solar começa em abril/2024. "
            "Os meses sem dados solares não são exibidos como zero."
        )
        if not cp45 and "EOL" in filtros["fontes"]:
            aviso += " Os dados eólicos desses meses permanecem na análise."
        st.info(aviso)
    return True

def executar_pipeline_aplicacao(ano_inicial, mes_inicial, ano_final, mes_final,
                                fontes, data_referencia, timeout):
    if "UFV" in fontes and (ano_inicial, mes_inicial) < (2024, 4):
        st.warning(
            "A base solar começa em abril de 2024. Janeiro a março de 2024 "
            "não têm cobertura UFV e não são contabilizados como geração ou corte zero."
        )
    return _executar_pipeline_snapshot(
        ano_inicial, mes_inicial, ano_final, mes_final, fontes,
        data_referencia, timeout, identidade_snapshot())

@st.cache_resource(show_spinner=False, max_entries=2)
def _executar_pipeline_snapshot(
    ano_inicial,
    mes_inicial,
    ano_final,
    mes_final,
    fontes,
    data_referencia,
    timeout,
    snapshot_id,
):
    """
    Executa o pipeline e mantém os resultados em cache.
    """

    return preparar_dados_aplicacao(
        ano_inicial=ano_inicial,
        mes_inicial=mes_inicial,
        ano_final=ano_final,
        mes_final=mes_final,
        fontes=fontes,
        data_referencia=data_referencia,
        timeout=timeout,
    )

from src.pipeline_mapa_eficiente import preparar_dados_mapa


def executar_mapa_aplicacao(ano_inicial, mes_inicial, ano_final, mes_final,
                            fontes, data_referencia, timeout):
    return _executar_mapa_snapshot(ano_inicial, mes_inicial, ano_final, mes_final,
                                  fontes, data_referencia, timeout,
                                  (identidade_snapshot(), identidade_fator_capacidade()))


@st.cache_resource(show_spinner=False, max_entries=1)
def _executar_mapa_snapshot(ano_inicial, mes_inicial, ano_final, mes_final,
                            fontes, data_referencia, timeout, snapshot_id):
    return preparar_dados_mapa(ano_inicial, mes_inicial, ano_final, mes_final,
                               fontes, data_referencia, timeout)


@st.cache_data(show_spinner=False)

def carregar_ufs_aplicacao(
    caminho_geojson,
):
    """
    Carrega e valida a malha das UFs utilizada pelo mapa.
    """

    return carregar_malha_ufs(caminho_geojson)

@st.cache_data(ttl=3600, show_spinner=False)
def carregar_subestacoes_mapa_inicial():
    return preparar_subestacoes_mapa(carregar_subestacoes(timeout=8))


def construir_mapa_aplicacao(
    dados_pipeline,
    gdf_ufs,
):
    """
    Constrói o mapa interativo com os resultados do pipeline.

    Retorno
    -------
    tuple
        Mapa interativo e relatório da construção.
    """

    (
        mapa_interativo,
        relatorio_mapa,
    ) = criar_mapa_interativo(
        gdf_ufs=gdf_ufs,
        gdf_usinas=dados_pipeline[
            "gdf_usinas"
        ],
        gdf_pontos=dados_pipeline[
            "gdf_pontos"
        ],
        gdf_linhas_desenhaveis=dados_pipeline[
            "gdf_linhas_desenhaveis"
        ],
        gdf_busca=dados_pipeline[
            "gdf_busca"
        ],
        usina_series_map=dados_pipeline[
            "usina_series_map"
        ],
        ponto_series_by_latlon=dados_pipeline[
            "ponto_series_by_latlon"
        ],
        subestacoes_mapa=dados_pipeline.get("subestacoes_mapa"),
    )

    return (
        mapa_interativo,
        relatorio_mapa,
    )

def renderizar_filtros_subsistemas(
    ultimo_ano_completo,
    ultimo_mes_completo,
):
    """
    Renderiza os filtros independentes da página Subsistemas.

    Retorno
    -------
    dict ou None
        Configuração selecionada quando o botão Aplicar
        for acionado. Caso contrário, retorna None.
    """

    anos_disponiveis = obter_anos_disponiveis()

    with st.container(
        border=True,
        key="filtros_subsistemas",
    ):
        (
            coluna_ano_inicial,
            coluna_mes_inicial,
            coluna_ano_final,
            coluna_mes_final,
            coluna_fonte,
            coluna_botao,
        ) = st.columns(
            [
                0.8,
                1.3,
                0.8,
                1.3,
                1.9,
                1,
            ],
            vertical_alignment="bottom",
        )

        with coluna_ano_inicial:
            ano_inicial = st.selectbox(
                "Ano inicial",
                options=anos_disponiveis,
                index=len(
                    anos_disponiveis
                ) - 1,
                key="subsistemas_ano_inicial",
            )

        meses_iniciais = obter_meses_disponiveis(
            ano=ano_inicial,
            ultimo_ano_completo=(
                ultimo_ano_completo
            ),
            ultimo_mes_completo=(
                ultimo_mes_completo
            ),
        )

        with coluna_mes_inicial:
            mes_inicial = st.selectbox(
                "Mês inicial",
                options=meses_iniciais,
                index=0,
                format_func=formatar_mes,
                key="subsistemas_mes_inicial",
            )

        with coluna_ano_final:
            ano_final = st.selectbox(
                "Ano final",
                options=anos_disponiveis,
                index=len(
                    anos_disponiveis
                ) - 1,
                key="subsistemas_ano_final",
            )

        meses_finais = obter_meses_disponiveis(
            ano=ano_final,
            ultimo_ano_completo=(
                ultimo_ano_completo
            ),
            ultimo_mes_completo=(
                ultimo_mes_completo
            ),
        )

        with coluna_mes_final:
            mes_final = st.selectbox(
                "Mês final",
                options=meses_finais,
                index=len(
                    meses_finais
                ) - 1,
                format_func=formatar_mes,
                key="subsistemas_mes_final",
            )

        with coluna_fonte:
            opcao_fonte = st.selectbox(
                "Tipo de fonte",
                options=list(
                    OPCOES_FONTES
                ),
                index=0,
                key="subsistemas_opcao_fonte",
            )

        fontes_selecionadas = (
            OPCOES_FONTES[
                opcao_fonte
            ]
        )

        with coluna_botao:
            aplicar_filtros = st.button(
                "Aplicar",
                use_container_width=True,
                type="primary",
                key="subsistemas_aplicar",
            )
            
        status_subsistemas = st.empty()
        resumo_subsistemas = st.empty()

    if not aplicar_filtros:
        return (
            None,
            status_subsistemas,
            resumo_subsistemas,
        )

    validar_periodo_interface(
        ano_inicial=ano_inicial,
        mes_inicial=mes_inicial,
        ano_final=ano_final,
        mes_final=mes_final,
        ultimo_ano_completo=(
            ultimo_ano_completo
        ),
        ultimo_mes_completo=(
            ultimo_mes_completo
        ),
    )

    return (
        {
            "ano_inicial": ano_inicial,
            "mes_inicial": mes_inicial,
            "ano_final": ano_final,
            "mes_final": mes_final,
            "fontes": tuple(
                fontes_selecionadas
            ),
            "rotulo_fonte": opcao_fonte,
        },
        status_subsistemas,
        resumo_subsistemas,
    )

def renderizar_filtros_ativos_elera(
    ultimo_ano_completo,
    ultimo_mes_completo,
):
    """
    Renderiza os filtros independentes da página ativos elera.

    Retorno
    -------
    dict ou None
        Configuração selecionada quando o botão Aplicar
        for acionado. Caso contrário, retorna None.
    """

    anos_disponiveis = obter_anos_disponiveis()

    with st.container(
        border=True,
        key="filtros_ativos_elera",
    ):
        (
            coluna_ano_inicial,
            coluna_mes_inicial,
            coluna_ano_final,
            coluna_mes_final,
            coluna_fonte,
            coluna_botao,
        ) = st.columns(
            [
                0.8,
                1.3,
                0.8,
                1.3,
                1.9,
                1,
            ],
            vertical_alignment="bottom",
        )

        with coluna_ano_inicial:
            ano_inicial = st.selectbox(
                "Ano inicial",
                options=anos_disponiveis,
                index=len(
                    anos_disponiveis
                ) - 1,
                key="ativos_elera_ano_inicial",
            )

        meses_iniciais = obter_meses_disponiveis(
            ano=ano_inicial,
            ultimo_ano_completo=(
                ultimo_ano_completo
            ),
            ultimo_mes_completo=(
                ultimo_mes_completo
            ),
        )

        with coluna_mes_inicial:
            mes_inicial = st.selectbox(
                "Mês inicial",
                options=meses_iniciais,
                index=0,
                format_func=formatar_mes,
                key="ativos_elera_mes_inicial",
            )

        with coluna_ano_final:
            ano_final = st.selectbox(
                "Ano final",
                options=anos_disponiveis,
                index=len(
                    anos_disponiveis
                ) - 1,
                key="ativos_elera_ano_final",
            )

        meses_finais = obter_meses_disponiveis(
            ano=ano_final,
            ultimo_ano_completo=(
                ultimo_ano_completo
            ),
            ultimo_mes_completo=(
                ultimo_mes_completo
            ),
        )

        with coluna_mes_final:
            mes_final = st.selectbox(
                "Mês final",
                options=meses_finais,
                index=len(
                    meses_finais
                ) - 1,
                format_func=formatar_mes,
                key="ativos_elera_mes_final",
            )

        with coluna_fonte:
            opcao_fonte = st.selectbox(
                "Tipo de fonte",
                options=list(
                    OPCOES_FONTES
                ),
                index=0,
                key="ativos_elera_opcao_fonte",
            )

        fontes_selecionadas = (OPCOES_FONTES[opcao_fonte])

        with coluna_botao:
            aplicar_filtros = st.button(
                "Aplicar",
                use_container_width=True,
                type="primary",
                key="ativos_elera_aplicar",
            )
            
        status_ativos_elera = st.empty()
        resumo_ativos_elera = st.empty()

    if not aplicar_filtros:
        return (None,status_ativos_elera,resumo_ativos_elera)

    validar_periodo_interface(
        ano_inicial=ano_inicial,
        mes_inicial=mes_inicial,
        ano_final=ano_final,
        mes_final=mes_final,
        ultimo_ano_completo=(
            ultimo_ano_completo
        ),
        ultimo_mes_completo=(
            ultimo_mes_completo
        ),
    )

    return (
        {
            "ano_inicial": ano_inicial,
            "mes_inicial": mes_inicial,
            "ano_final": ano_final,
            "mes_final": mes_final,
            "fontes": tuple(
                fontes_selecionadas
            ),
            "rotulo_fonte": opcao_fonte,
        },
        status_ativos_elera,
        resumo_ativos_elera,
    )

def renderizar_filtros_cp45(
    ultimo_ano_completo,
    ultimo_mes_completo,
):
    """
    Renderiza os filtros independentes da página CP45.

    Retorno
    -------
    dict ou None
        Configuração selecionada quando o botão Aplicar
        for acionado. Caso contrário, retorna None.
    """

    anos_disponiveis = obter_anos_disponiveis()

    with st.container(
        border=True,
        key="filtros_cp45",
    ):
        (
            coluna_ano_inicial,
            coluna_mes_inicial,
            coluna_ano_final,
            coluna_mes_final,
            coluna_botao,
        ) = st.columns(
            [
                0.8,
                1.3,
                0.8,
                1.3,
                1.0,
            ],
            vertical_alignment="bottom",
        )

        with coluna_ano_inicial:
            ano_inicial = st.selectbox(
                "Ano inicial",
                options=anos_disponiveis,
                index=len(
                    anos_disponiveis
                ) - 1,
                key="cp45_ano_inicial",
            )

        meses_iniciais = obter_meses_disponiveis(
            ano=ano_inicial,
            ultimo_ano_completo=(
                ultimo_ano_completo
            ),
            ultimo_mes_completo=(
                ultimo_mes_completo
            ),
        )

        with coluna_mes_inicial:
            mes_inicial = st.selectbox(
                "Mês inicial",
                options=meses_iniciais,
                index=0,
                format_func=formatar_mes,
                key="cp45_mes_inicial",
            )

        with coluna_ano_final:
            ano_final = st.selectbox(
                "Ano final",
                options=anos_disponiveis,
                index=len(
                    anos_disponiveis
                ) - 1,
                key="cp45_ano_final",
            )

        meses_finais = obter_meses_disponiveis(
            ano=ano_final,
            ultimo_ano_completo=(
                ultimo_ano_completo
            ),
            ultimo_mes_completo=(
                ultimo_mes_completo
            ),
        )

        with coluna_mes_final:
            mes_final = st.selectbox(
                "Mês final",
                options=meses_finais,
                index=len(
                    meses_finais
                ) - 1,
                format_func=formatar_mes,
                key="cp45_mes_final",
            )

        with coluna_botao:
            aplicar_filtros = st.button(
                "Aplicar",
                use_container_width=True,
                type="primary",
                key="cp45_aplicar",
            )

        status_cp45 = st.empty()

    if not aplicar_filtros:
        return (
            None,
            status_cp45,
        )

    validar_periodo_interface(
        ano_inicial=ano_inicial,
        mes_inicial=mes_inicial,
        ano_final=ano_final,
        mes_final=mes_final,
        ultimo_ano_completo=(
            ultimo_ano_completo
        ),
        ultimo_mes_completo=(
            ultimo_mes_completo
        ),
    )

    return (
        {
            "ano_inicial": ano_inicial,
            "mes_inicial": mes_inicial,
            "ano_final": ano_final,
            "mes_final": mes_final,
        },
        status_cp45
    )
    
# Premissas exibidas após o conteúdo da aba, inclusive antes de aplicar filtros.
_CAMPOS_RENOVAVEIS_PREMISSAS = (
    ("val_geracao, val_geracaolimitada, val_disponibilidade, val_geracaoreferencia",
     "Insumos do cálculo de corte e geração esperada pelo SINmulator."),
    ("cod_razaorestricao", "Motivo da restrição: ENE, REL ou CNF."),
)

_PREMISSAS_POR_ABA = {
    "mapa": (
        """- **Perfil horário:** média das meias horas observadas em cada hora do dia, no período e na fonte aplicados. O ponto de conexão reúne os perfis das usinas a ele vinculadas.
- **Geração esperada:** geração verificada mais o corte calculado pelo SINmulator.
- **Rede e capacidade:** a potência instalada usa o último mês completo validado do Fator de Capacidade. Subestações e linhas usam os cadastros do ONS.""",
        (*_CAMPOS_RENOVAVEIS_PREMISSAS,
         ("din_instante, nom_usina", "Horário e identificação da usina na base de restrição."),
         ("id_ons, val_capacidadeinstalada", "Identificação e potência instalada no Fator de Capacidade."),
         ("nom_subestacao, nom_agente_principal, val_niveltensao, val_latitude, val_longitude",
          "Nome, agente, tensão e localização no cadastro de subestações."),
         ("nom_linhadetransmissao, nom_subestacao_de, nom_subestacao_para",
          "Identificação e extremidades das linhas de transmissão.")),
    ),
    "subsistemas": (
        """- **Energia:** soma dos intervalos de 30 minutos de eólica e/ou solar no período aplicado. Cada valor em MWmed é multiplicado por 0,5 h para obter MWh.
- **Indicadores:** taxa de corte é o curtailment dividido pela geração esperada; participação é a parcela do corte total atribuída a cada subsistema.
- **Perfil horário:** soma das usinas por subsistema e meia hora, seguida pela média por hora do dia. Intervalos ausentes não são preenchidos; os tipos de corte usam os mesmos intervalos observados.""",
        (*_CAMPOS_RENOVAVEIS_PREMISSAS,
         ("din_instante, id_subsistema", "Agrupamento por período, hora e subsistema.")),
    ),
    "ativos_elera": (
        """- **Portfólio:** Janaúba, Alex, Alto Sertão, Renascença, Pontal, Seridó e Faísa, conforme a fonte e o período aplicados.
- **Participação da Elera:** corte e geração esperada são ponderados pela participação cadastrada: 59,92% em Faísa e 100% nos demais.
- **Energia e composição:** cada meia hora em MWmed é convertida em MWh com o fator 0,5 h. A composição dos cortes do ativo separa ENE, REL e CNF.""",
        (*_CAMPOS_RENOVAVEIS_PREMISSAS,
         ("din_instante, nom_usina", "Identificação dos ativos e agrupamento temporal.")),
    ),
    "cp45": (
        """- **Atual:** corte ENE calculado a partir dos registros do ONS. As duas meias horas renováveis são convertidas em MWh e somadas por hora.
- **Cenários:** 1 e 2 somam o corte ENE e a energia vertida turbinável (EVT). No 1, a geração hidráulica esperada inclui só os conjuntos com EVT na hora; no 2, todos os conjuntos da base hidráulica. O 3 rateia entre eólica e solar; o 4 rateia por fonte, sem EVT em ambos.
- **Rateio:** a taxa horária é o corte dividido pela geração esperada do grupo. A usa a taxa nacional; B usa a taxa do subsistema quando os preços dos quatro submercados divergem e a nacional quando são iguais. As diferenças são cenário menos Atual.""",
        (*_CAMPOS_RENOVAVEIS_PREMISSAS,
         ("din_instante, id_subsistema, nom_usina", "Hora, subsistema e ativo nas bases renováveis."),
         ("din_instante, id_subsistema, val_geracao, val_energiavertidaturbinavel",
          "Hora, subsistema, geração hidráulica e EVT na base do ONS."),
         ("MES_REFERENCIA, DIA, HORA, SUBMERCADO, PLD_HORA",
          "Campos do PLD horário da CCEE usados para identificar o descolamento.")),
    ),
}


def exibir_premissas_pagina(pagina, *, competencia_fator=None):
    premissas, campos = _PREMISSAS_POR_ABA[pagina]
    titulo_campos = "Campos originais do ONS e da CCEE" if pagina == "cp45" else "Campos originais do ONS utilizados"
    linhas = "\n".join(
        f"| {', '.join(f'`{campo}`' for campo in nomes.split(', '))} | {uso} |"
        for nomes, uso in campos
    )
    with st.container(key="premissas_pagina"), st.expander("Premissas e variáveis da análise"):
        if competencia_fator:
            st.caption(f"Fator de capacidade em uso: {competencia_fator}.")
        st.markdown(
            f"{premissas}\n\n**{titulo_campos}**\n\n"
            f"| Campos | Uso |\n| --- | --- |\n{linhas}"
        )


def mensagem_carregamento_dados(periodo):
    inicio = formatar_competencia(ano=periodo["ano_inicial"], mes=periodo["mes_inicial"])
    fim = formatar_competencia(ano=periodo["ano_final"], mes=periodo["mes_final"])
    return (
        f"Coletando e processando os dados de {inicio} a {fim}. "
        "A primeira execução pode levar alguns minutos."
    )


def renderizar_pagina_subsistemas(
    hoje,
    ultimo_ano_completo,
    ultimo_mes_completo,
):
    """
    Renderiza a página de análise dos subsistemas.
    """

    from src.subsistemas_monthly import preparar_dados_subsistemas

    try:
        (
            filtros_aplicados,
            status_subsistemas,
            resumo_subsistemas,
        ) = renderizar_filtros_subsistemas(
            ultimo_ano_completo=(
                ultimo_ano_completo
            ),
            ultimo_mes_completo=(
                ultimo_mes_completo
            ),
        )
    except ValueError as erro:
        st.error(
            str(erro)
        )

        return

    st.html(
        """
        <div class="cabecalho-subsistemas">
            <h1>Subsistemas</h1>
        </div>
        """
    )

    if filtros_aplicados is not None:
        st.session_state.pop("dados_subsistemas", None)
        st.session_state.pop("periodo_processado_subsistemas", None)
        st.session_state[
            "filtros_subsistemas"
        ] = filtros_aplicados

        st.session_state[
            "processar_subsistemas"
        ] = True

    filtros_subsistemas = st.session_state.get(
        "filtros_subsistemas"
    )

    if filtros_subsistemas is None:
        return
    if not exibir_cobertura_solar(filtros_subsistemas):
        st.session_state["processar_subsistemas"] = False
        return

    if st.session_state.get(
        "processar_subsistemas",
        False,
    ):
        mensagem_processamento = mensagem_carregamento_dados(filtros_subsistemas)

        try:
            with status_subsistemas.container():
                with st.spinner(
                    mensagem_processamento
                ):
                    dados_subsistemas = (
                        preparar_dados_subsistemas(
                            ano_inicial=(
                                filtros_subsistemas[
                                    "ano_inicial"
                                ]
                            ),
                            mes_inicial=(
                                filtros_subsistemas[
                                    "mes_inicial"
                                ]
                            ),
                            ano_final=(
                                filtros_subsistemas[
                                    "ano_final"
                                ]
                            ),
                            mes_final=(
                                filtros_subsistemas[
                                    "mes_final"
                                ]
                            ),
                            fontes=tuple(
                                filtros_subsistemas[
                                    "fontes"
                                ]
                            ),
                        )
                    )
        
            st.session_state[
                "dados_subsistemas"
            ] = dados_subsistemas
        
            st.session_state[
                "periodo_processado_subsistemas"
            ] = filtros_subsistemas.copy()
        
            st.session_state[
                "processar_subsistemas"
            ] = False
        
            status_subsistemas.empty()
        
            st.toast(
                "Dados dos subsistemas processados "
                "com sucesso.",
                icon="✅",
            )
        
        except Exception as erro:
            st.session_state[
                "processar_subsistemas"
            ] = False
        
            status_subsistemas.error(
                "Não foi possível processar os dados "
                "da análise por subsistemas."
            )
        
            st.exception(
                erro
            )
        
            return
    # ============================================================
    # RECUPERAÇÃO DOS DADOS PROCESSADOS
    # ============================================================
        
    dados_subsistemas = st.session_state.get(
        "dados_subsistemas"
    )
        
    periodo_processado = st.session_state.get(
        "periodo_processado_subsistemas"
    )
        
    if (
        dados_subsistemas is None
        or periodo_processado is None
    ):
        return
    
    # ============================================================
    # RESUMO DA BASE PROCESSADA
    # ============================================================
    
    resumo_pipeline = dados_subsistemas[
        "relatorios"
    ][
        "resumo_pipeline"
    ]
    
    rotulo_fonte = periodo_processado[
        "rotulo_fonte"
    ]
    
    rotulo_fonte_resumido = (
        ROTULOS_FONTES_RESUMIDOS.get(
            rotulo_fonte,
            rotulo_fonte,
        )
    )
    
    quantidade_registros = (
        f"{resumo_pipeline['registros_curtailment']:,}"
        .replace(
            ",",
            ".",
        )
    )

    resumo_subsistemas_html = (
        '<div class="resumo-subsistemas-filtros">'
        '<span class="resumo-subsistemas-indicador">●</span>'
        '<span>'
        f'Foram processados <strong>{quantidade_registros} '
        f'registros</strong> no período de '
        f'<strong>{resumo_pipeline["periodo_inicial"]}</strong> a '
        f'<strong>{resumo_pipeline["periodo_final"]}</strong>, '
        f'para a fonte '
        f'<strong>{rotulo_fonte_resumido}</strong>.'
        '</span>'
        '</div>'
    )
    
    resumo_subsistemas.html(
        resumo_subsistemas_html
    )
    
    # ============================================================
    # CÁLCULO DOS KPIS
    # ============================================================
    
    df_curtailment_subsistemas = dados_subsistemas[
        "df_curtailment"
    ]
    
    try:
        perfil_subsistemas = preparar_download_perfil_horario(df_curtailment_subsistemas)
        kpis_subsistemas = (
            calcular_kpis_subsistemas_aplicacao(
                df_curtailment_subsistemas
            )
        )
    
    except (
        TypeError,
        ValueError,
        KeyError,
    ) as erro:
        st.error(
            "Não foi possível calcular os indicadores "
            "da análise por subsistemas."
        )
    
        st.exception(
            erro
        )
    
        return
    
    
    # ============================================================
    # CARTÕES DOS KPIS
    # ============================================================
    corte_medio = formatar_percentual(
        kpis_subsistemas[
            "Corte Médio (%)"
        ]
    )
    
    corte_subsistema = formatar_percentual(
        kpis_subsistemas[
            "Corte do Subsistema Crítico (%)"
        ]
    )
    
    participacao_tipo = formatar_percentual(
        kpis_subsistemas[
            "Participação do Tipo Predominante (%)"
        ]
    )
    
    corte_mes = formatar_percentual(
        kpis_subsistemas[
            "Corte no Mês Crítico (%)"
        ]
    )

    html_kpis = (
        '<div class="kpis-subsistemas">'
    
        '<div class="kpi-subsistema-card">'
        '<div class="kpi-subsistema-icone kpi-icone-corte">'
        '<span class="kpi-subsistema-simbolo" aria-hidden="true">'
        '%'
        '</span>'
        '</div>'
        '<div class="kpi-subsistema-conteudo">'
        '<div class="kpi-subsistema-titulo">'
        'Corte médio'
        '</div>'
        '<div class="kpi-subsistema-valor">'
        f'{corte_medio}'
        '</div>'
        '<div class="kpi-subsistema-detalhe">'
        'No período analisado'
        '</div>'
        '</div>'
        '</div>'
    
        '<div class="kpi-subsistema-card">'
        '<div class="kpi-subsistema-icone kpi-icone-subsistema">'
        '<span class="kpi-subsistema-simbolo" aria-hidden="true">'
        '◎'
        '</span>'
        '</div>'
        '<div class="kpi-subsistema-conteudo">'
        '<div class="kpi-subsistema-titulo">'
        'Subsistema crítico'
        '</div>'
        '<div class="kpi-subsistema-valor" '
        'title="'
        f'{kpis_subsistemas["Nome do Subsistema Crítico"]}'
        '">'
        f'{kpis_subsistemas["Nome do Subsistema Crítico"]}'
        '</div>'
        '<div class="kpi-subsistema-detalhe">'
        f'{corte_subsistema} de corte'
        '</div>'
        '</div>'
        '</div>'
    
        '<div class="kpi-subsistema-card">'
        '<div class="kpi-subsistema-icone kpi-icone-tipo">'
        '<span class="kpi-subsistema-simbolo" aria-hidden="true">'
        '&#9889;&#65038;'
        '</span>'
        '</div>'
        '<div class="kpi-subsistema-conteudo">'
        '<div class="kpi-subsistema-titulo">'
        'Tipo predominante'
        '</div>'
        '<div class="kpi-subsistema-valor">'
        f'{kpis_subsistemas["Tipo Predominante"]}'
        '</div>'
        '<div class="kpi-subsistema-detalhe">'
        f'{participacao_tipo} do curtailment'
        '</div>'
        '</div>'
        '</div>'
    
        '<div class="kpi-subsistema-card">'
        '<div class="kpi-subsistema-icone kpi-icone-mes">'
        '<span class="kpi-subsistema-simbolo" aria-hidden="true">'
        '&#x1F4C5;'
        '</span>'
        '</div>'
        '<div class="kpi-subsistema-conteudo">'
        '<div class="kpi-subsistema-titulo">'
        'Mês crítico'
        '</div>'
        '<div class="kpi-subsistema-valor">'
        f'{kpis_subsistemas["Rótulo do Mês Crítico"]}'
        '</div>'
        '<div class="kpi-subsistema-detalhe">'
        f'{corte_mes} de corte'
        '</div>'
        '</div>'
        '</div>'
    
        '</div>'
    )
    
    st.html(
        html_kpis
    )

    # ============================================================
    # GRÁFICOS DE CURTAILMENT POR SUBSISTEMA
    # ============================================================
    
    with st.container(
        key="graficos_subsistemas",
    ):
        with st.container(
            key="linha_superior_graficos",
            ):
                (
                    coluna_grafico_mensal,
                    coluna_grafico_participacao,
                ) = st.columns(
                    [
                        1.75,
                        1,
                    ],
                    gap="medium",
                )
            
                with coluna_grafico_mensal:
                    with st.container(
                        border=True,
                        key="card_grafico_mensal",
                    ):
                        # ==========================================
                        # DOWNLOAD CO CURTAILMENT MENSAL
                        # ==========================================

                        try:
                            dados_download_mensal = (
                                preparar_download_curtailment_mensal(
                                    df_curtailment_subsistemas
                                )
                            )
                        
                            arquivo_mensal_xlsx = (
                                gerar_excel_dataframe(
                                    df=dados_download_mensal,
                                    nome_planilha=(
                                        "Curtailment mensal"
                                    ),
                                )
                            )
                        
                        except (
                            TypeError,
                            ValueError,
                            KeyError,
                        ) as erro:
                            arquivo_mensal_xlsx = None
                        
                            st.warning(
                                "Não foi possível preparar o arquivo "
                                "do curtailment mensal."
                            )
                        
                            st.caption(
                                str(erro)
                            )
                        
                        # ========================================
                        # CABEÇALHO DO GRÁFICO
                        # ========================================
                        (
                            coluna_titulo,
                            coluna_tipo,
                            coluna_download,
                        ) = st.columns(
                            [
                                4,
                                1.15,
                                0.38,
                            ],
                            vertical_alignment="bottom",
                        )
                
                        with coluna_titulo:
                            st.html(
                                """
                                <div class="titulo-card-grafico">
                                    Curtailment mensal por subsistema
                                </div>
                                """
                            )
                
                        with coluna_tipo:
                            tipo_mensal_rotulo = st.selectbox(
                                "Tipo de curtailment",
                                options=[
                                    "Todos",
                                    "Energético",
                                    "Elétrico",
                                    "Confiabilidade",
                                ],
                                key="subsistemas_tipo_mensal",
                                label_visibility="collapsed",
                            )

                        with coluna_download:
                            with st.container(
                                key="download_mensal",
                            ):
                                if arquivo_mensal_xlsx is not None:
                                    nome_arquivo_mensal = (
                                        "SINmulator_"
                                        "curtailment_mensal_"
                                        f"{filtros_subsistemas['ano_inicial']}-"
                                        f"{filtros_subsistemas['mes_inicial']:02d}_"
                                        f"{filtros_subsistemas['ano_final']}-"
                                        f"{filtros_subsistemas['mes_final']:02d}"
                                        ".xlsx"
                                    )
                        
                                    st.download_button(
                                        label="Baixar",
                                        data=arquivo_mensal_xlsx,
                                        file_name=nome_arquivo_mensal,
                                        mime=(
                                            "application/vnd.openxmlformats-officedocument."
                                            "spreadsheetml.sheet"
                                        ),
                                        help=(
                                            "Baixar o curtailment mensal por "
                                            "subsistema e tipo"
                                        ),
                                        key="botao_download_mensal",
                                    )
                
                        tipo_mensal_codigo = TIPOS_CURTAILMENT[tipo_mensal_rotulo]
                
                        try:
                            base_mensal = (
                                preparar_curtailment_mensal_subsistemas(
                                    df=df_curtailment_subsistemas,
                                    tipo_curtailment=tipo_mensal_codigo,
                                )
                            )
                
                        except (
                            TypeError,
                            ValueError,
                            KeyError,
                        ) as erro:
                            st.warning(
                                "Não foi possível preparar o curtailment "
                                "mensal para o tipo selecionado."
                            )
                
                            st.caption(
                                str(erro)
                            )
                
                            base_mensal = pd.DataFrame(
                                columns=[
                                    "mes",
                                    "id_subsistema",
                                    "curtailment_gwh",
                                ]
                            )
                
                        ordem_subsistemas = [
                            "N",
                            "NE",
                            "SE",
                            "S",
                        ]
                
                        data_inicial = pd.Timestamp(
                            year=filtros_subsistemas[
                                "ano_inicial"
                            ],
                            month=filtros_subsistemas[
                                "mes_inicial"
                            ],
                            day=1,
                        )
                
                        data_final = pd.Timestamp(
                            year=filtros_subsistemas[
                                "ano_final"
                            ],
                            month=filtros_subsistemas[
                                "mes_final"
                            ],
                            day=1,
                        )
                
                        meses_disponiveis = pd.date_range(
                            start=data_inicial,
                            end=data_final,
                            freq="MS",
                        )
                
                        indice_completo = pd.MultiIndex.from_product(
                            [
                                meses_disponiveis,
                                ordem_subsistemas,
                            ],
                            names=[
                                "mes",
                                "id_subsistema",
                            ],
                        )
                
                        base_mensal_completa = (
                            base_mensal
                            .set_index(
                                [
                                    "mes",
                                    "id_subsistema",
                                ]
                            )
                            .reindex(
                                indice_completo,
                                fill_value=0.0,
                            )
                            .reset_index()
                        )
            
                        rotulos_subsistemas = {
                            "N": "N",
                            "NE": "NE",
                            "SE": "SE",
                            "S": "S",
                        }
                        
                        cores_subsistemas = {
                            "N": "#F3A6B8",
                            "NE": "#2F6690",
                            "SE": "#3FA7A3",
                            "S": "#8172B3",
                        }
                        
                        dados_plot_mensal = (
                            base_mensal_completa
                            .copy()
                        )
                        
                        dados_plot_mensal["mes_rotulo"] = (
                            dados_plot_mensal["mes"]
                            .dt.strftime("%m/%Y")
                        )
                        
                        dados_plot_mensal["subsistema_rotulo"] = (
                            dados_plot_mensal["id_subsistema"]
                            .map(
                                rotulos_subsistemas
                            )
                        )
                        
                        ordem_meses = (
                            dados_plot_mensal[
                                [
                                    "mes",
                                    "mes_rotulo",
                                ]
                            ]
                            .drop_duplicates()
                            .sort_values(
                                "mes"
                            )[
                                "mes_rotulo"
                            ]
                            .tolist()
                        )
                        
                        ordem_subsistemas_rotulos = [
                            "N",
                            "NE",
                            "SE",
                            "S",
                        ]
                        
                        cores_subsistemas_rotulos = {
                            rotulos_subsistemas[codigo]: cor
                            for codigo, cor
                            in cores_subsistemas.items()
                        }
                        
                        fig_mensal = px.bar(
                            dados_plot_mensal,
                            x="mes_rotulo",
                            y="curtailment_gwh",
                            color="subsistema_rotulo",
                            category_orders={
                                "mes_rotulo": ordem_meses,
                                "subsistema_rotulo": (
                                    ordem_subsistemas_rotulos
                                ),
                            },
                            color_discrete_map=(
                                cores_subsistemas_rotulos
                            ),
                            labels={
                                "mes_rotulo": "Mês",
                                "curtailment_gwh": (
                                    "Curtailment (GWh)"
                                ),
                                "subsistema_rotulo": (
                                    "Subsistema"
                                ),
                            },
                            custom_data=[
                                "subsistema_rotulo",
                            ],
                        )
                        
                        fig_mensal.update_traces(
                            marker_line_color="#FFFFFF",
                            marker_line_width=0.7,
                            hovertemplate=(
                                "<b>%{customdata[0]}</b>"
                                "<br>Mês: %{x}"
                                "<br>Curtailment: %{y:,.2f} GWh"
                                "<extra></extra>"
                            ),
                        )
                        
                        fig_mensal.update_layout(
                            barmode="stack",
                            height=325,
                            margin={
                                "l": 10,
                                "r": 10,
                                "t": 52,
                                "b": 10,
                            },
                            paper_bgcolor="rgba(0,0,0,0)",
                            plot_bgcolor="rgba(0,0,0,0)",
                            font={
                                "family": (
                                    "Segoe UI, Arial, sans-serif"
                                ),
                                "color": "#334155",
                                "size": 12,
                            },
                            legend={
                                "title": {
                                    "text": "",
                                },
                                "orientation": "h",
                                "yanchor": "bottom",
                                "y": 1.02,
                                "xanchor": "center",
                                "x": 0.5,
                                "font": {
                                    "size": 13,
                                    "color": "#334155",
                                },
                            },
                            hoverlabel={
                                "bgcolor": "#FFFFFF",
                                "bordercolor": "#D9E2EC",
                                "font": {
                                    "color": "#102D57",
                                    "size": 12,
                                },
                            },
                            bargap=0.25,
                        )
                        
                        fig_mensal.update_xaxes(
                            title=None,
                            showgrid=False,
                            showline=False,
                            tickfont={
                                "size": 11,
                                "color": "#64748B",
                            },
                            fixedrange=True,
                        )
                        
                        fig_mensal.update_yaxes(
                            title="Curtailment (GWh)",
                            gridcolor="rgba(148, 163, 184, 0.20)",
                            griddash="dot",
                            zeroline=False,
                            showline=False,
                            tickfont={
                                "size": 10,
                                "color": "#64748B",
                            },
                            title_font={
                                "size": 11,
                                "color": "#475569",
                            },
                            tickformat=",.0f",
                            fixedrange=True,
                        )
                        
                        st.plotly_chart(
                            fig_mensal,
                            width="stretch",
                            height=325,
                            config={
                                "displayModeBar": False,
                                "responsive": True,
                            },
                            key=(
                                "grafico_mensal_"
                                f"{tipo_mensal_codigo}"
                            ),
                        )
            
            
                with coluna_grafico_participacao:
                    with st.container(
                        border=True,
                        key="card_grafico_participacao",
                    ):
                        rotulo_tipo_participacao = {
                            "TODOS": "Todos os tipos",
                            "ENE": "Energético",
                            "REL": "Elétrico",
                            "CNF": "Confiabilidade",
                        }.get(
                            tipo_mensal_codigo,
                            tipo_mensal_rotulo,
                        )
                        
                        titulo_participacao_html = (
                            '<div class="cabecalho-card-grafico">'
                            '<div class="titulo-card-grafico">'
                            'Participação do curtailment'
                            '</div>'
                            '<span class="selo-tipo-curtailment">'
                            f'{rotulo_tipo_participacao}'
                            '</span>'
                            '</div>'
                        )
                        
                        st.markdown(
                            titulo_participacao_html,
                            unsafe_allow_html=True,
                        )
                        
                        participacao_subsistemas = (
                            base_mensal_completa
                            .groupby(
                                "id_subsistema",
                                as_index=False,
                                observed=True,
                            )
                            .agg(
                                curtailment_gwh=(
                                    "curtailment_gwh",
                                    "sum",
                                )
                            )
                        )
                
                        participacao_subsistemas[
                            "subsistema_rotulo"
                        ] = (
                            participacao_subsistemas[
                                "id_subsistema"
                            ]
                            .map(
                                rotulos_subsistemas
                            )
                        )
                
                        participacao_subsistemas = (
                            participacao_subsistemas[
                                participacao_subsistemas[
                                    "curtailment_gwh"
                                ] > 0
                            ]
                            .copy()
                        )
                
                        curtailment_total_gwh = (
                            participacao_subsistemas[
                                "curtailment_gwh"
                            ]
                            .sum()
                        )
                
                        if curtailment_total_gwh > 0:
                            participacao_subsistemas[
                                "participacao_pct"
                            ] = (
                                100
                                * participacao_subsistemas[
                                    "curtailment_gwh"
                                ]
                                / curtailment_total_gwh
                            )
            
                            ordem_codigos_subsistemas = [
                                "N",
                                "NE",
                                "SE",
                                "S",
                            ]
                            
                            participacao_subsistemas[
                                "id_subsistema"
                            ] = pd.Categorical(
                                participacao_subsistemas[
                                    "id_subsistema"
                                ],
                                categories=ordem_codigos_subsistemas,
                                ordered=True,
                            )
                            
                            participacao_subsistemas = (
                                participacao_subsistemas
                                .sort_values(
                                    "id_subsistema"
                                )
                                .reset_index(
                                    drop=True
                                )
                            )
                            
                            limite_rotulo_externo = 5.0
            
                            participacoes = (
                                participacao_subsistemas[
                                    "participacao_pct"
                                ]
                                .fillna(0.0)
                                .astype(float)
                                .tolist()
                            )
            
                            nomes_subsistemas = (
                                participacao_subsistemas[
                                    "subsistema_rotulo"
                                ]
                                .astype(str)
                                .tolist()
                            )
                            
                            posicoes_rotulos = [
                                (
                                    "inside"
                                    if participacao >= 5.0
                                    else "outside"
                                )
                                for participacao in participacoes
                            ]
                            
                            textos_percentuais = [
                                (
                                    f"{participacao:.1f}%"
                                    if participacao >= limite_rotulo_externo
                                    else (
                                        f"{subsistema}<br>{participacao:.1f}%"
                                    )
                                )
                                for subsistema, participacao
                                in zip(
                                    nomes_subsistemas,
                                    participacoes,
                                )
                            ]
                            
                            destaque_fatias = [
                                0.0
                                for _ in participacoes
                            ]
                
                            fig_participacao = px.pie(
                                participacao_subsistemas,
                                names="subsistema_rotulo",
                                values="curtailment_gwh",
                                hole=0.62,
                                category_orders={
                                    "subsistema_rotulo": (
                                        ordem_subsistemas_rotulos
                                    ),
                                },
                                color="subsistema_rotulo",
                                color_discrete_map=(
                                    cores_subsistemas_rotulos
                                ),
                            )
                
                            fig_participacao.update_traces(
                                sort=False,
                                direction="clockwise",
                                rotation=0,
                                domain={
                                    "x": [
                                        0.05,
                                        0.95,
                                    ],
                                    "y": [
                                        0.00,
                                        0.78,
                                    ],
                                },
                                marker={
                                    "line": {
                                        "color": "#FFFFFF",
                                        "width": 0.5,
                                    },
                                },
                                text=textos_percentuais,
                                textinfo="text",
                                textposition=posicoes_rotulos,
                                insidetextorientation="horizontal",
                                insidetextfont={
                                    "size": 12,
                                    "color": "#FFFFFF",
                                },
                                outsidetextfont={
                                    "size": 11,
                                    "color": "#334155",
                                },
                                hovertemplate=(
                                    "<b>%{label}</b>"
                                    "<br>Curtailment: %{value:,.2f} GWh"
                                    "<br>Participação: %{percent:.1%}"
                                    "<extra></extra>"
                                ),
                                automargin=True,
                            )
                
                            total_formatado = (
                                f"{curtailment_total_gwh:,.1f}"
                                .replace(
                                    ",",
                                    "X",
                                )
                                .replace(
                                    ".",
                                    ",",
                                )
                                .replace(
                                    "X",
                                    ".",
                                )
                            )
                
                            fig_participacao.update_layout(
                                height=365,
                                margin={
                                    "l": 55,
                                    "r": 55,
                                    "t": 65,
                                    "b": 10,
                                },
                                uniformtext={
                                    "minsize": 9,
                                    "mode": "show",
                                },
                                paper_bgcolor="rgba(0,0,0,0)",
                                plot_bgcolor="rgba(0,0,0,0)",
                                font={
                                    "family": (
                                        "Segoe UI, Arial, sans-serif"
                                    ),
                                    "color": "#334155",
                                    "size": 12,
                                },
                                legend={
                                    "title": {
                                        "text": "",
                                    },
                                    "orientation": "h",
                                    "yanchor": "bottom",
                                    "y": 1.05,
                                    "xanchor": "center",
                                    "x": 0.5,
                                    "font": {
                                        "size": 13,
                                        "color": "#334155",
                                    },
                                    "itemsizing": "constant",
                                    "traceorder": "normal",
                                },
                                hoverlabel={
                                    "bgcolor": "#FFFFFF",
                                    "bordercolor": "#D9E2EC",
                                    "font": {
                                        "color": "#102D57",
                                        "size": 12,
                                    },
                                },
                                annotations=[
                                    {
                                        "text": (
                                            f"<b>{total_formatado}</b>"
                                            "<br>"
                                            "<span style='font-size:11px'>"
                                            "GWh no período"
                                            "</span>"
                                        ),
                                        "x": 0.5,
                                        "y": 0.39,
                                        "showarrow": False,
                                        "align": "center",
                                        "font": {
                                            "size": 16,
                                            "color": "#102D57",
                                        },
                                    }
                                ],
                            )
                
                            st.plotly_chart(
                                fig_participacao,
                                width="stretch",
                                height=325,
                                config={
                                    "displayModeBar": False,
                                    "responsive": True,
                                },
                                key=(
                                    "grafico_participacao_"
                                    f"{tipo_mensal_codigo}"
                                ),
                            )
                
                        else:
                            st.info(
                                "Não há valores de curtailment para "
                                "o tipo selecionado."
                            )
        with st.container(
            key="linha_inferior_graficos",
            ):
                (
                    coluna_heatmap,
                    coluna_direita_inferior,
                ) = st.columns(
                    [
                        1.75,
                        1,
                    ],
                    gap="medium",
                )
                
                with coluna_heatmap:
                    with st.container(
                        border=True,
                        key="card_heatmap_subsistemas",
                    ):
                        # ====================================================
                        # DOWNLOAD DO PERFIL HORÁRIO
                        # ====================================================
                
                        try:
                            arquivo_heatmap_xlsx = gerar_excel_dataframe(
                                df=perfil_subsistemas,
                                nome_planilha="Perfil horário",
                            )

                        except (
                            TypeError,
                            ValueError,
                            KeyError,
                        ) as erro_download_heatmap:
                            arquivo_heatmap_xlsx = None
                
                            st.warning(
                                "Não foi possível preparar o arquivo "
                                "do perfil horário."
                            )
                
                            st.caption(
                                str(
                                    erro_download_heatmap
                                )
                            )
                
                        # ====================================================
                        # CABEÇALHO DO HEATMAP
                        # ====================================================
                
                        (
                            coluna_titulo_heatmap,
                            coluna_tipo_heatmap,
                            coluna_download_heatmap,
                        ) = st.columns(
                            [
                                5,
                                1.15,
                                0.45,
                            ],
                            vertical_alignment="center",
                        )
                        
                        with coluna_titulo_heatmap:
                            st.html(
                                """
                                <div class="titulo-card-grafico">
                                    Perfil horário de curtailment
                                </div>
                                """
                            )
                
                        with coluna_tipo_heatmap:
                            tipo_heatmap_rotulo = st.selectbox(
                                "Tipo de curtailment do perfil horário",
                                options=[
                                    "Todos",
                                    "Energético",
                                    "Elétrico",
                                    "Confiabilidade",
                                ],
                                key="subsistemas_tipo_heatmap",
                                label_visibility="collapsed",
                            )
                
                        with coluna_download_heatmap:
                            with st.container(
                                key="download_heatmap",
                            ):
                                if arquivo_heatmap_xlsx is not None:
                                    nome_arquivo_heatmap = (
                                        "SINmulator_"
                                        "perfil_horario_"
                                        f"{filtros_subsistemas['ano_inicial']}-"
                                        f"{filtros_subsistemas['mes_inicial']:02d}_"
                                        f"{filtros_subsistemas['ano_final']}-"
                                        f"{filtros_subsistemas['mes_final']:02d}"
                                        ".xlsx"
                                    )
                
                                    st.download_button(
                                        label="Baixar",
                                        data=arquivo_heatmap_xlsx,
                                        file_name=nome_arquivo_heatmap,
                                        mime=(
                                            "application/vnd.openxmlformats-"
                                            "officedocument.spreadsheetml.sheet"
                                        ),
                                        help=(
                                            "Baixar o perfil horário médio "
                                            "por subsistema e tipo"
                                        ),
                                        key="botao_download_heatmap",
                                    )
                
                        tipo_heatmap_codigo = TIPOS_CURTAILMENT[
                            tipo_heatmap_rotulo
                        ]
                        # ========================================================
                        # PREPARAÇÃO DOS DADOS DO HEATMAP
                        # ========================================================
                        
                        try:
                            tabela_heatmap = (
                                preparar_perfil_horario_curtailment(
                                     df=df_curtailment_subsistemas,
                                    tipo_curtailment=(
                                        tipo_heatmap_codigo
                                    ),
                                )
                            )
                        
                        except (
                             TypeError,
                             ValueError,
                              KeyError,
                        ) as erro:
                             st.warning(
                                   "Não foi possível preparar o perfil horário "
                                   "de curtailment."
                             )
                        
                             st.caption(str(erro))
                        
                        # ========================================================
                        # RÓTULOS PARA EXIBIÇÃO
                        # ========================================================
                        
                        rotulos_heatmap_subsistemas = {
                            "N": "N",
                            "NE": "NE",
                            "SE": "SE",
                            "S": "S",
                        }
                        
                        tabela_heatmap_plot = tabela_heatmap.copy()
                        
                        tabela_heatmap_plot.index = [
                            rotulos_heatmap_subsistemas.get(
                                subsistema,
                                subsistema,
                            )
                            for subsistema in tabela_heatmap_plot.index]
                        
                        # ========================================================
                        # CONSTRUÇÃO DO HEATMAP
                        # ========================================================
                        
                        fig_heatmap = px.imshow(
                            tabela_heatmap_plot,
                            x=list(
                                range(24)
                            ),
                            y=tabela_heatmap_plot.index,
                            color_continuous_scale=[
                                [
                                    0.00,
                                    "#FFF7F9",
                                ],
                                [
                                    0.15,
                                    "#FCE1E8",
                                ],
                                [
                                    0.35,
                                    "#F7BAC9",
                                ],
                                [
                                    0.55,
                                    "#ED809B",
                                ],
                                [
                                    0.75,
                                    "#D94C70",
                                ],
                                [
                                    1.00,
                                    "#A61E4D",
                                ],
                            ],
                            zmin=0,
                            aspect="auto",
                            labels={
                                "x": "Hora do dia",
                                "y": "",
                                "color": "MW médio",
                            },
                        )
                        
                        fig_heatmap.update_traces(
                            hoverongaps=False,
                            xgap=3,
                            ygap=5,
                            hovertemplate=(
                                "<b>%{y}</b>"
                                "<br>Hora: %{x}:00"
                                "<br>Curtailment médio: "
                                "%{z:,.2f} MW"
                                "<extra></extra>"
                            ),
                        )
                        
                        fig_heatmap.update_layout(
                            height=300,
                            margin={
                                "l": 5,
                                "r": 25,
                                "t": 20,
                                "b": 25,
                            },
                            paper_bgcolor="rgba(0,0,0,0)",
                            plot_bgcolor="rgba(0,0,0,0)",
                            font={
                                "family": (
                                    "Segoe UI, Arial, sans-serif"
                                ),
                                "color": "#334155",
                                "size": 12,
                            },
                            coloraxis_colorbar={
                                "title": {
                                    "text": "MW médio",
                                    "side": "right",
                                },
                                "thickness": 13,
                                "len": 0.78,
                                "x": 1.01,
                                "tickfont": {
                                    "size": 10,
                                    "color": "#64748B",
                                },
                            },
                            hoverlabel={
                                "bgcolor": "#FFFFFF",
                                "bordercolor": "#D9E2EC",
                                "font": {
                                    "color": "#102D57",
                                    "size": 12,
                                },
                            },
                        )
                        
                        fig_heatmap.update_xaxes(
                            title="Hora do dia",
                            tickmode="linear",
                            dtick=1,
                            side="bottom",
                            showgrid=False,
                            showline=False,
                            tickfont={
                                "size": 10,
                                "color": "#64748B",
                            },
                            title_font={
                                "size": 11,
                                "color": "#475569",
                            },
                            fixedrange=True,
                        )
                        
                        fig_heatmap.update_yaxes(
                            title=None,
                            showgrid=False,
                            showline=False,
                            tickfont={
                                "size": 13,
                                "color": "#334155",
                            },
                            autorange="reversed",
                            fixedrange=True,
                        )
                        
                        st.plotly_chart(
                            fig_heatmap,
                            width="stretch",
                            height=300,
                            config={
                                "displayModeBar": False,
                                "responsive": True,
                            },
                            key=(
                                "heatmap_subsistemas_"
                                f"{tipo_heatmap_codigo}"
                            ),
                        ) 
                        
                
                        st.caption(
                            "Média do corte total a cada 30 min, incluindo os intervalos "
                            "observados sem corte. Células em branco indicam ausência de dados."
                        )

                with coluna_direita_inferior:
                    with st.container(
                        border=True,
                        key="card_corte_subsistema",
                    ):
                        # ====================================================
                        # DADOS E DOWNLOAD DO GRÁFICO DE CORTE
                        # ====================================================
                
                        try:
                            tabela_corte_tipo = (
                                preparar_corte_subsistema_tipo(
                                    df_curtailment_subsistemas
                                )
                            )
                
                            tabela_download_corte = (
                                tabela_corte_tipo
                                .pivot_table(
                                    index=[
                                        "id_subsistema",
                                        "geracao_esperada_mwh",
                                    ],
                                    columns="tipo_curtailment",
                                    values="curtailment_mwh",
                                    aggfunc="sum",
                                    fill_value=0.0,
                                )
                                .reset_index()
                            )
                
                            for codigo in [
                                "ENE",
                                "REL",
                                "CNF",
                            ]:
                                if (
                                    codigo
                                    not in tabela_download_corte.columns
                                ):
                                    tabela_download_corte[
                                        codigo
                                    ] = 0.0
                
                            tabela_download_corte[
                                "Curtailment Todos (MWh)"
                            ] = (
                                tabela_download_corte["ENE"]
                                + tabela_download_corte["REL"]
                                + tabela_download_corte["CNF"]
                            )
                
                            mascara_geracao_positiva = (
                                tabela_download_corte[
                                    "geracao_esperada_mwh"
                                ] > 0
                            )
                
                            for codigo in [
                                "ENE",
                                "REL",
                                "CNF",
                            ]:
                                coluna_corte = (
                                    f"Corte {codigo} (%)"
                                )
                
                                tabela_download_corte[
                                    coluna_corte
                                ] = 0.0
                
                                tabela_download_corte.loc[
                                    mascara_geracao_positiva,
                                    coluna_corte,
                                ] = (
                                    100
                                    * tabela_download_corte.loc[
                                        mascara_geracao_positiva,
                                        codigo,
                                    ]
                                    / tabela_download_corte.loc[
                                        mascara_geracao_positiva,
                                        "geracao_esperada_mwh",
                                    ]
                                )
                
                            tabela_download_corte[
                                "Corte Todos (%)"
                            ] = 0.0
                
                            tabela_download_corte.loc[
                                mascara_geracao_positiva,
                                "Corte Todos (%)",
                            ] = (
                                100
                                * tabela_download_corte.loc[
                                    mascara_geracao_positiva,
                                    "Curtailment Todos (MWh)",
                                ]
                                / tabela_download_corte.loc[
                                    mascara_geracao_positiva,
                                    "geracao_esperada_mwh",
                                ]
                            )
                
                            dados_download_corte = (
                                tabela_download_corte
                                .rename(
                                    columns={
                                        "id_subsistema": (
                                            "Subsistema"
                                        ),
                                        "geracao_esperada_mwh": (
                                            "Geração Esperada (MWh)"
                                        ),
                                        "ENE": (
                                            "Curtailment ENE (MWh)"
                                        ),
                                        "REL": (
                                            "Curtailment REL (MWh)"
                                        ),
                                        "CNF": (
                                            "Curtailment CNF (MWh)"
                                        ),
                                    }
                                )
                            )
                
                            dados_download_corte = (
                                dados_download_corte[
                                    [
                                        "Subsistema",
                                        "Curtailment ENE (MWh)",
                                        "Curtailment REL (MWh)",
                                        "Curtailment CNF (MWh)",
                                        "Curtailment Todos (MWh)",
                                        "Geração Esperada (MWh)",
                                        "Corte ENE (%)",
                                        "Corte REL (%)",
                                        "Corte CNF (%)",
                                        "Corte Todos (%)",
                                    ]
                                ]
                            )
                
                            ordem_download_subsistemas = {
                                "N": 1,
                                "NE": 2,
                                "SE": 3,
                                "S": 4,
                            }
                
                            dados_download_corte[
                                "ordem_subsistema"
                            ] = (
                                dados_download_corte[
                                    "Subsistema"
                                ]
                                .map(
                                    ordem_download_subsistemas
                                )
                                .fillna(99)
                            )
                
                            dados_download_corte = (
                                dados_download_corte
                                .sort_values(
                                    "ordem_subsistema"
                                )
                                .drop(
                                    columns="ordem_subsistema"
                                )
                                .reset_index(
                                    drop=True
                                )
                            )
                
                            arquivo_corte_xlsx = (
                                gerar_excel_dataframe(
                                    df=dados_download_corte,
                                    nome_planilha=(
                                        "Corte por subsistema"
                                    ),
                                )
                            )
                
                        except (
                            TypeError,
                            ValueError,
                            KeyError,
                        ) as erro:
                            arquivo_corte_xlsx = None
                
                            tabela_corte_tipo = pd.DataFrame(
                                columns=[
                                    "id_subsistema",
                                    "tipo_curtailment",
                                    "tipo_rotulo",
                                    "curtailment_mwh",
                                    "geracao_esperada_mwh",
                                    "corte_pct",
                                ]
                            )
                
                            st.warning(
                                "Não foi possível preparar o corte "
                                "por subsistema e tipo."
                            )
                
                            st.caption(
                                str(erro)
                            )
                
                        # ====================================================
                        # CABEÇALHO E DOWNLOAD
                        # ====================================================
                
                        (
                            coluna_titulo_corte,
                            coluna_download_corte,
                        ) = st.columns(
                            [
                                5,
                                0.45,
                            ],
                            vertical_alignment="center",
                        )
                
                        with coluna_titulo_corte:
                            st.html(
                                """
                                <div class="titulo-card-grafico">
                                    Corte por subsistema e tipo
                                </div>
                                """
                            )
                
                        with coluna_download_corte:
                            with st.container(
                                key="download_corte",
                            ):
                                if arquivo_corte_xlsx is not None:
                                    nome_arquivo_corte = (
                                        "SINmulator_"
                                        "corte_por_subsistema_"
                                        f"{filtros_subsistemas['ano_inicial']}-"
                                        f"{filtros_subsistemas['mes_inicial']:02d}_"
                                        f"{filtros_subsistemas['ano_final']}-"
                                        f"{filtros_subsistemas['mes_final']:02d}"
                                        ".xlsx"
                                    )
                
                                    st.download_button(
                                        label="Baixar",
                                        data=arquivo_corte_xlsx,
                                        file_name=nome_arquivo_corte,
                                        mime=(
                                            "application/vnd.openxmlformats-"
                                            "officedocument.spreadsheetml.sheet"
                                        ),
                                        help=(
                                            "Baixar os dados de corte por "
                                            "subsistema e tipo"
                                        ),
                                        key="botao_download_corte",
                                    )

                        # ====================================================
                        # CONSTRUÇÃO DO GRÁFICO
                        # ====================================================

                        cores_tipos = {
                            "Energético": "#E57373",
                            "Elétrico": "#F5A65B",
                            "Confiabilidade": "#A58ACB",
                        }
                
                        ordem_tipos = [
                            "Energético",
                            "Elétrico",
                            "Confiabilidade",
                        ]
                
                        fig_corte_tipo = px.bar(
                            tabela_corte_tipo,
                            y="id_subsistema",
                            x="corte_pct",
                            color="tipo_rotulo",
                            orientation="h",
                            barmode="stack",
                            category_orders={
                                "id_subsistema": [
                                    "N",
                                    "NE",
                                    "SE",
                                    "S",
                                ],
                                "tipo_rotulo": ordem_tipos,
                            },
                            color_discrete_map=cores_tipos,
                            labels={
                                "id_subsistema": "",
                                "corte_pct": "Corte (%)",
                                "tipo_rotulo": "Tipo",
                            },
                            custom_data=[
                                "tipo_rotulo",
                                "curtailment_mwh",
                            ],
                        )
                        fig_corte_tipo.update_traces(
                            marker_line_color="#FFFFFF",
                            marker_line_width=0.7,
                            hovertemplate=(
                                "<b>Subsistema %{y}</b>"
                                "<br>Tipo: %{customdata[0]}"
                                "<br>Corte: %{x:.2f}%"
                                "<br>Curtailment: "
                                "%{customdata[1]:,.2f} MWh"
                                "<extra></extra>"
                            ),
                        )
                        
                        fig_corte_tipo.update_layout(
                            height=300,
                            margin={
                                "l": 5,
                                "r": 15,
                                "t": 55,
                                "b": 15,
                            },
                            paper_bgcolor="rgba(0,0,0,0)",
                            plot_bgcolor="rgba(0,0,0,0)",
                            font={
                                "family": (
                                    "Segoe UI, Arial, sans-serif"
                                ),
                                "color": "#334155",
                                "size": 12,
                            },
                            legend={
                                "title": {
                                    "text": "",
                                },
                                "orientation": "h",
                                "yanchor": "bottom",
                                "y": 1.03,
                                "xanchor": "center",
                                "x": 0.5,
                                "font": {
                                    "size": 11,
                                    "color": "#334155",
                                },
                            },
                            hoverlabel={
                                "bgcolor": "#FFFFFF",
                                "bordercolor": "#D9E2EC",
                                "font": {
                                    "color": "#102D57",
                                    "size": 12,
                                },
                            },
                            bargap=0.32,
                        )
                        
                        fig_corte_tipo.update_xaxes(
                            title="Corte (%)",
                            ticksuffix="%",
                            gridcolor="rgba(148, 163, 184, 0.20)",
                            griddash="dot",
                            zeroline=False,
                            showline=False,
                            tickfont={
                                "size": 10,
                                "color": "#64748B",
                            },
                            title_font={
                                "size": 11,
                                "color": "#475569",
                            },
                            fixedrange=True,
                        )
                        
                        fig_corte_tipo.update_yaxes(
                            title=None,
                            autorange="reversed",
                            showgrid=False,
                            showline=False,
                            tickfont={
                                "size": 12,
                                "color": "#334155",
                            },
                            fixedrange=True,
                        )
                        
                        st.plotly_chart(
                            fig_corte_tipo,
                            width="stretch",
                            height=290,
                            config={
                                "displayModeBar": False,
                                "responsive": True,
                            },
                            key="grafico_corte_subsistema_tipo",
                        )
    
    # ============================================================
    # RESUMO POR SUBSISTEMA
    # ============================================================
    
    try:
        tabela_resumo_subsistemas = (
            preparar_resumo_subsistemas_aplicacao(
                df_curtailment_subsistemas,
                perfil_subsistemas,
            )
        )
    
    except (
        TypeError,
        ValueError,
        KeyError,
    ) as erro:
        st.warning(
            "Não foi possível preparar a tabela de resumo "
            "por subsistema."
        )
    
        st.caption(
            str(erro)
        )
    
        tabela_resumo_subsistemas = pd.DataFrame()
        
    arquivo_resumo_xlsx = None

    if not tabela_resumo_subsistemas.empty:
        dados_download_resumo = (tabela_resumo_subsistemas.copy())
    
        arquivo_resumo_xlsx = (gerar_excel_dataframe(df=dados_download_resumo,nome_planilha=("Resumo por subsistema")))
    
    with st.container(
        border=True,
        key="card_tabela_subsistemas",
    ):
        (coluna_titulo_resumo,coluna_download_resumo) = st.columns([8,0.45],vertical_alignment="center")

        # =======================================
        # TÍTULO DO CARD DE RESUMO
        # =======================================
        with coluna_titulo_resumo:
            st.html(
                """
                <div class="titulo-card-grafico">
                    Resumo por subsistema
                </div>
                """
            )
        # =======================================
        # BOTÃO DE DOWNLOAD DA TABELA DE RESUMO
        # =======================================
        with coluna_download_resumo:
            with st.container(
                key="download_resumo",
            ):
                if arquivo_resumo_xlsx is not None:
                    nome_arquivo_resumo = (
                        "SINmulator_"
                        "resumo_subsistemas_"
                        f"{filtros_subsistemas['ano_inicial']}-"
                        f"{filtros_subsistemas['mes_inicial']:02d}_"
                        f"{filtros_subsistemas['ano_final']}-"
                        f"{filtros_subsistemas['mes_final']:02d}"
                        ".xlsx"
                    )
        
                    st.download_button(
                        label="Baixar",
                        data=arquivo_resumo_xlsx,
                        file_name=nome_arquivo_resumo,
                        mime=(
                            "application/vnd.openxmlformats-"
                            "officedocument.spreadsheetml.sheet"
                        ),
                        help=(
                            "Baixar a tabela de resumo por "
                            "subsistema"
                        ),
                        key="botao_download_resumo",
                    )
    
        if tabela_resumo_subsistemas.empty:
            st.info("Não há dados disponíveis para a tabela de resumo.")
    
        else:
            tabela_exibicao = (tabela_resumo_subsistemas.copy())
    
            tabela_exibicao[
                "Curtailment (GWh)"
            ] = tabela_exibicao[
                "Curtailment (GWh)"
            ].map(
                lambda valor: (
                    formatar_numero_brasileiro(
                        valor,
                        casas_decimais=1,
                    )
                )
            )
    
            tabela_exibicao[
                "Geração Esperada (GWh)"
            ] = tabela_exibicao[
                "Geração Esperada (GWh)"
            ].map(
                lambda valor: (
                    formatar_numero_brasileiro(
                        valor,
                        casas_decimais=1,
                    )
                )
            )
    
            tabela_exibicao[
                "Corte (%)"
            ] = tabela_exibicao[
                "Corte (%)"
            ].map(
                lambda valor: (
                    (
                        formatar_numero_brasileiro(
                            valor,
                            casas_decimais=2,
                        )
                        + "%"
                    )
                    if pd.notna(valor)
                    else "—"
                )
            )
    
            tabela_exibicao[
                "Participação (%)"
            ] = tabela_exibicao[
                "Participação (%)"
            ].map(
                lambda valor: (
                    (
                        formatar_numero_brasileiro(
                            valor,
                            casas_decimais=2,
                        )
                        + "%"
                    )
                    if pd.notna(valor)
                    else "—"
                )
            )
    
            cores_subsistemas_tabela = {
                "N": "#F3A6B8",
                "NE": "#5F8FB5",
                "SE": "#68BDB7",
                "S": "#9B8AC4",
            }
            
            linhas_tabela = []
            
            for _, linha in tabela_exibicao.iterrows():
                subsistema = str(
                    linha["Subsistema"]
                )
            
                cor_subsistema = (
                    cores_subsistemas_tabela.get(
                        subsistema,
                        "#94A3B8",
                    )
                )
            
                linhas_tabela.append(
                    (
                        "<tr>"
                        "<td>"
                        '<div class="subsistema-tabela">'
                        '<span class="subsistema-cor" '
                        f'style="background-color:{cor_subsistema};">'
                        "</span>"
                        f"<span>{subsistema}</span>"
                        "</div>"
                        "</td>"
                        f'<td class="numero-tabela">'
                        f'{linha["Curtailment (GWh)"]}'
                        "</td>"
                        f'<td class="numero-tabela">'
                        f'{linha["Geração Esperada (GWh)"]}'
                        "</td>"
                        f'<td class="numero-tabela">'
                        f'{linha["Corte (%)"]}'
                        "</td>"
                        f'<td class="numero-tabela">'
                        f'{linha["Participação (%)"]}'
                        "</td>"
                        f"<td>{linha['Tipo Predominante']}</td>"
                        f"<td>{linha['Mês Crítico']}</td>"
                        f"<td>{linha['Hora Crítica']}</td>"
                        "</tr>"
                    )
                )
            
            html_tabela_resumo = (
                '<div class="tabela-resumo-wrapper">'
                '<table class="tabela-resumo-subsistemas">'
                "<thead>"
                "<tr>"
                "<th>Subsistema</th>"
                "<th>Curtailment (GWh)</th>"
                "<th>Geração esperada (GWh)</th>"
                "<th>Corte (%)</th>"
                "<th>Participação (%)</th>"
                "<th>Tipo predominante</th>"
                "<th>Mês crítico</th>"
                "<th>Hora crítica</th>"
                "</tr>"
                "</thead>"
                "<tbody>"
                + "".join(
                    linhas_tabela
                )
                + "</tbody>"
                "</table>"
                "</div>"
            )
            
            st.html(
                html_tabela_resumo
            )
            st.caption("Hora crítica: maior corte médio no perfil horário de Todos.")

    # ============================================================
    # EXPORTAÇÃO DA ANÁLISE DETALHADA
    # ============================================================
    
    with st.container(
        border=True,
        key="card_exportacao_subsistemas",
    ):
        (coluna_texto_exportacao,coluna_granularidade,coluna_download_detalhado) = st.columns([4.8, 1.8, 2.2], vertical_alignment="center")
    
        with coluna_texto_exportacao:
            st.html(
                """
                <div class="cabecalho-exportacao-subsistemas">
                    <div class="titulo-card-grafico">
                        Exportar análise detalhada
                    </div>
    
                    <div class="subtitulo-exportacao-subsistemas">
                        Curtailment por tipo, geração esperada
                        e corte percentual, sempre divididos
                        por subsistema.
                    </div>
                </div>
                """
            )
    
        with coluna_granularidade:
            granularidade_rotulo = st.selectbox(
                "Granularidade",
                options=list(
                    GRANULARIDADES_EXPORTACAO.keys()
                ),
                index=0,
                key="granularidade_exportacao_subsistemas",
            )
    
        granularidade_codigo = (GRANULARIDADES_EXPORTACAO[granularidade_rotulo])
    
        arquivo_exportacao_xlsx = None
        with coluna_download_detalhado:
            botoes_exportacao = st.container(
                horizontal=True, horizontal_alignment="right", vertical_alignment="center", gap="small",
            )
        with botoes_exportacao:
            preparar_exportacao = st.button(
                "Preparar Excel", key="preparar_exportacao_detalhada_subsistemas"
            )

        if preparar_exportacao:
    
            try:
                dados_exportacao_subsistemas = (
                    preparar_exportacao_subsistemas_aplicacao(
                        df_curtailment=(df_curtailment_subsistemas),
                        granularidade=(granularidade_codigo)
                    )
                )
    
                nome_planilha_exportacao = {
                    "DIA_HORA": "Dia e hora",
                    "MES_HORA": "Mês e hora",
                    "ANO_HORA": "Ano e hora",
                    "DIA": "Dia",
                    "MES": "Mês",
                    "ANO": "Ano",
                }[granularidade_codigo]

                arquivo_exportacao_xlsx = (
                    gerar_excel_dataframe(
                        df=dados_exportacao_subsistemas,
                        nome_planilha=(
                            nome_planilha_exportacao
                        ),
                    )
                )
    
            except (
                TypeError,
                ValueError,
                KeyError,
            ) as erro_exportacao:
                st.warning("Não foi possível preparar a análise detalhada para download.")
    
                st.caption(str(erro_exportacao))
    
        with botoes_exportacao:
            with st.container(
                key="download_detalhado", width="content",
            ):
                if arquivo_exportacao_xlsx is not None:
                    nome_granularidade_arquivo = (granularidade_codigo.lower())
    
                    nome_arquivo_exportacao = (
                        "SINmulator_"
                        "analise_subsistemas_"
                        f"{nome_granularidade_arquivo}_"
                        f"{filtros_subsistemas['ano_inicial']}-"
                        f"{filtros_subsistemas['mes_inicial']:02d}_"
                        f"{filtros_subsistemas['ano_final']}-"
                        f"{filtros_subsistemas['mes_final']:02d}"
                        ".xlsx"
                    )
    
                    st.download_button(
                        label="Baixar",
                        data=arquivo_exportacao_xlsx,
                        file_name=(nome_arquivo_exportacao),
                        mime=("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                        help=("Baixar a análise detalhada por subsistema na granularidade selecionada"),
                        key="botao_download_detalhado",
                        on_click="ignore",
                    )

def renderizar_pagina_ativos_elera(
    hoje,
    ultimo_ano_completo,
    ultimo_mes_completo
):
    
    """
    Renderiza a página provisória da aba Ativos Elera.
    """

    try:
        (
            filtros_aplicados,
            status_ativos_elera,
            resumo_ativos_elera,
        ) = renderizar_filtros_ativos_elera(
            ultimo_ano_completo=(
                ultimo_ano_completo
            ),
            ultimo_mes_completo=(
                ultimo_mes_completo
            ),
        )

    except ValueError as erro:
        st.error(str(erro))

        return
    #==========================================
    # CABEÇALHO
    #==========================================
    st.html(
        """
        <div class="cabecalho-ativos-elera">
                <h1>Ativos Elera</h1>
        </div>
        """
    )
    
    #==========================================
    # FILTROS APLICADOS
    #==========================================
    
    if filtros_aplicados is not None:
        st.session_state.pop("dados_ativos_elera", None)
        st.session_state.pop("periodo_processado_ativos_elera", None)
        st.session_state["filtros_ativos_elera"] = filtros_aplicados
        st.session_state["processar_ativos_elera"] = True
        
    filtros_ativos_elera = (st.session_state.get("filtros_ativos_elera"))
    if filtros_ativos_elera is None:
        return
    if not exibir_cobertura_solar(filtros_ativos_elera):
        st.session_state["processar_ativos_elera"] = False
        return

    #==========================================
    # PROCESSAMENTO
    #==========================================
    
    if st.session_state.get("processar_ativos_elera",False):
        mensagem_processamento = mensagem_carregamento_dados(filtros_ativos_elera)

        try:
            with status_ativos_elera.container():
                with st.spinner(mensagem_processamento):
                    dados_ativos_elera = {
                        "df_curtailment": carregar_portfolio_mensal(
                            filtros_ativos_elera["ano_inicial"],
                            filtros_ativos_elera["mes_inicial"],
                            filtros_ativos_elera["ano_final"],
                            filtros_ativos_elera["mes_final"],
                            filtros_ativos_elera["fontes"],
                        )
                    }

            st.session_state["dados_ativos_elera"] = dados_ativos_elera

            st.session_state["periodo_processado_ativos_elera"] = filtros_ativos_elera.copy()

            st.session_state["processar_ativos_elera"] = False

            status_ativos_elera.empty()

            st.toast("Dados dos ativos Elera processados com sucesso.",icon="✅")

        except Exception as erro:
            st.session_state["processar_ativos_elera"] = False

            status_ativos_elera.error("Não foi possível processar os dados dos ativos da Elera.")

            st.exception(erro)

            return

    #==============================================
    # RECUPERAÇÃO DOS DADOS PROCESSADOS
    #==============================================
    
    dados_ativos_elera = st.session_state.get("dados_ativos_elera")
    periodo_processado = st.session_state.get("periodo_processado_ativos_elera")

    if (dados_ativos_elera is None or periodo_processado is None):
        return

    df_curtailment_ativos_elera = (dados_ativos_elera["df_curtailment"])

    inicio_resumo = formatar_competencia(
        ano=periodo_processado["ano_inicial"], mes=periodo_processado["mes_inicial"],
    )
    fim_resumo = formatar_competencia(
        ano=periodo_processado["ano_final"], mes=periodo_processado["mes_final"],
    )
    rotulo_fonte = periodo_processado["rotulo_fonte"]
    fonte_resumo = ROTULOS_FONTES_RESUMIDOS.get(rotulo_fonte, rotulo_fonte)
    quantidade_registros = f"{len(df_curtailment_ativos_elera):,}".replace(",", ".")
    resumo_ativos_elera.html(
        '<div class="resumo-subsistemas-filtros">'
        '<span class="resumo-subsistemas-indicador">●</span>'
        '<span>'
        f'Foram processados <strong>{quantidade_registros} registros</strong> '
        f'no período de <strong>{inicio_resumo}</strong> a <strong>{fim_resumo}</strong>, '
        f'para a fonte <strong>{fonte_resumo}</strong>.'
        '</span></div>'
    )
    
    #=====================================
    # CÁLCULO DOS KPIs
    #=====================================
    
    try:
        kpis_ativos_elera = (calcular_kpis_ativos_elera_aplicacao(df_curtailment_ativos_elera))

    except (TypeError,ValueError,KeyError) as erro:
        st.error("Não foi possível calcular os indicadores dos ativos da Elera.")

        st.exception(erro)

        return

    # ============================================================
    # FORMATAÇÃO DOS KPIs
    # ============================================================
    
    geracao_esperada_elera = (formatar_numero_brasileiro(kpis_ativos_elera["Geração Esperada (GWh)"],casas_decimais=2))
    
    curtailment_elera = (formatar_numero_brasileiro(kpis_ativos_elera["Curtailment (GWh)"],casas_decimais=2))
    
    corte_medio_elera = (formatar_numero_brasileiro(kpis_ativos_elera["Corte Médio (%)"],casas_decimais=2))
    
    usina_mais_cortada = (kpis_ativos_elera["Usina Mais Cortada"])
    
    fonte_usina_mais_cortada = (kpis_ativos_elera["Fonte da Usina Mais Cortada"])
    
    corte_usina_mais_cortada = (formatar_numero_brasileiro(kpis_ativos_elera["Corte da Usina Mais Cortada (%)"],casas_decimais=2))
    
    curtailment_usina_mais_cortada = (formatar_numero_brasileiro(kpis_ativos_elera["Curtailment da Usina Mais Cortada (GWh)"],casas_decimais=2))

    # ============================================================
    # CARDS DOS KPIs
    # ============================================================
    
    html_kpis_ativos_elera = (
        '<div class="kpis-ativos-elera">'
    
        # Geração esperada
        '<div class="kpi-elera-card">'
        '<div class="kpi-elera-icone kpi-elera-icone-geracao">'
        '<span class="kpi-elera-simbolo" aria-hidden="true">'
        '&#9889;&#65038;'
        '</span>'
        '</div>'
        '<div class="kpi-elera-conteudo">'
        '<div class="kpi-elera-titulo">'
        'Geração esperada'
        '</div>'
        '<div class="kpi-elera-valor">'
        f'{geracao_esperada_elera} GWh'
        '</div>'
        '<div class="kpi-elera-detalhe">'
        'Produção potencial dos sete ativos'
        '</div>'
        '</div>'
        '</div>'
    
        # Curtailment
        '<div class="kpi-elera-card">'
        '<div class="kpi-elera-icone kpi-elera-icone-curtailment">'
        '<span class="kpi-elera-simbolo" aria-hidden="true">'
        '&#9888;'
        '</span>'
        '</div>'
        '<div class="kpi-elera-conteudo">'
        '<div class="kpi-elera-titulo">'
        'Curtailment'
        '</div>'
        '<div class="kpi-elera-valor">'
        f'{curtailment_elera} GWh'
        '</div>'
        '<div class="kpi-elera-detalhe">'
        'Energia restringida no período'
        '</div>'
        '</div>'
        '</div>'
    
        # Corte médio
        '<div class="kpi-elera-card">'
        '<div class="kpi-elera-icone kpi-elera-icone-corte">'
        '<span class="kpi-elera-simbolo" aria-hidden="true">'
        '%'
        '</span>'
        '</div>'
        '<div class="kpi-elera-conteudo">'
        '<div class="kpi-elera-titulo">'
        'Corte médio'
        '</div>'
        '<div class="kpi-elera-valor">'
        f'{corte_medio_elera}%'
        '</div>'
        '<div class="kpi-elera-detalhe">'
        'Curtailment sobre a geração esperada'
        '</div>'
        '</div>'
        '</div>'
    
        # Usina mais cortada
        '<div class="kpi-elera-card">'
        '<div class="kpi-elera-icone kpi-elera-icone-usina">'
        '<span class="kpi-elera-simbolo" aria-hidden="true">'
        '&#9678;'
        '</span>'
        '</div>'
        '<div class="kpi-elera-conteudo">'
        '<div class="kpi-elera-titulo">'
        'Usina mais cortada'
        '</div>'
        '<div class="kpi-elera-valor">'
        f'{usina_mais_cortada}'
        '</div>'
        '<div class="kpi-elera-detalhe">'
        f'{corte_usina_mais_cortada}% de corte'
        f' | {curtailment_usina_mais_cortada} GWh'
        f' | {fonte_usina_mais_cortada}'
        '</div>'
        '</div>'
        '</div>'
    
        '</div>'
    )
    
    st.html(html_kpis_ativos_elera)
    # ============================================================
    # BASES DOS GRÁFICOS DO PORTFÓLIO
    # ============================================================
    
    try:
        base_mensal_curtailment_elera = (preparar_curtailment_mensal_elera_aplicacao(df_curtailment_ativos_elera))
        base_participacao_curtailment_elera = (preparar_participacao_curtailment_elera_aplicacao(df_curtailment_ativos_elera))
        base_mensal_geracao_elera = (preparar_geracao_mensal_elera_aplicacao(df_curtailment_ativos_elera))
        base_participacao_geracao_elera = (preparar_participacao_geracao_elera_aplicacao(df_curtailment_ativos_elera))
    
    except (TypeError,ValueError,KeyError) as erro:
        st.error("Não foi possível preparar os gráficos do portfólio Elera.")
        st.exception(erro)
        return

    # ============================================================
    # PALETAS DOS GRÁFICOS
    # ============================================================
    
    cores_fontes_elera = {
        "Solar": "#FF7538",
        "Eólica": "#318CE7",
    }
    
    cores_tipos_elera = {
        "Energético": "#E57373",
        "Elétrico": "#F5A65B",
        "Confiabilidade": "#A58ACB",
    }
    cor_geracao_esperada_elera = "#034694"
    # ============================================================
    # GRÁFICOS MENSAIS E PARTICIPAÇÃO
    # ============================================================
    
    with st.container(key="graficos_portfolio_elera"):
        (
            coluna_mensal_elera,
            coluna_participacao_elera,
        ) = st.columns(
            [
                1.75,
                1,
            ],
            gap="medium",
            vertical_alignment="top",
        )
    
        with coluna_mensal_elera:
            with st.container(
                border=True,
                key="card_mensal_elera",
            ):
                # =================================================
                # CABEÇALHO E SELETOR
                # =================================================
    
                (coluna_titulo_mensal,coluna_seletor_mensal,coluna_download_portfolio) = st.columns([2.7,2.1,0.35],vertical_alignment="center")
                
                with coluna_titulo_mensal:
                    st.html(
                        """
                        <div class="titulo-card-grafico">
                            Mensal do portfólio
                        </div>
                        """
                    )
    
                with coluna_seletor_mensal:
                    metrica_elera = st.segmented_control(
                        "Métrica dos gráficos",
                        options=[
                            "Curtailment",
                            "Geração esperada",
                        ],
                        default="Curtailment",
                        key="metrica_portfolio_elera",
                        label_visibility="collapsed",
                        selection_mode="single",
                    )
    
                if metrica_elera is None:
                    metrica_elera = "Curtailment"
    
                # =================================================
                # GRÁFICO DE CURTAILMENT
                # =================================================
    
                if metrica_elera == "Curtailment":
                    ordem_meses_elera = (
                        base_mensal_curtailment_elera[["mes","mes_rotulo"]]
                        .drop_duplicates()
                        .sort_values("mes")["mes_rotulo"]
                        .tolist()
                    )
    
                    ordem_tipos_elera = [
                        "Energético",
                        "Elétrico",
                        "Confiabilidade",
                    ]
    
                    fig_mensal_elera = px.bar(
                        base_mensal_curtailment_elera,
                        x="mes_rotulo",
                        y="curtailment_gwh",
                        color="tipo_rotulo",
                        barmode="stack",
                        category_orders={
                            "mes_rotulo": ordem_meses_elera,
                            "tipo_rotulo": ordem_tipos_elera,
                        },
                        color_discrete_map=(cores_tipos_elera),
                        labels={
                            "mes_rotulo": "Mês",
                            "curtailment_gwh": ("Curtailment (GWh)"),
                            "tipo_rotulo": ("Tipo de curtailment"),
                        },
                        custom_data=["tipo_rotulo","tipo_curtailment"],
                    )
    
                    fig_mensal_elera.update_traces(
                        marker_line_color=("rgba(255,255,255,0.75)"),
                        marker_line_width=0.5,
                        hovertemplate=(
                            "<b>%{customdata[0]}</b>"
                            "<br>Código: %{customdata[1]}"
                            "<br>Mês: %{x}"
                            "<br>Curtailment: %{y:,.2f} GWh"
                            "<extra></extra>"
                        ),
                    )
    
                    titulo_eixo_y = ("Curtailment (GWh)")
                    mostrar_legenda = True
                    base_download_portfolio_elera = (
                        base_mensal_curtailment_elera[
                            [
                                "mes",
                                "mes_rotulo",
                                "tipo_curtailment",
                                "tipo_rotulo",
                                "curtailment_gwh",
                            ]
                        ]
                        .copy()
                        .rename(
                            columns={"mes": "Mês",
                                     "mes_rotulo": "Competência",
                                     "tipo_curtailment": ("Código do curtailment"),
                                     "tipo_rotulo": ("Tipo de curtailment"),
                                     "curtailment_gwh": ("Curtailment (GWh)")
                            }
                        )
                    )
                    
                    nome_planilha_portfolio_elera = ("Curtailment mensal")
                    nome_metrica_arquivo_portfolio = ("curtailment")
    
                # =================================================
                # GRÁFICO DE GERAÇÃO ESPERADA
                # =================================================
    
                else:
                    ordem_meses_elera = (
                        base_mensal_geracao_elera[["mes","mes_rotulo"]]
                        .drop_duplicates()
                        .sort_values("mes")["mes_rotulo"]
                        .tolist()
                    )
    
                    fig_mensal_elera = px.bar(
                        base_mensal_geracao_elera,
                        x="mes_rotulo",
                        y="geracao_esperada_gwh",
                        category_orders={
                            "mes_rotulo": ordem_meses_elera,
                        },
                        labels={
                            "mes_rotulo": "Mês",
                            "geracao_esperada_gwh": (
                                "Geração esperada (GWh)"
                            ),
                        },
                    )
    
                    fig_mensal_elera.update_traces(
                        marker_color=cor_geracao_esperada_elera,
                        marker_line_color=(
                            "rgba(255,255,255,0.75)"
                        ),
                        marker_line_width=0.5,
                        hovertemplate=(
                            "<b>Geração esperada</b>"
                            "<br>Mês: %{x}"
                            "<br>Geração esperada: "
                            "%{y:,.2f} GWh"
                            "<extra></extra>"
                        ),
                    )
    
                    titulo_eixo_y = ("Geração esperada (GWh)")
                    mostrar_legenda = False
                    base_download_portfolio_elera = (
                        base_mensal_geracao_elera[["mes","mes_rotulo","geracao_esperada_gwh"]]
                        .copy()
                        .rename(
                            columns={
                                "mes": "Mês",
                                "mes_rotulo": "Competência",
                                "geracao_esperada_gwh": ("Geração esperada (GWh)")
                            }
                        )
                    )
                    
                    nome_planilha_portfolio_elera = ("Geração mensal")
                    nome_metrica_arquivo_portfolio = ("geracao_esperada")

                # =================================================
                # DOWNLOAD PORTFOLIO
                # =================================================
                arquivo_download_portfolio_elera = (
                    gerar_excel_dataframe(
                        df=base_download_portfolio_elera,
                        nome_planilha=(nome_planilha_portfolio_elera)
                    )
                )
                
                periodo_inicial_arquivo = (
                    f"{periodo_processado['ano_inicial']}-"
                    f"{periodo_processado['mes_inicial']:02d}"
                )
                
                periodo_final_arquivo = (
                    f"{periodo_processado['ano_final']}-"
                    f"{periodo_processado['mes_final']:02d}"
                )
                
                nome_arquivo_portfolio_elera = (
                    "SINmulator_"
                    "portfolio_elera_"
                    f"{nome_metrica_arquivo_portfolio}_"
                    f"{periodo_inicial_arquivo}_"
                    f"{periodo_final_arquivo}"
                    ".xlsx"
                )
                with coluna_download_portfolio:
                    with st.container(key="download_portfolio_elera"):
                        st.download_button(
                            label="Baixar",
                            data=arquivo_download_portfolio_elera,
                            file_name=(nome_arquivo_portfolio_elera),
                            mime=("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                            help=("Baixar os dados exibidos no gráfico mensal do portfólio"),
                            key=(f"botao_download_portfolio_elera_{metrica_elera}")
                        )
                                
                # =================================================
                # FORMATAÇÃO COMPARTILHADA
                # =================================================
    
                fig_mensal_elera.update_layout(
                    height=345,
                    margin={
                        "l": 10,
                        "r": 10,
                        "t": (
                            55
                            if mostrar_legenda
                            else 25
                        ),
                        "b": 15,
                    },
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    font={
                        "family": (
                            "Segoe UI, Arial, sans-serif"
                        ),
                        "color": "#334155",
                        "size": 12,
                    },
                    showlegend=mostrar_legenda,
                    legend={
                        "title": {
                            "text": "",
                        },
                        "orientation": "h",
                        "yanchor": "bottom",
                        "y": 1.03,
                        "xanchor": "center",
                        "x": 0.5,
                        "font": {
                            "size": 12,
                            "color": "#334155",
                        },
                    },
                    hoverlabel={
                        "bgcolor": "#FFFFFF",
                        "bordercolor": "#D9E2EC",
                        "font": {
                            "color": "#102D57",
                            "size": 12,
                        },
                    },
                    bargap=0.25,
                )
    
                fig_mensal_elera.update_xaxes(
                    title=None,
                    showgrid=False,
                    showline=False,
                    tickfont={
                        "size": 11,
                        "color": "#64748B",
                    },
                    fixedrange=True,
                )
    
                fig_mensal_elera.update_yaxes(
                    title=titulo_eixo_y,
                    gridcolor=(
                        "rgba(148, 163, 184, 0.20)"
                    ),
                    zeroline=False,
                    showline=False,
                    tickfont={
                        "size": 10,
                        "color": "#64748B",
                    },
                    title_font={
                        "size": 11,
                        "color": "#475569",
                    },
                    tickformat=",.0f",
                    fixedrange=True,
                )
    
                st.plotly_chart(
                    fig_mensal_elera,
                    width="stretch",
                    height=345,
                    config={
                        "displayModeBar": False,
                        "responsive": True,
                    },
                    key=(
                        "grafico_mensal_elera_"
                        f"{metrica_elera}"
                    ),
                )
            
        with coluna_participacao_elera:
            with st.container(border=True,key="card_participacao_elera"):
                if metrica_elera == "Curtailment":
                    titulo_participacao_elera = ("Participação no curtailment por ativo")
                    base_participacao_elera = (base_participacao_curtailment_elera.copy())
                    coluna_valor_participacao = ("curtailment_gwh")
                    rotulo_valor_participacao = ("Curtailment")
    
                else:
                    titulo_participacao_elera = ("Participação na geração por ativo")
                    base_participacao_elera = (base_participacao_geracao_elera.copy())
                    coluna_valor_participacao = ("geracao_esperada_gwh")
                    rotulo_valor_participacao = ("Geração esperada")
    
                st.html(
                    ('<div class="titulo-card-grafico">'
                     f'{titulo_participacao_elera}'
                     '</div>')
                )
    
                ordem_ativos_participacao = (base_participacao_elera["ativo_elera"].tolist())
    
                fig_participacao_elera = px.bar(
                    base_participacao_elera,
                    x="participacao_pct",
                    y="ativo_elera",
                    color="fonte_elera",
                    orientation="h",
                    category_orders={"ativo_elera": (ordem_ativos_participacao),"fonte_elera": ["Solar","Eólica",]},
                    color_discrete_map=(cores_fontes_elera),
                    labels={"participacao_pct": ("Participação (%)"),"ativo_elera": "","fonte_elera": "Fonte"},
                    custom_data=["fonte_elera",coluna_valor_participacao],
                    text="participacao_pct"
                )
    
                fig_participacao_elera.update_traces(
                    texttemplate="%{x:.1f}%",
                    textposition="outside",
                    cliponaxis=False,
                    marker_line_color="#FFFFFF",
                    marker_line_width=0.5,
                    hovertemplate=(
                        "<b>%{y}</b>"
                        "<br>Fonte: %{customdata[0]}"
                        "<br>Participação: %{x:.2f}%"
                        f"<br>{rotulo_valor_participacao}: "
                        "%{customdata[1]:,.2f} GWh"
                        "<extra></extra>")
                )

                maior_participacao = (base_participacao_elera["participacao_pct"].max())

                limite_eixo_participacao = max(maior_participacao * 1.18,10.0)
    
                fig_participacao_elera.update_layout(
                    height=345,
                    margin={
                        "l": 5,
                        "r": 45,
                        "t": 50,
                        "b": 15,
                    },
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    font={"family": ("Segoe UI, Arial, sans-serif"),"color": "#334155","size": 12,},
                    legend={
                        "title": {"text": ""},
                        "orientation": "h",
                        "yanchor": "bottom",
                        "y": 1.03,
                        "xanchor": "center",
                        "x": 0.5,
                        "font": {"size": 11,"color": "#334155",}},
                    hoverlabel={"bgcolor": "#FFFFFF","bordercolor": "#D9E2EC","font": {"color": "#102D57","size": 12}},
                    bargap=0.28,
                )
    
                fig_participacao_elera.update_xaxes(
                    title="Participação (%)",
                    range=[0,limite_eixo_participacao],
                    ticksuffix="%",
                    gridcolor=("rgba(148, 163, 184, 0.20)"),
                    zeroline=False,
                    showline=False,
                    tickfont={"size": 10,"color": "#64748B"},
                    title_font={"size": 11,"color": "#475569"},
                    fixedrange=True,
                )
    
                fig_participacao_elera.update_yaxes(
                    title=None,
                    autorange="reversed",
                    showgrid=False,
                    showline=False,
                    tickfont={"size": 11,"color": "#334155"},
                    fixedrange=True,
                )
    
                st.plotly_chart(
                    fig_participacao_elera,
                    width="stretch",
                    height=345,
                    config={"displayModeBar": False,"responsive": True},
                    key=(f"grafico_participacao_elera_{metrica_elera}"),
                )

    # ============================================================
    # ANÁLISE INDIVIDUAL POR ATIVO
    # ============================================================
    
    st.html(
        """
        <div class="titulo-secao-elera">
            Análise por ativo
        </div>
        """
    )
    
    rotulos_ativos_elera = {
        "Janaúba": "☀ Janaúba",
        "Alex": "☀ Alex",
        "Alto Sertão": "≈ Alto Sertão",
        "Renascença": "≈ Renascença",
        "Pontal": "≈ Pontal",
        "Seridó": "≈ Seridó",
        "Faísa": "≈ Faísa",
    }
    
    ativos_disponiveis, _ = obter_opcoes_ativos_elera(
        df_curtailment_ativos_elera
    )
    # O Streamlit pode manter a escolha anterior quando as opções mudam.
    if st.session_state.get("ativo_individual_elera") not in ativos_disponiveis:
        st.session_state.pop("ativo_individual_elera", None)
    with st.container(key="seletor_ativo_elera"):
        ativo_selecionado_elera = st.pills(
            "Selecione o ativo",
            options=ativos_disponiveis,
            default=ativos_disponiveis[0],
            selection_mode="single",
            required=True,
            format_func=lambda ativo: (
                rotulos_ativos_elera.get(
                    ativo,
                    ativo,
                )
            ),
            key="ativo_individual_elera",
            label_visibility="collapsed",
            width="stretch",
            wrap=True,
        )
    try:
        analise_ativo_elera = (
            preparar_analise_individual_elera_aplicacao(
                df_curtailment=(
                    df_curtailment_ativos_elera
                ),
                ativo_selecionado=(
                    ativo_selecionado_elera
                ),
            )
        )
    
    except (
        TypeError,
        ValueError,
        KeyError,
    ) as erro:
        st.error(
            "Não foi possível preparar a análise "
            "individual do ativo selecionado."
        )
    
        st.exception(
            erro
        )
    
        return
    curtailment_ativo_formatado = (formatar_numero_brasileiro(analise_ativo_elera["curtailment_gwh"],casas_decimais=2))
    
    corte_ativo = analise_ativo_elera["corte_pct"]
    
    if corte_ativo is not None:
        corte_ativo_formatado = (
            formatar_numero_brasileiro(
                corte_ativo,
                casas_decimais=2,
            )
        )
    
    else:
        corte_ativo_formatado = "—"
    
    mes_critico_ativo = analise_ativo_elera["mes_critico"]
    
    corte_mes_critico = analise_ativo_elera["corte_mes_critico_pct"]
    
    if corte_mes_critico is not None:
        corte_mes_critico_formatado = (formatar_numero_brasileiro(corte_mes_critico,casas_decimais=2))
    
    else:
        corte_mes_critico_formatado = "—"
    
    composicao_cortes_ativo = (analise_ativo_elera["composicao_cortes"].set_index("tipo_curtailment"))
    
    dados_composicao_ativo = {}
    
    for codigo in ["ENE","REL","CNF"]:
        if codigo in composicao_cortes_ativo.index:
            linha_tipo = composicao_cortes_ativo.loc[codigo]
    
            dados_composicao_ativo[codigo] = {"pct": float(linha_tipo["composicao_pct"]),"gwh": float(linha_tipo["curtailment_gwh"])}
    
        else:
            dados_composicao_ativo[codigo] = {"pct": 0.0,"gwh": 0.0}
   
    ene_gwh_formatado = formatar_numero_brasileiro(
        dados_composicao_ativo["ENE"]["gwh"],
        casas_decimais=2,
    )
    
    rel_gwh_formatado = formatar_numero_brasileiro(
        dados_composicao_ativo["REL"]["gwh"],
        casas_decimais=2,
    )
    
    cnf_gwh_formatado = formatar_numero_brasileiro(
        dados_composicao_ativo["CNF"]["gwh"],
        casas_decimais=2,
    )
    
    ene_pct = dados_composicao_ativo["ENE"]["pct"]
    rel_pct = dados_composicao_ativo["REL"]["pct"]
    cnf_pct = dados_composicao_ativo["CNF"]["pct"]

    with st.container(key="analise_individual_elera"):
        (coluna_grafico_ativo,coluna_resumo_ativo) = st.columns([1.55,1],gap="medium",vertical_alignment="top")
        
        with coluna_grafico_ativo:
            with st.container(border=True,key="card_grafico_ativo_elera"):
                (coluna_titulo_grafico_ativo,
                    coluna_visao_grafico_ativo,
                    coluna_metrica_grafico_ativo,
                    coluna_download_ativo) = st.columns([1.20,1.85,2.1,0.35],vertical_alignment="center")
            
                with coluna_titulo_grafico_ativo:
                    st.html(
                        """
                        <div class="titulo-card-grafico">
                            Análise do ativo
                        </div>
                        """
                    )
            
                with coluna_visao_grafico_ativo:
                    visao_individual_elera = (
                            st.segmented_control("Visão do ativo",options=["Volume Mensal","Perfil horário"],
                                default="Volume Mensal",
                                key="visao_individual_elera",
                                label_visibility="collapsed",
                                selection_mode="single",
                            )
                        )
            
                with coluna_metrica_grafico_ativo:
                    metrica_individual_elera = (
                        st.segmented_control("Métrica do ativo",options=["Curtailment","Geração esperada"],
                                default="Curtailment",
                                key="metrica_individual_elera",
                                label_visibility="collapsed",
                                selection_mode="single",
                            )
                        )
            
                if visao_individual_elera is None:
                    visao_individual_elera = "Volume Mensal"
            
                if metrica_individual_elera is None:
                    metrica_individual_elera = "Curtailment"

                
                
                # ============================================================
                # GRÁFICO DE CURTAILMENT
                # ============================================================
                
                if (visao_individual_elera == "Volume Mensal" and metrica_individual_elera == "Curtailment"):
                    base_grafico_ativo = (analise_ativo_elera["base_mensal_tipo"].copy())
        
                    ordem_eixo_x = (
                        base_grafico_ativo[["mes","mes_rotulo"]]
                        .drop_duplicates()
                        .sort_values("mes")["mes_rotulo"]
                        .tolist()
                    )
        
                    fig_ativo_elera = px.bar(
                        base_grafico_ativo,
                        x="mes_rotulo",
                        y="curtailment_gwh",
                        color="tipo_rotulo",
                        barmode="stack",
                        category_orders={
                            "mes_rotulo": ordem_eixo_x,
                            "tipo_rotulo": [
                                "Energético",
                                "Elétrico",
                                "Confiabilidade",
                            ],
                        },
                        color_discrete_map=(
                            cores_tipos_elera
                        ),
                        labels={
                            "mes_rotulo": "Mês",
                            "curtailment_gwh": (
                                "Curtailment (GWh)"
                            ),
                            "tipo_rotulo": "Tipo",
                        },
                        custom_data=[
                            "tipo_curtailment",
                            "tipo_rotulo",
                        ],
                    )
        
                    fig_ativo_elera.update_traces(
                        marker_line_color="#FFFFFF",
                        marker_line_width=0.5,
                        hovertemplate=(
                            "<b>%{customdata[1]}</b>"
                            "<br>Código: %{customdata[0]}"
                            "<br>Mês: %{x}"
                            "<br>Curtailment: "
                            "%{y:,.2f} GWh"
                            "<extra></extra>"
                        ),
                    )
        
                    titulo_eixo_ativo = ("Curtailment (GWh)")
                    mostrar_legenda_ativo = True

                    base_download_ativo_elera = (
                        analise_ativo_elera["base_mensal_tipo"][["mes","mes_rotulo","tipo_curtailment","tipo_rotulo","curtailment_gwh"]]
                        .copy()
                        .rename(
                            columns={
                                "mes": "Mês",
                                "mes_rotulo": "Competência",
                                "tipo_curtailment": ("Código do curtailment"),
                                "tipo_rotulo": ("Tipo de curtailment"),
                                "curtailment_gwh": ("Curtailment (GWh)")
                            }
                        )
                    )
                    
                    nome_planilha_ativo_elera = ("Curtailment mensal")
                    
                    nome_visao_arquivo_ativo = "mensal"
                    nome_metrica_arquivo_ativo = "curtailment"
                
                # ============================================================
                # GRÁFICO DE GERAÇÃO ESPERADA
                # ============================================================
                elif (visao_individual_elera == "Volume Mensal" and metrica_individual_elera== "Geração esperada"):
                    base_grafico_ativo = (analise_ativo_elera["base_mensal_resumo"].copy())
        
                    ordem_eixo_x = (
                        base_grafico_ativo[["mes","mes_rotulo"]]
                        .drop_duplicates()
                        .sort_values("mes")["mes_rotulo"]
                        .tolist()
                    )
        
                    fig_ativo_elera = px.bar(
                        base_grafico_ativo,
                        x="mes_rotulo",
                        y="geracao_esperada_gwh",
                        category_orders={
                            "mes_rotulo": ordem_eixo_x,
                        },
                        labels={
                            "mes_rotulo": "Mês",
                            "geracao_esperada_gwh": (
                                "Geração esperada (GWh)"
                            ),
                        },
                    )
        
                    fig_ativo_elera.update_traces(
                        marker_color=(
                            cor_geracao_esperada_elera
                        ),
                        marker_line_color="#FFFFFF",
                        marker_line_width=0.5,
                        hovertemplate=(
                            "<b>Geração esperada</b>"
                            "<br>Mês: %{x}"
                            "<br>Geração esperada: "
                            "%{y:,.2f} GWh"
                            "<extra></extra>"
                        ),
                    )
        
                    titulo_eixo_ativo = (
                        "Geração esperada (GWh)"
                    )
        
                    mostrar_legenda_ativo = False
                    base_download_ativo_elera = (
                        analise_ativo_elera["base_mensal_resumo"][["mes","mes_rotulo","geracao_esperada_gwh"]]
                        .copy()
                        .rename(columns={"mes": "Mês","mes_rotulo": "Competência","geracao_esperada_gwh": ("Geração esperada (GWh)")})
                    )
                    
                    nome_planilha_ativo_elera = ("Geração mensal")
                    
                    nome_visao_arquivo_ativo = "mensal"
                    nome_metrica_arquivo_ativo = "geracao_esperada"

                # ============================================================
                # PERFIL HORÁRIO COM CURTAILMENT
                # ============================================================
                elif (visao_individual_elera== "Perfil horário" and metrica_individual_elera == "Curtailment"):
                    base_grafico_ativo = (analise_ativo_elera["perfil_horario_tipo"].copy())
        
                    ordem_eixo_x = [f"{hora:02d}:00" for hora in range(24)]
        
                    fig_ativo_elera = px.bar(
                        base_grafico_ativo,
                        x="hora_rotulo",
                        y="curtailment_mw",
                        color="tipo_rotulo",
                        barmode="stack",
                        category_orders={
                            "hora_rotulo": ordem_eixo_x,
                            "tipo_rotulo": [
                                "Energético",
                                "Elétrico",
                                "Confiabilidade",
                            ],
                        },
                        color_discrete_map=(
                            cores_tipos_elera
                        ),
                        labels={
                            "hora_rotulo": "Hora",
                            "curtailment_mw": (
                                "Curtailment médio (MW)"
                            ),
                            "tipo_rotulo": "Tipo",
                        },
                        custom_data=[
                            "tipo_curtailment",
                            "tipo_rotulo",
                        ],
                    )
        
                    fig_ativo_elera.update_traces(
                        marker_line_color="#FFFFFF",
                        marker_line_width=0.4,
                        hovertemplate=(
                            "<b>%{customdata[1]}</b>"
                            "<br>Código: %{customdata[0]}"
                            "<br>Hora: %{x}"
                            "<br>Curtailment médio: "
                            "%{y:,.2f} MW"
                            "<extra></extra>"
                        ),
                    )
        
                    titulo_eixo_ativo = ("Curtailment médio (MW)")
        
                    mostrar_legenda_ativo = True
                    base_download_ativo_elera = (
                        analise_ativo_elera["perfil_horario_tipo"][["hora","hora_rotulo","tipo_curtailment","tipo_rotulo","curtailment_mw"]]
                        .copy()
                        .rename(
                            columns={
                                "hora": "Hora numérica",
                                "hora_rotulo": "Hora",
                                "tipo_curtailment": ("Código do curtailment"),
                                "tipo_rotulo": ("Tipo de curtailment"),
                                "curtailment_mw": ("Curtailment médio (MW)"),
                            }
                        )
                    )
                    
                    nome_planilha_ativo_elera = ("Curtailment horário")
                    
                    nome_visao_arquivo_ativo = "perfil_horario"
                    nome_metrica_arquivo_ativo = "curtailment"

                # ============================================================
                # PERFIL HORÁRIO COM GERAÇÃO ESPERADA
                # ============================================================
                else:
                    base_grafico_ativo = (analise_ativo_elera["perfil_horario_resumo"].copy())
        
                    ordem_eixo_x = [f"{hora:02d}:00" for hora in range(24)]
        
                    fig_ativo_elera = px.bar(
                        base_grafico_ativo,
                        x="hora_rotulo",
                        y="geracao_esperada_mw",
                        category_orders={
                            "hora_rotulo": ordem_eixo_x,
                        },
                        labels={
                            "hora_rotulo": "Hora",
                            "geracao_esperada_mw": (
                                "Geração esperada média (MW)"
                            ),
                        },
                    )
        
                    fig_ativo_elera.update_traces(
                        marker_color=(
                            cor_geracao_esperada_elera
                        ),
                        marker_line_color="#FFFFFF",
                        marker_line_width=0.4,
                        hovertemplate=(
                            "<b>Geração esperada</b>"
                            "<br>Hora: %{x}"
                            "<br>Potência média: "
                            "%{y:,.2f} MW"
                            "<extra></extra>"
                        ),
                    )
                    titulo_eixo_ativo = ("Geração esperada média (MW)")
        
                    mostrar_legenda_ativo = False
                    base_download_ativo_elera = (
                        analise_ativo_elera["perfil_horario_resumo"][["hora","hora_rotulo","geracao_esperada_mw"]]
                        .copy()
                        .rename(
                            columns={"hora": "Hora numérica","hora_rotulo": "Hora","geracao_esperada_mw": ("Geração esperada média (MW)")}
                        )
                    )
                    
                    nome_planilha_ativo_elera = ("Geração horária")
                    
                    nome_visao_arquivo_ativo = "perfil_horario"
                    nome_metrica_arquivo_ativo = "geracao_esperada"

                # ============================================================
                # DOWNLOAD DO GRÁFICO INDIVIDUAL
                # ============================================================
                
                base_download_ativo_elera.insert(0,"Ativo",analise_ativo_elera["ativo"])
                
                base_download_ativo_elera.insert(1,"Fonte",analise_ativo_elera["fonte"])
                
                base_download_ativo_elera.insert(2,"Estado",analise_ativo_elera["estado"])
                
                arquivo_download_ativo_elera = (gerar_excel_dataframe(df=base_download_ativo_elera,nome_planilha=(nome_planilha_ativo_elera)))
                nome_ativo_arquivo = (ativo_selecionado_elera.strip().lower()
                    .replace(" ","_")
                    .replace("ã","a")
                    .replace("á","a")
                    .replace("â","a")
                    .replace("é","e")
                    .replace("ê","e")
                    .replace("í","i")
                    .replace("ó","o")
                    .replace("ô","o")
                    .replace("ú","u")
                    .replace("ç","c")
                )
                periodo_inicial_arquivo = (f"{periodo_processado['ano_inicial']}-{periodo_processado['mes_inicial']:02d}")
                periodo_final_arquivo = (f"{periodo_processado['ano_final']}-{periodo_processado['mes_final']:02d}")
                nome_arquivo_ativo_elera = (
                    "SINmulator_ativo_elera_"
                    f"{nome_ativo_arquivo}_"
                    f"{nome_visao_arquivo_ativo}_"
                    f"{nome_metrica_arquivo_ativo}_"
                    f"{periodo_inicial_arquivo}_"
                    f"{periodo_final_arquivo}"
                    ".xlsx"
                )

                with coluna_download_ativo:
                    with st.container(
                        key="download_ativo_elera",
                    ):
                        st.download_button(
                            label="Baixar",
                            data=arquivo_download_ativo_elera,
                            file_name=(nome_arquivo_ativo_elera),
                            mime=("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                            help=("Baixar os dados exibidos no gráfico do ativo selecionado"),
                            key=("botao_download_ativo_elera_"
                                f"{ativo_selecionado_elera}_"
                                f"{visao_individual_elera}_"
                                f"{metrica_individual_elera}"
                            ),
                        )
                # ============================================================
                # FORMATAÇÃO COMPARTILHADA
                # ============================================================
                
                fig_ativo_elera.update_layout(
                    height=350,
                    margin={
                        "l": 10,
                        "r": 10,
                        "t": (
                            50
                            if mostrar_legenda_ativo
                            else 20
                        ),
                        "b": 15,
                    },
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    font={
                        "family": (
                            "Segoe UI, Arial, sans-serif"
                        ),
                        "color": "#334155",
                        "size": 12,
                    },
                    showlegend=mostrar_legenda_ativo,
                    legend={
                        "title": {
                            "text": "",
                        },
                        "orientation": "h",
                        "yanchor": "bottom",
                        "y": 1.03,
                        "xanchor": "center",
                        "x": 0.5,
                        "font": {
                            "size": 12,
                            "color": "#334155",
                        },
                    },
                    hoverlabel={
                        "bgcolor": "#FFFFFF",
                        "bordercolor": "#D9E2EC",
                        "font": {
                            "color": "#102D57",
                            "size": 12,
                        },
                    },
                    bargap=0.25,
                )
                
                if (visao_individual_elera == "Perfil horário"):
                    fig_ativo_elera.update_xaxes(
                        title="Hora do dia",
                        categoryorder="array",
                        categoryarray=ordem_eixo_x,
                        tickmode="array",
                        tickvals=[
                            f"{hora:02d}:00" for hora in range(0,24,2,)],
                        showgrid=False,
                        showline=False,
                        tickfont={"size": 10,"color": "#64748B"},
                        fixedrange=True,
                    )
        
                else:
                    fig_ativo_elera.update_xaxes(
                        title=None,
                        categoryorder="array",
                        categoryarray=ordem_eixo_x,
                        showgrid=False,
                        showline=False,
                        tickfont={"size": 11,"color": "#64748B"},
                        fixedrange=True,
                    )
                
                fig_ativo_elera.update_yaxes(
                    title=titulo_eixo_ativo,
                    gridcolor=(
                        "rgba(148, 163, 184, 0.20)"
                    ),
                    zeroline=False,
                    showline=False,
                    tickfont={
                        "size": 10,
                        "color": "#64748B",
                    },
                    title_font={
                        "size": 11,
                        "color": "#475569",
                    },
                    tickformat=",.0f",
                    fixedrange=True,
                )
                
                st.plotly_chart(
                    fig_ativo_elera,
                    width="stretch",
                    height=350,
                    config={
                        "displayModeBar": False,
                        "responsive": True,
                    },
                    key=(
                        "grafico_individual_elera_"
                        f"{ativo_selecionado_elera}_"
                        f"{visao_individual_elera}_"
                        f"{metrica_individual_elera}"
                    ),
                )

        with coluna_resumo_ativo:
            with st.container(border=True,key="card_resumo_ativo_elera"):
                fonte_ativo_resumo = (analise_ativo_elera["fonte"])
        
                if fonte_ativo_resumo == "Solar":
                    simbolo_fonte_ativo = "☀"
                    classe_fonte_ativo = "solar"
        
                else:
                    simbolo_fonte_ativo = "≋"
                    classe_fonte_ativo = "eolica"
                    
                html_resumo_ativo = (
                    '<div class="resumo-ativo-elera">'
                
                    # ========================================================
                    # CABEÇALHO COM ATIVO, FONTE E ESTADO
                    # ========================================================
                
                    '<div class="resumo-ativo-cabecalho-compacto">'
                
                    '<div class="resumo-ativo-identificacao">'
                
                    '<strong class="resumo-ativo-nome-compacto">'
                    f'{analise_ativo_elera["ativo"]}'
                    '</strong>'
                
                    '</div>'
                
                    '<div class="resumo-ativo-selos">'
                
                    '<span class="resumo-ativo-selo '
                    f'resumo-ativo-selo-{classe_fonte_ativo}">'
                    '<span class="resumo-ativo-selo-icone">'
                    f'{simbolo_fonte_ativo}'
                    '</span>'
                    f'{analise_ativo_elera["fonte"]}'
                    '</span>'
                
                    '<span class="resumo-ativo-selo '
                    'resumo-ativo-selo-local">'
                    '<span class="resumo-ativo-selo-icone">'
                    '⌖'
                    '</span>'
                    f'{analise_ativo_elera["estado"]}'
                    '</span>'
                
                    '</div>'
                
                    '</div>'
                
                    # ========================================================
                    # KPIs
                    # ========================================================
                
                    '<div class="resumo-ativo-kpis">'
                
                    '<div class="resumo-ativo-kpi">'
                    '<span>Curtailment</span>'
                    '<strong>'
                    f'{curtailment_ativo_formatado} GWh'
                    '</strong>'
                    '</div>'
                
                    '<div class="resumo-ativo-kpi">'
                    '<span>Corte</span>'
                    '<strong>'
                    f'{corte_ativo_formatado}%'
                    '</strong>'
                    '</div>'
                
                    '<div class="resumo-ativo-kpi">'
                    '<span>Mês crítico</span>'
                    '<strong>'
                    f'{mes_critico_ativo}'
                    '</strong>'
                    '<small>'
                    f'{corte_mes_critico_formatado}% de corte'
                    '</small>'
                    '</div>'
                
                    '</div>'
                
                    '</div>'
                )
    
                st.html(html_resumo_ativo)
                st.html(
                    '<div class="titulo-card-grafico">'
                    'Composição dos cortes no período'
                    '</div>'
                )
                ordem_tipos_composicao = ["ENE", "REL", "CNF"]
                cores_composicao_cortes = {
                    codigo: cores_tipos_elera[rotulo]
                    for rotulo, codigo in TIPOS_CURTAILMENT.items()
                    if codigo in ordem_tipos_composicao
                }
                base_composicao_grafico = analise_ativo_elera["composicao_cortes"]
                base_composicao_grafico = (
                    base_composicao_grafico.loc[
                        base_composicao_grafico["curtailment_gwh"] > 0,
                        ["tipo_curtailment", "tipo_rotulo", "curtailment_gwh", "composicao_pct"],
                    ]
                    .set_index("tipo_curtailment")
                    .reindex(ordem_tipos_composicao)
                    .dropna(subset=["curtailment_gwh"])
                    .reset_index()
                )

                if base_composicao_grafico.empty:
                    st.info("Não há valores de curtailment no período selecionado.")
                else:
                    altura_composicao_ativo = 209
                    tipos = base_composicao_grafico["tipo_curtailment"]
                    participacoes = base_composicao_grafico["composicao_pct"]
                    fig_composicao_ativo = px.pie(
                        base_composicao_grafico,
                        names="tipo_curtailment",
                        values="curtailment_gwh",
                        hole=0.62,
                        color="tipo_curtailment",
                        color_discrete_map=cores_composicao_cortes,
                        category_orders={"tipo_curtailment": ordem_tipos_composicao},
                        custom_data=["tipo_rotulo"],
                    )
                    fig_composicao_ativo.update_traces(
                        sort=False,
                        direction="clockwise",
                        rotation=0,
                        domain={"x": [0.05, 0.95], "y": [0.08, 0.92]},
                        marker={"line": {"color": "#FFFFFF", "width": 0.5}},
                        text=[
                            f"{pct:.1f}%" if pct >= 5 else f"{tipo}<br>{pct:.1f}%"
                            for tipo, pct in zip(tipos, participacoes)
                        ],
                        textinfo="text",
                        textposition=["inside" if pct >= 5 else "outside" for pct in participacoes],
                        insidetextorientation="horizontal",
                        insidetextfont={"size": 12, "color": "#FFFFFF"},
                        outsidetextfont={"size": 11, "color": "#334155"},
                        hovertemplate=(
                            "<b>%{label} | %{customdata[0]}</b>"
                            "<br>Curtailment: %{value:,.2f} GWh"
                            "<br>Participação: %{percent:.1%}"
                            "<extra></extra>"
                        ),
                        automargin=True,
                    )
                    total_formatado = formatar_numero_brasileiro(
                        base_composicao_grafico["curtailment_gwh"].sum()
                    )
                    fig_composicao_ativo.update_layout(
                        height=altura_composicao_ativo,
                        margin={"l": 40, "r": 12, "t": 15, "b": 15},
                        uniformtext={"minsize": 9, "mode": "show"},
                        paper_bgcolor="rgba(0,0,0,0)",
                        plot_bgcolor="rgba(0,0,0,0)",
                        font={"family": "Segoe UI, Arial, sans-serif", "color": "#334155", "size": 12},
                        legend={
                            "title": {"text": ""},
                            "orientation": "v",
                            "yanchor": "middle",
                            "y": 0.5,
                            "xanchor": "left",
                            "x": 1.02,
                            "font": {"size": 13, "color": "#334155"},
                            "itemsizing": "constant",
                            "traceorder": "normal",
                        },
                        hoverlabel={
                            "bgcolor": "#FFFFFF",
                            "bordercolor": "#D9E2EC",
                            "font": {"color": "#102D57", "size": 12},
                        },
                        annotations=[{
                            "text": f"<b>{total_formatado}</b><br>"
                                    "<span style='font-size:11px'>GWh no período</span>",
                            "x": 0.5,
                            "y": 0.5,
                            "showarrow": False,
                            "align": "center",
                            "font": {"size": 16, "color": "#102D57"},
                        }],
                    )
                    st.plotly_chart(
                        fig_composicao_ativo,
                        width="stretch",
                        height=altura_composicao_ativo,
                        config={"displayModeBar": False, "responsive": True},
                        key=f"grafico_composicao_ativo_elera_{ativo_selecionado_elera}",
                    )
    # ============================================================
    # EXPORTAÇÃO DETALHADA DOS ATIVOS ELERA
    # ============================================================
    
    with st.container(border=True,key="card_exportacao_ativos_elera"):
        (
            coluna_titulo_exportacao_elera,
            coluna_recorte_exportacao_elera,
            coluna_granularidade_exportacao_elera,
            coluna_download_exportacao_elera,
        ) = st.columns([2.7, 1.2, 1.2, 1.8], gap="medium", vertical_alignment="center")
    
        with coluna_titulo_exportacao_elera:
            st.html(
                """
                <div class="cabecalho-exportacao-elera">
                    <div class="titulo-card-grafico">
                        Exportar análise detalhada
                    </div>
    
                    <div class="subtitulo-exportacao-elera">
                        Curtailment por tipo, geração esperada e
                        corte percentual, separados por ativo,
                        fonte e estado. Usa o período aplicado e o recorte
                        escolhido aqui, independentemente da fonte do painel.
                    </div>
                </div>
                """
            )
    
        with coluna_recorte_exportacao_elera:
            recorte_exportacao_elera = st.selectbox(
                "Ativos",
                options=[
                    "Portfólio inteiro", "Somente eólicas", "Somente solares",
                    "Alex", "Janaúba", "Alto Sertão", "Renascença", "Pontal", "Seridó", "Faísa",
                ],
                index=0,
                key="recorte_exportacao_elera",
            )
    
        with coluna_granularidade_exportacao_elera:
            granularidade_exportacao_elera = st.selectbox(
                "Granularidade",
                options=[
                    "Mês e hora",
                    "Dia e hora",
                    "Dia",
                    "Mês",
                    "Ano",
                ],
                index=2,
                key="granularidade_exportacao_elera",
            )
        with coluna_download_exportacao_elera:
            botoes_exportacao_elera = st.container(
                horizontal=True, horizontal_alignment="right", vertical_alignment="center", gap="small",
            )
        with botoes_exportacao_elera:
            preparar_exportacao_elera = st.button("Preparar Excel", key="elera_preparar_excel")
        if not preparar_exportacao_elera:
            return

        fontes_por_recorte = {
            "Portfólio inteiro": ("EOL", "UFV"),
            "Somente eólicas": ("EOL",),
            "Somente solares": ("UFV",),
            **{
                ativo["nome_exibicao"]: ("UFV" if ativo["fonte"] == "Solar" else "EOL",)
                for ativo in ATIVOS_ELERA.values()
            },
        }
        fontes_exportacao = fontes_por_recorte[recorte_exportacao_elera]
        ano_i, mes_i = periodo_processado["ano_inicial"], periodo_processado["mes_inicial"]
        ano_f, mes_f = periodo_processado["ano_final"], periodo_processado["mes_final"]
        inicio, fim = (ano_i, mes_i), (ano_f, mes_f)
        if "UFV" in fontes_exportacao and inicio < INICIO_COBERTURA_UFV:
            st.caption("A base solar do ONS começa em abril/2024. Meses anteriores não são preenchidos com zero.")
            if fim < INICIO_COBERTURA_UFV:
                fontes_exportacao = tuple(fonte for fonte in fontes_exportacao if fonte != "UFV")
        if not fontes_exportacao:
            st.info("Não há registros solares para exportar no período aplicado.")
            return

        fontes_painel = set(periodo_processado["fontes"])
        fontes_adicionais = tuple(fonte for fonte in fontes_exportacao if fonte not in fontes_painel)
        try:
            with coluna_titulo_exportacao_elera, st.spinner("Preparando o Excel dos Ativos Elera..."):
                partes = [df_curtailment_ativos_elera] if fontes_painel.intersection(fontes_exportacao) else []
                if fontes_adicionais:
                    partes.append(carregar_fontes_exportacao_elera(
                        ano_i, mes_i, ano_f, mes_f, fontes_adicionais, snapshot_atual,
                    ))
                base_exportacao = partes[0] if len(partes) == 1 else pd.concat(partes, ignore_index=True)
                base_exportacao_detalhada_elera = preparar_exportacao_detalhada_elera_aplicacao(
                    df_curtailment=base_exportacao,
                    recorte_selecionado=recorte_exportacao_elera,
                    granularidade=granularidade_exportacao_elera,
                )
                arquivo_exportacao_detalhada_elera = gerar_excel_dataframe(
                    df=base_exportacao_detalhada_elera, nome_planilha="Análise detalhada",
                )
        except (FileNotFoundError, OSError, TypeError, ValueError, KeyError) as erro:
            st.warning(f"Não foi possível preparar a exportação: {erro}")
            return

        nomes_recortes_arquivo = {
            "Portfólio inteiro": "portfolio_inteiro",
            "Somente solares": "somente_solares",
            "Somente eólicas": "somente_eolicas",
            "Janaúba": "janauba",
            "Alex": "alex",
            "Alto Sertão": "alto_sertao",
            "Renascença": "renascenca",
            "Pontal": "pontal",
            "Seridó": "serido",
            "Faísa": "faisa",
        }
    
        nomes_granularidades_arquivo = {
            "Mês e hora": "mes_hora",
            "Dia e hora": "dia_hora",
            "Dia": "dia",
            "Mês": "mes",
            "Ano": "ano",
        }
    
        nome_recorte_arquivo = (nomes_recortes_arquivo[recorte_exportacao_elera])
        nome_granularidade_arquivo = (nomes_granularidades_arquivo[granularidade_exportacao_elera])
        periodo_inicial_exportacao = (f"{periodo_processado['ano_inicial']}-{periodo_processado['mes_inicial']:02d}")
        periodo_final_exportacao = (f"{periodo_processado['ano_final']}-{periodo_processado['mes_final']:02d}")
        nome_arquivo_exportacao_elera = (
            "SINmulator_"
            "analise_detalhada_elera_"
            f"{nome_recorte_arquivo}_"
            f"{nome_granularidade_arquivo}_"
            f"{periodo_inicial_exportacao}_"
            f"{periodo_final_exportacao}"
            ".xlsx"
        )
        with botoes_exportacao_elera:
            with st.container(key="download_detalhado_elera", width="content"):
                st.download_button(
                    label="Baixar",
                    data=(arquivo_exportacao_detalhada_elera),
                    file_name=(nome_arquivo_exportacao_elera),
                    mime=("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                    help=("Baixar a análise detalhada dos ativos selecionados"),
                    on_click="ignore",
                    key=("botao_download_detalhado_elera_"
                        f"{nome_recorte_arquivo}_{nome_granularidade_arquivo}"),
                )

def renderizar_pagina_cp45(
    hoje,
    ultimo_ano_completo,
    ultimo_mes_completo,
):
    """
    Renderiza a página CP45.
    """

    # A ausência EVT bloqueia apenas CP45, sem impedir as outras páginas.
    try:
        snapshot_evt = identidade_snapshot_evt()
    except DadosEVTIndisponiveis as erro:
        st.session_state.pop("df_ativos_cenarios_cp45", None)
        st.error(str(erro))
        return
    if st.session_state.get("_snapshot_evt_cp45") != snapshot_evt:
        st.session_state.pop("df_ativos_cenarios_cp45", None)
        st.session_state["_snapshot_evt_cp45"] = snapshot_evt

    # ========================================================
    # FILTROS
    # ========================================================

    try:

        (
            filtros_aplicados,
            status_cp45
        ) = renderizar_filtros_cp45(
            ultimo_ano_completo=(
                ultimo_ano_completo
            ),
            ultimo_mes_completo=(
                ultimo_mes_completo
            ),
        )

    except ValueError as erro:

        st.error(
            str(erro)
        )

        return

    # ========================================================
    # CABEÇALHO
    # ========================================================
    st.html(
        """
        <div class="cabecalho-cp45">
            <h1>CP45</h1>
        </div>
        """
    )

    # ========================================================
    # SALVA FILTROS
    # ========================================================

    if filtros_aplicados is not None:
        # Nunca rotular um resultado antigo com os novos filtros após falha.
        st.session_state.pop("df_ativos_cenarios_cp45", None)

        st.session_state[
            "filtros_cp45"
        ] = filtros_aplicados

        st.session_state[
            "processar_cp45"
        ] = True

    filtros_cp45 = st.session_state.get(
        "filtros_cp45"
    )

    if filtros_cp45 is None:
        return
    if (filtros_cp45["ano_final"], filtros_cp45["mes_final"]) < INICIO_COBERTURA_UFV:
        st.session_state["processar_cp45"] = False
        exibir_cobertura_solar(filtros_cp45, cp45=True)
        return

    # ========================================================
    # PROCESSAMENTO
    # ========================================================

    if st.session_state.get(
        "processar_cp45",
        False,
    ):

        try:

            with status_cp45.container():

                with st.spinner(
                    mensagem_carregamento_dados(filtros_cp45)
                ):

                    # ------------------------------------
                    # BASES
                    # ------------------------------------

                    df_pld, _ = carregar_pld_cp45_aplicacao(estado_dados(PASTA_PLD, "*.csv"))
                    df_pld_aberto = preparar_pld_aberto_cp45_aplicacao(df_pld)
                    df_ativos_cenarios_cp45 = preparar_cp45_mensal(
                        filtros_cp45["ano_inicial"],
                        filtros_cp45["mes_inicial"],
                        filtros_cp45["ano_final"],
                        filtros_cp45["mes_final"],
                        df_pld_aberto,
                    )

                    st.session_state[
                        "df_ativos_cenarios_cp45"
                    ] = (
                        df_ativos_cenarios_cp45
                    )

            st.session_state[
                "processar_cp45"
            ] = False

        except DadosEVTIndisponiveis as erro:
            st.session_state["processar_cp45"] = False
            st.error(str(erro))
            return

        except Exception as erro:

            st.session_state[
                "processar_cp45"
            ] = False

            st.exception(
                erro
            )

            return
    # ========================================================
    # RESULTADOS
    # ========================================================

    df_ativos_cenarios_cp45 = (
        st.session_state.get(
            "df_ativos_cenarios_cp45"
        )
    )
    
    if df_ativos_cenarios_cp45 is None:
        return
    
    col_esq, col_centro, col_dir = st.columns([1, 8, 1])
        
    usinas_disponiveis = sorted(
        df_ativos_cenarios_cp45[
            "ativo"
        ]
        .dropna()
        .unique()
        .tolist()
    )
    if not usinas_disponiveis:
        st.warning(
            "Nenhuma usina encontrada para o período selecionado."
        )
        return

    inicio_cp45 = formatar_competencia(ano=filtros_cp45["ano_inicial"], mes=filtros_cp45["mes_inicial"])
    fim_cp45 = formatar_competencia(ano=filtros_cp45["ano_final"], mes=filtros_cp45["mes_final"])
    quantidade_cp45 = f"{len(df_ativos_cenarios_cp45):,}".replace(",", ".")
    status_cp45.html(
        '<div class="resumo-subsistemas-filtros">'
        '<span class="resumo-subsistemas-indicador">●</span><span>'
        f'Foram processados <strong>{quantidade_cp45} registros horários por ativo</strong> '
        f'no período de <strong>{inicio_cp45}</strong> a <strong>{fim_cp45}</strong> '
        'para a análise de cenários da CP45.</span></div>'
    )
    # ========================================================
    # SELETOR DE ESCOPO
    # ========================================================
    
    with st.container(
        border=True,
        key="seletor_usina_cp45",
    ):
    
        coluna_escopo, coluna_selecao = st.columns(
            [1, 3]
        )
    
        with coluna_escopo:
    
            escopo_cp45 = st.segmented_control(
                "Escopo",
                options=[
                    "Usina",
                    "Fonte",
                ],
                default="Usina",
                key="cp45_escopo",
                selection_mode="single",
            )
    
        with coluna_selecao:
    
            if escopo_cp45 == "Usina":
    
                selecao_cp45 = st.selectbox(
                    "Usina",
                    options=usinas_disponiveis,
                    key="cp45_usina",
                )
    
            else:
    
                selecao_cp45 = st.selectbox(
                    "Fonte",
                    options=[
                        "Solar",
                        "Eólica",
                    ],
                    key="cp45_fonte",
                )
        resumo_selecao_cp45 = st.empty()
    # ========================================================
    # PREPARA ANÁLISE DA USINA
    # ========================================================
    if escopo_cp45 == "Usina":
        analise_cp45 = (
            preparar_analise_cp45_aplicacao(
                df_ativos_cenarios_cp45=(
                    df_ativos_cenarios_cp45
                ),
                ano_inicial=(
                    filtros_cp45["ano_inicial"]
                ),
                mes_inicial=(
                    filtros_cp45["mes_inicial"]
                ),
                ano_final=(
                    filtros_cp45["ano_final"]
                ),
                mes_final=(
                    filtros_cp45["mes_final"]
                ),
                usina_selecionada=(
                    selecao_cp45
                ),
            )
        )
    
    else:
    
        mapa_fontes = {
            "Solar": "UFV",
            "Eólica": "EOL",
        }
    
        analise_cp45 = (
            preparar_analise_fonte_cp45_aplicacao(
                df_ativos_cenarios_cp45=(
                    df_ativos_cenarios_cp45
                ),
                ano_inicial=(
                    filtros_cp45["ano_inicial"]
                ),
                mes_inicial=(
                    filtros_cp45["mes_inicial"]
                ),
                ano_final=(
                    filtros_cp45["ano_final"]
                ),
                mes_final=(
                    filtros_cp45["mes_final"]
                ),
                fonte_selecionada=(
                    mapa_fontes[
                        selecao_cp45
                    ]
                ),
            )
        )

    indicadores = (
        analise_cp45[
            "indicadores"
        ]
    )
    exibir_cobertura_solar(filtros_cp45, cp45=True, fonte_resultado=indicadores["fonte"])

    resumo_cenarios = (
        analise_cp45[
            "resumo_cenarios"
        ]
    )

    resumo_mensal = (
        analise_cp45[
            "resumo_mensal"
        ]
    )

    nomes_cenarios_cp45 = {
        "Atual": "Cenário atual",
        "1A": "EVT vertendo",
        "1B": "EVT vertendo (PLD)",
        "2A": "EVT Parque completo",
        "2B": "EVT Parque completo (PLD)",
        "3A": "EOL + UFV",
        "3B": "EOL + UFV (PLD)",
        "4A": "Por fonte",
        "4B": "Por fonte (PLD)",
    }
    melhor_cenario = nomes_cenarios_cp45.get(
        indicadores[
            "melhor_cenario_codigo"
        ],
        indicadores[
            "melhor_cenario_codigo"
        ],
    )
    geracao_esperada_cp45 = (
        formatar_numero_brasileiro(
            indicadores["geracao_esperada_gwh"],
            casas_decimais=1,
        )
    )
    
    curtailment_atual_cp45 = (
        formatar_numero_brasileiro(
            indicadores["curtailment_atual_gwh"],
            casas_decimais=1,
        )
    )
    
    reducao_potencial_cp45 = (
        formatar_numero_brasileiro(
            indicadores["melhor_reducao_pct"],
            casas_decimais=1,
        )
    )

    if escopo_cp45 == "Usina":

        resumo_selecao_cp45.html(
            (
                '<div class="resumo-subsistemas-filtros">'
                '<span class="resumo-subsistemas-indicador">●</span>'
                '<span>'
                f'Usina <strong>{indicadores["ativo"]}</strong> | '
                f'Fonte <strong>{indicadores["fonte"]}</strong> | '
                f'Subsistema <strong>{indicadores["subsistema"]}</strong>'
                '</span>'
                '</div>'
            )
        )
    
    else:
    
        resumo_selecao_cp45.html(
            (
                '<div class="resumo-subsistemas-filtros">'
                '<span class="resumo-subsistemas-indicador">●</span>'
                '<span>'
                f'Fonte <strong>{indicadores["fonte"]}</strong> | '
                f'{indicadores["quantidade_ativos"]} ativos | '
                f'Subsistemas <strong>{", ".join(indicadores["subsistemas"])}</strong>'
                '</span>'
                '</div>'
            )
        )

    # ========================================================
    # KPIs
    # ========================================================

    html_kpis_cp45 = (
        '<div class="kpis-cp45">'
    
        # Geração esperada
        '<div class="kpi-cp45-card">'
        '<div class="kpi-cp45-icone kpi-cp45-icone-geracao">'
        '<span class="kpi-cp45-simbolo">⚡︎</span>'
        '</div>'
        '<div class="kpi-cp45-conteudo">'
        '<div class="kpi-cp45-titulo">Geração esperada</div>'
        '<div class="kpi-cp45-valor">'
        f'{geracao_esperada_cp45} GWh'
        '</div>'
        '</div>'
        '</div>'
    
        # Curtailment
        '<div class="kpi-cp45-card">'
        '<div class="kpi-cp45-icone kpi-cp45-icone-curtailment">'
        '<span class="kpi-cp45-simbolo">⚠</span>'
        '</div>'
        '<div class="kpi-cp45-conteudo">'
        '<div class="kpi-cp45-titulo">Curtailment atual</div>'
        '<div class="kpi-cp45-valor">'
        f'{curtailment_atual_cp45} GWh'
        '</div>'
        '</div>'
        '</div>'
    
        # Melhor cenário
        '<div class="kpi-cp45-card">'
        '<div class="kpi-cp45-icone kpi-cp45-icone-cenario">'
        '<span class="kpi-cp45-simbolo">◎</span>'
        '</div>'
        '<div class="kpi-cp45-conteudo">'
        '<div class="kpi-cp45-titulo">Melhor cenário</div>'
        '<div class="kpi-cp45-valor">'
        f'{melhor_cenario}'
        '</div>'
        '</div>'
        '</div>'
    
        # Redução potencial
        '<div class="kpi-cp45-card">'
        '<div class="kpi-cp45-icone kpi-cp45-icone-reducao">'
        '<span class="kpi-cp45-simbolo">%</span>'
        '</div>'
        '<div class="kpi-cp45-conteudo">'
        '<div class="kpi-cp45-titulo">Redução simulada de curtailment</div>'
        '<div class="kpi-cp45-valor">'
        f'{reducao_potencial_cp45}%'
        '</div>'
        '<div class="kpi-cp45-detalhe">Do cenário Atual ao cenário com menor curtailment</div>'
        '</div>'
        '</div>'
    
        '</div>'
    )
    st.html(html_kpis_cp45)

    # ========================================================
    # GRÁFICOS
    # ========================================================

    inicio_graficos = f"{filtros_cp45['ano_inicial']}-{filtros_cp45['mes_inicial']:02d}"
    fim_graficos = f"{filtros_cp45['ano_final']}-{filtros_cp45['mes_final']:02d}"
    periodo_graficos = f"{inicio_graficos} a {fim_graficos}"
    slug_graficos = unicodedata.normalize("NFKD", selecao_cp45).encode("ascii", "ignore").decode()
    slug_graficos = re.sub(r"[^a-zA-Z0-9]+", "_", slug_graficos).strip("_")[:90].lower()

    def botao_excel_grafico(resumo, nome, chave, metrica, codigo=None):
        st.download_button(
            "Baixar",
            data=gerar_excel_grafico_cp45(
                resumo, escopo=escopo_cp45, selecao=selecao_cp45, periodo=periodo_graficos,
                metrica=metrica, codigo_cenario=codigo,
            ),
            file_name=(
                f"SINmulator_CP45_{chave}_{slug_graficos}_{inicio_graficos}_{fim_graficos}"
                f"{'_' + codigo if codigo else ''}.xlsx"
            ),
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            help=f"Baixar dados e premissas de {nome}",
            on_click="ignore", key=f"cp45_baixar_{chave}",
        )

    linha_comparacao = st.container(key="cp45_comparacao_linha")
    coluna_grafico, coluna_legenda = linha_comparacao.columns([2.45, 1.4], gap="medium")
    with coluna_grafico, st.container(border=True, key="card_comparacao_cp45"):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            st.html('<div class="titulo-card-grafico">Comparação dos cenários</div>', width="content")
            with st.container(horizontal=True, width="content", vertical_alignment="center", gap="small", wrap=False):
                metrica_cp45 = st.segmented_control(
                    "Métrica",
                    options=["Curtailment (GWh)","Corte (%)"],
                    default="Curtailment (GWh)",
                    key="cp45_metrica_comparacao",
                    label_visibility="collapsed",
                    selection_mode="single",
                )
                download_comparacao = st.container(key="download_cp45_comparacao", width="content")
        with download_comparacao:
            botao_excel_grafico(
                resumo_cenarios, "Comparação dos cenários", "comparacao", metrica_cp45 or "Corte (%)",
            )
        if metrica_cp45 == "Curtailment (GWh)":
            fig = (grafico_curtailment_cenarios_cp45(resumo_cenarios))
        else:
            fig = (grafico_corte_cenarios_cp45(resumo_cenarios))
                
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    with coluna_legenda:
        grupos_legenda = (
            ("1", "EVT nos conjuntos vertendo"),
            ("2", "EVT com todo o parque hidráulico"),
            ("3", "Eólica e solar juntas, sem EVT"),
            ("4", "Eólica e solar separadas, sem EVT"),
        )
        linhas_legenda = "".join(
            f'<li><strong>{grupo}{letra}</strong> · {escopo} · {rateio}</li>'
            for grupo, escopo in grupos_legenda
            for letra, rateio in (("A", "Rateio nacional"), ("B", "Rateio condicionado ao PLD"))
        )
        st.html(
            '<style>'
            '.st-key-cp45_comparacao_linha{width:min(1500px,calc(100vw - 3rem));margin:0 auto 1rem}'
            '.st-key-cp45_comparacao_linha .st-key-card_comparacao_cp45{width:100%;margin:0;flex:1 0 auto}'
            '.st-key-cp45_comparacao_linha [data-testid="stLayoutWrapper"]:has(> .st-key-card_comparacao_cp45),'
            '.st-key-cp45_comparacao_linha :is([data-testid="stElementContainer"],[data-testid="stHtml"]):has(.cp45-legenda-cenarios)'
            '{display:flex;flex:1 0 auto;flex-direction:column}'
            '.cp45-legenda-cenarios{flex:1 0 auto}'
            '.cp45-legenda-cenarios{padding:.8rem .95rem;background:#fff;'
            'border:1px solid #e2e8f0;border-radius:13px;color:#0f2948;'
            'box-shadow:0 6px 18px rgba(15,42,70,.08);font-size:.84rem;line-height:1.45}'
            '.cp45-legenda-cenarios ul{list-style:none;margin:.45rem 0;padding:0}'
            '.cp45-legenda-cenarios li{padding:.22rem 0}'
            '.cp45-legenda-cenarios p{font-size:.79rem;margin:.5rem 0 0;color:#475569}'
            '</style>'
            '<aside class="cp45-legenda-cenarios" aria-label="Descrição dos cenários">'
            '<div class="titulo-card-grafico">Descrição dos cenários</div><ul>'
            '<li><strong>Atual</strong> · Corte ENE observado, sem rateio</li>'
            f'{linhas_legenda}</ul>'
            '<p>Nos cenários B, aplica-se a taxa do subsistema quando há descolamento '
            'horário de PLD; caso contrário, vale a taxa nacional.</p>'
            '<p><strong>EVT (Energia Vertida Turbinável):</strong> energia que a hidrelétrica '
            'poderia gerar com a água vertida que não passou pelas turbinas.</p>'
            '<p><strong>ENE (Razão Energética):</strong> corte de geração porque o sistema '
            'não consegue aproveitar toda a energia disponível para atender à demanda naquele momento.</p>'
            '</aside>'
        )

    with st.container(border=True, key="card_mensal_cp45"):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            st.html('<div class="titulo-card-grafico">Evolução mensal</div>', width="content")
            download_mensal = st.container(key="download_cp45_mensal", width="content")

        (coluna_cenario,coluna_rateio_mensal) = st.columns([3, 1.3])
        with coluna_cenario:
            cenario_base = st.selectbox(
                "Cenário",
                options=[1,2,3,4],
                format_func=lambda valor: {
                    1: "EVT nos conjuntos vertendo",
                    2: "EVT parque hidráulico completo",
                    3: "EOL + UFV",
                    4: "Rateio por fonte",
                }[valor],
                key="cp45_cenario_base",
            )
        with coluna_rateio_mensal:
            tipo_rateio_mensal = st.radio(
                "Rateio",
                options=[
                    "Nacional",
                    "Condicionado ao PLD",
                ],
                index=0,
                horizontal=True,
                key="cp45_rateio_mensal",
            )
        if cenario_base == 1:
            codigo_cenario = (
                "1A"
                if tipo_rateio_mensal == "Nacional"
                else "1B"
            )
        
        elif cenario_base == 2:
        
            codigo_cenario = (
                "2A"
                if tipo_rateio_mensal == "Nacional"
                else "2B"
            )
        
        elif cenario_base == 3:
        
            codigo_cenario = (
                "3A"
                if tipo_rateio_mensal == "Nacional"
                else "3B"
            )
        
        else:
        
            codigo_cenario = (
                "4A"
                if tipo_rateio_mensal == "Nacional"
                else "4B"
            )
        with download_mensal:
            botao_excel_grafico(resumo_mensal, "Evolução mensal", "evolucao_mensal", "Curtailment (GWh)", codigo_cenario)
        fig_mensal = (grafico_mensal_cenario_cp45(resumo_mensal,codigo_cenario))
        st.plotly_chart(fig_mensal,width="stretch",config={"displayModeBar": False})

    # ========================================================
    # TABELA RESUMO
    # ========================================================
    
    with st.container(border=True,key="card_tabela_cp45"):
    
        st.html(
             """
            <div class="titulo-card-grafico">
                Resumo dos Cenários
            </div>
            """
        )
        tabela_resumo_cp45 = (
            resumo_cenarios[
                [
                    "codigo",
                    "cenario",
                    "curtailment_gwh",
                    "corte_pct",
                    "diferenca_atual_gwh",
                    "diferenca_atual_pp",
                ]
            ].rename(
                columns={
                    "codigo": "Código",
                    "cenario": "Cenário",
                    "curtailment_gwh": "Curtailment (GWh)",
                    "corte_pct": "Corte (%)",
                    "diferenca_atual_gwh": "Curtailment vs. Atual (GWh)",
                    "diferenca_atual_pp": "Taxa de corte vs. Atual (p.p.)",
                }
            )
        )
        tabela_resumo_cp45 = (
            tabela_resumo_cp45.style.format(
                {
                    "Curtailment (GWh)": "{:,.2f}",
                    "Corte (%)": "{:,.2f}",
                    "Curtailment vs. Atual (GWh)": "{:,.2f}",
                    "Taxa de corte vs. Atual (p.p.)": "{:,.2f}",
                },
                decimal=",",
                thousands=".",
            )
        )
        
        st.dataframe(
            tabela_resumo_cp45,
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "**Curtailment vs. Atual (GWh)** mostra a diferença no volume de energia cortada. "
            "**Taxa de corte vs. Atual (p.p.)** mostra a diferença na taxa de corte, em pontos percentuais. "
            "Em ambos os casos, o valor é o do cenário da linha menos o do cenário Atual."
        )
    with st.container(border=True, key="card_exportacao_cp45"):
        texto_exportacao, acao_exportacao = st.columns([4, 1.4], vertical_alignment="center")
        with texto_exportacao:
            st.html(
                '<div class="cabecalho-exportacao-subsistemas">'
                '<div class="titulo-card-grafico">Exportação horária por cenário</div>'
                '<div class="subtitulo-exportacao-subsistemas">'
                'Uma linha por ativo, fonte, subsistema e hora. O Excel reúne os cenários '
                'lado a lado e inclui a aba Premissas.</div></div>'
            )
            st.caption(f"{escopo_cp45}: {selecao_cp45}. Respeita o período aplicado.")

        periodo_exportacao = (
            filtros_cp45["ano_inicial"], filtros_cp45["mes_inicial"],
            filtros_cp45["ano_final"], filtros_cp45["mes_final"],
        )
        selecao = selecao_cp45 if escopo_cp45 == "Usina" else mapa_fontes[selecao_cp45]
        if len(df_ativos_cenarios_cp45) > LIMITE_LINHAS_CP45:
            chave = "ativo" if escopo_cp45 == "Usina" else "fonte"
            mascara = df_ativos_cenarios_cp45[chave].astype("string").str.strip().eq(selecao)
            if mascara.sum() > LIMITE_LINHAS_CP45:
                meses = sorted(
                    df_ativos_cenarios_cp45.loc[mascara, "din_instante"].dt.to_period("M").unique()
                )
                with texto_exportacao:
                    st.caption(
                        "O recorte completo excede o limite de uma aba do Excel. "
                        "Escolha um mês para exportar, sem alterar os filtros do painel."
                    )
                    mes_excel = st.selectbox(
                        "Mês para exportar", meses,
                        format_func=lambda mes: mes.strftime("%m/%Y"),
                        key="cp45_mes_exportacao",
                    )
                periodo_exportacao = (mes_excel.year, mes_excel.month) * 2

        with acao_exportacao, st.container(
            horizontal=True, wrap=False, horizontal_alignment="right",
            vertical_alignment="center", gap="small",
        ):
            if st.button("Preparar Excel", key="cp45_preparar_excel"):
                try:
                    with texto_exportacao, st.spinner("Preparando o Excel da CP45..."):
                        df_pld, _ = carregar_pld_cp45_aplicacao(estado_dados(PASTA_PLD, "*.csv"))
                        pld_aberto = preparar_pld_aberto_cp45_aplicacao(df_pld)
                        from src.analise_cp45 import filtrar_base_cp45, filtrar_base_fonte_cp45

                        filtro = filtrar_base_cp45 if escopo_cp45 == "Usina" else filtrar_base_fonte_cp45
                        base_horaria = filtro(df_ativos_cenarios_cp45, *periodo_exportacao, selecao)
                        arquivo = gerar_excel_horario_cp45(base_horaria, pld_aberto)
                except (ValueError, TypeError, KeyError, OSError) as erro:
                    with texto_exportacao:
                        st.warning("Não foi possível preparar o Excel da CP45.")
                        st.caption(str(erro))
                else:
                    recorte = unicodedata.normalize("NFKD", selecao_cp45).encode("ascii", "ignore").decode()
                    recorte = re.sub(r"[^a-zA-Z0-9]+", "_", recorte).strip("_")[:90].lower()
                    ano_i, mes_i, ano_f, mes_f = periodo_exportacao
                    with st.container(key="download_cp45", width="content"):
                        st.download_button(
                            "Baixar", data=arquivo,
                            file_name=(f"SINmulator_CP45_{escopo_cp45.lower()}_{recorte}_"
                                       f"{ano_i}-{mes_i:02d}_{ano_f}-{mes_f:02d}.xlsx"),
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            help="Baixar os resultados horários da CP45 e as premissas",
                            on_click="ignore", key="cp45_baixar_excel",
                        )

@st.cache_data(show_spinner=False)
def calcular_kpis_subsistemas_aplicacao(
    df_curtailment,
):
    """
    Calcula os KPIs da página Subsistemas.
    """

    return calcular_kpis_curtailment(df_curtailment)

# FUNÇÕES COM CACHE - ATIVOS ELERA

@st.cache_data(show_spinner=False, max_entries=1)
def calcular_kpis_ativos_elera_aplicacao(
    df_curtailment,
):
    """
    Calcula os KPIs da página Ativos Elera.
    """

    return calcular_kpis_ativos_elera(df_curtailment)

@st.cache_data(show_spinner=False, max_entries=1)
def preparar_curtailment_mensal_elera_aplicacao(
    df_curtailment,
):
    """
    Prepara o curtailment mensal do portfólio Elera.
    """

    return preparar_curtailment_mensal_ativos_elera(df_curtailment)


@st.cache_data(show_spinner=False, max_entries=1)
def preparar_participacao_curtailment_elera_aplicacao(
    df_curtailment,
):
    """
    Prepara a participação dos ativos no curtailment.
    """

    return preparar_participacao_curtailment_ativos_elera(df_curtailment)

@st.cache_data(show_spinner=False, max_entries=1)
def preparar_geracao_mensal_elera_aplicacao(
    df_curtailment,
):
    """
    Prepara a geração esperada mensal do portfólio Elera.
    """

    return preparar_geracao_esperada_mensal_ativos_elera(df_curtailment)

@st.cache_data(show_spinner=False, max_entries=1)
def preparar_participacao_geracao_elera_aplicacao(
    df_curtailment,
):
    """
    Prepara a participação dos ativos na geração esperada.
    """

    return preparar_participacao_geracao_ativos_elera(df_curtailment)

@st.cache_data(show_spinner=False, max_entries=1)
def preparar_analise_individual_elera_aplicacao(
    df_curtailment,
    ativo_selecionado,
):
    return preparar_analise_individual_ativo_elera(df=df_curtailment, ativo_selecionado=ativo_selecionado)

@st.cache_data(show_spinner="Carregando dados para a exportação...", max_entries=2)
def carregar_fontes_exportacao_elera(ano_i, mes_i, ano_f, mes_f, fontes, estado_snapshot):
    """Carrega apenas fontes do Excel ausentes no painel, preservando o período aplicado."""
    fim = pd.Period(year=ano_f, month=mes_f, freq="M")
    inicio = pd.Period(year=ano_i, month=mes_i, freq="M")
    for fonte in fontes:
        primeiro = max(inicio, pd.Period("2024-04", freq="M")) if fonte == "UFV" else inicio
        meses_disponiveis = cobertura_fonte_cache(fonte, estados_fonte(fonte))
        if not set(pd.period_range(primeiro, fim, freq="M")).issubset(meses_disponiveis):
            raise ValueError(f"Faltam meses completos de {fonte} para o período aplicado.")
    return carregar_portfolio_mensal(ano_i, mes_i, ano_f, mes_f, fontes)


@st.cache_data(show_spinner=False, max_entries=1)
def preparar_exportacao_detalhada_elera_aplicacao(df_curtailment,recorte_selecionado,granularidade):
    """
    Prepara a base detalhada para exportação.
    """

    return preparar_exportacao_detalhada_ativos_elera(df=df_curtailment,recorte_selecionado=recorte_selecionado,granularidade=granularidade)
    
# FUNCOES COM CACHE: BASES DE PLD DA CP45

@st.cache_data(show_spinner=False)
def carregar_pld_cp45_aplicacao(estado):
    """
    Carrega e trata os arquivos anuais de PLD
    armazenados no repositório.

    Retorna
    -------
    tuple
        Base longa de PLD e relatório de carregamento.
    """

    return carregar_bases_pld()

@st.cache_data(show_spinner=False)
def preparar_pld_aberto_cp45_aplicacao(
    df_pld,
):
    """
    Abre os valores de PLD por submercado e calcula
    o descolamento horário.
    """

    return preparar_pld_aberto(
        df_pld
    )

# FUNCOES COM CACHE: SUBSISTEMAS

@st.cache_data(show_spinner=False)
def preparar_resumo_subsistemas_aplicacao(
    df_curtailment,
    perfil_subsistemas,
):
    """
    Prepara a tabela de resumo da página Subsistemas.
    """

    return preparar_resumo_subsistemas(df_curtailment, perfil=perfil_subsistemas)
# ============================================================
# ============================================================

# ============================================================
# CACHE: OPÇÕES DOS FILTROS DA CP45
# ============================================================

@st.cache_data(show_spinner=False)
def obter_opcoes_cp45_aplicacao(
    df_ativos_cenarios_cp45,
):
    """
    Retorna usinas e limites temporais disponíveis.
    """

    return obter_opcoes_filtros_cp45(df_ativos_cenarios_cp45)
# ============================================================
# CACHE: ANÁLISE INDIVIDUAL DA CP45
# ============================================================

@st.cache_data(show_spinner=False, max_entries=1)
def preparar_analise_cp45_aplicacao(
    df_ativos_cenarios_cp45,
    ano_inicial,
    mes_inicial,
    ano_final,
    mes_final,
    usina_selecionada,
):
    """
    Prepara indicadores, resumo dos cenários e
    resultados mensais da usina selecionada.
    """

    resultado = preparar_analise_individual_cp45(
        df=(
            df_ativos_cenarios_cp45
        ),
        ano_inicial=int(
            ano_inicial
        ),
        mes_inicial=int(
            mes_inicial
        ),
        ano_final=int(
            ano_final
        ),
        mes_final=int(
            mes_final
        ),
        usina_selecionada=str(
            usina_selecionada
        ).strip(),
    )
    resultado.pop("base_horaria", None)
    return resultado

# ============================================================
# CACHE: ANÁLISE POR FONTE DA CP45
# ============================================================

@st.cache_data(show_spinner=False, max_entries=1)
def preparar_analise_fonte_cp45_aplicacao(
    df_ativos_cenarios_cp45,
    ano_inicial,
    mes_inicial,
    ano_final,
    mes_final,
    fonte_selecionada,
):
    """
    Prepara indicadores, resumo dos cenários e
    resultados mensais da fonte selecionada.
    """

    resultado = preparar_analise_fonte_cp45(
        df=(
            df_ativos_cenarios_cp45
        ),
        ano_inicial=int(
            ano_inicial
        ),
        mes_inicial=int(
            mes_inicial
        ),
        ano_final=int(
            ano_final
        ),
        mes_final=int(
            mes_final
        ),
        fonte_selecionada=str(
            fonte_selecionada
        ).strip(),
    )
    resultado.pop("base_horaria", None)
    return resultado

@st.cache_data(show_spinner=False)
def obter_fontes_cp45_aplicacao(
    df_ativos_cenarios_cp45,
):
    """
    Retorna as fontes disponíveis na base CP45.
    """

    return sorted(
        df_ativos_cenarios_cp45[
            "fonte"
        ]
        .dropna()
        .astype(str)
        .unique()
        .tolist()
    )



@st.cache_data(show_spinner=False)
def gerar_excel_dataframe(
    df,
    nome_planilha,
):
    """
    Gera um arquivo XLSX em memória a partir
    de um DataFrame.
    """

    if not isinstance(
        df,
        pd.DataFrame,
    ):
        raise TypeError(
            "df deve ser um DataFrame."
        )

    buffer = BytesIO()

    nome_planilha_excel = str(
        nome_planilha
    )[:31]

    with pd.ExcelWriter(
        buffer,
        engine="openpyxl",
    ) as escritor:
        df.to_excel(
            escritor,
            sheet_name=nome_planilha_excel,
            index=False,
        )

        planilha = escritor.book[
            nome_planilha_excel
        ]

        planilha.freeze_panes = "A2"
        planilha.auto_filter.ref = (
            planilha.dimensions
        )

        for coluna in planilha.columns:
            maior_largura = 0

            letra_coluna = (
                coluna[0].column_letter
            )

            for celula in coluna:
                if celula.value is None:
                    continue

                maior_largura = max(
                    maior_largura,
                    len(
                        str(
                            celula.value
                        )
                    ),
                )

            planilha.column_dimensions[
                letra_coluna
            ].width = min(
                max(
                    maior_largura + 2,
                    12,
                ),
                36,
            )

    buffer.seek(0)

    return buffer.getvalue()

@st.cache_data(show_spinner=False)
def preparar_exportacao_subsistemas_aplicacao(
    df_curtailment,
    granularidade,
):
    """
    Prepara a análise detalhada por subsistema
    para exportação.
    """

    return preparar_exportacao_subsistemas(
        df=df_curtailment,
        granularidade=granularidade,
    )

@st.cache_data(show_spinner=False)
def carregar_imagem_base64(
    caminho_imagem,
):
    """
    Converte uma imagem local em uma URI base64 para
    utilização em elementos HTML.
    """

    caminho = Path(caminho_imagem)

    if not caminho.exists():
        return None

    extensao = (caminho.suffix.lower().replace(".",""))

    tipos_mime = {
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "webp": "image/webp",
        "svg": "image/svg+xml",
    }

    tipo_mime = tipos_mime.get(extensao,"image/png",)

    imagem_base64 = base64.b64encode(caminho.read_bytes()).decode("utf-8")

    return (f"data:{tipo_mime};base64,{imagem_base64}")

def formatar_percentual(
    valor,
):
    """
    Formata um percentual segundo o padrão brasileiro.
    """

    if valor is None:
        return "Não disponível"

    return (f"{valor:,.2f}%".replace(",","X").replace(".",",").replace("X","."))

# ============================================================
# COMPETÊNCIA MAIS RECENTE
# ============================================================

from zoneinfo import ZoneInfo

hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date()

(
    ultimo_ano_completo,
    ultimo_mes_completo,
) = obter_ultima_competencia_completa(
    data_referencia=hoje
)

if not CAMINHO_UFS.exists():
    st.error(
        "A malha das UFs não foi encontrada."
    )

    st.code(
        str(CAMINHO_UFS)
    )

    st.stop()


(
    gdf_ufs,
    relatorio_ufs,
) = carregar_ufs_aplicacao(
    CAMINHO_UFS
)


# ============================================================
# NAVEGAÇÃO
# ============================================================

pagina_ativa = st.query_params.get("pagina", "home")

paginas_permitidas = {"home", "mapa", "subsistemas", "ativos_elera", "cp45", "termicas"}

if pagina_ativa not in paginas_permitidas:
    pagina_ativa = "home"


# ============================================================
# BARRA DE NAVEGAÇÃO
# ============================================================

classe_mapa = (
    "sin-navbar-item sin-navbar-item-ativo"
    if pagina_ativa == "mapa"
    else "sin-navbar-item"
)

classe_subsistemas = (
    "sin-navbar-item sin-navbar-item-ativo"
    if pagina_ativa == "subsistemas"
    else "sin-navbar-item"
)

classe_ativos_elera = (
    "sin-navbar-item sin-navbar-item-ativo "
    "sin-navbar-item-elera"
    if pagina_ativa == "ativos_elera"
    else (
        "sin-navbar-item "
        "sin-navbar-item-elera")
)
classe_cp45 = (
    "sin-navbar-item sin-navbar-item-ativo"
    if pagina_ativa == "cp45"
    else "sin-navbar-item"
)
classe_termicas = (
    "sin-navbar-item sin-navbar-item-ativo"
    if pagina_ativa == "termicas"
    else "sin-navbar-item"
)
logo_elera_base64 = carregar_imagem_base64(CAMINHO_LOGO_ELERA)

if logo_elera_base64 is not None:
    html_logo_elera = (
        '<span class="sin-navbar-logo-elera">'
        '<img '
        f'src="{logo_elera_base64}" '
        'alt="" '
        'aria-hidden="true" '
        'width="18" '
        'height="18" '
        'style="'
        'display:block;'
        'width:18px;'
        'height:18px;'
        'margin:0;'
        'padding:0;'
        'object-fit:contain;'
        '">'
        '</span>'
    )

else:
    html_logo_elera = (
        '<span '
        'class="sin-navbar-logo-elera '
        'sin-navbar-logo-elera-fallback" '
        'aria-hidden="true">'
        '☀'
        '</span>'
    )

html_navbar = (
    '<div class="sin-navbar">'
    '<div class="sin-navbar-marca">'
    '<span class="sin-navbar-icone" aria-hidden="true">'
    '<img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADAAAABIBAMAAABCXWsYAAAAMFBMVEX///////////////////////////////////////////////////////////////9Or7hAAAAAEHRSTlMAESIzRFVmd4iZqrvM3e7/dpUBFQAAAmtJREFUeNqNlb9PFEEUxz+392O5DcWZWJ2iZ6IFVsTY0FlYUJgcFSV3NsbGyD9gINFKC4klhS52VkevBiq1MWqDNoREEgoTskRhjzuO+1rMzN2eMgnT7M5+5s133pv33sIZxw33EvwDqhUPyC97AHM+UL7lAbz2gaoP5JdO9aMuHXosKE95QG7VA5gcAVeHoLiQXfZhIC4dZCyMoh1RbQjujcjHQ6+UZrZSZ2BRdSv2ASg13XxdKZCDUJKkHSctpUAItCRJfyx4aMB94KIkqWkOmU8M+AEEiaROPg4yGVC6DPQXgI9VJy2lMN4GGJP6tfXYvkopNNp22UFZMUDDgi8GTKjZUOzklFKQAfluPlEcwAWbfCEC4GSuWoECvLDO3HRhWGuZhbK+tlwgQ0lxwIyZPQpmncUMQC7YqwAcl6JDOnfgHcFeBVYLY0b6O9cgfEuvaONg70N1TAZ04LG9X0nSIblEkrRBSTLiADwjNFsuM03G4hguSZJOyG1nLTbhrpWIalmLKfi8tZVIX3kuSerXiExk7QU3i7KHCQCeOp+1NukOQyT1BinRtgl3bBzcLTqLX/a5acD8ii1hXtlnA4iUlvQTgEVVzFapidXKtEvdrslcVgCi3rltaRlg8bfJ9p6J7m635srjpTHYNWD+iSuoiq2XeZMsxtdv1s+6bBIFJ8bX6+aSAN7YznAFgMISvAeX1YC9MR24Gtxx3acbjzaVB4OKHZeGoa8fDVtfup+t8U9D0G9mvms2MwkzW90e6UOtIRgdEz4QJB5AwwfG/gfG4aMN329jwrMV+cQDaPhA+XRxaHvlz5/19/YX7bFPbi7hllUAAAAASUVORK5CYII=" alt="" width="24" height="36" style="display:block;width:24px;height:36px;object-fit:contain;">'
    '</span>'
    '<span class="sin-navbar-nome">'
    'SINmulator'
    '</span>'
    '</div>'

    '<div class="sin-navbar-menu">'
    '<a class="sin-navbar-item'
    + (' sin-navbar-item-ativo' if pagina_ativa == 'home' else '')
    + '" href="?pagina=home" target="_self"'
    + (' aria-current="page"' if pagina_ativa == 'home' else '')
    + '><span class="sin-navbar-item-icone" aria-hidden="true">&#8962;</span><span>Home</span></a>'
    +

    f'<a class="{classe_mapa}" '
    'href="?pagina=mapa" target="_self">'
    '<span class="sin-navbar-item-icone" aria-hidden="true">'
    '&#128506;&#65039;'
    '</span>'
    '<span>Mapa</span>'
    '</a>'

    f'<a class="{classe_subsistemas}" '
    'href="?pagina=subsistemas" target="_self">'
    '<span class="sin-navbar-item-icone" aria-hidden="true">'
    '&#9638;'
    '</span>'
    '<span>Subsistemas</span>'
    '</a>'

    f'<a class="{classe_ativos_elera}" '
    'href="?pagina=ativos_elera" target="_self" '
    'title="Visualizar os ativos da Elera">'
    f'{html_logo_elera}'
    '<span>Ativos Elera</span>'
    '</a>'
    
    f'<a class="{classe_cp45}" '
    'href="?pagina=cp45" target="_self" '
    'title="Visualizar a análise da CP45">'
    '<span class="sin-navbar-item-icone" '
    'aria-hidden="true">'
    '▤'
    '</span>'
    '<span>CP45</span>'
    '</a>'

    f'<a class="{classe_termicas}" href="?pagina=termicas" target="_self">'
    '<span class="sin-navbar-item-icone" aria-hidden="true">♨</span>'
    '<span>Térmicas</span>'
    '</a>'

    '</div>'
    '</div>'
)

st.html('<style>:root { color-scheme: only light; }</style>')
st.html(html_navbar)

if pagina_ativa == "home":
    from src.pagina_home import renderizar_pagina_home

    renderizar_pagina_home()
    st.stop()
st.caption(
    "Cobertura do histórico: EOL a partir de janeiro/2024; UFV a partir de abril/2024. "
    "Meses anteriores ao início da fonte não representam geração ou curtailment zero."
)


# Remove resultados de sessões antigas quando uma nova coleta chega ao deploy.
try:
    snapshot_atual = identidade_snapshot()
except (OSError, ValueError) as erro_snapshot:
    st.error(str(erro_snapshot))
    st.stop()
if st.session_state.get("_snapshot_curtailment") != snapshot_atual:
    for chave in ("dados_pipeline", "periodo_processado", "dados_subsistemas",
                  "periodo_processado_subsistemas", "dados_ativos_elera",
                  "periodo_processado_ativos_elera", "df_ativos_cenarios_cp45"):
        st.session_state.pop(chave, None)
    st.session_state["_snapshot_curtailment"] = snapshot_atual

# O calendário impede o mês em andamento; a grade real de cada base
# impede meses ausentes e intervalos com lacunas, inclusive dentro do histórico.
chave_de_fonte = {
    "mapa": "opcao_fonte", "subsistemas": "subsistemas_opcao_fonte",
    "ativos_elera": "ativos_elera_opcao_fonte",
}
if pagina_ativa == "cp45":
    fontes_obrigatorias = ("EOL", "UFV", "EVT", "PLD")
elif pagina_ativa == "termicas":
    comparando = st.session_state.get("term_visao") == "Curtailment × térmicas"
    fontes_comparacao = st.session_state.get("term_compara_fonte", ("EOL", "UFV"))
    fontes_obrigatorias = ("TERMICAS", *fontes_comparacao) if comparando else ("TERMICAS",)
else:
    escolha = st.session_state.get(chave_de_fonte.get(pagina_ativa, "opcao_fonte"))
    fontes_obrigatorias = OPCOES_FONTES.get(escolha, OPCOES_FONTES[next(iter(OPCOES_FONTES))])

cobertura = {
    f: cobertura_fonte_cache(f, estado_dados(PASTA_PLD, "*.csv") if f == "PLD" else estados_fonte(f))
    for f in fontes_obrigatorias
}
competencias_disponiveis = competencias_pagina(hoje, fontes_obrigatorias, cobertura)
if not competencias_disponiveis and pagina_ativa != "termicas":
    st.info("Não há meses completos disponíveis para esta análise.")
    if pagina_ativa in chave_de_fonte:
        st.selectbox("Tipo de fonte", list(OPCOES_FONTES), key=chave_de_fonte[pagina_ativa])
    st.stop()

# Protege contra períodos aplicados antes de uma revisão/correção do snapshot.
chaves_filtro = {
    "mapa": ("periodo_selecionado", "dados_pipeline", "periodo_processado"),
    "subsistemas": ("filtros_subsistemas", "dados_subsistemas", "periodo_processado_subsistemas"),
    "ativos_elera": ("filtros_ativos_elera", "dados_ativos_elera", "periodo_processado_ativos_elera"),
    "cp45": ("filtros_cp45", "df_ativos_cenarios_cp45"),
}
chaves = chaves_filtro.get(pagina_ativa, ())
if chaves and (aplicado := st.session_state.get(chaves[0])) is not None:
    try:
        inicio = pd.Period(year=aplicado["ano_inicial"], month=aplicado["mes_inicial"], freq="M")
        fim = pd.Period(year=aplicado["ano_final"], month=aplicado["mes_final"], freq="M")
        validar_intervalo(competencias_disponiveis, inicio, fim)
    except (KeyError, ValueError, TypeError):
        for chave in chaves:
            st.session_state.pop(chave, None)

# ============================================================
# CONTEÚDO DA ABA SUBSISTEMAS
# ============================================================
if pagina_ativa == "subsistemas":
    renderizar_pagina_subsistemas(
        hoje=hoje,
        ultimo_ano_completo=(ultimo_ano_completo),
        ultimo_mes_completo=(ultimo_mes_completo),
    )

    exibir_premissas_pagina("subsistemas")
    st.stop()
# ============================================================
# CONTEÚDO DA ABA ATIVOS ELERA
# ============================================================
if pagina_ativa == "ativos_elera":
    renderizar_pagina_ativos_elera(
        hoje=hoje,
        ultimo_ano_completo=(ultimo_ano_completo),
        ultimo_mes_completo=(ultimo_mes_completo)
    )

    exibir_premissas_pagina("ativos_elera")
    st.stop()
# ============================================================
# CONTEÚDO DA ABA CP45
# ============================================================
if pagina_ativa == "cp45":
    renderizar_pagina_cp45(
        hoje=hoje,
        ultimo_ano_completo=ultimo_ano_completo,
        ultimo_mes_completo=ultimo_mes_completo,
    )

    exibir_premissas_pagina("cp45")
    st.stop()
# ============================================================
# CONTEÚDO DA ABA TÉRMICAS
# ============================================================
if pagina_ativa == "termicas":
    from src.pagina_termicas import renderizar_pagina_termicas

    renderizar_pagina_termicas(competencias_disponiveis, snapshot_atual)
    st.stop()
# ============================================================
# FILTROS SUSPENSOS DO MAPA
# ============================================================
anos_disponiveis = obter_anos_disponiveis()

with st.container(
    border=True,
    key="filtros_mapa",
):
    (
        coluna_ano_inicial,
        coluna_mes_inicial,
        coluna_ano_final,
        coluna_mes_final,
        coluna_fonte,
        coluna_botao,
    ) = st.columns(
        [
            0.8,
            1.3,
            0.8,
            1.3,
            1.9,
            1,
        ],
        vertical_alignment="bottom",
    )

    with coluna_ano_inicial:
        ano_inicial = st.selectbox(
            "Ano inicial",
            options=anos_disponiveis,
            index=len(
                anos_disponiveis
            ) - 1,
            key="ano_inicial",
        )

    meses_iniciais_disponiveis = (
        obter_meses_disponiveis(
            ano=ano_inicial,
            ultimo_ano_completo=(
                ultimo_ano_completo
            ),
            ultimo_mes_completo=(
                ultimo_mes_completo
            ),
        )
    )

    with coluna_mes_inicial:
        mes_inicial = st.selectbox(
            "Mês inicial",
            options=meses_iniciais_disponiveis,
            index=0,
            format_func=formatar_mes,
            key="mes_inicial",
        )

    with coluna_ano_final:
        ano_final = st.selectbox(
            "Ano final",
            options=anos_disponiveis,
            index=len(
                anos_disponiveis
            ) - 1,
            key="ano_final",
        )

    meses_finais_disponiveis = (
        obter_meses_disponiveis(
            ano=ano_final,
            ultimo_ano_completo=(
                ultimo_ano_completo
            ),
            ultimo_mes_completo=(
                ultimo_mes_completo
            ),
        )
    )

    with coluna_mes_final:
        mes_final = st.selectbox(
            "Mês final",
            options=meses_finais_disponiveis,
            index=len(
                meses_finais_disponiveis
            ) - 1,
            format_func=formatar_mes,
            key="mes_final",
        )

    with coluna_fonte:
        opcao_fonte = st.selectbox(
            "Tipo de fonte",
            options=list(
                OPCOES_FONTES
            ),
            index=0,
            key="opcao_fonte",
        )

    fontes_selecionadas = (
        OPCOES_FONTES[
            opcao_fonte
        ]
    )

    with coluna_botao:
        carregar_periodo = st.button(
            "Aplicar",
            use_container_width=True,
            type="primary",
        )
        
    status_processamento = st.empty()

    resumo_filtros = st.empty()

# ============================================================
# VALIDAÇÃO DO PERÍODO
# ============================================================

if carregar_periodo:
    try:
        validar_periodo_interface(
            ano_inicial=ano_inicial,
            mes_inicial=mes_inicial,
            ano_final=ano_final,
            mes_final=mes_final,
            ultimo_ano_completo=(
                ultimo_ano_completo
            ),
            ultimo_mes_completo=(
                ultimo_mes_completo
            ),
        )

        st.session_state.pop("dados_pipeline", None)
        st.session_state.pop("periodo_processado", None)
        st.session_state[
            "periodo_selecionado"
        ] = {
            "ano_inicial": ano_inicial,
            "mes_inicial": mes_inicial,
            "ano_final": ano_final,
            "mes_final": mes_final,
            "fontes": list(
                fontes_selecionadas
            ),
            "rotulo_fonte": opcao_fonte,
        }
        
        st.session_state[
            "processar_periodo"
        ] = True

    except ValueError as erro:
        st.error(
            str(erro)
        )

        if "periodo_processado" in st.session_state:
            st.info(
                "O período anterior continuará ativo até que "
                "uma nova seleção válida seja aplicada."
            )


# ============================================================
# PERÍODO SELECIONADO
# ============================================================

periodo_selecionado = st.session_state.get(
    "periodo_selecionado"
)
if periodo_selecionado is not None and not exibir_cobertura_solar(periodo_selecionado):
    st.session_state["processar_periodo"] = False

# ============================================================
# EXECUÇÃO DO PIPELINE
# ============================================================

if (
    periodo_selecionado is not None
    and st.session_state.get(
        "processar_periodo",
        False,
    )
):
    try:
        mensagem_processamento = mensagem_carregamento_dados(periodo_selecionado)

        with status_processamento.container():
            with st.spinner(
                mensagem_processamento
            ):
                dados_pipeline = (
                    executar_mapa_aplicacao(
                        ano_inicial=(
                            periodo_selecionado[
                                "ano_inicial"
                            ]
                        ),
                        mes_inicial=(
                            periodo_selecionado[
                                "mes_inicial"
                            ]
                        ),
                        ano_final=(
                            periodo_selecionado[
                                "ano_final"
                            ]
                        ),
                        mes_final=(
                            periodo_selecionado[
                                "mes_final"
                            ]
                        ),
                        fontes=tuple(
                            periodo_selecionado[
                                "fontes"
                            ]
                        ),
                        data_referencia=hoje,
                        timeout=TIMEOUT_PIPELINE,
                    )
                )

        st.session_state[
            "dados_pipeline"
        ] = dados_pipeline

        st.session_state[
            "periodo_processado"
        ] = periodo_selecionado.copy()

        st.session_state[
            "processar_periodo"
        ] = False
        
        status_processamento.empty()
        
        st.toast(
            "Mapa atualizado com sucesso.",
            icon="✅",
        )

    except Exception as erro:
        st.session_state[
            "processar_periodo"
        ] = False
    
        status_processamento.error(
            "Não foi possível concluir o processamento "
            "do período selecionado."
        )
    
        st.exception(
            erro
        )



# ============================================================
# RESUMO DO PIPELINE
# ============================================================

dados_pipeline = st.session_state.get(
    "dados_pipeline"
)

periodo_processado = st.session_state.get(
    "periodo_processado"
)

if (
    dados_pipeline is not None
    and periodo_processado is not None
):
    resumo_pipeline = dados_pipeline[
        "relatorios"
    ][
        "resumo_pipeline"
    ]

    rotulo_fonte = periodo_processado.get(
        "rotulo_fonte",
        "",
    )

    rotulo_fonte_resumido = (
        ROTULOS_FONTES_RESUMIDOS.get(
            rotulo_fonte,
            rotulo_fonte,
        )
    )

    quantidade_registros = (
        f"{resumo_pipeline['registros_curtailment']:,}"
        .replace(
            ",",
            ".",
        )
    )

    quantidade_linhas = (
        f"{resumo_pipeline['linhas_desenhaveis']:,}"
        .replace(
            ",",
            ".",
        )
    )

    resumo_html = (
        '<div class="resumo-filtros">'
        '<span class="resumo-filtros-icone">●</span>'
        '<span>'
        f'Foram processados <strong>{quantidade_registros} '
        f'registros</strong>, com '
        f'<strong>{resumo_pipeline["usinas"]} usinas</strong>, '
        f'<strong>{resumo_pipeline["pontos"]} pontos de conexão</strong> '
        f'e <strong>{quantidade_linhas} linhas de transmissão</strong> '
        f'no período de '
        f'<strong>{resumo_pipeline["periodo_inicial"]}</strong> a '
        f'<strong>{resumo_pipeline["periodo_final"]}</strong> '
        f'para a fonte <strong>{rotulo_fonte_resumido}</strong>.'
        '</span>'
        '</div>'
    )
    
    resumo_filtros.html(
        resumo_html
    )

# ============================================================
# MAPA INTERATIVO
# ============================================================

dados_pipeline = st.session_state.get(
    "dados_pipeline"
)

relatorio_mapa = None

with st.container(
    key="area_mapa",
):
    if dados_pipeline is None:
        (
            mapa_exibido,
            relatorio_mapa,
        ) = criar_mapa_inicial(
            gdf_ufs=gdf_ufs,
            subestacoes_mapa=carregar_subestacoes_mapa_inicial(),
        )

    else:
        try:
            (
                mapa_exibido,
                relatorio_mapa,
            ) = construir_mapa_aplicacao(
                dados_pipeline=dados_pipeline,
                gdf_ufs=gdf_ufs,
            )

        except (
            FileNotFoundError,
            TypeError,
            ValueError,
            RuntimeError,
        ) as erro:
            st.error(
                "Não foi possível construir o mapa "
                "com os dados processados."
            )

            st.exception(
                erro
            )

            (
                mapa_exibido,
                relatorio_mapa,
            ) = criar_mapa_inicial(
                gdf_ufs=gdf_ufs,
                subestacoes_mapa=carregar_subestacoes_mapa_inicial(),
            )

    html_mapa = (
        mapa_exibido
        .get_root()
        .render()
    )

    components.html(
        html_mapa,
        height=ALTURA_MAPA,
        scrolling=False,
    )

# ============================================================
# PREMISSAS DO MAPA
# ============================================================
competencia_fator_mapa = None
if dados_pipeline is not None:
    base_fcap = dados_pipeline["relatorios"].get("bases_auxiliares", {})
    mes_fcap = base_fcap.get("mes_fator_capacidade")
    ano_fcap = base_fcap.get("ano_fator_capacidade")
    if mes_fcap and ano_fcap:
        competencia_fator_mapa = f"{mes_fcap:02d}/{ano_fcap}"

exibir_premissas_pagina("mapa", competencia_fator=competencia_fator_mapa)
