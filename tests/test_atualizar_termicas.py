from io import BytesIO

import pandas as pd
import pytest

from scripts import atualizar_termicas as a
from src import coleta_termicas as t


def fonte(mes, *, com_fom=False, duplicar=False):
    dados = pd.DataFrame({
        t.INSTANTE: [mes.start_time] * 3,
        t.SUBSISTEMA: [" NE ", "NE", "SE"],
        "cod_usinaplanejamento": [1, 2, None],
        "ceg": ["UTE.A", "UTE.A", "UTE.B"],
        "nom_usina": ["A P1", "A P2", "B"],
        "val_verifgeracao": ["11.5", "0", "20.7"],
    })
    if com_fom:
        dados["val_despfom"] = [0.0, None, 10.0]
    if duplicar:
        dados = pd.concat([dados, dados.iloc[[0]]], ignore_index=True)
    f = BytesIO()
    dados.to_parquet(f, index=False)
    return f.getvalue(), {"source_url": "https://example.invalid/ons.parquet"}


def test_snapshot_publicado_e_reexecucao_idempotente(tmp_path):
    antigo, atual = [pd.Period(s, "M") for s in ["2025-05", "2026-10"]]
    cargas = {m: fonte(m, com_fom=m == atual) for m in (antigo, atual)}
    carregar = lambda _session, m: cargas[m]
    man = a.executar(tmp_path, [antigo, atual], atual, carregar)
    dados = t.ler_snapshot_mes(antigo, man, tmp_path)
    assert dados["val_despfom"].isna().all()
    assert dados["_usina_id"].tolist() == ["ONS:1", "ONS:2", "CEG:UTE.B"]
    assert dados["val_verifgeracao"].tolist() == [11.5, 0, 20.7]
    assert man["files"][str(atual)]["has_out_of_merit_dispatch"] is True
    assert man["files"][str(antigo)]["has_out_of_merit_dispatch"] is False
    assert man["files"][str(atual)]["hours_by_subsystem"] == {"NE": 1, "SE": 1}
    antes = (tmp_path / "manifest.json").stat().st_mtime_ns
    assert a.executar(tmp_path, [atual, antigo], atual, carregar) == man
    assert (tmp_path / "manifest.json").stat().st_mtime_ns == antes
    path = tmp_path / f"{atual}.parquet"
    path.write_bytes(path.read_bytes() + b"alterado")
    with pytest.raises(ValueError, match="divergente"):
        t.ler_snapshot_mes(atual, man, tmp_path)


def test_lote_com_duplicata_nao_publica(tmp_path):
    outubro, novembro = [pd.Period(s, "M") for s in ["2026-10", "2026-11"]]
    anterior = a.executar(tmp_path, [outubro], novembro, lambda _, m: fonte(m))
    with pytest.raises(ValueError, match="inconsistentes"):
        a.executar(tmp_path, [outubro, novembro], novembro,
                   lambda _, m: fonte(m, com_fom=True, duplicar=m == novembro))
    assert t.abrir_manifesto(tmp_path)[0] == anterior
    assert not (tmp_path / "2026-11.parquet").exists()
    assert not t.ler_snapshot_mes(outubro, anterior, tmp_path)["val_despfom"].notna().any()


def test_corrente_ausente_nao_vira_zero_e_fechado_falha(tmp_path):
    outubro, novembro = [pd.Period(s, "M") for s in ["2026-10", "2026-11"]]

    def falta(_, mes):
        if mes == novembro:
            raise a.MesIndisponivel()
        return fonte(mes)

    man = a.executar(tmp_path, [outubro, novembro], novembro, falta)
    assert man["unavailable_current_month"] == ["2026-11"]
    assert set(man["files"]) == {"2026-10"}
    with pytest.raises(a.MesIndisponivel):
        a.executar(tmp_path, [novembro], novembro + 1, falta)
    assert t.abrir_manifesto(tmp_path)[0] == man
    assert [str(m) for m in a.recentes(novembro)] == ["2026-08", "2026-09", "2026-10", "2026-11"]
