"""Preenche EMAIL_UNIDADE em config/integrantes.xlsx a partir de config/emails_unidade.csv.

- O CSV (separador ";") tem as colunas UNIDADE e EMAIL_UNIDADE (OBS é opcional e informativa).
- Só preenche células vazias; um e-mail já cadastrado diferente do CSV é apenas avisado.
- Unidade do CSV que não está na planilha, ou da planilha sem e-mail no CSV, é listada.
- Sem --gravar só simula; com --gravar faz backup da planilha antes de salvar.

Uso:
    python3 importar_emails_unidades.py [--gravar]
"""
import argparse
import csv
import os
import shutil
import unicodedata
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

from utilidades import email_valido

BASE = Path(__file__).resolve().parent


def _n(s) -> str:
    return unicodedata.normalize("NFC", str(s or "")).strip().upper()


def ler_csv(caminho) -> dict:
    out = {}
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        for linha in csv.DictReader(f, delimiter=";"):
            unidade, email = _n(linha.get("UNIDADE")), str(linha.get("EMAIL_UNIDADE") or "").strip().lower()
            if not unidade:
                continue
            if not email_valido(email):
                raise SystemExit(f"E-mail inválido no CSV para {unidade}: '{email}'")
            if unidade in out and out[unidade] != email:
                raise SystemExit(f"Unidade repetida no CSV com e-mails diferentes: {unidade}")
            out[unidade] = email
    usados = {}
    for unidade, email in out.items():
        if email in usados:
            raise SystemExit(f"O mesmo e-mail {email} está em {usados[email]} e {unidade}")
        usados[email] = unidade
    return out


def aplicar(planilha, emails: dict, gravar: bool):
    planilha = Path(planilha)
    wb = load_workbook(planilha)
    ws = wb.active
    cab = [str(c.value or "").strip().upper() for c in ws[1]]
    i_c, i_e = cab.index("UNIDADE") + 1, cab.index("EMAIL_UNIDADE") + 1
    preenchidos, divergentes, na_planilha = [], [], set()
    for r in range(2, ws.max_row + 1):
        unidade = _n(ws.cell(r, i_c).value)
        if not unidade:
            continue
        na_planilha.add(unidade)
        novo = emails.get(unidade)
        atual = str(ws.cell(r, i_e).value or "").strip().lower()
        if not novo:
            continue
        if not atual:
            ws.cell(r, i_e, novo)
            preenchidos.append((unidade, novo))
        elif atual != novo:
            divergentes.append((unidade, atual, novo))
    sem_email = sorted(c for c in na_planilha if c not in emails)
    fora = sorted(set(emails) - na_planilha)
    backup = None
    if gravar and preenchidos:
        backup = planilha.with_name(f"{planilha.stem}.bak-{datetime.now():%Y%m%d-%H%M%S}{planilha.suffix}")
        shutil.copy2(planilha, backup)
        tmp = planilha.with_name(planilha.name + ".tmp")
        wb.save(tmp)
        os.replace(tmp, planilha)
    return preenchidos, divergentes, sem_email, fora, backup


def main(argv=None):
    ap = argparse.ArgumentParser(description="Preenche EMAIL_UNIDADE a partir de config/emails_unidade.csv.")
    ap.add_argument("--csv", default=str(BASE / "config" / "emails_unidade.csv"))
    ap.add_argument("--planilha", default=str(BASE / "config" / "integrantes.xlsx"))
    ap.add_argument("--gravar", action="store_true")
    a = ap.parse_args(argv)
    pre, div, sem, fora, backup = aplicar(a.planilha, ler_csv(a.csv), a.gravar)
    print(f"A preencher: {len(pre)}")
    for c, e in pre:
        print(f"  {c:<22} {e}")
    for c, atual, novo in div:
        print(f"  [AVISO] {c}: planilha tem {atual}, CSV tem {novo} (mantido o da planilha)")
    if sem:
        print("Unidades da planilha sem e-mail no CSV: " + ", ".join(sem))
    if fora:
        print("Unidades do CSV que não estão na planilha: " + ", ".join(fora))
    if not a.gravar:
        print("SIMULAÇÃO: nada foi gravado. Use --gravar para salvar.")
    elif backup:
        print(f"Planilha atualizada. Backup: {backup}")


if __name__ == "__main__":
    main()
