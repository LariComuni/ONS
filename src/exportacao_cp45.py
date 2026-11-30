"""Exportação dos resultados já calculados da CP45."""
from io import BytesIO

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from .analise_cp45 import CENARIOS_CP45
from .dados_pld import MAPA_COLUNAS_SUBMERCADO

LIMITE_LINHAS_CP45 = 1_048_575  # Uma linha da planilha é reservada ao cabeçalho.
_IDENTIFICACAO = ("Semestre", "Dia", "Hora", "Ativo/Usina", "Subsistema", "Fonte", "Descolamento PLD")
_CHAVE = ["din_instante", "ativo", "subsistema", "fonte"]
_CORTES = [c["coluna_curtailment"] for c in CENARIOS_CP45.values()]
COLUNAS_EXCEL_CP45 = (
    *_IDENTIFICACAO, "Curtailment Atual (MWh)", "Geração Esperada (MWh)", "Corte Atual (%)",
    *(nome for codigo in CENARIOS_CP45 if codigo != "Atual"
      for nome in (f"Corte {codigo} (%)", f"Curtailment {codigo} (MWh)")),
)
COLUNAS_PREMISSAS_CP45 = ("Cenário", "Pool de rateio", "Sub-cenário", "Regra da taxa de corte")

_PREMISSAS = {
    "1": (
        "1 - EVT, apenas conjuntos vertendo",
        "Corte ENE de EOL + UFV e EVT; geração esperada EOL + UFV e hidráulica dos conjuntos vertendo na hora.",
        "Divide o corte ENE de EOL + UFV mais o EVT pela geração esperada de EOL + UFV mais "
        "a geração hidráulica realizada + EVT dos conjuntos com EVT positivo na hora.",
    ),
    "2": (
        "2 - EVT, parque hidráulico completo",
        "Corte ENE de EOL + UFV e EVT; geração esperada EOL + UFV e de todo o parque hidráulico da base.",
        "Divide o corte ENE de EOL + UFV mais o EVT pela geração esperada de EOL + UFV mais "
        "a geração hidráulica realizada + EVT de todos os conjuntos hidráulicos da base.",
    ),
    "3": (
        "3 - EOL + UFV",
        "Eólica e solar juntas, sem EVT nem geração hidráulica.",
        "Divide o corte ENE de EOL + UFV pela geração esperada conjunta de EOL + UFV.",
    ),
    "4": (
        "4 - Rateio por fonte",
        "Eólica e solar em pools separados, sem EVT nem geração hidráulica.",
        "Divide o corte ENE da fonte pela geração esperada da mesma fonte.",
    ),
}
_PERIMETRO = {
    "A": "Aplica a taxa do pool nacional (SIN).",
    "B": "Aplica a taxa do subsistema do ativo quando há descolamento horário de PLD. "
         "Sem descolamento identificado, aplica a taxa nacional, inclusive na ausência de PLD completo.",
}


def _linhas_premissas(codigos=CENARIOS_CP45, *, horario=True):
    yield ("Atual", "Sem rateio", "Atual observado",
           "Corte por razão energética (ENE) observado no ONS, dividido pela geração esperada do ativo.")
    for codigo in codigos:
        if codigo == "Atual":
            continue
        grupo, perimetro = codigo
        nome, pool, regra = _PREMISSAS[grupo]
        yield (nome, pool, f"{codigo} - {CENARIOS_CP45[codigo]['perimetro']}",
               f"{regra} {_PERIMETRO[perimetro]}")
    if not horario:
        return
    yield ("Leitura da planilha", "Uma linha por ativo, fonte, subsistema e hora.", "Corte (%)",
           "Curtailment do cenário em MWh dividido pela geração esperada do ativo naquela hora. "
           "Em branco quando a geração esperada não é positiva.")
    yield ("Descolamento PLD", "Quatro submercados", "Sim / Não / Sem dados",
           "Sim se os quatro preços estiverem disponíveis e houver diferença; Não se forem iguais; "
           "Sem dados se faltar algum preço.")


def _classificar_pld(pld, horas):
    """Distingue horas sem os quatro PLDs para exibir sem alterar a simulação."""
    colunas_pld = list(MAPA_COLUNAS_SUBMERCADO.values())
    instantes = pd.to_datetime(pld["DIN_INSTANTE"], errors="raise")
    numeros = pld[colunas_pld].apply(pd.to_numeric, errors="coerce")
    completo = np.isfinite(numeros.to_numpy(dtype=float, na_value=np.nan)).all(axis=1)
    existe_descolamento = pld["DESCOLAMENTO_HORARIO"].fillna(False).to_numpy(dtype=bool)
    situacao = np.where(completo, np.where(existe_descolamento, "Sim", "Não"), "Sem dados")
    return pd.Series(situacao, index=instantes).reindex(horas).fillna("Sem dados")


def _cabecalho(folha, nomes, larguras, ultima_linha):
    folha.auto_filter.ref = f"A1:{get_column_letter(len(nomes))}{ultima_linha}"
    celulas = []
    for i, (nome, largura) in enumerate(zip(nomes, larguras, strict=True), start=1):
        folha.column_dimensions[get_column_letter(i)].width = largura
        celula = WriteOnlyCell(folha, value=nome)
        celula.font = Font(bold=True)
        celulas.append(celula)
    folha.append(celulas)


def _formatar(folha, valor, formato):
    celula = WriteOnlyCell(folha, value=valor)
    celula.number_format = formato
    return celula


def _rotulo(folha, valor):
    celula = WriteOnlyCell(folha, value=valor)
    celula.data_type = "s"
    return celula


