import os
import subprocess
from pathlib import Path

import pytest

import criptografia
import distribuicao as dist
from cadastro import ErroCadastro
from conftest import (CifradorFalso, EnviadorFalso, carregar, criar_chave, criar_relatorio,
                      linha, montar_planilha)


def rodar(cfg, aud, nome_arquivo, cif, env, **kw):
    cad = carregar(cfg)
    pl = dist.planejar(cfg, cad, cfg.dir_entrada / nome_arquivo)
    return dist.executar(cfg, cad, aud, pl, env, cifrar_fn=cif, **kw)


def test_cenario1_um_responsavel_um_enc(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a")])
    criar_chave(cfg, "chave_a"); criar_relatorio(cfg, "UN-ALFA.pdf")
    cif, env = CifradorFalso(), EnviadorFalso()
    r = rodar(cfg, aud, "UN-ALFA.pdf", cif, env)
    assert r.status == "CONCLUIDO"
    assert cif.chamadas == ["chave_a"]
    assert [a.name for a in (cfg.dir_processados / "UN-ALFA").glob("*.enc")] == ["UN-ALFA.enc"]
    assert {d for d, _ in env.enviados} == {"resp.a@inst.org", "un.alfa@inst.org"}
    assert len({sha for _, sha in env.enviados}) == 1


def test_cenario2_destinatarios_sem_duplicidade(cfg, aud):
    montar_planilha(cfg, [linha("FOXTROT", "Resp D", "chave_d", EMAIL_UNIDADE="resp.d@inst.org")])
    criar_chave(cfg, "chave_d"); criar_relatorio(cfg, "UN-FOXTROT.pdf")
    env = EnviadorFalso()
    rodar(cfg, aud, "UN-FOXTROT.pdf", CifradorFalso(), env)
    assert [d for d, _ in env.enviados] == ["resp.d@inst.org"]


def test_linhas_duplicadas_na_planilha(cfg):
    montar_planilha(cfg, [linha("FOXTROT", "Resp D", "chave_d")] * 3)
    criar_chave(cfg, "chave_d")
    c = carregar(cfg).obter("FOXTROT")
    assert len(c.responsaveis) == 1 and not c.problemas


def test_dois_responsaveis_ativos_bloqueia(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a"), linha("ALFA", "Resp B", "chave_b")])
    criar_chave(cfg, "chave_a"); criar_chave(cfg, "chave_b"); criar_relatorio(cfg, "UN-ALFA.pdf")
    cif = CifradorFalso()
    r = rodar(cfg, aud, "UN-ALFA.pdf", cif, EnviadorFalso())
    assert r.status == "BLOQUEADO" and cif.chamadas == []


def test_responsavel_inativo_e_ignorado(cfg):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a", ATIVO="não"),
                          linha("ALFA", "Resp B", "chave_b")])
    criar_chave(cfg, "chave_a"); criar_chave(cfg, "chave_b")
    c = carregar(cfg).obter("ALFA")
    assert c.responsavel.nome == "Resp B" and not c.problemas


def test_cenario3_unidade_inexistente(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a")])
    criar_chave(cfg, "chave_a"); criar_relatorio(cfg, "UN-XYZ.pdf")
    cif, env = CifradorFalso(), EnviadorFalso()
    r = rodar(cfg, aud, "UN-XYZ.pdf", cif, env)
    assert r.status == "BLOQUEADO" and "não existe no cadastro" in r.erros[0]
    assert cif.chamadas == [] and env.enviados == []


def test_nome_fora_do_padrao(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a")])
    criar_relatorio(cfg, "relatorio.pdf")
    assert rodar(cfg, aud, "relatorio.pdf", CifradorFalso(), EnviadorFalso()).status == "BLOQUEADO"


def test_cenario4_sem_chave(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "")])
    criar_relatorio(cfg, "UN-ALFA.pdf")
    cif, env = CifradorFalso(), EnviadorFalso()
    r = rodar(cfg, aud, "UN-ALFA.pdf", cif, env)
    assert r.status == "BLOQUEADO" and "Resp A" in r.erros[0]
    assert cif.chamadas == [] and env.enviados == []


