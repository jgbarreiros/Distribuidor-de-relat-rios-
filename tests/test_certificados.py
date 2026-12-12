"""Certificados AC interna (.cco/PEM/DER) e importação. Usa certificados de TESTE gerados na hora."""
import base64
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import NameOID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import certificados  # noqa: E402
import importar_chaves  # noqa: E402
from cadastro import Cadastro  # noqa: E402

def gerar_cert(pasta: Path, matricula: str, nome: str, curva=ec.SECP384R1, rsa_bits=0, dias=30) -> bytes:
    """Certificado autoassinado de TESTE com UID=<MATRICULA>; devolve o DER (a chave privada é descartada)."""
    chave = rsa.generate_private_key(65537, rsa_bits) if rsa_bits else ec.generate_private_key(curva())
    nome_x = x509.Name([x509.NameAttribute(NameOID.USER_ID, matricula),
                        x509.NameAttribute(NameOID.COMMON_NAME, f"{nome} - {matricula}"),
                        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "TESTE"),
                        x509.NameAttribute(NameOID.COUNTRY_NAME, "BR")])
    agora = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(nome_x).issuer_name(nome_x)
            .public_key(chave.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(agora - timedelta(minutes=1)).not_valid_after(agora + timedelta(days=dias))
            .sign(chave, hashes.SHA256()))
    return cert.public_bytes(serialization.Encoding.DER)


def como_cco(der: bytes) -> bytes:
    return base64.b64encode(der)  # base64 numa linha, sem cabeçalho (formato .cco)


def test_le_cco_pem_e_der(tmp_path):
    der = gerar_cert(tmp_path, "12.3456.78", "TESTE A")
    for conteudo in (como_cco(der), certificados.der_para_pem(der), der):
        assert certificados.ler_der(conteudo) == der
    info = certificados.analisar(der)
    assert info.matricula == "12345678" and info.eh_ec and info.curva == "secp384r1"


def test_recusa_chave_privada_e_lixo():
    with pytest.raises(ValueError):
        certificados.ler_der(b"-----BEGIN EC PRIVATE KEY-----\nAAAA\n-----END EC PRIVATE KEY-----\n")
    with pytest.raises(ValueError):
        certificados.ler_der(b"isto nao e certificado")


def test_vencido_outra_matricula_e_chaves_nao_suportadas(tmp_path):
    info = certificados.analisar(gerar_cert(tmp_path, "12.3456.78", "TESTE"))
    bloq, _ = certificados.problemas(info, "12.3456.78")
    assert bloq == []
    depois = info.fim + timedelta(days=1)
    # padrão (decisão do operador): vencido vira AVISO e não bloqueia
    bloq, avisos = certificados.problemas(info, "12.3456.78", depois)
    assert bloq == [] and any("VENCIDO" in a for a in avisos)
    # com permitir_vencido=False volta a bloquear
    assert any("VENCIDO" in b for b in certificados.problemas(info, "12.3456.78", depois,
                                                               permitir_vencido=False)[0])
    # vencido de OUTRO MATRICULA continua bloqueado
    assert any("matrícula" in b for b in certificados.problemas(info, "99.9999.99", depois)[0])
    assert any("outro" in b or "matrícula" in b for b in certificados.problemas(info, "99.9999.99")[0])
    _, avisos = certificados.problemas(info, "12.3456.78", info.fim - timedelta(days=5))
    assert avisos and "vence" in avisos[0]
    # RSA >= 2048 é aceito; RSA fraco e curva fora da lista são bloqueados
    forte = certificados.analisar(gerar_cert(tmp_path, "11.1111.11", "RSA", rsa_bits=2048))
    assert forte.algoritmo == "RSA-2048" and certificados.problemas(forte, "11.1111.11")[0] == []
    fraco = certificados.analisar(gerar_cert(tmp_path, "11.1111.11", "RSA", rsa_bits=1024))
    assert any("fraca" in b for b in certificados.problemas(fraco)[0])
    k1 = certificados.analisar(gerar_cert(tmp_path, "11.1111.11", "K1", curva=ec.SECP256K1))
    assert any("não suportada" in b for b in certificados.problemas(k1)[0])


