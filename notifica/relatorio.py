# -*- coding: utf-8 -*-
"""
Gera o relatório "EXPOSIÇÃO DE DADOS SENSÍVEIS" (CSIRT) a partir do
template_relatorio.docx, preenchendo:
  - a tabela de usuários (#, E-mail, Password sanitizada, Nome, Setor)
  - a lista "Sistemas da organização envolvidos"
  - a lista "Sistemas externos envolvidos"
O restante do documento (cabeçalho, recomendações, TLP, rodapé) é mantido intacto.
"""
from __future__ import annotations

import copy
import io
import re

from docx import Document
from docx.oxml.ns import qn

import os as _os

_DOMINIO = _os.environ.get("NOTIFICA_DOMINIO", "exemplo.org").strip().lower()
ORG_SUFFIXES = (f".{_DOMINIO}",)
ORG_EXACT = {_DOMINIO}


# ----------------------------------------------------------------------------
# Regras de negócio
# ----------------------------------------------------------------------------
def sanitize_password(pw: str) -> str:
    """Padrão do site: 2 primeiros + 2 últimos caracteres visíveis (Br******07).
    O miolo mascarado é limitado a 16 caracteres (hashes longos não estouram a tabela)."""
    pw = pw or ""
    n = len(pw)
    if n <= 4:
        return "*" * n
    return pw[:2] + "*" * min(n - 4, 16) + pw[-2:]


def host_of(url: str) -> str | None:
    """Extrai o host de uma URL; devolve None para o que não é site
    (ids de app Android, URL com credenciais, domínio de login do Windows etc.)."""
    low = (url or "").strip().lower()
    if not low or low.startswith("android://"):
        return None
    m = re.match(r"^[a-z][a-z0-9+.-]*://(.*)$", low)
    rest = m.group(1) if m else low
    authority = re.split(r"[/?#]", rest, maxsplit=1)[0]
    if "@" in authority:  # credenciais embutidas na URL
        return None
    host = authority.split(":")[0]
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,24}", host):  # precisa terminar em TLD alfabético
        return None
    if host.startswith(("com.", "br.com.")):  # ex.: com.google.android.gm
        return None
    if host.startswith("externo-" + _DOMINIO.split(".")[0]):  # rótulo do domínio de login, não é site
        return None
    return host


def is_org_host(host: str) -> bool:
    return host in ORG_EXACT or host.endswith(ORG_SUFFIXES)


def split_systems(urls) -> tuple[list[str], list[str]]:
    """(sistemas_org, sistemas_externos) como 'https://host', ordenados por tamanho."""
    org, ext = set(), set()
    for u in urls:
        h = host_of(u)
        if not h:
            continue
        (org if is_org_host(h) else ext).add("https://" + h)
    key = lambda s: (len(s), s)
    return sorted(org, key=key), sorted(ext, key=key)


def build_user_rows(prepara_rows: list[dict]) -> list[dict]:
    """Uma linha por usuário+senha (as várias URLs vão para as listas de sistemas)."""
    seen, out = set(), []
    for r in prepara_rows:
        email = r.get("user_email") if r.get("user_email") not in (None, "", "-") else r.get("user_login", "")
        key = (str(email).lower(), r.get("password", ""))
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "email": email,
            "password": sanitize_password(r.get("password", "")),
            "nome": r.get("user_name", "-"),
            "setor": r.get("setor_nome", "-"),
        })
    return out


# ----------------------------------------------------------------------------
# Manipulação do .docx
# ----------------------------------------------------------------------------
def _para_text(p) -> str:
    return "".join(t.text or "" for t in p.iter(qn("w:t")))