def test_chave_inexistente_no_diretorio(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_fantasma")])
    criar_relatorio(cfg, "UN-ALFA.pdf")
    assert rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(), EnviadorFalso()).status == "BLOQUEADO"


def test_chave_privada_recusada(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a")])
    criar_chave(cfg, "chave_a", "-----BEGIN PRIVATE KEY-----\nxx\n-----END PRIVATE KEY-----")
    criar_relatorio(cfg, "UN-ALFA.pdf")
    cif = CifradorFalso()
    assert rodar(cfg, aud, "UN-ALFA.pdf", cif, EnviadorFalso()).status == "BLOQUEADO"
    assert cif.chamadas == []


def test_path_traversal_na_chave(cfg, tmp_path):
    (tmp_path / "fora.pub").write_text("pub")
    montar_planilha(cfg, [linha("ALFA", "Resp A", "../fora.pub")])
    assert carregar(cfg).obter("ALFA").problemas


def test_mesma_chave_em_dois_unidade_bloqueia(cfg):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a"), linha("FOXTROT", "Resp D", "chave_a")])
    criar_chave(cfg, "chave_a")
    cad = carregar(cfg)
    assert any("outras unidades" in p for p in cad.obter("FOXTROT").problemas)
    assert any("outras unidades" in p for p in cad.obter("ALFA").problemas)


def test_fingerprint_divergente(cfg):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a", FINGERPRINT_ESPERADO="abc123")])
    criar_chave(cfg, "chave_a")
    assert any("Fingerprint" in p for p in carregar(cfg).obter("ALFA").problemas)


def test_fingerprint_correto(cfg):
    from utilidades import sha256_arquivo
    k = criar_chave(cfg, "chave_a")
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a", FINGERPRINT_ESPERADO=sha256_arquivo(k))])
    assert not carregar(cfg).obter("ALFA").problemas


def test_cenario5_falha_criptografia(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a")])
    criar_chave(cfg, "chave_a"); criar_relatorio(cfg, "UN-ALFA.pdf")
    env = EnviadorFalso()
    r = rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(falhar=True), env)
    assert r.status == "FALHA_CRIPTO" and env.enviados == []
    assert aud.operacao(r.op_id)["erros"]
    assert not list(cfg.dir_processados.rglob("*.enc"))
    assert not any(cfg.dir_temp.glob("*")) if cfg.dir_temp.exists() else True


def test_cenario6_falha_envio_e_reenvio(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a")])
    criar_chave(cfg, "chave_a"); criar_relatorio(cfg, "UN-ALFA.pdf")
    cif = CifradorFalso()
    r = rodar(cfg, aud, "UN-ALFA.pdf", cif, EnviadorFalso(falhar={"un.alfa@inst.org"}))
    assert r.status == "ENVIO_PARCIAL"
    st = {e["destinatario"]: e["status"] for e in aud.envios(r.op_id)}
    assert st == {"resp.a@inst.org": "ENVIADO", "un.alfa@inst.org": "FALHA"}
    env2 = EnviadorFalso()
    r2 = dist.reenviar_falhas(cfg, aud, r.op_id, env2)
    assert r2.status == "CONCLUIDO"
    assert [d for d, _ in env2.enviados] == ["un.alfa@inst.org"]
    assert len(cif.chamadas) == 1


def test_reenvio_recusado_se_enc_adulterado(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a")])
    criar_chave(cfg, "chave_a"); criar_relatorio(cfg, "UN-ALFA.pdf")
    r = rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(), EnviadorFalso(falhar={"resp.a@inst.org"}))
    r.enc.write_bytes(b"adulterado")
    env = EnviadorFalso()
    assert dist.reenviar_falhas(cfg, aud, r.op_id, env).status == "REENVIO_RECUSADO"
    assert env.enviados == []


def test_cenario7_varios_relatorios(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a"), linha("FOXTROT", "Resp D", "chave_d"),
                          linha("ECHO", "Resp E", "chave_e")])
    for k in ("chave_a", "chave_d", "chave_e"):
        criar_chave(cfg, k)
    nomes = ("UN-ALFA.pdf", "UN-FOXTROT.pdf", "UN-ECHO.pdf")
    for n in nomes:
        criar_relatorio(cfg, n)
    cif, env = CifradorFalso(), EnviadorFalso()
    for n in nomes:
        assert rodar(cfg, aud, n, cif, env).status == "CONCLUIDO"
    assert cif.chamadas == ["chave_a", "chave_d", "chave_e"]
    for unidade in ("ALFA", "FOXTROT", "ECHO"):
        assert (cfg.dir_processados / f"UN-{unidade}" / f"UN-{unidade}.enc").is_file()
    assert len(env.enviados) == 6 and len({d for d, _ in env.enviados}) == 6


def test_envio_duplicado_bloqueado(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a")])
    criar_chave(cfg, "chave_a"); criar_relatorio(cfg, "UN-ALFA.pdf")
    assert rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(), EnviadorFalso()).status == "CONCLUIDO"
    cif, env = CifradorFalso(), EnviadorFalso()
    r = rodar(cfg, aud, "UN-ALFA.pdf", cif, env)
    assert r.status == "BLOQUEADO" and "duplicidade" in r.erros[0]
    assert cif.chamadas == [] and env.enviados == []
    assert rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(), EnviadorFalso(), forcar=True).status == "CONCLUIDO"


