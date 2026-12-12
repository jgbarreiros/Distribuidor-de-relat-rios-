# -*- coding: utf-8 -*-
"""
Integração com o Elasticsearch do Notifica (consulta / prepara).

Credenciais NÃO ficam no código: vêm de .streamlit/secrets.toml ou de variáveis
de ambiente (NOTIFICA_ES_HOST, NOTIFICA_ES_API_KEY_ID, NOTIFICA_ES_API_KEY,
NOTIFICA_ES_VERIFY_CERTS, NOTIFICA_ES_CA_CERTS).
"""
from __future__ import annotations

import csv
import io
import os
import re

# Nomes dos índices (configuráveis por variável de ambiente)
INDICE_NOTIFICADOS = os.environ.get("NOTIFICA_INDICE_NOTIFICADOS", "notificados")
INDICE_USUARIOS = os.environ.get("NOTIFICA_INDICE_USUARIOS", "usuarios")

CONSULTA_FIELDS = ["user_login", "user_email", "password", "url", "notificado"]
PREPARA_FIELDS = [
    "data_notificacao", "user_name", "user_login", "user_email",
    "password", "url", "setor_nome", "unidade_nome", "regiao_sigla",
]


# ----------------------------------------------------------------------------
# Configuração / conexão
# ----------------------------------------------------------------------------
def resolve_config(secrets: dict | None = None) -> dict:
    """Junta configuração do secrets.toml (prioridade) e variáveis de ambiente."""
    secrets = secrets or {}
    env = os.environ

    def pick(key, env_name, default=""):
        return str(secrets.get(key) or env.get(env_name) or default)

    verify = secrets.get("verify_certs", env.get("NOTIFICA_ES_VERIFY_CERTS", "false"))
    return {
        "host": pick("host", "NOTIFICA_ES_HOST"),
        "api_key_id": pick("api_key_id", "NOTIFICA_ES_API_KEY_ID"),
        "api_key": pick("api_key", "NOTIFICA_ES_API_KEY"),
        "verify_certs": str(verify).strip().lower() in {"1", "true", "yes", "sim"},
        "ca_certs": pick("ca_certs", "NOTIFICA_ES_CA_CERTS"),
    }


def get_client(config: dict):
    if not (config.get("host") and config.get("api_key_id") and config.get("api_key")):
        raise RuntimeError(
            "Credenciais do Elasticsearch não configuradas "
            "(host, api_key_id e api_key)."
        )
    from elasticsearch import Elasticsearch  # import tardio: app abre mesmo sem a lib

    kwargs = {
        "hosts": [config["host"]],
        "api_key": (config["api_key_id"], config["api_key"]),
        "verify_certs": config.get("verify_certs", False),
    }
    if config.get("verify_certs") and config.get("ca_certs"):
        kwargs["ca_certs"] = config["ca_certs"]
    if not config.get("verify_certs"):
        try:
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        except Exception:
            pass
    return Elasticsearch(**kwargs)


# ----------------------------------------------------------------------------
# Normalização
# ----------------------------------------------------------------------------
def normalize_login(user_login: str) -> str:
    """123.456.789-00 -> 12345678900 ; 12.34 56.78 -> 12345678"""
    try:
        return user_login.replace(".", "").replace("-", "").replace(" ", "")
    except Exception:
        return user_login


def normalize_email(email: str) -> str:
    return email.strip().lower() if email else ""


# ----------------------------------------------------------------------------
# Entrada: registros do conversor ou TXT já gerado
# ----------------------------------------------------------------------------
_MANGLED_RE = re.compile(r"^([^:@\s]+):([^:@\s]{1,2})@")


def _fix_mangled(value: str) -> str:
    """Conserta e-mails vindos quebrados da planilha: fulano.sil:va@x -> fulano.silva@x"""
    return _MANGLED_RE.sub(r"\1\2@", value or "")


def _make_record(login: str, email: str, password: str, url: str) -> dict:
    login, email = _fix_mangled((login or "").strip()), _fix_mangled((email or "").strip())
    # e-mail nunca deve ir no campo login (normalize_login o corromperia)
    if "@" in login:
        email = email or login
        login = ""
    return {"login": login, "email": email, "password": password, "url": (url or "").strip()}


def from_converter_records(records: list[dict]) -> list[dict]:
    return [_make_record(r.get("login", ""), r.get("email", ""), r.get("password", ""), r.get("url", ""))
            for r in records]