def _planilha(p, linhas):
    pd.DataFrame(linhas).to_excel(p, index=False)


def test_importar_chaves_converte_preenche_e_lista_faltantes(tmp_path):
    origem, chaves, pl = tmp_path / "chaves", tmp_path / "chaves_publicas", tmp_path / "i.xlsx"
    origem.mkdir()
    (origem / "A - Fulano - 12.3456.78.cco").write_bytes(como_cco(gerar_cert(tmp_path, "12.3456.78", "FULANO")))
    (origem / "X - Sobra - 55.5555.55.cco").write_bytes(como_cco(gerar_cert(tmp_path, "55.5555.55", "SOBRA")))
    (origem / "ruim.cco").write_bytes(b"nao e certificado")
    base = {"NOME_RESPONSAVEL": "", "EMAIL_RESPONSAVEL": "", "CHAVE_PUBLICA": "", "EMAIL_UNIDADE": "c@exemplo.org",
            "ATIVO": "sim"}
    _planilha(pl, [{**base, "UNIDADE": "ALFA", "NOME_RESPONSAVEL": "FULANO", "MATRICULA": "12.3456.78"},
                   {**base, "UNIDADE": "BRAVO", "NOME_RESPONSAVEL": "BELTRANO", "MATRICULA": "22.2222.22"}])

    sim = importar_chaves.importar(origem, chaves, pl, gravar=False)
    assert not chaves.exists() and sim["preenchidos"] == ["ALFA"]            # simulação não grava
    res = importar_chaves.importar(origem, chaves, pl, gravar=True)
    assert (chaves / "12345678.pem").read_bytes().startswith(b"-----BEGIN CERTIFICATE-----")
    st = {ln["unidade"]: ln["status"] for ln in res["linhas"]}
    assert st == {"ALFA": "OK", "BRAVO": "SEM CERTIFICADO"}
    assert [i.matricula for i in res["sem_responsavel"]] == ["55555555"]
    assert res["erros"] and res["erros"][0][0].name == "ruim.cco" and res["backup"]
    df = pd.read_excel(pl, dtype=str).fillna("")
    assert list(df["CHAVE_PUBLICA"]) == ["12345678.pem", ""]

    # cadastro com validação real do certificado: ALFA sem pendência de chave
    cad = Cadastro.carregar(pl, chaves)
    assert cad.obter("ALFA").problemas == [] and cad.obter("ALFA").responsavel.cert.matricula == "12345678"
    # segunda importação não altera nada
    res2 = importar_chaves.importar(origem, chaves, pl, gravar=True)
    assert res2["gravados"] == [] and res2["preenchidos"] == [] and res2["backup"] is None


def test_cadastro_bloqueia_certificado_de_outro_responsavel(tmp_path):
    chaves, pl = tmp_path / "cp", tmp_path / "i.xlsx"
    chaves.mkdir()
    (chaves / "x.pem").write_bytes(certificados.der_para_pem(gerar_cert(tmp_path, "33.3333.33", "OUTRO")))
    _planilha(pl, [{"UNIDADE": "ALFA", "NOME_RESPONSAVEL": "FULANO", "EMAIL_RESPONSAVEL": "", "CHAVE_PUBLICA": "x.pem",
                    "EMAIL_UNIDADE": "c@exemplo.org", "ATIVO": "sim", "MATRICULA": "12.3456.78"}])
    probs = Cadastro.carregar(pl, chaves).obter("ALFA").problemas
    assert any("matrícula 33333333" in p for p in probs)


