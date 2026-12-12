"""Funções auxiliares: hash, validação de e-mail e remoção segura de temporários."""
import hashlib
import os
import re
import shutil
from pathlib import Path

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def sha256_arquivo(caminho) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


def email_valido(valor: str) -> bool:
    return bool(valor and _EMAIL.match(valor.strip()))


def remover_seguro(caminho) -> None:
    """Sobrescreve (1 passada) e remove. Melhor esforço: em SSD, sistemas com
    journaling/copy-on-write ou snapshots a sobrescrita NÃO garante destruição
    física. Por isso os temporários ficam em pasta 0700 e contêm apenas o
    arquivo já cifrado (.enc), nunca o relatório original."""
    p = Path(caminho)
    if not p.exists():
        return
    if p.is_dir():
        for filho in p.rglob("*"):
            if filho.is_file():
                remover_seguro(filho)
        shutil.rmtree(p, ignore_errors=True)
        return
    try:
        tamanho = p.stat().st_size
        with open(p, "r+b") as f:
            f.write(b"\x00" * tamanho)
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        pass
    try:
        p.unlink()
    except OSError:
        pass