def _set_cell(tc, text: str, align: str, size: int = 20):
    for shd in tc.findall(".//" + qn("w:shd")):
        shd.getparent().remove(shd)
    p = tc.find(qn("w:p"))
    # tira negrito do parágrafo e do run (a linha clonada vem do cabeçalho)
    for tag in ("w:b", "w:bCs"):
        for el in p.findall(".//" + qn(tag)):
            el.getparent().remove(el)
    for el in p.findall(".//" + qn("w:sz")) + p.findall(".//" + qn("w:szCs")):
        el.set(qn("w:val"), str(size))
    jc = p.find(qn("w:pPr")).find(qn("w:jc"))
    jc.set(qn("w:val"), align)
    run = p.find(qn("w:r"))
    t = run.find(qn("w:t"))
    t.text = text
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def _fill_users_table(doc, users: list[dict]):
    tbl = doc.tables[0]._tbl
    rows = tbl.findall(qn("w:tr"))
    header = rows[-1]  # linha com #, E-mail, Password...
    last = header
    for i, u in enumerate(users, 1):
        tr = copy.deepcopy(header)
        values = [str(i), str(u["email"]), u["password"], str(u["nome"]), str(u["setor"])]
        aligns = ["center", "left", "left", "left", "left"]
        for tc, v, a in zip(tr.findall(qn("w:tc")), values, aligns):
            _set_cell(tc, v, a)
        last.addnext(tr)
        last = tr


def _replace_list(body_children: list, header_text: str, items: list[str], empty_msg: str):
    """Troca os parágrafos-item que seguem o título `header_text`."""
    idx = next(i for i, el in enumerate(body_children) if _para_text(el).strip() == header_text)
    j = idx + 1
    # itens = parágrafos não vazios imediatamente após o título
    while j < len(body_children) and body_children[j].tag == qn("w:p") and _para_text(body_children[j]).strip():
        j += 1
    old = body_children[idx + 1:j]
    proto = copy.deepcopy(old[0])
    anchor = body_children[idx]
    for el in old:
        el.getparent().remove(el)
    for text in (items or [empty_msg]):
        p = copy.deepcopy(proto)
        ts = p.findall(".//" + qn("w:t"))
        ts[0].text = text
        for extra in ts[1:]:
            extra.text = ""
        anchor.addnext(p)
        anchor = p


def build_report(template_path: str, prepara_rows: list[dict]) -> bytes:
    doc = Document(template_path)
    users = build_user_rows(prepara_rows)
    org, ext = split_systems(r.get("url", "") for r in prepara_rows)

    _fill_users_table(doc, users)
    children = list(doc.element.body.iterchildren())
    _replace_list(children, "Sistemas da organização envolvidos:", org, "—")
    children = list(doc.element.body.iterchildren())
    _replace_list(children, "Sistemas externos envolvidos:", ext, "—")

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------------------
# Relatórios por unidade e conversão para PDF
# ----------------------------------------------------------------------------
import os
import shutil
import subprocess
import tempfile
import unicodedata

SEM_UNIDADE = "SEM UNIDADE"


def unidade_label(row: dict) -> str:
    """Rótulo do relatório: 'UN-<UNIDADE>', o mesmo padrão de nome que o Distribuidor espera."""
    v = str(row.get("unidade_nome") or "").strip()
    if v in ("", "-"):
        return SEM_UNIDADE
    v = re.sub(r"^UN[-_ ]+", "", v, flags=re.IGNORECASE).strip()
    return f"UN-{v.upper()}"


def group_by_unidade(prepara_rows: list[dict]) -> dict[str, list[dict]]:
    """{'UN-ALFA': [linhas...], ...} em ordem alfabética (SEM UNIDADE por último)."""
    groups: dict[str, list[dict]] = {}
    for r in prepara_rows:
        groups.setdefault(unidade_label(r), []).append(r)
    return dict(sorted(groups.items(), key=lambda kv: (kv[0] == SEM_UNIDADE, kv[0])))


def count_users(rows: list[dict]) -> int:
    return len(build_user_rows(rows))


def slug(text: str) -> str:
    """UN-SÃO JOÃO -> UN-SAO-JOAO (seguro para nome de arquivo)."""
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-") or "relatorio"


def _soffice_env() -> dict:
    env = os.environ.copy()
    env["SAL_USE_VCLPLUGIN"] = "svp"  # sem interface gráfica
    return env


def find_soffice() -> str | None:
    for name in ("soffice", "libreoffice"):
        path = shutil.which(name)
        if path:
            return path
    return None


