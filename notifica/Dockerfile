# Build feito a partir da pasta raiz (context: .).
# Pacotes Python: usa as wheels de wheels/ se houver (build sem internet); senão baixa do PyPI.
FROM ubuntu:24.04

ARG APT_MIRROR=""

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LANG=C.UTF-8 \
    TZ=America/Sao_Paulo \
    NOTIFICA_OUT_DIR=/saida/relatorio_notificacao \
    NOTIFICA_SAVE_DISK=0 \
    PATH=/opt/venv/bin:$PATH

# Python, LibreOffice (.docx -> .pdf), fonte do modelo (Carlito) e fuso horário.
RUN if [ -n "$APT_MIRROR" ]; then \
      rm -f /etc/apt/sources.list.d/ubuntu.sources; \
      printf 'deb %s noble main restricted universe multiverse\ndeb %s noble-updates main restricted universe multiverse\ndeb %s noble-security main restricted universe multiverse\n' \
        "$APT_MIRROR" "$APT_MIRROR" "$APT_MIRROR" > /etc/apt/sources.list; \
    fi \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      python3 python3-venv ca-certificates tzdata \
      libreoffice-writer \
      fonts-crosextra-carlito fonts-liberation fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

RUN (userdel -r ubuntu 2>/dev/null || true) \
 && useradd --create-home --uid 1000 app \
 && mkdir -p /app /saida \
 && chown -R app:app /app /saida \
 && python3 -m venv /opt/venv

WORKDIR /app

# Pacotes Python (wheels/ locais primeiro, PyPI se faltar algo)
COPY notifica/requirements.txt .
COPY wheels/ /wheels/
RUN pip install --find-links=/wheels -r requirements.txt \
 && rm -rf /wheels

# Código, template, logo (se houver) e tema escuro (.streamlit/config.toml)
COPY --chown=app:app notifica/ ./

USER app
EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/notifica/_stcore/health', timeout=3)" || exit 1

# Publicado pelo nginx em /notifica/
CMD ["streamlit", "run", "app.py", \
     "--server.address=0.0.0.0", "--server.port=8501", "--server.baseUrlPath=notifica", \
     "--server.headless=true", "--browser.gatherUsageStats=false"]
