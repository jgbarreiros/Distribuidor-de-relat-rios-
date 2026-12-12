import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import importar_emails_unidades as ie  # noqa: E402

BASE = Path(__file__).resolve().parents[1]


def _csv(tmp_path, linhas):
    p = tmp_path / "e.csv"
    p.write_text("UNIDADE;EMAIL_UNIDADE;OBS\n" + "\n".join(linhas) + "\n", encoding="utf-8")
    return p


def test_csv_de_exemplo_do_projeto():
    e = ie.ler_csv(BASE / "config" / "emails_unidade.exemplo.csv")
    assert e == {"ALFA": "un.alfa@exemplo.org", "BRAVO": "un.bravo@exemplo.org",
                 "CHARLIE": "un.charlie@exemplo.org", "SÃO JOÃO": "un.saojoao@exemplo.org"}


def test_csv_invalido_ou_repetido(tmp_path):
    with pytest.raises(SystemExit):
        ie.ler_csv(_csv(tmp_path, ["A;nao-e-email;"]))
    with pytest.raises(SystemExit):
        ie.ler_csv(_csv(tmp_path, ["A;x@exemplo.org;", "B;x@exemplo.org;"]))


def test_so_preenche_vazios_e_avisa_divergencia(tmp_path):
    pl = tmp_path / "p.xlsx"
    pd.DataFrame([{"UNIDADE": "ALFA", "EMAIL_UNIDADE": ""}, {"UNIDADE": "BRAVO", "EMAIL_UNIDADE": "outro@exemplo.org"},
                  {"UNIDADE": "XYZ", "EMAIL_UNIDADE": ""}]).to_excel(pl, index=False)
    e = {"ALFA": "un.alfa@exemplo.org", "BRAVO": "un.bravo@exemplo.org", "ABC": "un.abc@exemplo.org"}
    pre, div, sem, fora, bk = ie.aplicar(pl, e, gravar=False)
    assert pre == [("ALFA", "un.alfa@exemplo.org")] and div[0][0] == "BRAVO"
    assert sem == ["XYZ"] and fora == ["ABC"] and bk is None
    ie.aplicar(pl, e, gravar=True)
    df = pd.read_excel(pl, dtype=str).fillna("")
    assert list(df["EMAIL_UNIDADE"]) == ["un.alfa@exemplo.org", "outro@exemplo.org", ""]
