"""Configuração via variáveis de ambiente / config/.env (sem credenciais no código)."""
import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

BASE = Path(__file__).resolve().parent

ASSUNTO_PADRAO = "Distribuição de Relatório de Exposição de Dados – UN-{unidade}"
CORPO_PADRAO = (
    "Prezado(a),\n\nEncaminhamos, em anexo, o relatório de exposição de dados "
    "referente à unidade-{unidade}.\n\nO documento encontra-se criptografado.\n\n"
    "Atenciosamente,\n\nEquipe CSIRT\n"
)


def _bool(valor, padrao=False):
    if valor is None:
        return padrao
    return str(valor).strip().lower() in ("1", "true", "sim", "yes")


@dataclass
class Config:
    base: Path = BASE
    planilha: Path = None
    dir_chaves: Path = None
    dir_entrada: Path = None
    dir_processados: Path = None
    dir_temp: Path = None
    dir_logs: Path = None
    db_path: Path = None
    smtp_server: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = field(default="", repr=False)  # nunca aparece em repr/logs
    smtp_from: str = ""
    smtp_tls: bool = True
    smtp_ssl: bool = False
    smtp_ca_file: str = ""   # certificado da AC interna que emitiu o do servidor SMTP (opcional)
    smtp_tls_nome: str = ""  # nome esperado no certificado, quando o servidor é acessado por IP
    # Exceção explícita: servidor (exatamente este valor) autorizado a receber SEM TLS.
    smtp_sem_tls_permitido_para: str = ""
    smtp_helo: str = ""  # nome de apresentação (EHLO); vazio = nome da máquina
    # Decisão do operador (01/12/2026): certificado vencido gera aviso, mas não bloqueia.
    permitir_certificado_vencido: bool = True

    @property
    def smtp_excecao_sem_tls(self) -> bool:
        return bool(self.smtp_sem_tls_permitido_para) and \
            self.smtp_sem_tls_permitido_para.strip() == str(self.smtp_server).strip()
    smtp_tentativas: int = 3
    enviar_para_email_unidade: bool = True
    # Cópia (Cc) de todo e-mail de distribuição (EMAIL_COPIA). Vazio = sem cópia.
    email_copia: str = ""
    assunto: str = ASSUNTO_PADRAO
    corpo: str = CORPO_PADRAO
    assinatura_html: str = ""   # config/email_assinatura.html (opcional)
    logo: Path = None           # config/email_logo.png|.jpg (opcional, embutido no e-mail)

    def __post_init__(self):
        b = Path(self.base)
        self.planilha = self.planilha or b / "config" / "integrantes.xlsx"
        self.dir_chaves = self.dir_chaves or b / "chaves_publicas"
        self.dir_entrada = self.dir_entrada or b / "entrada"
        self.dir_processados = self.dir_processados or b / "processados"
        self.dir_temp = self.dir_temp or b / "temporarios"
        self.dir_logs = self.dir_logs or b / "logs"
        self.db_path = self.db_path or b / "banco" / "distribuicao.db"


def carregar(base: Path = BASE) -> Config:
    base = Path(base)
    if load_dotenv:
        load_dotenv(base / "config" / ".env")
    e = os.environ

    def ler(nome, padrao):
        p = base / "config" / nome
        return p.read_text(encoding="utf-8").strip("\n") if p.is_file() else padrao

    logo = next((base / "config" / n for n in ("email_logo.png", "email_logo.jpg", "email_logo.jpeg")
                 if (base / "config" / n).is_file()), None)

    return Config(
        base=base,
        smtp_server=e.get("SMTP_SERVER", ""),
        smtp_port=int(e.get("SMTP_PORT", "587")),
        smtp_user=e.get("SMTP_USER", ""),
        smtp_password=e.get("SMTP_PASSWORD", ""),
        smtp_from=e.get("SMTP_FROM", e.get("SMTP_USER", "")),
        smtp_tls=_bool(e.get("SMTP_USE_TLS"), True),
        smtp_ssl=_bool(e.get("SMTP_USE_SSL"), False),
        smtp_ca_file=e.get("SMTP_CA_FILE", ""),
        smtp_tls_nome=e.get("SMTP_TLS_NOME", ""),
        smtp_sem_tls_permitido_para=e.get("SMTP_SEM_TLS_PERMITIDO_PARA", ""),
        smtp_helo=e.get("SMTP_HELO", ""),
        permitir_certificado_vencido=_bool(e.get("PERMITIR_CERTIFICADO_VENCIDO"), True),
        smtp_tentativas=int(e.get("SMTP_TENTATIVAS", "3")),
        enviar_para_email_unidade=_bool(e.get("ENVIAR_PARA_EMAIL_UNIDADE"), True),
        email_copia=e.get("EMAIL_COPIA", "").strip(),
        # Assunto numa linha só: quebras de linha/tabulações no arquivo impediriam o envio.
        assunto=" ".join(ler("email_assunto.txt", ASSUNTO_PADRAO).split()),
        corpo=ler("email_corpo.txt", CORPO_PADRAO),
        assinatura_html=ler("email_assinatura.html", ""),
        logo=logo,
    )