def test_dry_run_nao_cifra_nem_envia(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a")])
    criar_chave(cfg, "chave_a"); criar_relatorio(cfg, "UN-ALFA.pdf")
    cif, env = CifradorFalso(), EnviadorFalso()
    r = rodar(cfg, aud, "UN-ALFA.pdf", cif, env, dry_run=True)
    assert r.status == "SIMULACAO_OK" and cif.chamadas == [] and env.enviados == []
    assert not list(cfg.dir_processados.rglob("*")) and aud.operacoes() == []


def test_original_nunca_e_enviado(cfg):
    from envio_email import EnviadorEmail
    from utilidades import sha256_arquivo
    enc = cfg.dir_entrada / "x.enc"; enc.write_bytes(b"conteudo")
    ok, _, erro = EnviadorEmail(cfg).enviar("a@b.org", "s", "c", enc, proibir_sha=sha256_arquivo(enc))
    assert not ok and "idêntico" in erro
    pdf = cfg.dir_entrada / "r.pdf"; pdf.write_bytes(b"x")
    ok, _, erro = EnviadorEmail(cfg).enviar("a@b.org", "s", "c", pdf)
    assert not ok and ".enc" in erro


def test_planilha_sem_coluna(cfg):
    import pandas as pd
    pd.DataFrame({"UNIDADE": ["A"]}).to_excel(cfg.planilha, index=False)
    with pytest.raises(ErroCadastro):
        carregar(cfg)


class SMTPFalso:
    def __init__(self, falhas):
        self.falhas, self.msgs = falhas, []
    def login(self, u, p): pass
    def send_message(self, m):
        if self.falhas:
            self.falhas -= 1
            raise OSError("conexão recusada")
        self.msgs.append(m)
    def quit(self): pass


def test_smtp_retentativas_e_um_destinatario_por_mensagem(cfg):
    from envio_email import EnviadorEmail
    cfg.smtp_tentativas = 3
    enc = cfg.dir_entrada / "a.enc"; enc.write_bytes(b"cifrado")
    s = SMTPFalso(falhas=2)
    e = EnviadorEmail(cfg, smtp_factory=lambda c: s, dormir=lambda x: None)
    ok, tent, _ = e.enviar("a@b.org", "assunto", "corpo", enc)
    assert ok and tent == 3 and s.msgs[0]["To"] == "a@b.org" and s.msgs[0]["Cc"] is None  # padrão: sem cópia


def test_smtp_sem_tls_recusado(cfg):
    from envio_email import EnviadorEmail
    cfg.smtp_tls = cfg.smtp_ssl = False
    enc = cfg.dir_entrada / "a.enc"; enc.write_bytes(b"c")
    ok, _, erro = EnviadorEmail(cfg, dormir=lambda x: None).enviar("a@b.org", "s", "c", enc)
    assert not ok and "TLS" in erro


def test_senha_nao_aparece_no_repr(cfg):
    cfg.smtp_password = "SEGREDO123"
    assert "SEGREDO123" not in repr(cfg)


def test_so_email_da_unidade_vai_para_a_unidade(cfg, aud):
    # Cadastro real: o destino é o e-mail institucional da unidade; EMAIL_RESPONSAVEL em branco.
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a", EMAIL_RESPONSAVEL="")])
    criar_chave(cfg, "chave_a"); criar_relatorio(cfg, "UN-ALFA.pdf")
    assert carregar(cfg).obter("ALFA").problemas == []
    cfg.enviar_para_email_unidade = False  # mesmo assim a unidade é o destino, por ser o único
    env = EnviadorFalso()
    r = rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(), env)
    assert r.status == "CONCLUIDO" and [d for d, _ in env.enviados] == ["un.alfa@inst.org"]


