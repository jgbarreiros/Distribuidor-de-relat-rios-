import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import configurar_smtp as cs  # noqa: E402
import configuracao  # noqa: E402


def test_atualizar_env_troca_remove_e_protege(tmp_path):
    (tmp_path / "config").mkdir()
    env = tmp_path / "config" / ".env"
    env.write_text("EMAIL_COPIA=csirt@exemplo.org\n# comentário\nSMTP_SERVER=192.0.2.10\nSMTP_PORT=25\n"
                   "SMTP_USER=\nSMTP_SEM_TLS_PERMITIDO_PARA=192.0.2.10\nSMTP_HELO=csirt.exemplo\n", encoding="utf-8")
    bk = cs.atualizar_env(env, {"SMTP_SERVER": "smtp.exemplo.org", "SMTP_PORT": "587",
                                "SMTP_USER": "fulano@exemplo.org", "SMTP_PASSWORD": "s3nh@=com#sinais",
                                "SMTP_USE_TLS": "true"})
    txt = env.read_text(encoding="utf-8")
    assert "SEM_TLS" not in txt and "SMTP_HELO" not in txt and "EMAIL_COPIA=csirt@exemplo.org" in txt
    assert "# comentário" in txt and txt.count("SMTP_SERVER=") == 1
    assert oct(env.stat().st_mode & 0o777) == "0o600" and oct(bk.stat().st_mode & 0o777) == "0o600"
    assert "192.0.2.10" in bk.read_text()
    for k in ("SMTP_SERVER", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD"):
        os.environ.pop(k, None)
    cfg = configuracao.carregar(tmp_path)
    assert cfg.smtp_server == "smtp.exemplo.org" and cfg.smtp_port == 587
    assert cfg.smtp_password == "s3nh@=com#sinais" and not cfg.smtp_excecao_sem_tls
    assert "s3nh@" not in repr(cfg)                         # senha fora do repr
