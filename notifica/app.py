import io
import os
import streamlit as st
from openpyxl import load_workbook

# Importação flexível de módulo
try:
    from conversor import extract_geral, extract_sheet, extract_txt, format_records, SHEETS, DOMINIO
except ImportError:
    from conversor.conversor import extract_geral, extract_sheet, extract_txt, format_records, SHEETS, DOMINIO

try:
    import notifica_es
    import relatorio
except ImportError:
    from conversor import notifica_es, relatorio

import datetime as dt
import hmac
import pandas as pd
TEMPLATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "template_relatorio.docx")

LOGO_PATH = "logo.png"

st.set_page_config(
    page_title="Notifica", 
    page_icon=LOGO_PATH if os.path.exists(LOGO_PATH) else "🛡️",
    layout="centered"
)

# Controle de estado para o botão de limpar
if "uploader_key" not in st.session_state:
    st.session_state.uploader_key = 0
for _k, _v in {"records": [], "txt_content": "", "errors": [], "processed": False, "es_result": None, "insert_msg": None, "prepared_rows": None, "prepared_all": None, "reports": None}.items():
    st.session_state.setdefault(_k, _v)

# Estilização Customizada Dark Theme
st.markdown("""
    <style>
    /* Ocultar elementos nativos da interface */
    #MainMenu, header, footer, [data-testid="stHeader"], [data-testid="stToolbar"] {
        visibility: hidden;
        height: 0;
    }

    /* Fundo da Aplicação */
    .stApp {
        background-color: #0f172a;
        color: #f8fafc;
    }

    /* Títulos e Cabeçalho */
    h1 {
        color: #f8fafc !important;
        font-weight: 700 !important;
        font-size: 2rem !important;
        margin: 0 !important;
        padding: 0 !important;
    }
    
    .stCaption {
        color: #94a3b8 !important;
        font-size: 0.9rem !important;
        margin-top: 0.2rem !important;
    }

    /* Flexbox no Cabeçalho */
    [data-testid="stColumn"] {
        display: flex;
        flex-direction: column;
        justify-content: center;
    }

    /* Area de Upload de Arquivos */
    section[data-testid="stFileUploader"] {
        background-color: #1e293b;
        border: 2px dashed #334155;
        border-radius: 10px;
        padding: 1rem;
        transition: border-color 0.2s ease;
    }
    section[data-testid="stFileUploader"]:hover {
        border-color: #0284c7;
    }

    /* Expanders */
    div[data-testid="stExpander"] {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-radius: 10px;
        overflow: hidden;
    }
    div[data-testid="stExpander"] summary {
        color: #38bdf8 !important;
        font-weight: 600;
    }

    /* Selectbox */
    div[data-baseweb="select"] > div {
        background-color: #1e293b !important;
        border: 1px solid #334155 !important;
        color: #f8fafc !important;
        border-radius: 8px !important;
    }

    /* Botão Principal (Processar) */
    div.stButton > button[kind="primary"] {
        background-color: #0284c7 !important;
        color: #ffffff !important;
        border: none !important;
        border-radius: 8px !important;
        font-weight: 600 !important;
        font-size: 1rem !important;
        padding: 0.6rem 1.2rem !important;
        width: 100%;
        transition: all 0.2s ease-in-out;
    }
    div.stButton > button[kind="primary"]:hover {
        background-color: #0369a1 !important;
        box-shadow: 0 4px 14px rgba(2, 132, 199, 0.4);
    }

    /* Botão Secundário / Limpar */
    div.stButton > button[kind="secondary"] {
        background-color: #334155 !important;
        color: #f8fafc !important;
        border: 1px solid #475569 !important;
        border-radius: 8px !important;
        font-weight: 600 !important;
        width: 100%;
        padding: 0.55rem 1rem !important;
        transition: all 0.2s ease-in-out;
    }
    div.stButton > button[kind="secondary"]:hover {
        background-color: #ef4444 !important;
        border-color: #dc2626 !important;
        color: #ffffff !important;
    }

    /* Botão de Download */
    div.stDownloadButton > button {
        background-color: #10b981 !important;
        color: #ffffff !important;
        border: none !important;
        border-radius: 8px !important;
        font-weight: 600 !important;
        width: 100%;
        transition: all 0.2s ease-in-out;
    }
    div.stDownloadButton > button:hover {
        background-color: #059669 !important;
        box-shadow: 0 4px 14px rgba(16, 185, 129, 0.4);
    }

    /* Botão Sempre Visível no Cabeçalho */
    a[data-testid="stLinkButton"] {
        background-color: #1e293b !important;
        color: #38bdf8 !important;
        border: 1px solid #0284c7 !important;
        border-radius: 8px !important;
        font-weight: 600 !important;
        text-align: center;
        text-decoration: none !important;
        width: 100%;
        display: block;
        padding: 0.55rem 0.8rem !important;
        transition: all 0.2s ease-in-out;
    }
    a[data-testid="stLinkButton"]:hover {
        background-color: #0284c7 !important;
        color: #ffffff !important;
        box-shadow: 0 4px 12px rgba(2, 132, 199, 0.3);
    }

    /* Divisores Visuais */
    hr {
        border-color: #334155 !important;
        margin: 1.2rem 0 !important;
    }
    </style>
""", unsafe_allow_html=True)

