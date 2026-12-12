import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from auditoria import Auditoria  # noqa: E402
from cadastro import Cadastro  # noqa: E402
from configuracao import Config  # noqa: E402
from criptografia import ResultadoCripto  # noqa: E402
from utilidades import sha256_arquivo  # noqa: E402


class EnviadorFalso:
    def __init__(self, falhar=()):
        self.falhar = set(falhar)
        self.enviados = []  # (destinatario, sha_anexo)

    def enviar(self, dest, assunto, corpo, anexo, proibir_sha=None):
        if dest in self.falhar:
            return False, 3, "SMTP indisponível"
        self.enviados.append((dest, sha256_arquivo(anexo)))
        return True, 1, ""


class CifradorFalso:
    """Simula o Cifrador: grava um .enc diferente do original e registra as chamadas."""
    def __init__(self, falhar=False):
        self.falhar, self.chamadas = falhar, []

    def __call__(self, pubkey, entrada, saida, **kw):
        self.chamadas.append(Path(pubkey).name)
        if self.falhar:
            return ResultadoCripto(False, "Cifrador retornou código 1")
        Path(saida).write_bytes(b"ENC:" + Path(pubkey).name.encode() + Path(entrada).read_bytes()[::-1])
        return ResultadoCripto(True, "ok", sha256_arquivo(saida))


@pytest.fixture
def cfg(tmp_path):
    for d in ("chaves_publicas", "entrada", "config"):
        (tmp_path / d).mkdir()
    return Config(base=tmp_path, smtp_tentativas=2, smtp_from="csirt.teste@inst.org")


def montar_planilha(cfg, linhas):
    cols = ["UNIDADE", "NOME_RESPONSAVEL", "EMAIL_RESPONSAVEL", "CHAVE_PUBLICA", "EMAIL_UNIDADE",
            "FINGERPRINT_ESPERADO", "ATIVO"]
    pd.DataFrame([{c: l.get(c, "") for c in cols} for l in linhas]).to_excel(cfg.planilha, index=False)


def criar_chave(cfg, nome, conteudo=None):
    p = cfg.dir_chaves / nome
    p.write_text(conteudo or f"-----BEGIN PUBLIC KEY-----\n{nome}\n-----END PUBLIC KEY-----\n")
    return p


def criar_relatorio(cfg, nome, texto="DADOS FICTICIOS"):
    p = cfg.dir_entrada / nome
    p.write_text(texto + nome)
    return p


def linha(unidade, responsavel, chave, **extra):
    d = dict(UNIDADE=unidade, NOME_RESPONSAVEL=responsavel,
             EMAIL_RESPONSAVEL=f"{responsavel.lower().replace(' ', '.')}@inst.org",
             CHAVE_PUBLICA=chave, EMAIL_UNIDADE=f"un.{unidade.lower()}@inst.org")
    d.update(extra)
    return d


@pytest.fixture
def aud(cfg):
    return Auditoria(cfg.db_path)


def carregar(cfg):
    return Cadastro.carregar(cfg.planilha, cfg.dir_chaves, validar_certificados=False)
