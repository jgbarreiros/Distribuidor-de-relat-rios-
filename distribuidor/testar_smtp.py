"""Diagnóstico do servidor SMTP configurado em config/.env.

Por padrão NÃO envia e-mail: conecta, faz EHLO, lista as extensões, testa o STARTTLS
(com verificação do certificado) e mostra quem emitiu o certificado do servidor.

Envio de teste (só com confirmação explícita, e apenas de um .enc de teste):
    python3 testar_smtp.py --enviar-para seu.email@exemplo.org --confirmo
"""
import argparse
import smtplib
import socket
import ssl
import sys
import tempfile
from pathlib import Path

import configuracao


def _cert_info(host, port):
    """Faz STARTTLS SEM verificar só para LER o certificado apresentado (nada é enviado)."""
    s = smtplib.SMTP(host, port, timeout=15)
    try:
        s.ehlo()
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        s.starttls(context=ctx)
        der = s.sock.getpeercert(binary_form=True)
        versao = s.sock.version()
    finally:
        try:
            s.quit()
        except Exception:  # noqa: BLE001
            pass
    pem = ssl.DER_cert_to_PEM_cert(der)
    with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as f:
        f.write(pem)
    info = ssl._ssl._test_decode_cert(f.name)  # noqa: SLF001 (somente leitura)
    Path(f.name).unlink(missing_ok=True)
    return info, versao


def _testar_login(s, cfg):
    """Testa usuário/senha (não envia e-mail; a senha nunca é exibida)."""
    if not cfg.smtp_user:
        return True
    s.ehlo()
    print("Mecanismos de login (AUTH): " + (s.esmtp_features.get("auth", "") or "— nenhum anunciado"))
    try:
        s.login(cfg.smtp_user, cfg.smtp_password)
        print(f"[OK] Login aceito para {cfg.smtp_user}")
        return True
    except smtplib.SMTPAuthenticationError as e:
        print(f"[ERRO] Login RECUSADO para {cfg.smtp_user} (código {e.smtp_code}). Confira usuário e senha.")
    except smtplib.SMTPNotSupportedError:
        print("[ERRO] Este servidor/porta não oferece login (AUTH). Tente a porta 587 ou 465 do servidor de e-mail.")
    except (smtplib.SMTPException, OSError) as e:
        print(f"[ERRO] Login falhou para {cfg.smtp_user}: {type(e).__name__} "
              "(o servidor encerrou a conexão; confira usuário e senha).")
    return False


def _diagnosticar_ssl(cfg):
    ctx = ssl.create_default_context(cafile=cfg.smtp_ca_file or None)
    try:
        s = smtplib.SMTP_SSL(cfg.smtp_server, cfg.smtp_port, timeout=15, context=ctx)
    except ssl.SSLCertVerificationError as e:
        print(f"[ERRO] SSL falhou na verificação do certificado: {e.verify_message}")
        print("   Opções: SMTP_CA_FILE=<certificado da AC que emitiu o do servidor>.")
        return False
    except (OSError, smtplib.SMTPException) as e:
        print(f"[ERRO] SSL não conectou: {type(e).__name__}: {e}")
        return False
    try:
        print(f"[OK] SSL com verificação do certificado: OK ({s.sock.version()})")
        return _testar_login(s, cfg)
    finally:
        try:
            s.quit()
        except Exception:  # noqa: BLE001
            pass


def diagnosticar(cfg):
    host, port = cfg.smtp_server, cfg.smtp_port
    print(f"Servidor: {host}:{port}  |  usuário: {'(nenhum — autenticação por IP)' if not cfg.smtp_user else 'configurado'}")
    from utilidades import email_valido
    print(f"Remetente (SMTP_FROM): {cfg.smtp_from or '(VAZIO — preencha)'}"
          + ("" if email_valido(cfg.smtp_from) else "  [ERRO] não é um e-mail válido"))
    try:
        socket.create_connection((host, port), 10).close()
        print("[OK] Porta acessível")
    except OSError as e:
        print(f"[ERRO] Não conectou: {e}")
        return False
    if cfg.smtp_ssl:
        return _diagnosticar_ssl(cfg)
    s = smtplib.SMTP(host, port, timeout=15)
    try:
        code, banner = s.ehlo()
        print(f"EHLO: {code}  {banner.decode(errors='replace').splitlines()[0]}")
        ext = sorted(s.esmtp_features)
        print("Extensões: " + ", ".join(ext))
        tem_starttls = s.has_extn("starttls")
    finally:
        try:
            s.quit()
        except Exception:  # noqa: BLE001
            pass
    if not tem_starttls:
        if cfg.smtp_excecao_sem_tls:
            print("[AVISO] O servidor NÃO oferece STARTTLS. EXCEÇÃO AUTORIZADA para este servidor "
                  "(SMTP_SEM_TLS_PERMITIDO_PARA): o envio será sem TLS. O anexo .enc continua cifrado; "
                  "remetente, destinatários, assunto e corpo trafegam em claro.")
            if cfg.smtp_user:
                print("[ERRO] SMTP_USER está preenchido: credenciais não podem trafegar sem TLS.")
                return False
            return True
        print("[ERRO] O servidor NÃO oferece STARTTLS nesta porta. Pela regra do projeto, envio sem TLS é proibido.")
        print("   Exceção possível (só para um relay interno autorizado): SMTP_SEM_TLS_PERMITIDO_PARA=<servidor>.")
        return False
    print("[OK] STARTTLS oferecido")
    try:
        info, versao = _cert_info(host, port)
        subj = ", ".join("=".join(x[0]) for x in info.get("subject", ()))
        iss = ", ".join("=".join(x[0]) for x in info.get("issuer", ()))
        print(f"Certificado do servidor ({versao}):\n  Para: {subj}\n  Emitido por: {iss}\n"
              f"  Validade: {info.get('notBefore')} a {info.get('notAfter')}\n"
              f"  Nomes: {info.get('subjectAltName', '—')}")
    except Exception as e:  # noqa: BLE001
        print(f"[AVISO] Não foi possível ler o certificado: {type(e).__name__}: {e}")
    # Agora o teste real, com verificação (como o envio faz).
    s = smtplib.SMTP(host, port, timeout=15)
    try:
        s.ehlo()
        ctx = ssl.create_default_context(cafile=cfg.smtp_ca_file or None)
        if cfg.smtp_tls_nome:
            s._host = cfg.smtp_tls_nome  # noqa: SLF001 nome esperado no certificado
        s.starttls(context=ctx)
        print("[OK] STARTTLS com verificação do certificado: OK")
        return _testar_login(s, cfg)
    except ssl.SSLCertVerificationError as e:
        print(f"[ERRO] STARTTLS falhou na verificação do certificado: {e.verify_message}")
        print("   Opções: SMTP_CA_FILE=<certificado da AC que emitiu o do servidor> e/ou "
              "SMTP_TLS_NOME=<nome que está no certificado>.")
        return False
    finally:
        try:
            s.quit()
        except Exception:  # noqa: BLE001
            pass


