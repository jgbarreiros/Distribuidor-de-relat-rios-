"""Leitura e validação de certificados X.509 (chaves públicas) com a biblioteca `cryptography`.

Formatos aceitos na leitura: PEM, DER e base64 sem cabeçalho (ex.: arquivos .cco).
O importador grava sempre PEM em chaves_publicas/. A cifra não confere validade,
então ela é conferida aqui, antes de cifrar. Certificado vencido NÃO bloqueia por padrão:
gera aviso e o envio segue (permitir_vencido=True). Os demais problemas bloqueiam.
Nada aqui lê ou grava chave privada.
"""
import base64
import binascii
import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import NameOID

import criptografia

AVISO_DIAS = 30


@dataclass
class InfoCert:
    matricula: str            # do campo UID do certificado, só dígitos
    cn: str
    emissor: str
    inicio: datetime
    fim: datetime
    curva: str          # ex.: secp384r1; "" se não for EC
    algoritmo: str      # "EC" ou "RSA-<bits>"
    serial: str
    sha256_der: str     # impressão digital do certificado (DER)
    suporte: str = ""   # "" = a chave serve para cifrar; senão, o motivo

    @property
    def eh_ec(self) -> bool:
        return self.algoritmo == "EC"


def ler_der(conteudo: bytes) -> bytes:
    """Devolve o DER do certificado a partir de PEM, DER ou base64 sem cabeçalho."""
    if b"PRIVATE KEY" in conteudo:
        raise ValueError("O arquivo contém chave PRIVADA: recusado")
    if conteudo[:1] == b"\x30":  # DER (SEQUENCE)
        return conteudo
    texto = conteudo.decode("ascii", errors="strict")
    m = re.search(r"-----BEGIN CERTIFICATE-----(.+?)-----END CERTIFICATE-----", texto, re.S)
    corpo = m.group(1) if m else texto
    try:
        der = base64.b64decode(re.sub(r"\s+", "", corpo), validate=True)
    except (binascii.Error, ValueError) as e:
        raise ValueError("Não é um certificado em PEM, DER ou base64") from e
    if der[:1] != b"\x30":
        raise ValueError("Conteúdo decodificado não parece um certificado X.509")
    return der


def der_para_pem(der: bytes) -> bytes:
    b64 = base64.b64encode(der).decode()
    linhas = "\n".join(b64[i:i + 64] for i in range(0, len(b64), 64))
    return f"-----BEGIN CERTIFICATE-----\n{linhas}\n-----END CERTIFICATE-----\n".encode()


_CACHE: dict = {}  # sha256 do DER -> InfoCert (o Streamlit relê a planilha a cada clique)


def analisar(der: bytes) -> InfoCert:
    chave = hashlib.sha256(der).hexdigest()
    if chave not in _CACHE:
        _CACHE[chave] = _analisar(der)
    return _CACHE[chave]


def _nome(n: x509.Name, oid) -> str:
    v = n.get_attributes_for_oid(oid)
    return str(v[0].value) if v else ""


def _analisar(der: bytes) -> InfoCert:
    try:
        cert = x509.load_der_x509_certificate(der)
    except ValueError as e:
        raise ValueError("Não foi possível ler o certificado X.509") from e
    chave = cert.public_key()
    if isinstance(chave, ec.EllipticCurvePublicKey):
        alg, curva = "EC", chave.curve.name
    elif isinstance(chave, rsa.RSAPublicKey):
        alg, curva = f"RSA-{chave.key_size}", ""
    else:
        alg, curva = type(chave).__name__, ""
    return InfoCert(
        matricula=re.sub(r"\D", "", _nome(cert.subject, NameOID.USER_ID)),
        cn=_nome(cert.subject, NameOID.COMMON_NAME),
        emissor=_nome(cert.issuer, NameOID.COMMON_NAME) or cert.issuer.rfc4514_string(),
        inicio=cert.not_valid_before_utc, fim=cert.not_valid_after_utc,
        curva=curva, algoritmo=alg, serial=format(cert.serial_number, "X"),
        sha256_der=hashlib.sha256(der).hexdigest(),
        suporte=criptografia.motivo_nao_suportada(chave))


def ler_arquivo(caminho) -> InfoCert:
    return analisar(ler_der(Path(caminho).read_bytes()))


AVISO_VENCIDO = "Certificado VENCIDO em {fim} — será usado mesmo assim (decisão do operador)"


def problemas(info: InfoCert, matricula_esperado: str = "", agora: datetime = None,
              permitir_vencido: bool = True):
    """(bloqueios, avisos) para usar o certificado na cifra."""
    agora = agora or datetime.now(timezone.utc)
    bloq, avisos = [], []
    if info.suporte:
        bloq.append(info.suporte)
    if agora > info.fim:
        if permitir_vencido:
            avisos.append(AVISO_VENCIDO.format(fim=f"{info.fim:%d/%m/%Y}"))
        else:
            bloq.append(f"Certificado VENCIDO em {info.fim:%d/%m/%Y}")
    elif agora < info.inicio:
        bloq.append(f"Certificado ainda não é válido (início {info.inicio:%d/%m/%Y})")
    elif info.fim - agora < timedelta(days=AVISO_DIAS):
        avisos.append(f"Certificado vence em {info.fim:%d/%m/%Y}")
    esperado = re.sub(r"\D", "", matricula_esperado or "")
    if esperado and info.matricula and info.matricula != esperado:
        bloq.append(f"Certificado é da matrícula {info.matricula}, mas o responsável cadastrado é {matricula_esperado}")
    return bloq, avisos