# Senha de acesso opcional (defina NOTIFICA_APP_PASSWORD no ambiente para ativar)
APP_PASSWORD = os.environ.get("NOTIFICA_APP_PASSWORD", "")
if APP_PASSWORD and not st.session_state.get("auth_ok"):
    st.title("Notifica")
    st.caption("Acesso restrito")
    typed = st.text_input("Senha de acesso", type="password", key="app_password")
    if typed:
        if hmac.compare_digest(typed.encode(), APP_PASSWORD.encode()):
            st.session_state.auth_ok = True
            st.rerun()
        else:
            st.error("Senha incorreta.")
    st.stop()

# Cabeçalho com o botão do Notifica sempre visível no canto superior direito
col_logo, col_title, col_notifica = st.columns([1, 3.2, 1.8], vertical_alignment="center")

with col_logo:
    if os.path.exists(LOGO_PATH):
        st.image(LOGO_PATH, width=64)
    else:
        st.markdown("<h1 style='font-size: 38px; margin: 0; text-align: center;'>🛡️</h1>", unsafe_allow_html=True)

with col_title:
    st.title("Notifica")
    st.caption("Módulo de Processamento de Vazamentos")


st.divider()

# Upload de arquivos com chave dinâmica de reinicialização
uploaded_files = st.file_uploader(
    "Selecione as planilhas (.xlsx) e/ou arquivos de vazamento (.txt)",
    type=["xlsx", "txt"],
    accept_multiple_files=True,
    key=f"uploader_{st.session_state.uploader_key}"
)

# TXT de vazamento ("Login | Senha | URL"): opção de completar logins sem domínio
user_to_email = True
if uploaded_files and any(f.name.lower().endswith(".txt") for f in uploaded_files):
    user_to_email = st.checkbox(
        f"TXT: logins sem '@' (ex.: maria.souza) → tentar como 'login@{DOMINIO}' no SIEM",
        value=True,
        help=f"Logins que parecem nome de usuário recebem '@{DOMINIO}' para a consulta. Os que não existirem no "
             "SIEM aparecem como NÃO ENCONTRADO. Contas genéricas (admin, user...) e logins terminados em '.tr', "
             "'.com' etc. continuam ignorados.",
    )

