"""Importa os certificados (chaves públicas AC interna) dos responsáveis para o Distribuidor.

- Lê os arquivos da pasta de origem (padrão: chaves/), em .cco (base64 sem cabeçalho),
  PEM ou DER. Recusa qualquer arquivo com chave privada.
- Identifica o responsável pela matrícula do certificado (campo UID), não pelo nome do arquivo.
- Grava cada certificado em PEM em chaves_publicas/<MATRICULA>.pem, formato lido na cifra.
  Nunca sobrescreve um certificado
  diferente já existente.
- Preenche CHAVE_PUBLICA na planilha para o responsável com o mesma matrícula, só onde está vazia.
- Lista: Unidades com certificado válido, vencido, faltando, e certificados sem responsável.
- Sem --gravar apenas simula; com --gravar faz backup da planilha antes de salvar.

Uso:
    python3 importar_chaves.py [--origem chaves] [--gravar]
"""
import argparse
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import load_workbook

import certificados

BASE = Path(__file__).resolve().parent
EXTENSOES = {".cco", ".cer", ".crt", ".pem", ".der"}


def _dig(s) -> str:
    return re.sub(r"\D", "", str(s or ""))


def ler_origem(origem: Path):
    """[(arquivo, InfoCert, der)], [(arquivo, erro)]"""
    ok, erros = [], []
    for f in sorted(Path(origem).iterdir()):
        if not f.is_file() or f.suffix.lower() not in EXTENSOES:
            continue
        try:
            der = certificados.ler_der(f.read_bytes())
            info = certificados.analisar(der)
            if not info.matricula:
                raise ValueError("certificado sem matrícula (campo UID)")
            ok.append((f, info, der))
        except (ValueError, RuntimeError, UnicodeDecodeError) as e:
            erros.append((f, str(e)))
    return ok, erros