def gerar_excel_horario_cp45(base_horaria, pld_aberto):
    """Escreve resultados no grão horário da base de cenários, sem agregar usinas distintas."""
    if base_horaria.empty:
        raise ValueError("O recorte selecionado não tem resultados horários.")
    if len(base_horaria) > LIMITE_LINHAS_CP45:
        raise ValueError("O recorte excede o limite de linhas de uma aba do Excel. Selecione um período menor.")

    instantes = pd.to_datetime(base_horaria["din_instante"], errors="raise")
    if instantes.isna().any() or not instantes.eq(instantes.dt.floor("h")).all():
        raise ValueError("A base da CP45 contém instantes que não estão na frequência horária.")
    if base_horaria.duplicated(_CHAVE).any():
        raise ValueError("A base contém linhas horárias repetidas para o mesmo ativo, subsistema e fonte.")

    dados = base_horaria[[*_CHAVE, "geracao_esperada_mwh", *_CORTES]].sort_values(_CHAVE)
    horas = pd.DatetimeIndex(instantes.unique())
    status = _classificar_pld(pld_aberto, horas).to_dict()
    calendario = {
        ts: (f"H{1 if ts.month <= 6 else 2}/{ts.year}", ts.date(), ts.time())
        for ts in horas
    }

    arquivo = Workbook(write_only=True)
    folha = arquivo.create_sheet("Resultados horários")
    folha.freeze_panes = "E2"
    _cabecalho(folha, COLUNAS_EXCEL_CP45, (13, 14, 10, 40, 13, 10, 22, 25, 27, 17, *(24,)*16), len(dados) + 1)
    for ts, ativo, subsistema, fonte, esperado, atual, *cenarios in dados.itertuples(index=False, name=None):
        semestre, dia, hora = calendario[ts]
        def percentual(corte):
            return _formatar(folha, corte / esperado if esperado > 0 else None, "0.00%")

        linha = [
            semestre, _formatar(folha, dia, "dd/mm/yyyy"), _formatar(folha, hora, "hh:mm"),
            _rotulo(folha, ativo), subsistema, fonte, status[ts], atual, esperado, percentual(atual),
        ]
        for corte in cenarios:
            linha.extend((percentual(corte), corte))
        folha.append(linha)

    _escrever_premissas(arquivo, _linhas_premissas())
    buffer = BytesIO()
    arquivo.save(buffer)
    return buffer.getvalue()


def _escrever_premissas(arquivo, linhas):
    premissas = arquivo.create_sheet("Premissas")
    premissas.freeze_panes = "A2"
    linhas = list(linhas)
    _cabecalho(premissas, COLUNAS_PREMISSAS_CP45, (35, 55, 32, 85), len(linhas) + 1)
    alinhamento = Alignment(wrap_text=True, vertical="center")
    for idx, linha in enumerate(linhas, start=2):
        premissas.row_dimensions[idx].height = 62
        celulas = [_rotulo(premissas, valor) for valor in linha]
        for celula in celulas:
            celula.alignment = alinhamento
        premissas.append(celulas)


def gerar_excel_grafico_cp45(resumo, *, escopo, selecao, periodo, metrica, codigo_cenario=None):
    """Exporta as séries do gráfico, sem recalcular cortes ou criar meses ausentes."""
    mensal = codigo_cenario is not None
    base = resumo
    if mensal:
        base = base.loc[base["codigo"].isin(("Atual", codigo_cenario))]
    base = base.sort_values(["mes_referencia", "ordem"] if mensal else ["ordem"])

    colunas = {
        "codigo": "Código",
        "cenario": "Cenário",
        "perimetro": "Rateio",
        "geracao_esperada_gwh": "Geração esperada (GWh)",
        "curtailment_gwh": "Curtailment (GWh)",
        "corte_pct": "Corte (%)",
        "diferenca_atual_gwh": "Curtailment vs. Atual (GWh)",
        "diferenca_atual_pp": "Taxa de corte vs. Atual (p.p.)",
    }
    if mensal:
        colunas = {"mes_rotulo": "Mês", **colunas}

    arquivo = Workbook(write_only=True)
    folha = arquivo.create_sheet("Evolução mensal" if mensal else "Comparação dos cenários")
    folha.freeze_panes = "A2"
    larguras = ((14,) if mensal else ()) + (12, 44, 24, 25, 22, 14, 29, 30)
    _cabecalho(folha, colunas.values(), larguras, len(base) + 1)
    for valores in base[list(colunas)].itertuples(index=False, name=None):
        linha = []
        for coluna, valor in zip(colunas, valores, strict=True):
            if pd.isna(valor):
                linha.append(None)
            elif coluna == "corte_pct":
                linha.append(_formatar(folha, valor / 100, "0.00%"))
            elif isinstance(valor, str):
                linha.append(_rotulo(folha, valor))
            else:
                linha.append(_formatar(folha, valor, "#,##0.00"))
        folha.append(linha)

    codigos_presentes = set(base["codigo"])
    codigos = [c for c in CENARIOS_CP45 if c in codigos_presentes]
    notas = [
        ("Filtros do gráfico", f"{escopo}: {selecao}", "Período aplicado", periodo),
        ("Métrica exibida", metrica, "", "A planilha também registra a outra métrica e as diferenças em relação ao cenário Atual."),
        ("Leitura da planilha", "Uma linha por mês e cenário." if mensal else "Uma linha por cenário.",
         "Corte (%)", "Curtailment dividido pela geração esperada no recorte. As diferenças são em GWh e pontos percentuais (p.p.)."),
    ]
    _escrever_premissas(arquivo, [*_linhas_premissas(codigos, horario=False), *notas])
    buffer = BytesIO()
    arquivo.save(buffer)
    return buffer.getvalue()