def test_sem_nenhum_email_bloqueia(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a", EMAIL_RESPONSAVEL="", EMAIL_UNIDADE="")])
    criar_chave(cfg, "chave_a"); criar_relatorio(cfg, "UN-ALFA.pdf")
    assert any("Sem e-mail de destino" in p for p in carregar(cfg).obter("ALFA").problemas)
    env = EnviadorFalso()
    r = rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(), env)
    assert r.status == "BLOQUEADO" and env.enviados == []


def test_adicionar_relatorio_pela_interface(tmp_path):
    ent = tmp_path / "entrada"
    ok, m = dist.adicionar_relatorio(ent, "UN-ALFA.pdf", b"conteudo")
    assert ok and (ent / "UN-ALFA.pdf").read_bytes() == b"conteudo"
    assert oct((ent / "UN-ALFA.pdf").stat().st_mode & 0o777) == "0o600"
    ok, m = dist.adicionar_relatorio(ent, "UN-ALFA.pdf", b"conteudo")      # mesmo conteúdo
    assert ok and "mesmo conteúdo" in m
    ok, m = dist.adicionar_relatorio(ent, "UN-ALFA.pdf", b"OUTRO")         # nunca sobrescreve
    assert not ok and (ent / "UN-ALFA.pdf").read_bytes() == b"conteudo"
    ok, m = dist.adicionar_relatorio(ent, "../../UN-BRAVO.pdf", b"x")       # caminho descartado
    assert ok and (ent / "UN-BRAVO.pdf").is_file() and not (tmp_path / "UN-BRAVO.pdf").exists()
    assert not dist.adicionar_relatorio(ent, "relatorio.pdf", b"x")[0]         # fora do padrão
    assert not dist.adicionar_relatorio(ent, "UN-CHARLIE.pdf", b"")[0]        # vazio
    ok, _ = dist.adicionar_relatorio(ent, "UN-SÃO JOÃO DA SERRA.pdf", b"x")
    assert ok


def test_smtp_sem_usuario_nao_faz_login(cfg):
    # Relay por IP: sem SMTP_USER não há login, e o envio segue normalmente.
    from envio_email import EnviadorEmail
    s = SMTPFalso(falhas=0)
    s.login = lambda *a: (_ for _ in ()).throw(AssertionError("não deveria autenticar"))
    cfg.smtp_user = ""
    enc = cfg.dir_entrada / "a.enc"; enc.write_bytes(b"cifrado")
    ok, tent, erro = EnviadorEmail(cfg, smtp_factory=lambda c: s, dormir=lambda x: None).enviar(
        "un.alfa@exemplo.org", "s", "c", enc)
    assert ok and tent == 1, erro