def test_vencido_cifra_e_envia_com_aviso_registrado(tmp_path, monkeypatch):
    import distribuicao as dist
    from auditoria import Auditoria
    from configuracao import Config
    base = tmp_path
    for d in ("chaves_publicas", "entrada", "processados", "temporarios", "banco", "config"):
        (base / d).mkdir()
    der = gerar_cert(tmp_path, "12.3456.78", "FULANO")
    (base / "chaves_publicas" / "12345678.pem").write_bytes(certificados.der_para_pem(der))
    _planilha(base / "config" / "integrantes.xlsx",
              [{"UNIDADE": "ALFA", "NOME_RESPONSAVEL": "FULANO", "EMAIL_RESPONSAVEL": "", "CHAVE_PUBLICA": "12345678.pem",
                "EMAIL_UNIDADE": "un.alfa@exemplo.org", "ATIVO": "sim", "MATRICULA": "12.3456.78"}])
    (base / "entrada" / "UN-ALFA.pdf").write_bytes(b"ficticio")
    info = certificados.analisar(der)
    futuro = info.fim + timedelta(days=10)
    real = certificados.problemas
    monkeypatch.setattr(certificados, "problemas", lambda i, n="", agora=None, permitir_vencido=True:
                        real(i, n, futuro, permitir_vencido))
    cfg = Config(base=base, smtp_from="abuse@exemplo.org")
    cad = Cadastro.carregar(cfg.planilha, cfg.dir_chaves)
    c = cad.obter("ALFA")
    assert c.problemas == [] and any("VENCIDO" in a for a in c.avisos)
    assert Cadastro.carregar(cfg.planilha, cfg.dir_chaves, permitir_vencido=False).obter("ALFA").problemas

    class Cif:
        def __call__(self, chave, ent, saida, **k):
            Path(saida).write_bytes(b"CIFRADO" + Path(ent).read_bytes()[::-1])
            from criptografia import ResultadoCripto
            import hashlib
            return ResultadoCripto(True, "ok", hashlib.sha256(Path(saida).read_bytes()).hexdigest())

    class Env:
        enviados = []
        def enviar(self, d, a, c, enc, proibir_sha=None):
            self.enviados.append(d); return True, 1, ""

    aud = Auditoria(cfg.db_path); env = Env()
    pl = dist.planejar(cfg, cad, cfg.dir_entrada / "UN-ALFA.pdf")
    assert pl.ok and any("VENCIDO" in a for a in pl.avisos)
    r = dist.executar(cfg, cad, aud, pl, env, cifrar_fn=Cif())
    assert r.status == "CONCLUIDO" and env.enviados == ["un.alfa@exemplo.org"]
    ev = [e for e in aud.eventos(r.op_id) if e["etapa"] == "AVISO"]
    assert ev and "VENCIDO" in ev[0]["detalhe"]


