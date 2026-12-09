"""Camada cadastral de subestações, independente das séries de curtailment."""
import re
from collections import Counter
from html import escape

import folium
import pandas as pd
from branca.element import Template
from folium.plugins import Search

COLUNAS = {
    "id_subestacao", "nom_subestacao", "nom_agente_principal",
    "val_niveltensao", "val_latitude", "val_longitude",
}


def preparar_subestacoes_mapa(cadastro):
    """Agrupa as tensões por ID, mantendo um único marcador por subestação."""
    features = []
    resultado = {"type": "FeatureCollection", "features": features}
    if cadastro is None or not COLUNAS.issubset(cadastro.columns):
        return resultado

    dados = cadastro.loc[:, sorted(COLUNAS)].copy()
    for coluna in ("val_latitude", "val_longitude", "val_niveltensao"):
        dados[coluna] = pd.to_numeric(dados[coluna], errors="coerce")

    ids = []
    for id_subestacao, linhas in dados.groupby("id_subestacao", sort=True):
        validas = linhas[
            linhas["val_latitude"].between(-90, 90)
            & linhas["val_longitude"].between(-180, 180)
            & ~((linhas["val_latitude"] == 0) & (linhas["val_longitude"] == 0))
        ]
        nomes = [str(x).strip() for x in linhas["nom_subestacao"].dropna() if str(x).strip()]
        if validas.empty or not nomes:
            continue
        local = validas.iloc[0]
        nome = re.sub(r"^(?:SE\b[\s.\-:]*)+", "", nomes[0], flags=re.IGNORECASE)
        if not nome:
            continue
        agentes = dict.fromkeys(
            str(x).strip() for x in linhas["nom_agente_principal"].dropna() if str(x).strip()
        )
        tensoes = sorted(set(linhas.loc[linhas["val_niveltensao"].between(0.01, 5000), "val_niveltensao"]), reverse=True)
        texto_tensoes = " / ".join(f"{kv:g}".replace(".", ",") for kv in tensoes)
        ids.append(str(id_subestacao).strip())
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [
                float(local["val_longitude"]), float(local["val_latitude"]),
            ]},
            "properties": {
                "nome": escape(f"SE {nome}"),
                "agente": escape(" / ".join(agentes) or "Não informado"),
                "tensoes": f"{texto_tensoes} kV" if texto_tensoes else "Não informada",
            },
        })
    repeticoes = Counter(f["properties"]["nome"] for f in features)
    for feature, id_subestacao in zip(features, ids):
        props = feature["properties"]
        nome = props["nome"]
        props["nome_busca"] = (
            f"{nome} ({escape(id_subestacao)})" if repeticoes[nome] > 1 else nome
        )
    return resultado


class BuscaSubestacoes(Search):
    """Busca isolada para não acionar o painel das usinas."""
    _template = Template("""
        {% macro script(this, kwargs) %}
        const controle_{{ this.get_name() }} = new L.Control.Search({
            layer: {{ this.layer.get_name() }},
            propertyName: 'nome_busca',
            position: 'topright',
            textPlaceholder: 'Buscar subestação...',
            textErr: 'Subestação não encontrada',
            zoom: 10,
            marker: false,
            filterData: function(texto, registros) {
                const normalizar = (s) => s.normalize('NFD')
                    .replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                const busca = normalizar(texto);
                return Object.fromEntries(Object.entries(registros).filter(
                    ([nome]) => normalizar(nome).includes(busca)));
            }
        });
        controle_{{ this.get_name() }}.on('search:locationfound', function() {
            {{ this._parent.get_name() }}.addLayer({{ this.layer.get_name() }});
        });
        {{ this._parent.get_name() }}.addControl(controle_{{ this.get_name() }});
        // O Leaflet Search monta a camada ao registrar a busca.
        // Mantenha-a oculta até a seleção no controle ou na busca.
        {{ this._parent.get_name() }}.removeLayer({{ this.layer.get_name() }});
        {% endmacro %}
    """)


def adicionar_subestacoes(mapa, subestacoes):
    """Adiciona uma camada desativada por padrão e uma busca própria."""
    if not subestacoes or not subestacoes.get("features"):
        return None
    camada = folium.GeoJson(
        subestacoes,
        name="Subestações",
        show=False,
        marker=folium.CircleMarker(
            radius=4, color="#575757", weight=1, fill=True,
            fill_color="#808080", fill_opacity=0.9,
            bubbling_mouse_events=False,
        ),
        tooltip=folium.GeoJsonTooltip(
            fields=["nome", "agente", "tensoes"],
            aliases=["Nome", "Agente principal", "Tensão"],
            sticky=False,
        ),
    ).add_to(mapa)
    BuscaSubestacoes(camada, search_label="nome_busca").add_to(mapa)
    return camada