def test_config_le_ca_e_nome_tls(tmp_path, monkeypatch):
    import configuracao
    (tmp_path / "config").mkdir()
    for k in ("SMTP_CA_FILE", "SMTP_TLS_NOME"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SMTP_CA_FILE", "/x/ac.pem"); monkeypatch.setenv("SMTP_TLS_NOME", "smtp.mb")
    c = configuracao.carregar(tmp_path)
    assert c.smtp_ca_file == "/x/ac.pem" and c.smtp_tls_nome == "smtp.mb"


def _cfg_excecao(cfg, servidor="192.0.2.10", permitido="192.0.2.10"):
    cfg.smtp_server, cfg.smtp_sem_tls_permitido_para = servidor, permitido
    cfg.smtp_tls = cfg.smtp_ssl = False
    cfg.smtp_user = ""
    return cfg


def test_excecao_sem_tls_so_para_o_servidor_autorizado(cfg):
    from envio_email import EnviadorEmail
    enc = cfg.dir_entrada / "a.enc"; enc.write_bytes(b"cifrado")
    # servidor diferente do autorizado: recusado
    _cfg_excecao(cfg, servidor="192.0.2.99")
    ok, _, erro = EnviadorEmail(cfg, smtp_factory=lambda c: SMTPFalso(0), dormir=lambda x: None).enviar(
        "a@b.org", "s", "c", enc)
    assert not ok and "TLS" in erro
    # servidor autorizado: envia e registra o modo
    _cfg_excecao(cfg)
    e = EnviadorEmail(cfg, smtp_factory=lambda c: SMTPFalso(0), dormir=lambda x: None)
    ok, _, erro = e.enviar("a@b.org", "s", "c", enc)
    assert ok and e.ultimo_modo.startswith("SEM TLS"), erro


def test_excecao_sem_tls_nunca_com_credenciais(cfg):
    from envio_email import EnviadorEmail
    enc = cfg.dir_entrada / "a.enc"; enc.write_bytes(b"cifrado")
    _cfg_excecao(cfg); cfg.smtp_user = "usuario"
    ok, _, erro = EnviadorEmail(cfg, smtp_factory=lambda c: SMTPFalso(0), dormir=lambda x: None).enviar(
        "a@b.org", "s", "c", enc)
    assert not ok and "Credenciais" in erro


def test_excecao_registra_transporte_na_auditoria(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a", EMAIL_RESPONSAVEL="")])
    criar_chave(cfg, "chave_a"); criar_relatorio(cfg, "UN-ALFA.pdf")
    class Env(EnviadorFalso):
        ultimo_modo = "SEM TLS (exceção autorizada)"
    r = rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(), Env())
    assert r.status == "CONCLUIDO"
    ev = [dict(x) for x in aud.db.execute("SELECT etapa, detalhe FROM eventos WHERE etapa='ENVIO'")]
    assert ev and "SEM TLS" in ev[0]["detalhe"]


def test_remetente_invalido_bloqueia_envio(cfg):
    from envio_email import EnviadorEmail
    enc = cfg.dir_entrada / "a.enc"; enc.write_bytes(b"cifrado")
    cfg.smtp_from = "<remetente>"
    s = SMTPFalso(0)
    ok, _, erro = EnviadorEmail(cfg, smtp_factory=lambda c: s, dormir=lambda x: None).enviar(
        "a@b.org", "s", "c", enc)
    assert not ok and "SMTP_FROM" in erro and s.msgs == []


def test_recusa_do_servidor_nao_e_repetida(cfg):
    import smtplib
    from envio_email import EnviadorEmail
    enc = cfg.dir_entrada / "a.enc"; enc.write_bytes(b"cifrado")
    cfg.smtp_tentativas = 3
    class Recusa(SMTPFalso):
        def send_message(self, m):
            raise smtplib.SMTPRecipientsRefused({"x@b.org": (454, b"4.7.1 Relay access denied")})
    esperas = []
    ok, tent, erro = EnviadorEmail(cfg, smtp_factory=lambda c: Recusa(0), dormir=esperas.append).enviar(
        "x@b.org", "s", "c", enc)
    assert not ok and tent == 1 and esperas == [] and "Relay access denied" in erro


def test_so_criptografar_nao_envia_nem_bloqueia_o_envio_real(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a")])
    criar_chave(cfg, "chave_a"); criar_relatorio(cfg, "UN-ALFA.pdf")
    env = EnviadorFalso()
    r = rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(), env, apenas_criptografar=True)
    assert r.status == "TESTE_CRIPTO" and env.enviados == []
    assert r.enc.name == "UN-ALFA.enc" and r.enc.parent.parent.name == "TESTE" and r.enc.is_file()
    r_b = rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(), env, apenas_criptografar=True)
    assert r_b.enc.name == "UN-ALFA.enc" and r_b.enc != r.enc and r.enc.is_file()   # não sobrescreve
    assert not (cfg.dir_processados / "UN-ALFA").exists()
    assert not list(cfg.dir_temp.iterdir())                         # temporário removido
    # o envio real continua permitido (teste não conta como distribuído)
    r2 = rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(), env)
    assert r2.status == "CONCLUIDO" and len(env.enviados) == 2