_WEBMAIL_RE = re.compile(r"^Login:\s*(.+?),\s*Senha:\s*(.*),Plaintext;\s*$")


_EMAIL_LOGIN_RE = re.compile(r"^([^:@\s]+(?::[^:@\s]{1,2})?@[^:@\s]+):(.*)$")
_NUM_LOGIN_RE = re.compile(r"^(\d+):(.*)$")


def _parse_url_line(line: str):
    """URL:Login:Senha. A URL pode ter esquema, porta e caminho; a senha pode ter ':'."""
    scheme = ""
    rest = line
    m = re.match(r"^([a-zA-Z][a-zA-Z0-9+.-]*://)(.*)$", line)
    if m:
        scheme, rest = m.group(1), m.group(2)
    tokens = rest.split(":")
    if len(tokens) < 3:
        return None
    url = scheme + tokens[0]
    idx = 1
    # porta (até 5 dígitos, opcionalmente seguida de /caminho) — matrícula tem 8 dígitos
    if len(tokens) >= 4 and re.fullmatch(r"\d{1,5}(/.*)?", tokens[1]):
        url += ":" + tokens[1]
        idx = 2
    remainder = ":".join(tokens[idx:])
    m = _EMAIL_LOGIN_RE.match(remainder) or _NUM_LOGIN_RE.match(remainder)
    if m:
        ident, pwd = m.group(1), m.group(2)
    else:
        parts = remainder.split(":", 1)
        if len(parts) < 2:
            return None
        ident, pwd = parts
    return url, ident, pwd


def parse_txt(text: str) -> list[dict]:
    """Lê o TXT gerado pelo conversor (formatos 1 a 4 e modo automático)."""
    mode = None
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            low = line.lower()
            if low.startswith("[login: email"):
                mode = "webmail"
            elif low.startswith("[login,email"):
                mode = "csv"
            elif low.startswith("[url:"):
                mode = "url"
            continue

        m = _WEBMAIL_RE.match(line)
        if m and mode in (None, "webmail"):
            out.append(_make_record(m.group(1), "", m.group(2), ""))
            continue
        if mode == "csv":
            parts = line.split(",")
            if len(parts) >= 4:
                out.append(_make_record(parts[0], parts[1], ",".join(parts[2:-1]), parts[-1]))
            continue
        parsed = _parse_url_line(line)
        if parsed:
            url, ident, pwd = parsed
            out.append(_make_record(ident, "", pwd, url))
    return out


# ----------------------------------------------------------------------------
# Consulta (índice de notificados)
# ----------------------------------------------------------------------------
def buscar_urls_notificadas(es, login: str, email: str) -> list[str]:
    norm_login = normalize_login(login) if login else ""
    norm_email = normalize_email(email)
    if not norm_login and not norm_email:
        return []
    should = []
    if norm_login:
        should.append({"match_phrase": {"user_login": norm_login}})
    if norm_email:
        should.append({"match_phrase": {"user_email": norm_email}})
    resp = es.search(
        index=INDICE_NOTIFICADOS,
        query={"bool": {"should": should, "minimum_should_match": 1}},
        size=1000,  # o padrão (10) poderia perder notificações antigas do mesmo usuário
    )
    return [h["_source"].get("url", "-") for h in resp["hits"]["hits"]]


def url_key(u: str) -> str:
    """Chave de comparação/exibição da URL: só o host, em minúsculas.
    https://portal.exemplo.org/acesso -> portal.exemplo.org"""
    u = re.sub(r"^[a-z][a-z0-9+.-]*://", "", (u or "").strip().lower())
    u = re.split(r"[/?#]", u, maxsplit=1)[0]
    u = u.split("@")[-1]
    return re.sub(r":\d+$", "", u)


