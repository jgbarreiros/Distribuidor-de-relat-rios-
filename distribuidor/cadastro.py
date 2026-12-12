"""Leitura e validação da planilha de Unidades (um responsável ativo por unidade)."""
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

import certificados
from criptografia import chave_parece_privada
from utilidades import email_valido, sha256_arquivo

OBRIGATORIAS = ["UNIDADE", "NOME_RESPONSAVEL", "EMAIL_RESPONSAVEL", "CHAVE_PUBLICA", "EMAIL_UNIDADE"]
OPCIONAIS = ["FINGERPRINT_ESPERADO", "ATIVO"]
# Colunas informativas (preenchidas pelos importadores); não afetam a validação.
INFO_RESPONSAVEL = ["CARGO", "MATRICULA", "NOME_COMPLETO", "FONTE_RESPONSAVEL", "OBS_RESPONSAVEL",
                    "EXCECAO_MATRICULA_TESTE", "EXCECAO_MATRICULA"]
INFO_UNIDADE = ["REGIAO", "USUARIOS"]
SUFIXOS = ["", ".pub", ".pem", ".crt", ".cer", ".key"]


class ErroCadastro(Exception):
    pass


@dataclass
class Responsavel:
    unidade: str
    nome: str
    email: str
    chave_ref: str
    chave_path: Path = None
    fingerprint: str = ""
    fingerprint_esperado: str = ""
    info: dict = field(default_factory=dict)
    cert: object = None  # certificados.InfoCert, quando a chave foi lida


@dataclass
class Unidade:
    nome: str
    email_unidade: str = ""
    info: dict = field(default_factory=dict)
    responsaveis: list = field(default_factory=list)  # ativos, deduplicados
    problemas: list = field(default_factory=list)
    avisos: list = field(default_factory=list)
    # Exceção de TESTE (coluna EXCECAO_MATRICULA_TESTE=sim): aceita certificado de outro matrícula,
    # mas só para "Só criptografar (teste)"; o envio real fica bloqueado.
    somente_teste: bool = False
    # Exceção do operador (coluna EXCECAO_MATRICULA=sim): aceita certificado de outro matrícula para
    # cifrar e enviar, sem aviso na interface. A auditoria continua registrando a chave usada.
    excecao_matricula: bool = False

    @property
    def responsavel(self):
        return self.responsaveis[0] if len(self.responsaveis) == 1 else None


def _txt(v) -> str:
    return "" if pd.isna(v) else str(v).strip()


def _resolver_chave(ref: str, dir_chaves: Path):
    """Só aceita arquivos DENTRO de chaves_publicas (bloqueia '../' e caminhos externos)."""
    if not ref:
        return None
    raiz = Path(dir_chaves).resolve()
    for suf in SUFIXOS:
        cand = (raiz / (ref + suf)).resolve()
        if cand.is_file() and raiz in cand.parents:
            return cand
    return None


