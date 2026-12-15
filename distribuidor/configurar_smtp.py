"""Configura o envio AUTENTICADO (servidor de e-mail) em config/.env, sem expor a senha.

- Pergunta servidor, porta e usuário; a senha é lida com getpass (não aparece na tela nem
  vai para o histórico do terminal) e só é gravada em config/.env (permissão 600).
- Porta 587 => STARTTLS; porta 465 => SSL. TLS fica obrigatório: remove a exceção
  SMTP_SEM_TLS_PERMITIDO_PARA e o SMTP_HELO (usados só no relay por IP).
- Faz backup do .env (config/.env.bak-<data>) e roda o diagnóstico de testar_smtp.py,
  que NÃO envia e-mail.

Uso:
    python3 configurar_smtp.py
"""
import getpass
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
ENV = BASE / "config" / ".env"
REMOVER = {"SMTP_SEM_TLS_PERMITIDO_PARA", "SMTP_HELO"}


def atualizar_env(caminho: Path, valores: dict, remover=REMOVER) -> Path:
    """Reescreve o .env trocando/acrescentando chaves e removendo as de `remover`.
    Devolve o caminho do backup (ou None se o .env não existia)."""
    linhas = caminho.read_text(encoding="utf-8").splitlines() if caminho.is_file() else []
    backup = None
    if caminho.is_file():
        backup = caminho.with_name(f".env.bak-{datetime.now():%Y%m%d-%H%M%S}")
        shutil.copy2(caminho, backup)
        os.chmod(backup, 0o600)
    feitos, saida = set(), []
    for ln in linhas:
        chave = ln.split("=", 1)[0].strip() if "=" in ln and not ln.lstrip().startswith("#") else None
        if chave in remover:
            continue
        if chave in valores:
            saida.append(f"{chave}={valores[chave]}")
            feitos.add(chave)
        else:
            saida.append(ln)
    for k, v in valores.items():
        if k not in feitos:
            saida.append(f"{k}={v}")
    tmp = caminho.with_name(".env.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(saida) + "\n")
    os.replace(tmp, caminho)
    os.chmod(caminho, 0o600)
    return backup


def main():
    print("Configuração do envio autenticado (servidor de e-mail). A senha não será exibida.")
    servidor = input("Servidor SMTP (ex.: smtp.exemplo.org): ").strip()
    porta = input("Porta [587]: ").strip() or "587"
    usuario = input("Usuário (ex.: usuario@exemplo.org): ").strip()
    senha = getpass.getpass("Senha: ")
    remetente = input("Remetente (SMTP_FROM) [abuse@exemplo.org]: ").strip() or "abuse@exemplo.org"
    if not (servidor and porta.isdigit() and usuario and senha):
        sys.exit("Dados incompletos: nada foi alterado.")
    if any(c in senha for c in "\n\r"):
        sys.exit("Senha com quebra de linha não é suportada no .env.")
    valores = {"SMTP_SERVER": servidor, "SMTP_PORT": porta, "SMTP_USER": usuario,
               "SMTP_PASSWORD": senha, "SMTP_FROM": remetente,
               "SMTP_USE_TLS": "false" if porta == "465" else "true",
               "SMTP_USE_SSL": "true" if porta == "465" else "false"}
    backup = atualizar_env(ENV, valores)
    senha = None  # noqa: F841 (não manter em memória)
    print(f"[OK] config/.env atualizado (permissão 600)." + (f" Backup: {backup.name}" if backup else ""))
    print("   Exceção 'sem TLS' e SMTP_HELO removidas: o envio autenticado exige TLS.\n")
    print("Diagnóstico (não envia e-mail):")
    os.execv(sys.executable, [sys.executable, str(BASE / "testar_smtp.py")])


if __name__ == "__main__":
    main()
