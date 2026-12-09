"""Decide se a rodada extra precisa coletar o mês recém-encerrado."""
import argparse
from datetime import datetime
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.cobertura_mensal import INICIO_UFV, competencias_snapshot


def planejar(hoje, fontes, *, primeira, raiz=None):
    mes = pd.Period(hoje, "M") - 1
    if not 2024 <= mes.year <= 2026:
        return None
    fontes = tuple(f for f in fontes if f != "UFV" or mes >= INICIO_UFV)
    if not fontes:
        return None
    kwargs = {} if raiz is None else {"raiz": raiz}
    if primeira or any(mes not in competencias_snapshot(f, mes, **kwargs) for f in fontes):
        return str(mes)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fontes", nargs="+", choices=("EOL", "UFV", "EVT", "TERMICAS"), required=True)
    parser.add_argument("--primeira", action="store_true")
    args = parser.parse_args()
    hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    print(planejar(hoje, args.fontes, primeira=args.primeira) or "")


if __name__ == "__main__":
    main()
