"""Cifra híbrida dos relatórios com a biblioteca `cryptography` (sem ferramentas externas).

Cada relatório é cifrado para UMA chave pública (o certificado X.509 do responsável da unidade)
e gera um único arquivo .enc. Formato DRC1 (todos os inteiros em big-endian):

    "DRC1" | tipo (1 byte) | len_kem (2 bytes) | kem | nonce (12 bytes) | cifrado + tag GCM (16 bytes)

    tipo 1 = EC : kem = ponto público efêmero (X9.62, não comprimido);
                  chave AES = HKDF-SHA256(ECDH(efêmera, destinatário), salt=kem, info=INFO)
    tipo 2 = RSA: kem = chave AES-256 aleatória cifrada com RSA-OAEP (MGF1-SHA256, SHA-256)

O texto em claro é  len_nome (2 bytes) | nome original (UTF-8) | conteúdo  — assim o nome e a
extensão do relatório também ficam cifrados. Tudo é cifrado com AES-256-GCM, e o cabeçalho inteiro (até o nonce) entra como dado
associado: qualquer alteração no arquivo faz a decifragem falhar. A chave privada só é usada
em `decifrar`, lida do arquivo informado no momento e nunca gravada.
"""
import os
import struct
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from utilidades import sha256_arquivo

MAGIC = b"DRC1"
TIPO_EC, TIPO_RSA = 1, 2
INFO = b"distribuidor-relatorios/DRC1/aes-256-gcm"
CURVAS = (ec.SECP256R1, ec.SECP384R1, ec.SECP521R1,
          ec.BrainpoolP256R1, ec.BrainpoolP384R1, ec.BrainpoolP512R1)
RSA_MIN_BITS = 2048


@dataclass
class ResultadoCripto:
    ok: bool
    mensagem: str = ""
    sha256_enc: str = ""


class ErroCripto(Exception):
    pass


def chave_parece_privada(caminho) -> bool:
    try:
        trecho = Path(caminho).read_bytes()[:4096].upper()
    except OSError:
        return False
    return b"PRIVATE KEY" in trecho


# ---------------- chaves ----------------
def chave_publica_de_bytes(dados: bytes):
    """Chave pública a partir de certificado (PEM/DER) ou de 'PUBLIC KEY' em PEM/DER."""
    if b"PRIVATE KEY" in dados.upper():
        raise ErroCripto("O arquivo contém chave PRIVADA: recusado")
    for carregar in (lambda d: x509.load_pem_x509_certificate(d).public_key(),
                     lambda d: x509.load_der_x509_certificate(d).public_key(),
                     serialization.load_pem_public_key, serialization.load_der_public_key):
        try:
            return carregar(dados)
        except Exception:  # noqa: BLE001 - tenta o próximo formato
            continue
    raise ErroCripto("Não é um certificado X.509 nem chave pública (PEM ou DER)")


def motivo_nao_suportada(chave) -> str:
    """'' se a chave serve para cifrar; senão, o motivo (em português)."""
    if isinstance(chave, ec.EllipticCurvePublicKey):
        if not isinstance(chave.curve, CURVAS):
            nomes = ", ".join(c.name for c in CURVAS)
            return f"Curva {chave.curve.name} não suportada (use uma destas: {nomes})"
        return ""
    if isinstance(chave, rsa.RSAPublicKey):
        if chave.key_size < RSA_MIN_BITS:
            return f"Chave RSA de {chave.key_size} bits é fraca (mínimo {RSA_MIN_BITS})"
        return ""
    return f"Tipo de chave não suportado ({type(chave).__name__}); use EC ou RSA"


# ---------------- cifra / decifra em memória ----------------
def _hkdf(segredo: bytes, salt: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=INFO).derive(segredo)


_OAEP = padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)


def cifrar_bytes(chave_publica, dados: bytes, nome: str = "") -> bytes:
    motivo = motivo_nao_suportada(chave_publica)
    if motivo:
        raise ErroCripto(motivo)
    if isinstance(chave_publica, ec.EllipticCurvePublicKey):
        efemera = ec.generate_private_key(chave_publica.curve)
        kem = efemera.public_key().public_bytes(serialization.Encoding.X962,
                                                serialization.PublicFormat.UncompressedPoint)
        k = _hkdf(efemera.exchange(ec.ECDH(), chave_publica), kem)
        tipo = TIPO_EC
    else:
        k = AESGCM.generate_key(bit_length=256)
        kem = chave_publica.encrypt(k, _OAEP)
        tipo = TIPO_RSA
    nonce = os.urandom(12)
    cabecalho = MAGIC + struct.pack(">BH", tipo, len(kem)) + kem + nonce
    n = Path(nome).name.encode("utf-8")[:1024]
    claro = struct.pack(">H", len(n)) + n + dados
    return cabecalho + AESGCM(k).encrypt(nonce, claro, cabecalho)