def test_so_criptografar_respeita_bloqueios(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "nao_existe")])
    criar_relatorio(cfg, "UN-ALFA.pdf")
    r = rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(), None, apenas_criptografar=True)
    assert r.status == "BLOQUEADO" and r.enc is None


def test_limpar_entrada_remove_so_os_relatorios(cfg, aud):
    criar_relatorio(cfg, "UN-ALFA.pdf"); criar_relatorio(cfg, "UN-BRAVO.pdf")
    (cfg.dir_entrada / ".gitkeep").write_text("")
    (cfg.dir_processados / "UN-ALFA").mkdir(parents=True)
    enc = cfg.dir_processados / "UN-ALFA" / "UN-ALFA.enc"; enc.write_bytes(b"cifrado")
    removidos = dist.limpar_entrada(cfg.dir_entrada)
    assert removidos == ["UN-ALFA.pdf", "UN-BRAVO.pdf"]
    assert dist.listar_relatorios(cfg.dir_entrada) == []
    assert (cfg.dir_entrada / ".gitkeep").exists() and enc.read_bytes() == b"cifrado"
    assert dist.limpar_entrada(cfg.dir_entrada) == []          # limpar de novo não faz nada


def test_nome_do_enc_sempre_un_nome_mesmo_repetindo(cfg, aud):
    montar_planilha(cfg, [linha("ALFA", "Resp A", "chave_a")])
    criar_chave(cfg, "chave_a"); criar_relatorio(cfg, "UN-ALFA.pdf")
    env = EnviadorFalso()
    r1 = rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(), env)
    r2 = rodar(cfg, aud, "UN-ALFA.pdf", CifradorFalso(), env, forcar=True)
    assert r1.enc.name == r2.enc.name == "UN-ALFA.enc" and r1.enc != r2.enc
    assert r1.enc.is_file() and r2.enc.is_file()