def docx_to_pdf(docs: dict[str, bytes], timeout: int = 240) -> dict[str, bytes]:
    """
    Converte vários .docx (nome -> bytes) para PDF com o LibreOffice, em uma única
    chamada (bem mais rápido que uma por arquivo). Retorna nome -> bytes do PDF.
    """
    soffice = find_soffice()
    if not soffice:
        raise RuntimeError(
            "LibreOffice não encontrado. Instale com: sudo apt install libreoffice-writer"
        )
    base = os.path.dirname(os.path.abspath(__file__))
    # pasta temporária ao lado do app (visível também para LibreOffice instalado via snap)
    work = tempfile.mkdtemp(prefix="pdf_", dir=base)
    try:
        in_dir, out_dir, profile = (os.path.join(work, d) for d in ("in", "out", "profile"))
        os.makedirs(in_dir)
        os.makedirs(out_dir)
        names = {}
        for i, (label, data) in enumerate(docs.items()):
            fname = f"{i:03d}.docx"
            with open(os.path.join(in_dir, fname), "wb") as f:
                f.write(data)
            names[label] = fname[:-5]
        cmd = [
            soffice, f"-env:UserInstallation=file://{profile}", "--headless",
            "--convert-to", "pdf", "--outdir", out_dir,
            *[os.path.join(in_dir, n + ".docx") for n in names.values()],
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=_soffice_env())
        result = {}
        for label, stem in names.items():
            pdf = os.path.join(out_dir, stem + ".pdf")
            if not os.path.exists(pdf):
                raise RuntimeError(
                    f"Falha ao converter '{label}' para PDF. {(proc.stderr or proc.stdout or '').strip()[:300]}"
                )
            with open(pdf, "rb") as f:
                result[label] = f.read()
        return result
    finally:
        shutil.rmtree(work, ignore_errors=True)


def make_zip(files: dict[str, bytes]) -> bytes:
    """nome_do_arquivo -> bytes  =>  .zip em memória."""
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def safe_filename(label: str) -> str:
    """Mantém o nome da unidade como é (maiúsculas e acentos), tirando só o que o sistema de arquivos não aceita."""
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", label).strip(" .") or "relatorio"


def file_names(labels) -> dict[str, str]:
    """UN-SÃO JOÃO -> 'UN-SÃO JOÃO' (sem extensão); evita nomes repetidos."""
    used, out = set(), {}
    for label in labels:
        base = safe_filename(label)
        name, k = base, 2
        while name.lower() in used:
            name, k = f"{base} ({k})", k + 1
        used.add(name.lower())
        out[label] = name
    return out


def unique_dir(base: str) -> str:
    """Se 'relatorio_notificacao' já existe, usa 'relatorio_notificacao (2)', '(3)'..."""
    base = os.path.abspath(os.path.expanduser(base))
    path, k = base, 2
    while os.path.exists(path):
        path, k = f"{base} ({k})", k + 1
    return path


def build_package(template_path: str, rows: list[dict]) -> dict:
    """Um .docx e um .pdf por unidade. Se o PDF falhar, os .docx continuam disponíveis."""
    groups = group_by_unidade(rows)
    docs = {label: build_report(template_path, rws) for label, rws in groups.items()}
    pkg = {"groups": groups, "docs": docs, "names": file_names(docs), "pdfs": None, "pdf_error": None}
    try:
        pkg["pdfs"] = docx_to_pdf(docs)
    except Exception as e:
        pkg["pdf_error"] = str(e)
    return pkg


def package_files(pkg: dict) -> dict[str, bytes]:
    """nome_do_arquivo -> bytes (todos os .docx e .pdf do pacote)."""
    files = {}
    for label, data in pkg["docs"].items():
        files[pkg["names"][label] + ".docx"] = data
        if pkg["pdfs"]:
            files[pkg["names"][label] + ".pdf"] = pkg["pdfs"][label]
    return files


def package_zip(pkg: dict) -> bytes:
    return make_zip(package_files(pkg))


def save_package(pkg: dict, base_dir: str) -> str:
    """Grava os arquivos numa pasta nova e devolve o caminho dela."""
    out = unique_dir(base_dir)
    os.makedirs(out)
    for name, data in package_files(pkg).items():
        with open(os.path.join(out, name), "wb") as f:
            f.write(data)
    return out
