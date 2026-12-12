"""Cifra híbrida DRC1 com a biblioteca cryptography: ida e volta, adulteração e recusas."""
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import criptografia  # noqa: E402
from test_certificados import gerar_cert  # noqa: E402


def _par(tmp_path, chave, nome="chave"):
    """Grava a chave privada (de TESTE) e a pública em PEM; devolve os caminhos."""
    priv = tmp_path / f"{nome}.key"
    priv.write_bytes(chave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
    pub = tmp_path / f"{nome}.pem"
    pub.write_bytes(chave.public_key().public_bytes(serialization.Encoding.PEM,
                                                    serialization.PublicFormat.SubjectPublicKeyInfo))
    return priv, pub


@pytest.mark.parametrize("chave", [ec.generate_private_key(ec.SECP384R1()),
                                   ec.generate_private_key(ec.BrainpoolP512R1()),
                                   ec.generate_private_key(ec.SECP256R1()),
                                   rsa.generate_private_key(65537, 2048)],
                         ids=["secp384r1", "brainpoolP512r1", "secp256r1", "rsa2048"])
def test_ida_e_volta(tmp_path, chave):
    priv, pub = _par(tmp_path, chave)
    original = tmp_path / "rel.pdf"; original.write_bytes(b"%PDF relatorio ficticio " * 500)
    r = criptografia.cifrar(pub, original, tmp_path / "rel.enc")
    assert r.ok, r.mensagem
    blob = (tmp_path / "rel.enc").read_bytes()
    assert blob[:4] == b"DRC1" and b"relatorio ficticio" not in blob
    assert ((tmp_path / "rel.enc").stat().st_mode & 0o777) == 0o600
    d = criptografia.decifrar(priv, tmp_path / "rel.enc", tmp_path / "rec.pdf")
    assert d.ok, d.mensagem
    assert (tmp_path / "rec.pdf").read_bytes() == original.read_bytes()
    # sem --saida: volta com o nome original (que viaja cifrado) e não sobrescreve
    (tmp_path / "rel.pdf").rename(tmp_path / "orig.pdf")
    d2 = criptografia.decifrar(priv, tmp_path / "rel.enc")
    assert d2.ok and Path(d2.mensagem).name == "rel.pdf"
    assert not criptografia.decifrar(priv, tmp_path / "rel.enc").ok


def test_cifra_com_certificado_x509_e_nao_deterministica(tmp_path):
    from certificados import der_para_pem
    cert = tmp_path / "cert.pem"; cert.write_bytes(der_para_pem(gerar_cert(tmp_path, "12.3456.78", "TESTE")))
    entrada = tmp_path / "a.txt"; entrada.write_text("mesmo conteúdo")
    assert criptografia.cifrar(cert, entrada, tmp_path / "1.enc").ok
    assert criptografia.cifrar(cert, entrada, tmp_path / "2.enc").ok
    assert (tmp_path / "1.enc").read_bytes() != (tmp_path / "2.enc").read_bytes()


def test_adulteracao_e_chave_errada_falham(tmp_path):
    priv, pub = _par(tmp_path, ec.generate_private_key(ec.SECP384R1()))
    outra, _ = _par(tmp_path, ec.generate_private_key(ec.SECP384R1()), "outra")
    entrada = tmp_path / "a.txt"; entrada.write_text("segredo")
    assert criptografia.cifrar(pub, entrada, tmp_path / "a.enc").ok
    blob = bytearray((tmp_path / "a.enc").read_bytes()); blob[-20] ^= 1
    (tmp_path / "b.enc").write_bytes(bytes(blob))
    assert not criptografia.decifrar(priv, tmp_path / "b.enc", tmp_path / "x.txt").ok
    assert not criptografia.decifrar(outra, tmp_path / "a.enc", tmp_path / "y.txt").ok
    assert not (tmp_path / "x.txt").exists() and not (tmp_path / "y.txt").exists()


def test_recusas(tmp_path):
    priv, pub = _par(tmp_path, ec.generate_private_key(ec.SECP384R1()))
    entrada = tmp_path / "a.txt"; entrada.write_text("x")
    assert "PRIVADA" in criptografia.cifrar(priv, entrada, tmp_path / "a.enc").mensagem
    assert not criptografia.cifrar(pub, entrada, tmp_path / "a.bin").ok            # extensão errada
    (tmp_path / "ja.enc").write_bytes(b"existente")
    r = criptografia.cifrar(pub, entrada, tmp_path / "ja.enc")                     # nunca sobrescreve
    assert not r.ok and (tmp_path / "ja.enc").read_bytes() == b"existente"
    _, fraca = _par(tmp_path, rsa.generate_private_key(65537, 1024), "fraca")
    assert "fraca" in criptografia.cifrar(fraca, entrada, tmp_path / "f.enc").mensagem
    _, k1 = _par(tmp_path, ec.generate_private_key(ec.SECP256K1()), "k1")
    assert "não suportada" in criptografia.cifrar(k1, entrada, tmp_path / "k.enc").mensagem
    lixo = tmp_path / "lixo.pem"; lixo.write_text("nao e chave")
    assert not criptografia.cifrar(lixo, entrada, tmp_path / "l.enc").ok
    assert not criptografia.decifrar(priv, entrada, tmp_path / "z.txt").ok         # não é DRC1


def test_chave_privada_com_senha(tmp_path):
    chave = ec.generate_private_key(ec.SECP256R1())
    priv = tmp_path / "p.key"
    priv.write_bytes(chave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.BestAvailableEncryption(b"s3nh4")))
    pub = tmp_path / "p.pem"
    pub.write_bytes(chave.public_key().public_bytes(serialization.Encoding.PEM,
                                                    serialization.PublicFormat.SubjectPublicKeyInfo))
    entrada = tmp_path / "a.txt"; entrada.write_text("conteúdo")
    assert criptografia.cifrar(pub, entrada, tmp_path / "a.enc").ok
    assert "senha" in criptografia.decifrar(priv, tmp_path / "a.enc", tmp_path / "s.txt").mensagem
    assert criptografia.decifrar(priv, tmp_path / "a.enc", tmp_path / "c.txt", senha=b"s3nh4").ok
    assert (tmp_path / "c.txt").read_text() == "conteúdo"


def test_cli_decifrar(tmp_path, capsys):
    import decifrar
    priv, pub = _par(tmp_path, ec.generate_private_key(ec.SECP384R1()))
    entrada = tmp_path / "UN-ALFA.xlsx"; entrada.write_bytes(b"planilha ficticia")
    assert criptografia.cifrar(pub, entrada, tmp_path / "UN-ALFA.enc").ok
    assert decifrar.main([str(tmp_path / "UN-ALFA.enc"), "--chave", str(priv),
                          "--saida", str(tmp_path / "volta.xlsx")]) == 0
    assert (tmp_path / "volta.xlsx").read_bytes() == b"planilha ficticia"
    assert "decifrado" in capsys.readouterr().out
