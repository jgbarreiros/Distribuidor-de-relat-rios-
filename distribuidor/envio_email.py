"""Envio SMTP com TLS obrigatório, autenticação, tentativas e verificação de anexo.

Única exceção ao TLS: SMTP_SEM_TLS_PERMITIDO_PARA igual a SMTP_SERVER (relay interno
autorizado pelo responsável). Mesmo assim, se o servidor oferecer STARTTLS, ele é usado;
credenciais nunca trafegam sem TLS; o modo usado fica em `ultimo_modo` para a auditoria."""
import html
import re
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from utilidades import email_valido, sha256_arquivo


def html_para_texto(h: str) -> str:
    """Versão texto da assinatura HTML (para leitores que não exibem HTML)."""
    t = re.sub(r"(?is)<(script|style).*?</\1>", "", h or "")
    t = re.sub(r"(?i)<br\s*/?>|</(div|tr|p|table)>", "\n", t)
    t = re.sub(r"(?i)</td>", " ", t)
    t = html.unescape(re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ")
    linhas = [re.sub(r"[ \t]+", " ", ln).strip() for ln in t.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(linhas)).strip()


def montar_html(corpo: str, assinatura_html: str, cid_logo: str = "") -> str:
    """Corpo (texto do modelo, escapado) + assinatura HTML do operador."""
    corpo_html = "<br>\n".join(html.escape(ln) for ln in corpo.splitlines())
    assin = assinatura_html
    if cid_logo:  # troca a 1ª imagem da assinatura pela imagem embutida
        assin = re.sub(r'(<img\b[^>]*?\bsrc=)"[^"]*"', rf'\1"cid:{cid_logo}"', assin, count=1)
        # o logo embutido tem 180 px (nítido em telas de alta resolução) e é exibido com 90 px
        assin = re.sub(r'<img\b(?![^>]*\bwidth=)', '<img width="90" height="90"', assin, count=1)
        assin = re.sub(r'\sdfsrc="[^"]*"', "", assin)
    return ('<html><body><div style="font-family: arial, helvetica, sans-serif; font-size: 13px; '
            f'color: #1a1a1a;">{corpo_html}</div><br>\n{assin}</body></html>')


class EnviadorEmail:
    def __init__(self, cfg, smtp_factory=None, dormir=time.sleep):
        self.cfg = cfg
        self._factory = smtp_factory
        self._dormir = dormir
        self.ultimo_modo = ""  # "TLS" ou "SEM TLS (exceção autorizada)"

    def _verificar_anexo(self, anexo: Path, proibir_sha):
        if anexo.suffix.lower() != ".enc":
            raise ValueError("Somente arquivos .enc podem ser enviados")
        if not anexo.is_file() or anexo.stat().st_size == 0:
            raise ValueError("Anexo .enc ausente ou vazio")
        if proibir_sha and sha256_arquivo(anexo) == proibir_sha:
            raise ValueError("Anexo idêntico ao original (não criptografado); envio bloqueado")

    def _conectar(self):
        c = self.cfg
        excecao = c.smtp_excecao_sem_tls
        if not (c.smtp_tls or c.smtp_ssl or excecao):
            raise ValueError("SMTP sem TLS/SSL não é permitido")
        if excecao and c.smtp_user:
            raise ValueError("Credenciais não podem ser usadas sem TLS: deixe SMTP_USER vazio")
        if self._factory:
            self.ultimo_modo = "SEM TLS (exceção autorizada)" if excecao and not c.smtp_tls else "TLS"
            return self._factory(c)
        # Certificado do servidor SEMPRE verificado; aceita AC interna via SMTP_CA_FILE.
        ctx = ssl.create_default_context(cafile=c.smtp_ca_file or None)
        if c.smtp_ssl:
            return smtplib.SMTP_SSL(c.smtp_server, c.smtp_port, context=ctx, timeout=30,
                                    local_hostname=getattr(c, "smtp_helo", "") or None)
        s = smtplib.SMTP(c.smtp_server, c.smtp_port, timeout=30,
                         local_hostname=getattr(c, "smtp_helo", "") or None)
        if excecao:
            s.ehlo()
            if not s.has_extn("starttls"):
                self.ultimo_modo = "SEM TLS (exceção autorizada)"
                return s
        self.ultimo_modo = "TLS"
        if c.smtp_tls_nome:
            s._host = c.smtp_tls_nome  # noqa: SLF001 nome conferido no certificado (servidor por IP)
        s.starttls(context=ctx)
        return s

    def _montar(self, destinatario, assunto, corpo, anexo: Path) -> EmailMessage:
        m = EmailMessage()
        m["From"] = self.cfg.smtp_from
        m["To"] = destinatario  # uma mensagem por destinatário: ninguém vê a lista
        cc = self.copia_para(destinatario)
        if cc:
            m["Cc"] = cc  # cópia para o CSIRT (EMAIL_COPIA)
        m["Subject"] = assunto
        assin = getattr(self.cfg, "assinatura_html", "") or ""
        if assin:
            m.set_content(corpo + "\n\n" + html_para_texto(assin))
            logo = getattr(self.cfg, "logo", None)
            cid = make_msgid(domain="csirt.exemplo")[1:-1] if logo and Path(logo).is_file() else ""
            m.add_alternative(montar_html(corpo, assin, cid), subtype="html")
            if cid:
                tipo = "jpeg" if Path(logo).suffix.lower() in (".jpg", ".jpeg") else "png"
                m.get_payload()[1].add_related(Path(logo).read_bytes(), maintype="image", subtype=tipo,
                                               cid=f"<{cid}>", filename=Path(logo).name)
        else:
            m.set_content(corpo)
        m.add_attachment(anexo.read_bytes(), maintype="application",
                         subtype="octet-stream", filename=anexo.name)
        return m

    def copia_para(self, destinatario) -> str:
        cc = (getattr(self.cfg, "email_copia", "") or "").strip()
        return cc if cc and cc.lower() != str(destinatario).strip().lower() else ""

    def enviar(self, destinatario, assunto, corpo, anexo, proibir_sha=None):
        """Retorna (ok, tentativas, erro). Nunca inclui a senha no erro."""
        anexo = Path(anexo)
        if not email_valido(destinatario):
            return False, 0, f"Endereço inválido: {destinatario}"
        if not email_valido(self.cfg.smtp_from):
            return False, 0, f"Remetente (SMTP_FROM) inválido: '{self.cfg.smtp_from}'"
        if self.copia_para(destinatario) and not email_valido(self.copia_para(destinatario)):
            return False, 0, f"Endereço de cópia (EMAIL_COPIA) inválido: '{self.cfg.email_copia}'"
        try:
            self._verificar_anexo(anexo, proibir_sha)
            msg = self._montar(destinatario, assunto, corpo, anexo)
        except Exception as e:  # noqa: BLE001
            return False, 0, str(e)

        ultimo = ""
        for tentativa in range(1, max(1, self.cfg.smtp_tentativas) + 1):
            try:
                s = self._conectar()
                try:
                    if self.cfg.smtp_user:
                        s.login(self.cfg.smtp_user, self.cfg.smtp_password)
                    s.send_message(msg)
                finally:
                    try:
                        s.quit()
                    except Exception:  # noqa: BLE001
                        pass
                return True, tentativa, ""
            except smtplib.SMTPAuthenticationError:
                return False, tentativa, "Falha de autenticação SMTP (não será repetida)"
            except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused) as e:
                # Recusa do servidor (ex.: "Relay access denied"): repetir não resolve.
                return False, tentativa, f"{type(e).__name__}: {e}"[:300] + " (não será repetida)"
            except ValueError as e:
                return False, tentativa, str(e)
            except Exception as e:  # noqa: BLE001
                ultimo = f"{type(e).__name__}: {e}"[:300]
                if tentativa < self.cfg.smtp_tentativas:
                    self._dormir(2 ** tentativa)
        return False, self.cfg.smtp_tentativas, ultimo