def processar(es, records: list[dict], progress=None) -> list[dict]:
    """
    Para cada registro: consulta se já foi notificado (índice de notificados) e busca os
    dados do usuário no SIEM (índice de usuários). Devolve uma linha por registro.
    """
    cache: dict = {}
    rows = []
    total = len(records)
    for i, r in enumerate(records, 1):
        key = (r["login"], r["email"])
        if key not in cache:
            known = {url_key(u) for u in buscar_urls_notificadas(es, *key)}
            cache[key] = (known, buscar_usuario_siem(es, *key))
        known, info = cache[key]

        if not r["url"]:
            # vazamento sem URL: só conta como notificado se já houve notificação também sem URL
            notificado = bool(known & {"", "-"})
        else:
            notificado = url_key(r["url"]) in known

        rows.append({
            "found": bool(info),
            "user_name": info["user_name"] if info else "",
            "user_login": r["login"] or (info["user_login"] if info else ""),
            "user_email": info["user_email"] if info else r["email"],
            "password": r["password"],
            "url": r["url"],
            "setor_nome": info["setor_nome"] if info else "",
            "unidade_nome": info["unidade_nome"] if info else "",
            "regiao_sigla": info["regiao_sigla"] if info else "",
            "notificado": notificado,
        })
        if progress:
            progress(i, total)
    return rows


def rows_to_prepara(rows: list[dict], include_notified: bool = False) -> list[dict]:
    """Linhas no formato do prepara.csv: encontrados no SIEM e (por padrão) ainda não notificados."""
    return [
        {f: r.get(f, "") for f in PREPARA_FIELDS if f != "data_notificacao"} | {"data_notificacao": ""}
        for r in rows if r["found"] and (include_notified or not r["notificado"])
    ]


# ----------------------------------------------------------------------------
# Prepara (índice de usuários do SIEM)
# ----------------------------------------------------------------------------
def _get(src: dict, *path) -> str:
    cur = src
    for p in path:
        if not isinstance(cur, dict) or p not in cur:
            return "-"
        cur = cur[p]
    return cur


def buscar_usuario_siem(es, login: str, email: str):
    should = []
    if login:
        should.append({"match_phrase": {"user.id": normalize_login(login)}})
    if email:
        should.append({"match_phrase": {"user.email": email}})
    if not should:
        return None
    resp = es.search(index=INDICE_USUARIOS, query={"bool": {"should": should}})
    hits = resp["hits"]["hits"]
    if not hits:
        return None
    src = hits[0]["_source"]
    uid = _get(src, "user", "id")
    return {
        "user_login": "" if uid in ("-", None) else str(uid),
        "user_name": _get(src, "user", "nome"),
        "user_email": _get(src, "user", "email"),
        "setor_nome": _get(src, "setor", "nome"),
        "unidade_nome": _get(src, "unidade", "nome"),
        "regiao_sigla": _get(src, "regiao", "sigla"),
    }


# ----------------------------------------------------------------------------
# Inserção (índice de notificados): marca os usuários como notificados
# ----------------------------------------------------------------------------
def inserir_notificados(es, rows: list[dict], data_notificacao: str, progress=None):
    """
    Insere no índice de notificados as linhas do prepara.csv.
    - Ignora o que já estiver registrado (mesmo usuário + mesma URL), então é seguro
      clicar duas vezes ou reprocessar o mesmo arquivo.
    - Retorna (inseridos, ja_existentes, erros).
    """
    from elasticsearch import helpers

    cache: dict = {}
    batch_seen: set = set()
    actions, ja_existentes = [], 0
    total = len(rows)
    for i, r in enumerate(rows, 1):
        key = (r["user_login"], r["user_email"])
        if key not in cache:
            cache[key] = {url_key(u) for u in buscar_urls_notificadas(es, *key)}
        nurl = url_key(r["url"])
        dedup_key = (normalize_login(r["user_login"]), normalize_email(r["user_email"]), nurl)
        if nurl in cache[key] or dedup_key in batch_seen:
            ja_existentes += 1
        else:
            batch_seen.add(dedup_key)
            actions.append({
                "_index": INDICE_NOTIFICADOS,
                "_source": {
                    "data_notificacao": data_notificacao,
                    "user_name": r["user_name"],
                    "user_login": normalize_login(r["user_login"]),
                    "user_email": r["user_email"],
                    "password": r["password"],
                    "url": r["url"],
                    "setor_nome": r["setor_nome"],
                    "unidade_nome": r["unidade_nome"],
                    "regiao_sigla": r["regiao_sigla"],
                },
            })
        if progress:
            progress(i, total)

    inseridos, erros = 0, []
    if actions:
        inseridos, errs = helpers.bulk(es, actions, raise_on_error=False, stats_only=False)
        for e in errs:
            erros.append(str(e)[:300])
    return inseridos, ja_existentes, erros


# ----------------------------------------------------------------------------
def rows_to_csv(rows: list[dict], fieldnames: list[str]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()