# Painel de Mapeamento de Abas Detectadas
if uploaded_files:
    with st.expander("📋 Mapeamento de Abas Detectadas", expanded=True):
        for f in uploaded_files:
            st.markdown(f"**Arquivo:** `{f.name}`")
            if f.name.lower().endswith(".txt"):
                _raw = f.read()
                f.seek(0)
                _recs, _ = extract_txt(_raw.decode("utf-8-sig", errors="replace"), f.name, user_to_email)
                st.write(f"📄 TXT (Login | Senha | URL) — **{len(_recs)}** registro(s) válido(s).")
                continue
            try:
                wb_preview = load_workbook(filename=io.BytesIO(f.read()), read_only=True)
                f.seek(0)
                
                sheet_names = wb_preview.sheetnames
                wb_preview.close()
                
                actual_map = {name.strip().lower(): name for name in sheet_names}
                mapping_info = []
                
                if "geral" in actual_map:
                    mapping_info.append({
                        "Aba na Planilha": actual_map["geral"], 
                        "Status": "✅ Mapeada (Geral)", 
                    })
                else:
                    for expected, kind in SHEETS.items():
                        expected_lower = expected.lower()
                        if expected_lower in actual_map:
                            mapping_info.append({
                                "Aba na Planilha": actual_map[expected_lower], 
                                "Status": f"✅ Mapeada ({kind})", 
                            })

                mapped_names = [m["Aba na Planilha"] for m in mapping_info]
                for name in sheet_names:
                    if name not in mapped_names:
                        mapping_info.append({
                            "Aba na Planilha": name, 
                            "Status": "⚠️ Ignorada", 
                        })

                st.dataframe(mapping_info, width="stretch")

            except Exception as e:
                st.error(f"Erro ao ler abas do arquivo {f.name}: {e}")

# Seleção do formato de saída
mode = st.selectbox(
    "Formato de Exportação TXT",
    options=["auto", "1", "2", "3", "4"],
    format_func=lambda x: {
        "auto": "⚡ Automático (Separação por seções)",
        "1": "Formato 1 — Webmail/Externo",
        "2": "Formato 2 — CSV Padrão",
        "3": "Formato 3 — Mapeamento URL",
        "4": "Formato 4 — Mapeamento Direto"
    }[x]
)

# Execução do processamento
if uploaded_files and st.button("▶ Processar Arquivos", type="primary"):
    all_records, all_errors = [], []

    for uploaded_file in uploaded_files:
        file_bytes = uploaded_file.read()
        uploaded_file.seek(0)

        if uploaded_file.name.lower().endswith(".txt"):
            txt_records, txt_errors = extract_txt(
                file_bytes.decode("utf-8-sig", errors="replace"), uploaded_file.name, user_to_email,
            )
            for r in txt_records:
                r["source"] = uploaded_file.name
            all_records.extend(txt_records)
            all_errors.extend(txt_errors)
            continue

        wb = load_workbook(filename=io.BytesIO(file_bytes), read_only=True, data_only=True)
        actual = {str(name).strip().lower(): name for name in wb.sheetnames}

        sheet_records, sheet_errors = [], []

        if "geral" in actual:
            sheet_records, sheet_errors = extract_geral(wb[actual["geral"]])
        else:
            for expected, kind in SHEETS.items():
                if expected.lower() in actual:
                    recs, errs = extract_sheet(wb[actual[expected.lower()]], kind)
                    sheet_records.extend(recs)
                    sheet_errors.extend(errs)

        for r in sheet_records:
            r["source"] = uploaded_file.name

        all_records.extend(sheet_records)
        all_errors.extend(sheet_errors)
        wb.close()

    st.session_state.processed = True
    st.session_state.errors = all_errors
    st.session_state.records = all_records
    st.session_state.txt_content = ("\n".join(format_records(all_records, mode)) + "\n") if all_records else ""
    st.session_state.es_result = None

# Resultado do processamento (persistido em session_state)
if st.session_state.errors:
    with st.expander("⚠️ Inconsistências / Alertas de Leitura Encontrados", expanded=False):
        for err in st.session_state.errors:
            st.warning(err)

if st.session_state.txt_content:
    st.success(f"Sucesso! {len(st.session_state.records)} registros válidos processados.")

    col_dl, col_clr = st.columns(2)
    with col_dl:
        st.download_button(
            label="📥 Baixar TXT Processado",
            data=st.session_state.txt_content,
            file_name="vazamentos_processados_notifica.txt",
            mime="text/plain",
            width="stretch",
        )
    with col_clr:
        if st.button("🧹 Limpar tudo", width="stretch"):
            st.session_state.uploader_key += 1
            for _k, _v in {"records": [], "txt_content": "", "errors": [], "processed": False, "es_result": None, "insert_msg": None, "prepared_rows": None, "prepared_all": None, "reports": None}.items():
                st.session_state[_k] = _v
            st.rerun()