def enviar_teste(cfg, destino):
    from envio_email import EnviadorEmail
    from utilidades import email_valido
    if not email_valido(cfg.smtp_from):
        print(f"[ERRO] Remetente (SMTP_FROM) inválido: '{cfg.smtp_from}'. Nada foi enviado.")
        return False
    if not email_valido(destino) or destino.lower().split("@")[0] in ("seu.email", "seu_endereco", "seu.nome.real"):
        print(f"[ERRO] Destino inválido ou de exemplo: '{destino}'. Use um endereço seu. Nada foi enviado.")
        return False
    with tempfile.TemporaryDirectory() as d:
        enc = Path(d) / "TESTE-DISTRIBUIDOR.enc"
        enc.write_bytes(b"ARQUIVO DE TESTE - NAO CONTEM DADOS. Distribuidor de Relatorios / CSIRT\n")
        ok, tent, erro = EnviadorEmail(cfg).enviar(
            destino, "[TESTE] Distribuidor de Relatórios – envio de teste",
            "Mensagem de TESTE do Distribuidor de Relatórios (CSIRT). O anexo não contém dados.\n", enc)
    print(("[OK] Aceito pelo servidor" if ok else f"[ERRO] Falhou: {erro}") + f" (tentativas: {tent})")
    print("Lembrete: aceito pelo servidor não confirma recebimento nem leitura.")
    return ok


def sondar(servidor, porta, remetente, destino, helos):
    """Pergunta ao servidor se aceitaria o destinatário (MAIL FROM + RCPT TO) e cancela (RSET).
    NENHUMA mensagem é transmitida (não há DATA). Testa cada nome de apresentação (HELO)."""
    resultados = []
    for helo in helos:
        rot = helo or f"(nome da máquina: {socket.getfqdn()})"
        try:
            s = smtplib.SMTP(servidor, porta, timeout=15, local_hostname=helo or None)
            try:
                s.ehlo()
                c1, m1 = s.mail(remetente)
                c2, m2 = s.rcpt(destino) if c1 == 250 else (c1, m1)
                s.rset()
            finally:
                try:
                    s.quit()
                except Exception:  # noqa: BLE001
                    pass
            msg = (m2 or b"").decode(errors="replace")
            resultados.append((rot, c2, msg))
        except (OSError, smtplib.SMTPException) as e:
            resultados.append((rot, None, f"{type(e).__name__}: {e}"))
    print(f"Sondagem em {servidor}:{porta}  (remetente {remetente} -> {destino}; nada é enviado)")
    for rot, cod, msg in resultados:
        marca = "[OK] ACEITARIA" if cod in (250, 251) else "[ERRO] recusa"
        print(f"  HELO {rot:<40} {marca}  {cod or ''} {msg[:110]}")
    return any(cod in (250, 251) for _, cod, _ in resultados)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--enviar-para")
    ap.add_argument("--confirmo", action="store_true")
    ap.add_argument("--sondar", metavar="DESTINO",
                    help="só pergunta se o servidor aceitaria este destinatário (não envia nada)")
    ap.add_argument("--servidor", help="servidor a sondar (padrão: SMTP_SERVER do .env)")
    ap.add_argument("--porta", type=int, default=None)
    ap.add_argument("--helo", action="append", default=None,
                    help="nome de apresentação a testar (pode repetir)")
    a = ap.parse_args(argv)
    cfg = configuracao.carregar()
    if a.sondar:
        from utilidades import email_valido
        if not email_valido(a.sondar) or not email_valido(cfg.smtp_from):
            sys.exit("Destino ou SMTP_FROM inválido.")
        helos = [None] + (a.helo or ["csirt.exemplo", "exemplo.org"])
        ok = sondar(a.servidor or cfg.smtp_server, a.porta or cfg.smtp_port or 25, cfg.smtp_from, a.sondar, helos)
        sys.exit(0 if ok else 1)
    if not cfg.smtp_server:
        sys.exit("SMTP_SERVER não configurado em config/.env")
    ok = diagnosticar(cfg)
    if a.enviar_para:
        if not a.confirmo:
            sys.exit("Para enviar o e-mail de teste, repita com --confirmo.")
        if not ok:
            sys.exit("Diagnóstico com falha: envio de teste não realizado.")
        enviar_teste(cfg, a.enviar_para)


if __name__ == "__main__":
    main()