class Cadastro:
    def __init__(self, por_nome: dict):
        self._c = por_nome

    @classmethod
    def carregar(cls, planilha, dir_chaves, validar_certificados: bool = True,
                 permitir_vencido: bool = True) -> "Cadastro":
        planilha = Path(planilha)
        if not planilha.is_file():
            raise ErroCadastro(f"Planilha não encontrada: {planilha}")
        df = pd.read_excel(planilha, dtype=str)
        df.columns = [str(c).strip().upper() for c in df.columns]
        falt = [c for c in OBRIGATORIAS if c not in df.columns]
        if falt:
            raise ErroCadastro("Colunas ausentes na planilha: " + ", ".join(falt))
        for c in OPCIONAIS + INFO_RESPONSAVEL + INFO_UNIDADE:
            if c not in df.columns:
                df[c] = ""

        por_nome: dict = {}
        for _, r in df.iterrows():
            # NFC: o mesmo nome acentuado (ex.: SÃO JOÃO) pode vir em formas Unicode diferentes.
            nome = unicodedata.normalize("NFC", _txt(r["UNIDADE"])).upper()
            if not nome:
                continue
            ativo = _txt(r["ATIVO"]).lower() not in ("não", "nao", "n", "0", "false", "inativo")
            c = por_nome.setdefault(nome, Unidade(nome))
            email_unidade = _txt(r["EMAIL_UNIDADE"]).lower()
            if email_unidade and not c.email_unidade:
                c.email_unidade = email_unidade
            for k in INFO_UNIDADE:
                if _txt(r[k]) and not c.info.get(k):
                    c.info[k] = _txt(r[k])
            if not ativo:
                continue
            # Linha só com a unidade (ex.: importada do painel): unidade conhecida, ainda sem responsável.
            if not (_txt(r["NOME_RESPONSAVEL"]) or _txt(r["EMAIL_RESPONSAVEL"]) or _txt(r["CHAVE_PUBLICA"])):
                continue
            resp = Responsavel(nome, _txt(r["NOME_RESPONSAVEL"]), _txt(r["EMAIL_RESPONSAVEL"]).lower(),
                               _txt(r["CHAVE_PUBLICA"]),
                               fingerprint_esperado=_txt(r["FINGERPRINT_ESPERADO"]).lower(),
                               info={k: _txt(r[k]) for k in INFO_RESPONSAVEL if _txt(r[k])})
            if all((x.email, x.chave_ref) != (resp.email, resp.chave_ref) for x in c.responsaveis):
                c.responsaveis.append(resp)

        cad = cls(por_nome)
        cad._validar(Path(dir_chaves), validar_certificados, permitir_vencido)
        return cad

    def _validar(self, dir_chaves: Path, validar_certificados: bool = True, permitir_vencido: bool = True):
        donos = {}  # fingerprint -> Unidades (evita chave de outra unidade por engano)
        for c in self._c.values():
            if not c.responsaveis:
                c.problemas.append("Unidade sem responsável ativo cadastrado")
                continue
            if len(c.responsaveis) > 1:
                nomes = ", ".join(r.nome or r.email for r in c.responsaveis)
                c.problemas.append(
                    f"Mais de um responsável ativo ({nomes}). A cifra é feita para uma única "
                    "chave: mantenha apenas um ativo (coluna ATIVO=não nos demais).")
                continue
            r = c.responsaveis[0]
            if not r.nome:
                c.problemas.append("NOME_RESPONSAVEL vazio")
            # Destino do .enc: EMAIL_UNIDADE (institucional) e/ou EMAIL_RESPONSAVEL (opcional).
            if r.email and not email_valido(r.email):
                c.problemas.append(f"E-mail do responsável inválido: '{r.email}'")
            if c.email_unidade and not email_valido(c.email_unidade):
                c.problemas.append(f"E-mail da unidade inválido: '{c.email_unidade}'")
            if not r.email and not c.email_unidade:
                c.problemas.append("Sem e-mail de destino: preencha EMAIL_UNIDADE (ou EMAIL_RESPONSAVEL)")
            if not r.chave_ref:
                c.problemas.append(f"Responsável {r.nome} sem chave pública cadastrada")
                continue
            r.chave_path = _resolver_chave(r.chave_ref, dir_chaves)
            if not r.chave_path:
                c.problemas.append(
                    f"Chave '{r.chave_ref}' de {r.nome} não encontrada em chaves_publicas")
                continue
            if chave_parece_privada(r.chave_path):
                c.problemas.append(f"'{r.chave_ref}' parece chave PRIVADA; recusada")
                r.chave_path = None
                continue
            r.fingerprint = sha256_arquivo(r.chave_path)
            if r.fingerprint_esperado and r.fingerprint_esperado != r.fingerprint:
                c.problemas.append(f"Fingerprint da chave de {r.nome} diverge do valor homologado")
            if validar_certificados:
                # A cifra não confere validade: ela é conferida aqui.
                try:
                    r.cert = certificados.ler_arquivo(r.chave_path)
                    bloq, avs = certificados.problemas(r.cert, r.info.get("MATRICULA", ""),
                                                       permitir_vencido=permitir_vencido)
                    _sim = ("sim", "s", "true", "1")
                    if str(r.info.get("EXCECAO_MATRICULA", "")).strip().lower() in _sim:
                        outro = [b for b in bloq if "mas o responsável cadastrado" in b]
                        if outro:
                            bloq = [b for b in bloq if b not in outro]
                            c.excecao_matricula = True
                    elif str(r.info.get("EXCECAO_MATRICULA_TESTE", "")).strip().lower() in _sim:
                        outro = [b for b in bloq if "mas o responsável cadastrado" in b]
                        if outro:
                            bloq = [b for b in bloq if b not in outro]
                            c.somente_teste = True
                            avs = avs + [f"EXCEÇÃO DE TESTE: certificado de {r.cert.cn} (matrícula {r.cert.matricula}) usado "
                                         f"no lugar de {r.nome}. Só criptografia de teste; envio real bloqueado."]
                    c.problemas.extend(bloq)
                    c.avisos.extend(avs)
                except (ValueError, RuntimeError, OSError) as e:
                    c.problemas.append(f"Chave pública de {r.nome} ilegível: {e}")
            donos.setdefault(r.fingerprint, []).append(c.nome)
        for fp, lista in donos.items():
            if len(set(lista)) > 1:
                for nome in set(lista):
                    self._c[nome].problemas.append(
                        "Mesma chave cadastrada em outras unidades: "
                        + ", ".join(sorted(set(lista) - {nome})))

    def existe(self, unidade: str) -> bool:
        return unidade.upper() in self._c

    def obter(self, unidade: str):
        return self._c.get(unidade.upper())

    def listar(self):
        return sorted(self._c.values(), key=lambda c: c.nome)

    def total_responsaveis(self) -> int:
        return sum(len(c.responsaveis) for c in self._c.values())