def importar(origem, dir_chaves, planilha, gravar: bool, agora=None):
    agora = agora or datetime.now(timezone.utc)
    certs, erros = ler_origem(Path(origem))
    por_matricula = {}
    for f, info, der in certs:
        if info.matricula in por_matricula and por_matricula[info.matricula][1].sha256_der != info.sha256_der:
            # Dois certificados do mesma matrícula: fica o de validade mais longa.
            if info.fim <= por_matricula[info.matricula][1].fim:
                continue
        por_matricula[info.matricula] = (f, info, der)

    dir_chaves = Path(dir_chaves)
    gravados, conflitos = [], []
    for matricula, (f, info, der) in sorted(por_matricula.items()):
        destino = dir_chaves / f"{matricula}.pem"
        pem = certificados.der_para_pem(der)
        if destino.exists():
            if destino.read_bytes() == pem:
                continue
            conflitos.append((matricula, destino.name))
            continue
        gravados.append((matricula, destino.name))
        if gravar:
            dir_chaves.mkdir(parents=True, exist_ok=True)
            fd = os.open(destino, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            with os.fdopen(fd, "wb") as h:
                h.write(pem)

    wb = load_workbook(planilha)
    ws = wb.active
    cab = [str(c.value or "").strip().upper() for c in ws[1]]
    idx = {c: i + 1 for i, c in enumerate(cab)}
    linhas, usados, preenchidos, divergentes = [], set(), [], []
    for r in range(2, ws.max_row + 1):
        unidade = ws.cell(r, idx["UNIDADE"]).value
        if not unidade:
            continue
        nome = ws.cell(r, idx["NOME_COMPLETO"]).value if "NOME_COMPLETO" in idx else None
        nome = nome or ws.cell(r, idx["NOME_RESPONSAVEL"]).value or ""
        matricula_fmt = ws.cell(r, idx["MATRICULA"]).value if "MATRICULA" in idx else ""
        matricula = _dig(matricula_fmt)
        reg = por_matricula.get(matricula) if matricula else None
        status, detalhe = "SEM CERTIFICADO", ""
        if reg:
            usados.add(matricula)
            info = reg[1]
            bloq, avisos = certificados.problemas(info, matricula, agora)
            vencido = any("VENCIDO" in x for x in bloq + avisos)
            status = "BLOQUEADO" if bloq and not vencido else ("VENCIDO" if vencido else ("BLOQUEADO" if bloq else "OK"))
            detalhe = "; ".join(bloq + avisos) or f"válido até {info.fim:%d/%m/%Y}"
            atual = str(ws.cell(r, idx["CHAVE_PUBLICA"]).value or "").strip()
            novo = f"{matricula}.pem"
            if not atual:
                ws.cell(r, idx["CHAVE_PUBLICA"], novo)
                preenchidos.append(unidade)
            elif atual != novo:
                divergentes.append((unidade, atual, novo))
        linhas.append({"unidade": unidade, "nome": nome, "matricula": matricula_fmt or "", "status": status, "detalhe": detalhe})
    sem_resp = [por_matricula[n][1] for n in sorted(set(por_matricula) - usados)]

    backup = None
    if gravar and preenchidos:
        planilha = Path(planilha)
        backup = planilha.with_name(f"{planilha.stem}.bak-{datetime.now():%Y%m%d-%H%M%S}{planilha.suffix}")
        shutil.copy2(planilha, backup)
        tmp = planilha.with_name(planilha.name + ".tmp")
        wb.save(tmp)
        os.replace(tmp, planilha)
    return {"linhas": linhas, "erros": erros, "gravados": gravados, "conflitos": conflitos,
            "preenchidos": preenchidos, "divergentes": divergentes, "sem_responsavel": sem_resp,
            "backup": backup}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Importa certificados AC interna para chaves_publicas/.")
    ap.add_argument("--origem", default=str(BASE / "chaves"))
    ap.add_argument("--chaves", default=str(BASE / "chaves_publicas"))
    ap.add_argument("--planilha", default=str(BASE / "config" / "integrantes.xlsx"))
    ap.add_argument("--gravar", action="store_true")
    a = ap.parse_args(argv)
    res = importar(a.origem, a.chaves, a.planilha, a.gravar)

    grupos = {"OK": [], "VENCIDO": [], "BLOQUEADO": [], "SEM CERTIFICADO": []}
    for ln in res["linhas"]:
        grupos[ln["status"]].append(ln)
    titulos = {"OK": "Prontos para cifrar", "VENCIDO": "Certificado VENCIDO (será usado com aviso; recomendável renovar)",
               "BLOQUEADO": "Certificado com problema", "SEM CERTIFICADO": "Sem certificado na pasta"}
    for k in ("OK", "VENCIDO", "BLOQUEADO", "SEM CERTIFICADO"):
        if grupos[k]:
            print(f"\n{titulos[k]}: {len(grupos[k])}")
            for ln in grupos[k]:
                print(f"  {ln['unidade']:<22} {ln['nome'][:40]:<40} matrícula {ln['matricula']:<11} {ln['detalhe']}")
    if res["sem_responsavel"]:
        print("\nCertificados sem responsável na planilha: "
              + ", ".join(f"{i.cn} (matrícula {i.matricula})" for i in res["sem_responsavel"]))
    for f, e in res["erros"]:
        print(f"[AVISO] {f.name}: {e}")
    for matricula, nome in res["conflitos"]:
        print(f"[AVISO] chaves_publicas/{nome} já existe com outro conteúdo (não sobrescrito)")
    for unidade, atual, novo in res["divergentes"]:
        print(f"[AVISO] {unidade}: CHAVE_PUBLICA já é '{atual}' (o certificado importado seria '{novo}'); mantido")
    print(f"\nArquivos PEM {'gravados' if a.gravar else 'a gravar'}: {len(res['gravados'])} | "
          f"CHAVE_PUBLICA {'preenchida' if a.gravar else 'a preencher'}: {len(res['preenchidos'])}")
    if not a.gravar:
        print("SIMULAÇÃO: nada foi gravado. Use --gravar para aplicar.")
    elif res["backup"]:
        print(f"Backup da planilha: {res['backup']}")


if __name__ == "__main__":
    main()