elif st.session_state.processed:
    st.error("Nenhum registro válido foi encontrado nas planilhas.")

# ---------------------------------------------------------------------------
# Consulta / Preparação no Elasticsearch
# ---------------------------------------------------------------------------
st.divider()
st.subheader("🔎 Consulta e Preparação (Elasticsearch)")
st.caption(f"Verifica quem já foi notificado (índice {notifica_es.INDICE_NOTIFICADOS}) e traz os dados do SIEM "
           f"(índice {notifica_es.INDICE_USUARIOS}).")

source = st.radio(
    "Origem dos dados",
    ["Registros processados nesta sessão", "Enviar um TXT já gerado"],
    horizontal=True,
)


def get_es():
    try:
        cfg = dict(st.secrets["elasticsearch"])
    except Exception:
        cfg = {}
    return notifica_es.get_client(notifica_es.resolve_config(cfg))


es_records = []
if source == "Registros processados nesta sessão":
    if st.session_state.records:
        es_records = notifica_es.from_converter_records(st.session_state.records)
    else:
        st.info("Processe as planilhas acima primeiro, ou escolha 'Enviar um TXT já gerado'.")
else:
    txt_file = st.file_uploader("TXT gerado pelo conversor", type=["txt"], key=f"txt_{st.session_state.uploader_key}")
    if txt_file:
        es_records = notifica_es.parse_txt(txt_file.read().decode("utf-8", errors="replace"))
        if not es_records:
            st.warning("Não foi possível ler nenhum registro desse TXT.")

if es_records:
    st.write(f"**{len(es_records)}** registros prontos para consulta.")
    if st.button("▶ Consultar", type="primary", key="btn_es"):
        try:
            es = get_es()
            bar = st.progress(0.0, text="Consultando o Elasticsearch...")
            st.session_state.es_result = notifica_es.processar(
                es, es_records,
                lambda i, n: bar.progress(i / max(n, 1), text=f"Consultando o Elasticsearch... {i}/{n}"),
            )
            bar.empty()
            st.session_state.prepared_rows = None
            st.session_state.reports = None
            st.session_state.insert_msg = None
        except Exception as e:
            st.session_state.es_result = None
            st.error(f"Falha na comunicação com o Elasticsearch: {e}")
            st.caption("Confira .streamlit/secrets.toml, a conectividade com o servidor e se a biblioteca 'elasticsearch' está instalada.")

# ---------------------------------------------------------------------------
# Resultados Processados
# ---------------------------------------------------------------------------
NOT_FOUND = "NÃO ENCONTRADO!"
TABLE_COLUMNS = ["Data Notificação", "User", "Login", "E-mail", "Password", "URL", "Setor", "Unidade", "Região", "Notificado"]


def _blank(v):
    return "" if v in (None, "-") else v


def build_table(rows, date_str):
    out = []
    for r in rows:
        found = r["found"]
        out.append({
            "Data Notificação": date_str,
            "User": _blank(r["user_name"]) if found else NOT_FOUND,
            "Login": _blank(r["user_login"]),
            "E-mail": _blank(r["user_email"]),
            "Password": relatorio.sanitize_password(r["password"]),
            "URL": notifica_es.url_key(r["url"]) or r["url"],
            "Setor": _blank(r["setor_nome"]),
            "Unidade": _blank(r["unidade_nome"]),
            "Região": _blank(r["regiao_sigla"]),
            "Notificado": "sim" if r["notificado"] else "não",
        })
    return pd.DataFrame(out, columns=TABLE_COLUMNS)


def _color_user(v):
    return "color: #ef4444" if v == NOT_FOUND else ""


def _color_notificado(v):
    return "color: #22c55e; font-weight: bold" if v == "sim" else "color: #ef4444; font-weight: bold"


