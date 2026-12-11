"""Página inicial e guia das análises do SINmulator."""
from html import escape

import streamlit as st

ABAS = (
    ("mapa", "Mapa", "&#128506;&#65039;",
     "Localize usinas eólicas e solares, subestações e linhas de transmissão. "
     "Selecione uma usina para consultar a geração verificada, a geração esperada e os cortes."),
    ("subsistemas", "Subsistemas", "&#9638;",
     "Compare o curtailment entre os subsistemas do SIN por mês, hora do dia e motivo de corte."),
    ("ativos_elera", "Ativos Elera", "&#9728;",
     "Acompanhe a geração esperada e os cortes do portfólio Elera, no conjunto ou por ativo."),
    ("cp45", "CP45", "&#9636;",
     "Compare o cenário atual com simulações de rateio do curtailment discutidas na Consulta "
     "Pública 45. Os cenários são simulações, não regras vigentes."),
    ("termicas", "Térmicas", "&#9832;",
     "Consulte o despacho térmico por usina e subsistema e identifique horas em que o corte "
     "energético (ENE) coincidiu com geração térmica por ordem de mérito acima da inflexibilidade."),
)

ESTILO = """<style>
.sin-home { width: min(1500px, calc(100vw - 3rem)); margin: 0.35rem auto 2rem; }
.sin-home h1, .sin-home h2, .sin-home h3, .sin-home p { margin: 0; padding: 0; }
.sin-home h1, .sin-home h2, .sin-home h3 { color: #0f2948; font-weight: 700; }
.sin-home h1 { font-size: 1.65rem; line-height: 1.2; margin-bottom: 0.25rem; }
.sin-home h2 { font-size: 1.1rem; margin-bottom: 0.55rem; }
.sin-home h3 { font-size: 1rem; }
.sin-home p { color: #475569; line-height: 1.55; }
.sin-home-intro, .sin-home-card {
    border: 1px solid #e2e8f0; border-radius: 13px; background: #ffffff;
    box-shadow: 0 2px 6px rgba(15, 41, 72, 0.06); padding: 1.15rem 1.25rem;
}
.sin-home-intro { margin: 1rem 0 1.35rem; }
.sin-home-intro p { max-width: 92ch; }
.sin-home-comecar { margin-bottom: 0; }
.sin-home-credito { margin: 0.9rem 0 0; color: #475569; font-size: 0.78rem; line-height: 1.5; }
.sin-home-grade {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
    gap: 1rem;
}
.sin-home a.sin-home-card {
    display: flex; flex-direction: column; align-items: flex-start; gap: 0.55rem;
    color: #0f2948; text-decoration: none;
    transition: border-color 0.15s, background-color 0.15s;
}
.sin-home a.sin-home-card:hover, .sin-home a.sin-home-card:focus-visible {
    background-color: #f8fbff; border-color: #7ea2cc;
}
.sin-home a.sin-home-card:focus-visible { outline: 2px solid #204777; outline-offset: 2px; }
.sin-home-card p { font-size: 0.92rem; }
.sin-home-icone {
    display: grid; place-items: center; width: 2.25rem; height: 2.25rem;
    border-radius: 8px; background-color: #edf3fb; color: #204777;
}
.sin-home-atalho {
    margin-top: auto; padding-top: 0.35rem; color: #204777;
    font-size: 0.86rem; font-weight: 650;
}
@media (max-width: 900px) { .sin-home { width: calc(100vw - 1rem); } }
</style>"""


def renderizar_pagina_home():
    cards = "".join(
        f'<a class="sin-home-card" href="?pagina={rota}" target="_self">'
        f'<span class="sin-home-icone" aria-hidden="true">{icone}</span>'
        f'<h3>{escape(titulo)}</h3><p>{escape(descricao)}</p>'
        f'<span class="sin-home-atalho" aria-hidden="true">Abrir aba &#8594;</span></a>'
        for rota, titulo, icone, descricao in ABAS
    )
    st.html(
        ESTILO
        + '<section class="sin-home" aria-labelledby="sin-home-titulo">'
        '<div><h1 id="sin-home-titulo">SINmulator</h1>'
        '<p>Geração e curtailment no Sistema Interligado Nacional (SIN)</p></div>'
        '<div class="sin-home-intro">'
        '<h2>O que é o SINmulator?</h2>'
        '<p>O SINmulator reúne dados do Operador Nacional do Sistema Elétrico (ONS) e da '
        'Câmara de Comercialização de Energia Elétrica (CCEE) para explorar onde, quando e '
        'quanto da geração eólica e solar foi cortada. A ferramenta também permite comparar '
        'cenários de rateio e analisar quando os cortes coincidem com o despacho térmico.</p>'
        '</div>'
        '<h2>Explore as abas</h2>'
        f'<div class="sin-home-grade">{cards}</div>'
        '<div class="sin-home-intro sin-home-comecar"><h2>Como começar</h2>'
        '<p>Abra uma aba, selecione o período e a fonte, quando disponível, e clique em '
        '<strong>Aplicar</strong>. Os filtros oferecem apenas meses completos para as bases '
        'necessárias à análise. Consulte as premissas no fim de cada aba.</p>'
        '</div>'
        '<footer class="sin-home-credito">Agradecimento a Eric Scromovas Salge pelo desenvolvimento dos códigos iniciais do SINmulator, especialmente o da aba Mapa.</footer>'
        '</section>'
    )
