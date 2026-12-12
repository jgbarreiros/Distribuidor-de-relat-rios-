#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Conversor de vazamentos - Processamento LOCAL de planilhas XLSX para TXT.
Usado pela equipe de resposta a incidentes (CSIRT) no Notifica.

Dependências:
    pip install openpyxl pillow streamlit

Uso (Terminal/Tkinter):
    python conversor.py

Uso (Streamlit Web):
    streamlit run app.py
"""

from __future__ import annotations

import os
import re
import sys
from collections import Counter
from pathlib import Path

# Biblioteca para manipulação de arquivos Excel (.xlsx)
from openpyxl import load_workbook

# Tenta carregar as bibliotecas de Interface Gráfica (GUI - Tkinter)
try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    GUI_AVAILABLE = True
except ImportError:
    GUI_AVAILABLE = False

# Tenta carregar o suporte a processamento de imagens (PIL/Pillow) para carregar a Logo
try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False


# Domínio institucional: só e-mails @DOMINIO entram (configurável por variável de ambiente)
DOMINIO = os.environ.get("NOTIFICA_DOMINIO", "exemplo.org").strip().lower()

# Mapeamento das abas legadas/antigas (Servirá de fallback caso a aba "Geral" não exista)
SHEETS = {
    "webmail.exemplo.org": "webmail",
    "ead.exemplo.org": "ead",
    "portal.exemplo.org": "portal",
    "externo-exemplo.org": "externo",
}

# URLs padrão associadas aos serviços mapeados
URLS = {
    "ead": "https://ead.exemplo.org",
    "portal": "https://portal.exemplo.org",
    "externo": "https://externo.exemplo.org",
}


def clean(value) -> str:
    """
    Converte o valor de uma célula para texto (string), tratando nulos
    e removendo casas decimais de números inteiros que vêm como float.
    """
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value)).strip()
    return str(value).strip()


def normalize_header(value) -> str:
    """
    Normaliza textos e cabeçalhos para facilitar a identificação automática das colunas,
    removendo acentuação, caracteres especiais e convertendo para minúsculas.
    """
    text = clean(value).lower()
    text = (
        text.replace("á", "a")
        .replace("à", "a")
        .replace("ã", "a")
        .replace("â", "a")
        .replace("é", "e")
        .replace("ê", "e")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ô", "o")
        .replace("õ", "o")
        .replace("ú", "u")
        .replace("ç", "c")
    )
    return re.sub(r"[^a-z0-9]+", "", text)


def clean_matricula(value: str) -> str:
    """
    Remove pontos, traços e espaços da matrícula para padronização no formato numérico limpo.
    """
    if not value:
        return ""
    return str(value).replace(".", "").replace("-", "").replace(" ", "").strip()


def is_valid_matricula(value: str) -> bool:
    """
    Valida se a string enviada (após limpeza de pontuação) possui exatamente 8 dígitos numéricos.
    """
    cleaned = clean_matricula(value)
    return bool(re.fullmatch(r"\d{8}", cleaned))


def find_columns(ws) -> dict[str, int]:
    """
    Varre as primeiras linhas da planilha para identificar dinamicamente os índices
    das colunas relevantes com base em sinônimos.
    """
    aliases = {
        "domain": {"dominio", "agrupamento", "sistema", "dominioagrupamento"},
        "user": {
            "login", "usuario", "usuário", "user", "username",
            "matricula", "identificador", "email", "e-mail", "mail",
            "cpf", "cnpj", "documento", "conta"
        },
        "email": {"email", "e-mail", "mail", "enderecoemail", "endereçoemail"},
        "password": {
            "senha", "password", "pass", "passwd", "credencial"
        },
        "url": {"url", "site", "endereco", "endereço", "link"},
    }

    normalized_aliases = {
        key: {normalize_header(x) for x in values}
        for key, values in aliases.items()
    }

    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 10), values_only=True):
        found = {}
        for idx, value in enumerate(row, start=1):
            h = normalize_header(value)
            for field, options in normalized_aliases.items():
                if h in options and field not in found:
                    found[field] = idx

        if "password" in found and ("user" in found or "email" in found):
            return found

    if ws.max_column >= 2:
        return {"user": 1, "password": 2}

    return {}


def extract_geral(ws):
    """
    Processa e extrai dados especificamente da aba 'GERAL'.
    Aplica validações estritas de matrícula (8 dígitos), e-mail institucional (@DOMINIO)
    e filtragem de registros indesejados (ex: candidatos).
    """
    cols = find_columns(ws)
    records = []
    errors = []

    user_col = cols.get("user") or cols.get("email")
    password_col = cols.get("password")
    url_col = cols.get("url")
    domain_col = cols.get("domain")

    if not user_col or not password_col:
        errors.append("Aba Geral: Não foi possível identificar colunas de usuário e senha.")
        return records, errors

    for row_number in range(1, ws.max_row + 1):
        user = clean(ws.cell(row_number, user_col).value)
        password = clean(ws.cell(row_number, password_col).value)
        url = clean(ws.cell(row_number, url_col).value) if url_col else ""
        domain = clean(ws.cell(row_number, domain_col).value) if domain_col else ""

        if not user and not password:
            continue

        normalized_user = normalize_header(user)
        normalized_domain = normalize_header(domain)
        normalized_url = normalize_header(url)

        if row_number <= 10 and (
            normalized_user in {"login", "usuario", "user", "email", "matricula"} or 
            normalize_header(password) in {"senha", "password"}
        ):
            continue

        if "candidato" in normalized_domain or "candidato" in normalized_url:
            continue

        if not user or not password:
            continue

        if len(user) > 80 or len(password) > 80:
            errors.append(f"Geral - linha {row_number}: texto muito longo descartado.")
            continue

        if "@" in user:
            if ("@" + DOMINIO) not in user.lower():
                errors.append(f"Geral - linha {row_number}: E-mail externo ignorado ({user}).")
                continue
        else:
            cleaned = clean_matricula(user)
            if not is_valid_matricula(cleaned):
                errors.append(f"Geral - linha {row_number}: Matrícula inválida ({user}).")
                continue
            user = cleaned

        records.append({
            "kind": "geral",
            "login": user,
            "email": user if "@" in user else "",
            "password": password,
            "url": url or domain,
            "row": row_number,
        })

    return records, errors


def extract_sheet(ws, kind: str):
    """
    Extrai dados de abas individuais/antigas (módulo de fallback).
    """
    cols = find_columns(ws)
    records = []
    errors = []

    user_col = cols.get("user") or cols.get("email")
    email_col = cols.get("email")
    password_col = cols.get("password")

    if not user_col or not password_col:
        errors.append(f"{ws.title}: não foi possível identificar colunas de usuário e senha.")
        return records, errors

    header_user_terms = {
        "login", "usuario", "user", "username", "matricula",
        "email", "mail", "cpf", "cnpj", "documento", "identificador"
    }
    header_pass_terms = {"senha", "password", "pass", "passwd", "credencial"}

    for row_number in range(1, ws.max_row + 1):
        user = clean(ws.cell(row_number, user_col).value)
        password = clean(ws.cell(row_number, password_col).value)

        if not user and not password:
            continue

        normalized_user = normalize_header(user)
        normalized_pass = normalize_header(password)

        if row_number <= 10 and (
            normalized_user in header_user_terms or normalized_pass in header_pass_terms
        ):
            continue

        if len(user) > 80 or len(password) > 80:
            errors.append(f"{ws.title} - linha {row_number}: texto muito longo descartado.")
            continue

        if not user:
            errors.append(f"{ws.title} - linha {row_number}: usuário/e-mail vazio.")
            continue

        if not password:
            errors.append(f"{ws.title} - linha {row_number}: senha vazia.")
            continue

        email = clean(ws.cell(row_number, email_col).value) if email_col else ""

        if "@" in user:
            if ("@" + DOMINIO) not in user.lower():
                errors.append(f"{ws.title} - linha {row_number}: E-mail externo ignorado.")
                continue
        else:
            cleaned = clean_matricula(user)
            if not is_valid_matricula(cleaned):
                errors.append(f"{ws.title} - linha {row_number}: Matrícula inválida.")
                continue
            user = cleaned

        records.append({
            "kind": kind,
            "login": user,
            "email": email or (user if "@" in user else ""),
            "password": password,
            "url": URLS.get(kind, ""),
            "row": row_number,
        })

    return records, errors


# logins que são conta de sistema/lixo, não pessoa: não vale a pena procurar no SIEM
GENERIC_LOGINS = {
    "admin", "administrator", "administrador", "root", "user", "usuario", "test", "teste", "guest",
    "false", "true", "null", "none", "nan",
}


def clean_url(raw) -> tuple[str, bool]:
    """
    Limpa a URL de um vazamento em TXT. Retorna (url_limpa, descartada).
      - "sem url" / vazio            -> ("", False)
      - credenciais ou lixo na URL   -> ("", True)   (o registro é mantido, sem URL)
      - remove ID de sessão (;jsessionid=...), query string e "sobras" depois de ':' no caminho
    """
    u = (raw or "").strip().lstrip(":").strip()
    if not u or u == "-" or normalize_header(u) in {"semurl", "na", "null", "none", "nan"}:
        return "", False
    u = re.sub(r"[;:]jsessionid=\S*", "", u, flags=re.I)
    m = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*://)?([^/?#\s]*)(.*)$", u)
    scheme, authority, rest = m.group(1) or "", m.group(2), m.group(3)
    host = authority.split(":")[0].lower()
    # "@" na URL = credenciais embutidas (ou id de app Android); sem TLD alfabético = lixo
    if "@" in authority or not re.search(r"\.[a-z]{2,24}$", host):
        return "", True
    rest = re.split(r"[?#]", rest, maxsplit=1)[0].split(":")[0].strip()
    return f"{scheme}{authority}{rest}", False


def extract_txt(text: str, source: str = "", user_to_email: bool = True):
    """
    Lê TXT de vazamento no formato  "Login | Senha | URL"  (uma linha por registro).
    Mesmas regras das planilhas: só entram matrícula (8 dígitos) e e-mail @DOMINIO.
    Com user_to_email, logins que parecem nome de usuário (sem "@", ex.: "maria.souza")
    viram "login@DOMINIO", para serem conferidos no SIEM.
    Retorna (registros, avisos). Os avisos são resumidos (uma mensagem por tipo).
    """
    records, errors = [], []
    skipped, seen = Counter(), set()
    bad_urls = guessed = 0

    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip().lstrip("\ufeff")
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 3:
            skipped["linha fora do formato Login | Senha | URL"] += 1
            continue
        login, url_raw = parts[0], parts[-1]
        password = "|".join(parts[1:-1]).strip()

        if normalize_header(login) in {"login", "usuario", "user", "email", "matricula"} and \
                normalize_header(password) in {"senha", "password"}:
            continue  # cabeçalho
        if not login or not password:
            skipped["login ou senha vazio"] += 1
            continue
        if len(login) > 80 or len(password) > 200:
            skipped["texto muito longo"] += 1
            continue

        if "@" in login:
            if ("@" + DOMINIO) not in login.lower():
                skipped["e-mail externo"] += 1
                continue
            ident = email = login
        else:
            matricula = clean_matricula(login)
            if is_valid_matricula(matricula):
                ident, email = matricula, ""
            elif (user_to_email and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", login)
                  and re.search(r"[A-Za-z]", login)):
                low = login.lower()
                if low in GENERIC_LOGINS:
                    skipped["login genérico (admin, user, false...)"] += 1
                    continue
                if re.search(r"\.[a-z]{2}$", low) or re.search(r"\.(com|net|org|gov|edu|mil|info|biz)$", low):
                    skipped["login terminado em domínio/país (.tr, .com...)"] += 1
                    continue
                ident = email = f"{login}@{DOMINIO}"
                guessed += 1
            else:
                skipped["login que não é matrícula nem e-mail institucional"] += 1
                continue

        url, discarded = clean_url(url_raw)
        key = (ident.lower(), password, url.lower())
        if key in seen:
            skipped["linha repetida"] += 1
            continue
        seen.add(key)
        bad_urls += discarded
        records.append({
            "kind": "txt", "login": ident, "email": email,
            "password": password, "url": url, "row": n,
        })

    label = f"TXT {source}".strip()
    if skipped:
        detail = "; ".join(f"{k}: {v}" for k, v in skipped.most_common())
        errors.append(f"{label}: {sum(skipped.values())} linha(s) ignorada(s) — {detail}.")
    if bad_urls:
        errors.append(f"{label}: {bad_urls} URL(s) inválida(s) ou com credenciais embutidas descartada(s) "
                      "(o registro foi mantido, sem URL).")
    if guessed:
        errors.append(f"{label}: {guessed} login(s) sem domínio receberam '@{DOMINIO}' para consulta no SIEM "
                      "(palpite: os que não existirem aparecem como NÃO ENCONTRADO).")
    return records, errors


def load_csirt_workbook(filename: str):
    """
    Carrega a planilha Excel do CSIRT e aplica a LÓGICA DE PRIORIDADE:
    Se a aba 'Geral' estiver presente, apenas ela é processada.
    """
    wb = load_workbook(filename, read_only=True, data_only=True)

    records = []
    errors = []
    counts = {"webmail": 0, "ead": 0, "portal": 0, "externo": 0, "geral": 0}
    found_sheets = []

    actual = {str(name).strip().lower(): name for name in wb.sheetnames}
    source_name = Path(filename).name

    if "geral" in actual:
        ws_name = actual["geral"]
        found_sheets.append(ws_name)
        sheet_records, sheet_errors = extract_geral(wb[ws_name])
        for r in sheet_records:
            r["source"] = source_name
        records.extend(sheet_records)
        errors.extend(sheet_errors)
        counts["geral"] = len(sheet_records)
    else:
        for expected, kind in SHEETS.items():
            actual_name = actual.get(expected.lower())
            if not actual_name:
                errors.append(f"Aba não encontrada: {expected}")
                continue

            found_sheets.append(actual_name)
            ws = wb[actual_name]
            sheet_records, sheet_errors = extract_sheet(ws, kind)
            for r in sheet_records:
                r["source"] = source_name
            records.extend(sheet_records)
            errors.extend(sheet_errors)
            counts[kind] += len(sheet_records)

    wb.close()
    return records, errors, counts, found_sheets


def format_records(records, mode: str) -> list[str]:
    """
    Formata a lista de registros extraídos em strings organizadas.
    """
    output = []

    if mode == "auto":
        webmail_records = [r for r in records
                           if r["kind"] in {"webmail", "externo"} or (r["kind"] == "txt" and not r["url"])]
        url_records = [r for r in records
                       if r["kind"] in {"ead", "portal", "geral"} or (r["kind"] == "txt" and r["url"])]

        if webmail_records and url_records:
            output.append("# === EXTRAÇÃO: WEBMAIL / EXTERNO ===")
            output.append("[Login: email, Senha: **,Plaintext;]")
            for r in webmail_records:
                identifier = r["email"] if r["email"] else r["login"]
                if identifier:
                    output.append(f"Login: {identifier}, Senha: {r['password']},Plaintext;")

            output.append("\n# === EXTRAÇÃO: SISTEMAS / URL ===")
            output.append("[URL:Login:Senha]")
            for r in url_records:
                if r["url"]:
                    output.append(f"{r['url']}:{r['login']}:{r['password']}")
        elif webmail_records:
            output.append("[Login: email, Senha: **,Plaintext;]")
            for r in webmail_records:
                identifier = r["email"] if r["email"] else r["login"]
                if identifier:
                    output.append(f"Login: {identifier}, Senha: {r['password']},Plaintext;")
        else:
            output.append("[URL:Login:Senha]")
            for r in url_records:
                if r["url"]:
                    output.append(f"{r['url']}:{r['login']}:{r['password']}")

    elif mode == "1":
        output.append("[Login: email, Senha: **,Plaintext;]")
        for r in records:
            identifier = r["email"] if r["email"] else r["login"]
            if not identifier:
                continue
            output.append(f"Login: {identifier}, Senha: {r['password']},Plaintext;")

    elif mode == "2":
        output.append("[Login,Email,Senha,URL]")
        for r in records:
            output.append(f"{r['login']},{r['email']},{r['password']},{r['url']}")

    elif mode == "3":
        output.append("[URL:Email:Senha]")
        for r in records:
            if not r["url"]:
                continue
            identifier = r["email"] if r["email"] else r["login"]
            output.append(f"{r['url']}:{identifier}:{r['password']}")

    elif mode == "4":
        output.append("[URL:Login:Senha]")
        for r in records:
            if not r["url"]:
                continue
            output.append(f"{r['url']}:{r['login']}:{r['password']}")

    return output


def write_txt(path: str, lines: list[str]):
    """
    Grava as linhas formatadas no arquivo TXT final utilizando codificação UTF-8.
    """
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
        f.write("\n")


if GUI_AVAILABLE:
    class CSIRTApp(tk.Tk):
        """Interface desktop em Tkinter para execução autônoma."""
        COLOR_BG = "#0f172a"
        COLOR_SURFACE = "#1e293b"
        COLOR_SURFACE_ALT = "#334155"
        COLOR_PRIMARY = "#0284c7"
        COLOR_PRIMARY_HOVER = "#0369a1"
        COLOR_TEXT = "#f8fafc"
        COLOR_TEXT_MUTED = "#94a3b8"
        COLOR_SUCCESS = "#10b981"
        COLOR_TEXT_AREA = "#020617"

        def __init__(self):
            super().__init__()
            self.title("CSIRT")
            self.geometry("820x760")
            self.minsize(760, 680)
            self.configure(bg=self.COLOR_BG)

            self.input_files: list[str] = []
            self.input_var = tk.StringVar()
            self.output_var = tk.StringVar(value="vazamento_processado_csirt.txt")
            self.mode_var = tk.StringVar(value="auto")
            self.status_var = tk.StringVar(value="Aguardando seleção de planilha(s)...")
            self.logo_image = None

            self.apply_styles()
            self.build_ui()

        def apply_styles(self):
            style = ttk.Style(self)
            style.theme_use("clam")
            style.configure(".", background=self.COLOR_BG, foreground=self.COLOR_TEXT, font=("Segoe UI", 10))
            style.configure("TLabelframe", background=self.COLOR_SURFACE, borderColor=self.COLOR_SURFACE_ALT, borderWidth=1, relief="flat")
            style.configure("TLabelframe.Label", background=self.COLOR_SURFACE, foreground=self.COLOR_PRIMARY, font=("Segoe UI", 10, "bold"))
            style.configure("TLabel", background=self.COLOR_SURFACE, foreground=self.COLOR_TEXT)
            style.configure("Muted.TLabel", background=self.COLOR_SURFACE, foreground=self.COLOR_TEXT_MUTED)
            style.configure("HeaderTitle.TLabel", background=self.COLOR_BG, foreground=self.COLOR_TEXT, font=("Segoe UI", 16, "bold"))
            style.configure("HeaderSub.TLabel", background=self.COLOR_BG, foreground=self.COLOR_TEXT_MUTED, font=("Segoe UI", 10))
            style.configure("TEntry", fieldbackground=self.COLOR_BG, foreground=self.COLOR_TEXT, bordercolor=self.COLOR_SURFACE_ALT, insertcolor=self.COLOR_TEXT, padding=6)
            style.configure("TButton", background=self.COLOR_SURFACE_ALT, foreground=self.COLOR_TEXT, font=("Segoe UI", 9, "bold"), padding=(12, 6))
            style.map("TButton", background=[("active", self.COLOR_PRIMARY), ("disabled", "#1e293b")], foreground=[("disabled", "#64748b")])
            style.configure("Primary.TButton", background=self.COLOR_PRIMARY, foreground="#ffffff", font=("Segoe UI", 11, "bold"), padding=(20, 10))
            style.map("Primary.TButton", background=[("active", self.COLOR_PRIMARY_HOVER), ("disabled", "#1e293b")], foreground=[("disabled", "#64748b")])
            style.configure("TRadiobutton", background=self.COLOR_SURFACE, foreground=self.COLOR_TEXT, font=("Segoe UI", 9))
            style.map("TRadiobutton", foreground=[("active", self.COLOR_PRIMARY)], background=[("active", self.COLOR_SURFACE)])

        def build_ui(self):
            pad_x = 16
            header_frame = tk.Frame(self, bg=self.COLOR_BG)
            header_frame.pack(fill="x", padx=pad_x, pady=(16, 12))

            logo_label = tk.Label(header_frame, bg=self.COLOR_BG)
            logo_loaded = False
            script_dir = Path(__file__).parent.resolve()
            possible_logos = ["logo.png", "logo.jpg", "logo.jpeg"]
            logo_path = next((script_dir / name for name in possible_logos if (script_dir / name).exists()), None)

            if PIL_AVAILABLE and logo_path:
                try:
                    img = Image.open(logo_path).convert("RGBA").resize((54, 54), Image.Resampling.LANCZOS)
                    self.logo_image = ImageTk.PhotoImage(img)
                    logo_label.configure(image=self.logo_image)
                    logo_loaded = True
                except Exception:
                    pass

            if not logo_loaded:
                logo_label.configure(text="🛡️", font=("Segoe UI", 20, "bold"), fg=self.COLOR_PRIMARY, bg=self.COLOR_BG)
            logo_label.pack(side="left", padx=(0, 12))

            header_text_frame = tk.Frame(header_frame, bg=self.COLOR_BG)
            header_text_frame.pack(side="left", fill="y")
            ttk.Label(header_text_frame, text="CSIRT", style="HeaderTitle.TLabel").pack(anchor="w")
            ttk.Label(header_text_frame, text="Módulo de processamento de vazamentos interno", style="HeaderSub.TLabel").pack(anchor="w")

            file_frame = ttk.LabelFrame(self, text="  Planilhas de Entrada (XLSX)  ")
            file_frame.pack(fill="x", padx=pad_x, pady=6, ipady=4)
            ttk.Entry(file_frame, textvariable=self.input_var).pack(side="left", fill="x", expand=True, padx=(12, 8), pady=10)
            ttk.Button(file_frame, text="Buscar Planilhas", command=self.select_input).pack(side="right", padx=(0, 12), pady=10)

            sheets_frame = ttk.LabelFrame(self, text="  Mapeamento de Abas Detectadas  ")
            sheets_frame.pack(fill="x", padx=pad_x, pady=6, ipady=4)
            ttk.Label(sheets_frame, text="⚠ Regra Ativa: A aba 'Geral' tem prioridade. Outras serão ignoradas se ela existir.", style="Muted.TLabel").pack(anchor="w", padx=12, pady=(6,0))

            sheets_grid = tk.Frame(sheets_frame, bg=self.COLOR_SURFACE)
            sheets_grid.pack(fill="x", padx=12, pady=6)

            self.sheet_labels = {}
            sheet_items = [
                ("geral", "⭐ Geral (Prioridade Máxima)"),
                ("webmail", "webmail.exemplo.org"),
                ("ead", "ead.exemplo.org"),
                ("portal", "portal.exemplo.org"),
                ("externo", "externo-exemplo.org"),
            ]

            for idx, (kind, label_text) in enumerate(sheet_items):
                r, c = divmod(idx, 2)
                lbl = ttk.Label(sheets_grid, text=f"⚪ {label_text}", style="Muted.TLabel")
                lbl.grid(row=r, column=c, sticky="w", padx=10, pady=4)
                self.sheet_labels[kind] = lbl

            format_frame = ttk.LabelFrame(self, text="  Formato de Exportação TXT  ")
            format_frame.pack(fill="x", padx=pad_x, pady=6, ipady=2)

            formats = [
                ("auto", "⚡ Automático — Identificar e criar seções conforme os formatos de extração"),
                ("1", "Formato 1 — Webmail/Externo (Login: email/matrícula, Senha: ...,Plaintext;)"),
                ("2", "Formato 2 — CSV Padrão (Login,Email,Senha,URL)"),
                ("3", "Formato 3 — Mapeamento URL (URL:Email/Matrícula:Senha)"),
                ("4", "Formato 4 — Mapeamento Direto (URL:Login:Senha)"),
            ]

            for value, text in formats:
                ttk.Radiobutton(format_frame, text=text, value=value, variable=self.mode_var).pack(anchor="w", padx=14, pady=2)

            output_frame = ttk.LabelFrame(self, text="  Arquivo de Saída Unificado  ")
            output_frame.pack(fill="x", padx=pad_x, pady=6, ipady=4)

            ttk.Entry(output_frame, textvariable=self.output_var).pack(side="left", fill="x", expand=True, padx=(12, 8), pady=8)
            ttk.Button(output_frame, text="Salvar em...", command=self.select_output).pack(side="right", padx=(0, 12), pady=8)

            btn_container = tk.Frame(self, bg=self.COLOR_BG)
            btn_container.pack(fill="x", padx=pad_x, pady=10)

            self.process_button = ttk.Button(btn_container, text="▶ PROCESSAR E CONVERTER", style="Primary.TButton", command=self.process)
            self.process_button.pack(fill="x", ipady=2)

            result_frame = ttk.LabelFrame(self, text="  Relatório de Processamento  ")
            result_frame.pack(fill="both", expand=True, padx=pad_x, pady=(0, 6))

            self.result_text = tk.Text(
                result_frame, height=7, wrap="word", bg=self.COLOR_TEXT_AREA, fg=self.COLOR_TEXT,
                insertbackground=self.COLOR_TEXT, selectbackground=self.COLOR_PRIMARY,
                selectforeground="#ffffff", relief="flat", font=("Consolas", 9), state="disabled"
            )
            self.result_text.pack(fill="both", expand=True, padx=8, pady=8)

            status_bar = tk.Frame(self, bg=self.COLOR_SURFACE, height=26)
            status_bar.pack(fill="x", side="bottom")

            self.status_lbl = tk.Label(status_bar, textvariable=self.status_var, bg=self.COLOR_SURFACE, fg=self.COLOR_TEXT_MUTED, font=("Segoe UI", 9), anchor="w")
            self.status_lbl.pack(fill="x", padx=12, pady=3)

        def select_input(self):
            filenames = filedialog.askopenfilenames(
                title="Selecionar planilha(s) CSIRT",
                filetypes=[("Planilhas Excel", "*.xlsx"), ("Todos os arquivos", "*.*")]
            )
            if filenames:
                self.input_files = list(filenames)
                self.input_var.set(self.input_files[0] if len(self.input_files) == 1 else f"{len(self.input_files)} planilhas selecionadas")
                self.inspect_sheets()

        def select_output(self):
            filename = filedialog.asksaveasfilename(
                title="Salvar TXT CSIRT Unificado",
                defaultextension=".txt",
                initialfile="resultado_csirt.txt",
                filetypes=[("Arquivo TXT", "*.txt")],
            )
            if filename:
                self.output_var.set(filename)

        def inspect_sheets(self):
            try:
                has_geral = False
                found_any = set()

                for fname in self.input_files:
                    wb = load_workbook(fname, read_only=True, data_only=True)
                    actual = {str(name).strip().lower() for name in wb.sheetnames}
                    wb.close()
                    if "geral" in actual:
                        has_geral = True
                    found_any.update(actual)

                if has_geral:
                    self.sheet_labels["geral"].configure(text="🟢 ⭐ GERAL (Ativa)", foreground=self.COLOR_SUCCESS)
                    for k in ["webmail", "ead", "portal", "externo"]:
                        self.sheet_labels[k].configure(text=f"⏸️ {k} (Ignorada)", foreground=self.COLOR_TEXT_MUTED)
                else:
                    self.sheet_labels["geral"].configure(text="⚪ Geral (ausente)", foreground=self.COLOR_TEXT_MUTED)
                    for expected, kind in SHEETS.items():
                        if expected.lower() in found_any:
                            self.sheet_labels[kind].configure(text=f"🟢 {expected}", foreground=self.COLOR_SUCCESS)
                        else:
                            self.sheet_labels[kind].configure(text=f"⚪ {expected} (ausente)", foreground=self.COLOR_TEXT_MUTED)

                self.status_var.set(f"{len(self.input_files)} planilha(s) pronta(s) para processamento.")
            except Exception as exc:
                self.status_var.set("Erro ao verificar estrutura da(s) planilha(s).")
                messagebox.showerror("Erro de Leitura", f"Não foi possível ler os arquivos.\n\n{exc}")

        def set_result(self, text: str):
            self.result_text.configure(state="normal")
            self.result_text.delete("1.0", "end")
            self.result_text.insert("1.0", text)
            self.result_text.configure(state="disabled")

        def process(self):
            if not self.input_files:
                messagebox.showwarning("Atenção", "Selecione ao menos uma planilha XLSX de entrada.")
                return

            output_file = self.output_var.get().strip()
            mode = self.mode_var.get()

            if not output_file:
                messagebox.showwarning("Atenção", "Informe o nome/local do TXT de saída.")
                return

            if not output_file.lower().endswith(".txt"):
                output_file += ".txt"
                self.output_var.set(output_file)

            self.process_button.configure(state="disabled")
            self.status_var.set("Processando planilhas com segurança...")
            self.update_idletasks()

            try:
                all_records = []
                all_errors = []
                total_counts = {"webmail": 0, "ead": 0, "portal": 0, "externo": 0, "geral": 0}

                for fname in self.input_files:
                    records, errors, counts, _ = load_csirt_workbook(fname)
                    all_records.extend(records)
                    all_errors.extend([f"[{Path(fname).name}] {e}" for e in errors])
                    for k, v in counts.items():
                        total_counts[k] += v

                lines = format_records(all_records, mode)

                if len(lines) == 0 or (len(lines) == 1 and lines[0].startswith("#")):
                    raise ValueError("Nenhum registro válido foi encontrado para conversão.")

                write_txt(output_file, lines)

                valid_line_count = len([l for l in lines if l and not l.startswith("#") and not l.startswith("[")])

                summary = [
                    "============================================================",
                    "   RELATÓRIO DE PROCESSAMENTO LOCAL UNIFICADO — CSIRT",
                    "============================================================",
                    f"Arquivos Lidos  : {len(self.input_files)} planilha(s)",
                    f"Formato Saída   : Modo {mode}",
                    "------------------------------------------------------------",
                    f"Geral (Prior.)  : {total_counts.get('geral', 0)} registros",
                    f"Webmail         : {total_counts['webmail']} registros",
                    f"EAD             : {total_counts['ead']} registros",
                    f"Portal       : {total_counts['portal']} registros",
                    f"Externo         : {total_counts['externo']} registros",
                    "------------------------------------------------------------",
                    f"Total Lidos     : {sum(total_counts.values())} registros",
                    f"Linhas em TXT   : {valid_line_count} registros gerados",
                    f"Ocorrências     : {len(all_errors)} alertas/erros",
                    "------------------------------------------------------------",
                    f"Destino TXT     : {Path(output_file).resolve()}",
                    "============================================================",
                ]

                if all_errors:
                    summary.append("\nALERTAS E INCONSISTÊNCIAS DETECTADAS:")
                    summary.extend(f" • {e}" for e in all_errors[:100])
                    if len(all_errors) > 100:
                        summary.append(f" • ... e mais {len(all_errors) - 100} alertas omitidos.")

                report_text = "\n".join(summary)
                self.set_result(report_text)
                self.status_var.set("✅ Conversão concluída com sucesso!")
                messagebox.showinfo("Sucesso", f"Arquivo TXT gerado com sucesso!\n\nRegistros gerados: {valid_line_count}")

            except Exception as exc:
                self.status_var.set("❌ Erro durante o processamento.")
                self.set_result(f"ERRO DE PROCESSAMENTO:\n{exc}")
                messagebox.showerror("Erro de Processamento", str(exc))

            finally:
                self.process_button.configure(state="normal")


def main():
    if GUI_AVAILABLE:
        app = CSIRTApp()
        app.mainloop()
    else:
        print("GUI (Tkinter) não está disponível. Execute via Streamlit ou use o módulo em Python.")


if __name__ == "__main__":
    main()