def test_email_com_assinatura_html_e_logo_embutido(cfg, tmp_path):
    import email
    from email import policy
    from envio_email import EnviadorEmail, html_para_texto
    cfg.assinatura_html = ('<table><tr><td><img src="https://exemplo.org/logo.png" dfsrc="doc:x"/></td>'
                           '<td><b>CSIRT</b><br/>Equipe de Resposta a Incidentes</td></tr></table>')
    logo = tmp_path / "email_logo.png"; logo.write_bytes(b"\x89PNG\r\n\x1a\nFAKE"); cfg.logo = logo
    enc = cfg.dir_entrada / "UN-ALFA.enc"; enc.write_bytes(b"cifrado")
    m = EnviadorEmail(cfg)._montar("a@b.org", "Assunto", "Linha 1\nLinha <2>", enc)
    msg = email.message_from_bytes(m.as_bytes(), policy=policy.default)
    tipos = [p.get_content_type() for p in msg.walk()]
    assert tipos[:2] == ["multipart/mixed", "multipart/alternative"] and "image/png" in tipos
    htm = msg.get_body(("html",)).get_content()
    assert "cid:" in htm and "exemplo.org/logo.png" not in htm and "Linha &lt;2&gt;" in htm and "CSIRT" in htm
    assert 'width="90"' in htm
    txt = msg.get_body(("plain",)).get_content()
    assert txt.startswith("Linha 1") and "CSIRT" in txt and "Equipe de Resposta a Incidentes" in txt and "<" not in txt.split("\n")[-1]
    assert [p.get_filename() for p in msg.iter_attachments()][-1] == "UN-ALFA.enc"
    assert html_para_texto("<div>a&nbsp;&ccedil;</div><div>b</div>") == "a ç\nb"


def test_email_sem_assinatura_continua_texto_simples(cfg):
    from envio_email import EnviadorEmail
    cfg.assinatura_html = ""
    enc = cfg.dir_entrada / "UN-ALFA.enc"; enc.write_bytes(b"cifrado")
    m = EnviadorEmail(cfg)._montar("a@b.org", "A", "corpo", enc)
    assert m.get_body(("plain",)).get_content().strip() == "corpo" and m.get_body(("html",)) is None


def test_assunto_vira_uma_linha(tmp_path, monkeypatch):
    import configuracao
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "email_assunto.txt").write_text(" \t[TLP] Assunto\n - UN-{unidade} \n", encoding="utf-8")
    assert configuracao.carregar(tmp_path).assunto == "[TLP] Assunto - UN-{unidade}"


def test_copia_para_csirt(cfg, tmp_path, monkeypatch):
    import configuracao
    from envio_email import EnviadorEmail
    enc = cfg.dir_entrada / "a.enc"; enc.write_bytes(b"cifrado")
    cfg.email_copia = "csirt@exemplo.org"
    s = SMTPFalso(0)
    ok, _, erro = EnviadorEmail(cfg, smtp_factory=lambda c: s, dormir=lambda x: None).enviar(
        "un.alfa@exemplo.org", "s", "c", enc)
    assert ok, erro
    assert s.msgs[0]["To"] == "un.alfa@exemplo.org" and s.msgs[0]["Cc"] == "csirt@exemplo.org"
    # não duplica quando o destinatário já é o próprio CSIRT
    s2 = SMTPFalso(0)
    EnviadorEmail(cfg, smtp_factory=lambda c: s2, dormir=lambda x: None).enviar("CSIRT@exemplo.org", "s", "c", enc)
    assert s2.msgs[0]["Cc"] is None
    # cópia inválida bloqueia; vazia desliga
    cfg.email_copia = "invalido"
    assert not EnviadorEmail(cfg, smtp_factory=lambda c: SMTPFalso(0)).enviar("a@b.org", "s", "c", enc)[0]
    cfg.email_copia = ""
    s3 = SMTPFalso(0)
    EnviadorEmail(cfg, smtp_factory=lambda c: s3, dormir=lambda x: None).enviar("a@b.org", "s", "c", enc)
    assert s3.msgs[0]["Cc"] is None
    # padrão: sem cópia; EMAIL_COPIA=<endereço> liga
    (tmp_path / "cfgx" / "config").mkdir(parents=True)
    monkeypatch.delenv("EMAIL_COPIA", raising=False)
    assert configuracao.carregar(tmp_path / "cfgx").email_copia == ""
    monkeypatch.setenv("EMAIL_COPIA", "csirt@exemplo.org")
    assert configuracao.carregar(tmp_path / "cfgx").email_copia == "csirt@exemplo.org"