rows = st.session_state.es_result
if rows:
    st.markdown("### Resultados Processados")
    notif_date = st.date_input("Data da notificação", value=dt.date.today(), format="DD/MM/YYYY", key="notif_date")
    date_str = notif_date.isoformat()

    n_sim = sum(1 for r in rows if r["notificado"])
    n_pend = sum(1 for r in rows if r["found"] and not r["notificado"])
    n_nf = sum(1 for r in rows if not r["found"])
    m1, m2, m3 = st.columns(3)
    m1.metric("Já notificados", n_sim)
    m2.metric("A notificar", n_pend)
    m3.metric("Não encontrados no SIEM", n_nf)

    df = build_table(rows, date_str)
    styled = df.style.map(_color_user, subset=["User"]).map(_color_notificado, subset=["Notificado"])
    st.dataframe(styled, hide_index=True, width="stretch", height=min(36 * (len(df) + 1) + 3, 640))

    with st.expander("⚙️ Opções de Preparar Notificação"):
        include_notified = st.checkbox(
            "Incluir nos relatórios também os usuários já notificados", value=False, key="chk_incl_notified",
        )
        save_disk = st.checkbox("Salvar os arquivos em uma pasta ao preparar", value=os.environ.get("NOTIFICA_SAVE_DISK", "1") == "1", key="chk_save_disk")
        out_base = st.text_input(
            "Pasta de saída (se já existir, cria 'relatorio_notificacao (2)', '(3)'...)",
            value=os.environ.get("NOTIFICA_OUT_DIR", "~/Downloads/relatorio_notificacao"), key="out_base",
        )

    b1, b2, b3 = st.columns(3)
    with b1:
        st.download_button(
            "📄 Exportar para CSV",
            data="\ufeff" + df.to_csv(index=False),
            file_name="resultados_processados.csv",
            mime="text/csv",
            width="stretch",
        )
    with b2:
        if st.button("🧹 Limpar Dados", width="stretch", key="btn_clear_results"):
            st.session_state.es_result = None
            st.session_state.prepared_rows = None
            st.session_state.insert_msg = None
            st.session_state.reports = None
            st.rerun()
    with b3:
        if st.button("📋 Preparar Notificação", type="primary", width="stretch", key="btn_prepare"):
            st.session_state.prepared_rows = notifica_es.rows_to_prepara(rows)
            st.session_state.prepared_all = notifica_es.rows_to_prepara(rows, include_notified=True)
            st.session_state.insert_msg = None
            src = st.session_state.prepared_all if include_notified else st.session_state.prepared_rows
            st.session_state.reports = None
            if src:
                try:
                    with st.spinner("Gerando relatórios (.docx e .pdf) por unidade..."):
                        pkg = relatorio.build_package(TEMPLATE_PATH, [{**r, "data_notificacao": date_str} for r in src])
                    pkg["saved_dir"], pkg["save_error"] = None, None
                    if save_disk:
                        try:
                            pkg["saved_dir"] = relatorio.save_package(pkg, out_base)
                        except Exception as e:
                            pkg["save_error"] = str(e)
                    pkg["zip"] = relatorio.package_zip(pkg)
                    st.session_state.reports = pkg
                except Exception as e:
                    st.session_state.reports = {"error": str(e)}

    # -----------------------------------------------------------------------
    # Preparar Notificação: relatórios por unidade + registro no Elasticsearch
    # -----------------------------------------------------------------------
    if st.session_state.prepared_rows is not None:
        prepared = [{**r, "data_notificacao": date_str} for r in st.session_state.prepared_rows]
        st.divider()
        st.markdown("### 📋 Preparar Notificação")

        if st.session_state.insert_msg:
            ok, existing, errs = st.session_state.insert_msg
            st.success(f"{ok} registro(s) gravado(s). {existing} ignorado(s) (já registrados ou repetidos).")
            if errs:
                with st.expander(f"⚠️ {len(errs)} erro(s) na gravação"):
                    for e in errs:
                        st.code(e)

        if prepared:
            usuarios = len({str(r["user_email"]).lower() for r in prepared})
            p1, p2 = st.columns(2)
            p1.metric("Usuários a notificar", usuarios)
            p2.metric("Linhas (usuário × site)", len(prepared))
        st.caption("Usuários não encontrados no SIEM não têm unidade e ficam fora dos relatórios e do registro. "
                   "Mudou as opções acima? Clique em Preparar Notificação de novo.")

        pkg = st.session_state.reports
        if not pkg:
            st.info("Nenhum usuário para gerar relatório (todos já notificados ou não encontrados no SIEM).")
        elif pkg.get("error"):
            st.error(f"Não foi possível gerar os relatórios: {pkg['error']}")
            st.caption("Confira se template_relatorio.docx está na mesma pasta do app.py e se 'python-docx' está instalado.")
        else:
            st.markdown("#### 📄 Um relatório por unidade")
            if pkg["saved_dir"]:
                st.success(f"{len(pkg['docs'])} unidade(s) — arquivos salvos em: `{pkg['saved_dir']}`")
            elif pkg["save_error"]:
                st.warning(f"Não foi possível salvar na pasta: {pkg['save_error']}")
            if pkg["pdf_error"]:
                st.warning(f"Não foi possível gerar os PDFs: {pkg['pdf_error']} "
                           "Os .docx foram gerados normalmente; depois de instalar, clique em Preparar Notificação de novo.")

            st.download_button(
                "📦 Baixar relatorio_notificacao.zip",
                data=pkg["zip"], file_name="relatorio_notificacao.zip", mime="application/zip",
                key="dl_zip_all", width="stretch", type="primary",
            )
            for i, (label, rws) in enumerate(pkg["groups"].items()):
                nm = pkg["names"][label]
                c1, c2, c3 = st.columns([3, 1.3, 1.3], vertical_alignment="center")
                c1.markdown(f"**{label}** — {relatorio.count_users(rws)} usuário(s)  \n`{nm}.pdf`")
                c2.download_button(
                    "📄 .docx", data=pkg["docs"][label], file_name=nm + ".docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    key=f"dl_docx_{i}", width="stretch",
                )
                if pkg["pdfs"]:
                    c3.download_button(
                        "📕 .pdf", data=pkg["pdfs"][label], file_name=nm + ".pdf",
                        mime="application/pdf", key=f"dl_pdf_{i}", width="stretch",
                    )

        if prepared:
            with st.expander("Exportar prepara.csv"):
                st.download_button(
                    "📥 Baixar prepara.csv",
                    data=notifica_es.rows_to_csv(prepared, notifica_es.PREPARA_FIELDS),
                    file_name="prepara.csv", mime="text/csv", width="stretch",
                )

            st.markdown("#### 💾 Registrar como notificados")
            st.caption(
                f"Grava {len(prepared)} linha(s) no índice **{notifica_es.INDICE_NOTIFICADOS}** com a data {notif_date:%d/%m/%Y}. "
                "O que já estiver registrado (mesmo usuário e mesmo site) é ignorado."
            )
            confirm = st.checkbox("Confirmo que estes usuários foram (ou serão) notificados e quero gravar no Elasticsearch")
            if st.button("💾 Gravar no Elasticsearch", disabled=not confirm, key="btn_insert"):
                try:
                    es = get_es()
                    bar = st.progress(0.0, text="Verificando registros existentes...")
                    ok, existing, errs = notifica_es.inserir_notificados(
                        es, prepared, date_str,
                        lambda i, n: bar.progress(i / max(n, 1), text=f"Verificando registros existentes... {i}/{n}"),
                    )
                    bar.empty()
                    st.session_state.insert_msg = (ok, existing, errs)
                    if not errs:  # reflete na tabela: agora constam como notificados
                        for r in st.session_state.es_result:
                            if r["found"] and not r["notificado"]:
                                r["notificado"] = True
                    st.rerun()
                except Exception as e:
                    st.session_state.insert_msg = None
                    st.error(f"Falha ao gravar no Elasticsearch: {e}")