def decifrar_bytes(chave_privada, blob: bytes):
    """Devolve (nome_original, conteúdo)."""
    if len(blob) < 4 + 3 + 12 + 16 or blob[:4] != MAGIC:
        raise ErroCripto("Arquivo não está no formato DRC1")
    tipo, n = struct.unpack(">BH", blob[4:7])
    kem = blob[7:7 + n]
    nonce = blob[7 + n:19 + n]
    cabecalho, cifrado = blob[:19 + n], blob[19 + n:]
    if len(kem) != n or len(nonce) != 12:
        raise ErroCripto("Arquivo .enc truncado")
    try:
        if tipo == TIPO_EC:
            if not isinstance(chave_privada, ec.EllipticCurvePrivateKey):
                raise ErroCripto("O arquivo foi cifrado para chave EC; a chave informada não é EC")
            efemera = ec.EllipticCurvePublicKey.from_encoded_point(chave_privada.curve, kem)
            k = _hkdf(chave_privada.exchange(ec.ECDH(), efemera), kem)
        elif tipo == TIPO_RSA:
            if not isinstance(chave_privada, rsa.RSAPrivateKey):
                raise ErroCripto("O arquivo foi cifrado para chave RSA; a chave informada não é RSA")
            k = chave_privada.decrypt(kem, _OAEP)
        else:
            raise ErroCripto(f"Tipo de chave desconhecido no arquivo ({tipo})")
        claro = AESGCM(k).decrypt(nonce, cifrado, cabecalho)
    except (InvalidTag, ValueError) as e:
        raise ErroCripto("Falha ao decifrar: chave errada ou arquivo alterado") from e
    (n,) = struct.unpack(">H", claro[:2])
    return Path(claro[2:2 + n].decode("utf-8", errors="replace")).name, claro[2 + n:]


# ---------------- arquivos ----------------
def _gravar_exclusivo(saida: Path, dados: bytes):
    fd = os.open(saida, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(dados)


def cifrar(pubkey, entrada, saida, **_ignorado) -> ResultadoCripto:
    """Cifra `entrada` para a chave pública `pubkey` e grava `saida` (.enc, nunca sobrescreve)."""
    pubkey, entrada, saida = Path(pubkey), Path(entrada), Path(saida)
    if not pubkey.is_file():
        return ResultadoCripto(False, f"Chave pública inexistente: {pubkey.name}")
    if chave_parece_privada(pubkey):
        return ResultadoCripto(False, "O arquivo informado parece ser chave PRIVADA; recusado")
    if not entrada.is_file():
        return ResultadoCripto(False, "Arquivo de entrada inexistente")
    if saida.suffix.lower() != ".enc":
        return ResultadoCripto(False, "A saída deve ter extensão .enc")
    saida.parent.mkdir(parents=True, exist_ok=True)
    if saida.exists():
        return ResultadoCripto(False, "Arquivo de saída já existe; não sobrescrevo")
    try:
        blob = cifrar_bytes(chave_publica_de_bytes(pubkey.read_bytes()), entrada.read_bytes(), entrada.name)
        _gravar_exclusivo(saida, blob)
    except ErroCripto as e:
        return ResultadoCripto(False, str(e))
    except FileExistsError:
        return ResultadoCripto(False, "Arquivo de saída já existe; não sobrescrevo")
    except OSError as e:
        return ResultadoCripto(False, f"Falha ao gravar o arquivo cifrado: {e}")

    # Conferência final: o .enc existe, não está vazio e NÃO é cópia do original.
    if not saida.is_file() or saida.stat().st_size == 0:
        return ResultadoCripto(False, "Cifragem terminou sem gerar o arquivo .enc")
    h = sha256_arquivo(saida)
    if h == sha256_arquivo(entrada):
        saida.unlink(missing_ok=True)
        return ResultadoCripto(False, "Saída idêntica à entrada (não criptografada); descartada")
    return ResultadoCripto(True, "ok", h)


def carregar_chave_privada(caminho, senha: bytes = None):
    dados = Path(caminho).read_bytes()
    for carregar in (serialization.load_pem_private_key, serialization.load_der_private_key):
        try:
            return carregar(dados, password=senha)
        except TypeError as e:  # chave protegida e senha não informada (ou o contrário)
            raise ErroCripto("A chave privada exige senha" if senha is None else str(e)) from e
        except ValueError:
            continue
    raise ErroCripto("Chave privada inválida ou senha incorreta")


def decifrar(chave_privada_path, entrada, saida=None, senha: bytes = None) -> ResultadoCripto:
    """Decifra um .enc com a chave privada do destinatário (a chave não é guardada).
    Sem `saida`, grava ao lado do .enc com o nome original do relatório. Nunca sobrescreve."""
    entrada = Path(entrada)
    try:
        nome, dados = decifrar_bytes(carregar_chave_privada(chave_privada_path, senha), entrada.read_bytes())
        destino = Path(saida) if saida else entrada.parent / (nome or entrada.stem + ".decifrado")
        if destino.exists():
            return ResultadoCripto(False, f"{destino} já existe; não sobrescrevo")
        _gravar_exclusivo(destino, dados)
    except FileExistsError:
        return ResultadoCripto(False, "Arquivo de saída já existe; não sobrescrevo")
    except (ErroCripto, OSError) as e:
        return ResultadoCripto(False, str(e))
    return ResultadoCripto(True, str(destino))