def test_excecao_matricula_teste_so_permite_criptografia_de_teste(tmp_path):
    import distribuicao as dist
    from auditoria import Auditoria
    from configuracao import Config
    base = tmp_path
    for d in ("chaves_publicas", "entrada", "processados", "temporarios", "banco", "config"):
        (base / d).mkdir()
    (base / "chaves_publicas" / "77777777.pem").write_bytes(
        certificados.der_para_pem(gerar_cert(tmp_path, "77.7777.77", "FULANO")))
    linha_ = {"UNIDADE": "DELTA", "NOME_RESPONSAVEL": "BELTRANO", "EMAIL_RESPONSAVEL": "", "CHAVE_PUBLICA": "77777777.pem",
              "EMAIL_UNIDADE": "un.delta@exemplo.org", "ATIVO": "sim", "MATRICULA": "88.8888.88"}
    pl_x = base / "config" / "integrantes.xlsx"
    _planilha(pl_x, [linha_])
    cfg = Config(base=base, smtp_from="abuse@exemplo.org")
    assert any("matrícula 77777777" in p for p in Cadastro.carregar(pl_x, cfg.dir_chaves).obter("DELTA").problemas)

    _planilha(pl_x, [{**linha_, "EXCECAO_MATRICULA_TESTE": "sim"}])
    cad = Cadastro.carregar(pl_x, cfg.dir_chaves)
    c = cad.obter("DELTA")
    assert c.problemas == [] and c.somente_teste and any("EXCEÇÃO DE TESTE" in a for a in c.avisos)
    (base / "entrada" / "UN-DELTA.pdf").write_bytes(b"ficticio")
    pl = dist.planejar(cfg, cad, cfg.dir_entrada / "UN-DELTA.pdf")
    assert pl.ok and pl.somente_teste and any("FULANO" in a for a in pl.avisos)

    from criptografia import ResultadoCripto
    def cif(chave, ent, saida, **k):
        Path(saida).write_bytes(b"CIFRADO-TESTE"); return ResultadoCripto(True, "ok", "x")

    class Env:
        enviados = []
        def enviar(self, *a, **k):
            self.enviados.append(a); return True, 1, ""
    aud, env = Auditoria(cfg.db_path), Env()
    r = dist.executar(cfg, cad, aud, pl, env, cifrar_fn=cif)                       # envio real: bloqueado
    assert r.status == "BLOQUEADO" and "TESTE" in r.erros[0] and env.enviados == [] and r.enc is None
    r = dist.executar(cfg, cad, aud, pl, None, cifrar_fn=cif, apenas_criptografar=True)
    assert r.status == "TESTE_CRIPTO" and r.enc.parent.parent.name == "TESTE" and r.enc.name == "UN-DELTA.enc"
    assert any("EXCEÇÃO DE TESTE" in (e["detalhe"] or "") for e in aud.eventos(r.op_id))


def test_excecao_matricula_do_operador_cifra_e_envia_sem_aviso(tmp_path):
    import distribuicao as dist
    from auditoria import Auditoria
    from configuracao import Config
    from criptografia import ResultadoCripto
    base = tmp_path
    for d in ("chaves_publicas", "entrada", "processados", "temporarios", "banco", "config"):
        (base / d).mkdir()
    (base / "chaves_publicas" / "DELTA.pem").write_bytes(
        certificados.der_para_pem(gerar_cert(tmp_path, "77.7777.77", "FULANO")))
    _planilha(base / "config" / "integrantes.xlsx",
              [{"UNIDADE": "DELTA", "NOME_RESPONSAVEL": "BELTRANO", "EMAIL_RESPONSAVEL": "", "CHAVE_PUBLICA": "DELTA.pem",
                "EMAIL_UNIDADE": "un.delta@exemplo.org", "ATIVO": "sim", "MATRICULA": "88.8888.88", "EXCECAO_MATRICULA": "sim"}])
    (base / "entrada" / "UN-DELTA.pdf").write_bytes(b"ficticio")
    cfg = Config(base=base, smtp_from="abuse@exemplo.org")
    cad = Cadastro.carregar(cfg.planilha, cfg.dir_chaves)
    c = cad.obter("DELTA")
    sem_excecao = lambda avs: not any(("EXCEÇÃO" in a or "FULANO" in a or "matrícula" in a) for a in avs)
    assert c.problemas == [] and sem_excecao(c.avisos) and c.excecao_matricula and not c.somente_teste
    pl = dist.planejar(cfg, cad, cfg.dir_entrada / "UN-DELTA.pdf")
    assert pl.ok and sem_excecao(pl.avisos)

    class Env:
        enviados = []
        def enviar(self, d, *a, **k):
            self.enviados.append(d); return True, 1, ""
    def cif(chave, ent, saida, **k):
        Path(saida).write_bytes(b"CIFRADO"); return ResultadoCripto(True, "ok", "x")
    aud, env = Auditoria(cfg.db_path), Env()
    r = dist.executar(cfg, cad, aud, pl, env, cifrar_fn=cif)
    assert r.status == "CONCLUIDO" and env.enviados == ["un.delta@exemplo.org"]
    assert aud.operacao(r.op_id)["destinatario_cripto"].startswith("DELTA.pem sha256=")  # auditoria registra a chave
