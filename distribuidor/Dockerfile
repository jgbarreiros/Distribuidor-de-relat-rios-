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
    PATH=/opt/venv/bin:$PATH

# Python e fuso horário (a cifra é feita pela biblioteca cryptography, sem ferramentas externas).
RUN if [ -n "$APT_MIRROR" ]; then \
      rm -f /etc/apt/sources.list.d/ubuntu.sources; \
      printf 'deb %s noble main restricted universe multiverse\ndeb %s noble-updates main restricted universe multiverse\ndeb %s noble-security main restricted universe multiverse\n' \
        "$APT_MIRROR" "$APT_MIRROR" "$APT_MIRROR" > /etc/apt/sources.list; \
    fi \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      python3 python3-venv ca-certificates tzdata \
 && rm -rf /var/lib/apt/lists/*

RUN (userdel -r ubuntu 2>/dev/null || true) \
 && useradd --create-home --uid 1000 app \
 && mkdir -p /app /saida \
 && python3 -m venv /opt/venv

WORKDIR /app

COPY distribuidor/requirements.txt .
COPY wheels/ /wheels/
RUN pip install --find-links=/wheels -r requirements.txt \
 && rm -rf /wheels

COPY --chown=app:app distribuidor/*.py ./
COPY --chown=app:app distribuidor/.streamlit/ ./.streamlit/
COPY --chown=app:app distribuidor/assets/ ./assets/

# Pastas de dados (no compose elas são montadas a partir de ./distribuidor/...)
RUN mkdir -p config chaves_publicas banco entrada processados temporarios logs \
 && chmod 700 temporarios \
 && chown -R app:app /app /saida

USER app
EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/distribuidor/_stcore/health', timeout=3)" || exit 1

# Publicado pelo nginx em /distribuidor/ (o address do config.toml é sobrescrito aqui)
CMD ["streamlit", "run", "app.py", \
     "--server.address=0.0.0.0", "--server.port=8501", "--server.baseUrlPath=distribuidor", \
     "--server.headless=true", "--browser.gatherUsageStats=false"]
