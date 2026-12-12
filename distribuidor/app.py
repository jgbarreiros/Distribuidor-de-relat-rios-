"""Interface Streamlit do Distribuidor de Relatórios.  Executar:  streamlit run app.py"""
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

import configuracao
import distribuicao as dist
from auditoria import Auditoria
from cadastro import Cadastro, ErroCadastro
from envio_email import EnviadorEmail

LOGO = Path(__file__).resolve().parent / "assets" / "logo.png"
st.set_page_config(page_title="Distribuidor de Relatórios",
                   page_icon=str(LOGO) if LOGO.is_file() else "🔐", layout="wide")

# Sempre modo escuro, com a mesma paleta do painel.
CSS = """
<style>
#MainMenu, footer {visibility: hidden;}
[data-testid="stHeader"] {background: transparent;}
[data-testid="stToolbar"] {display: none;}
.stApp {background-color: #0f172a; color: #f8fafc;}
.block-container {padding-top: 2rem; max-width: 1250px;}
h1, h2, h3, h4 {color: #f8fafc !important;}
h1 {font-size: 2rem !important;}
hr {border-color: #334155 !important;}
[data-testid="stSidebar"] {background-color: #111c33; border-right: 1px solid #1e293b;}
[data-testid="stCaptionContainer"], .small {color: #94a3b8 !important;}
.small {font-size: .85rem;}
code {color: #7dd3fc !important; background: #0b1324 !important;}

[data-testid="stFileUploader"] section, [data-testid="stFileUploaderDropzone"] {
    background-color: #1e293b; border: 2px dashed #334155; border-radius: 10px;}
[data-testid="stFileUploaderDropzone"]:hover {border-color: #0284c7;}
[data-testid="stExpander"] details {background-color: #1e293b; border: 1px solid #334155; border-radius: 10px;}
[data-testid="stExpander"] summary {color: #38bdf8;}
[data-baseweb="select"] > div, [data-baseweb="input"], .stTextInput input {
    background-color: #1e293b !important; border-color: #334155 !important; color: #f8fafc !important;}
[data-testid="stVerticalBlockBorderWrapper"] {border-color: #334155 !important; border-radius: 12px;}

.stButton > button, .stDownloadButton > button {border-radius: 8px; font-weight: 600; transition: .15s;}
.stButton > button[kind="primary"] {background-color: #0284c7; border: 1px solid #0284c7; color: #fff;}
.stButton > button[kind="primary"]:hover {background-color: #0369a1; border-color: #0369a1;}
.stButton > button[kind="primary"]:disabled {background-color: #1e3a5f; border-color: #1e3a5f; color: #94a3b8;}
.stButton > button[kind="secondary"] {background-color: #334155; border: 1px solid #334155; color: #f8fafc;}
.stButton > button[kind="secondary"]:hover {background-color: #ef4444; border-color: #ef4444; color: #fff;}
.stDownloadButton > button {background-color: #10b981; border: 1px solid #10b981; color: #fff;}
.stDownloadButton > button:hover {background-color: #059669; border-color: #059669;}

.cards {display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin: 4px 0 16px 0;}
.card {background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 14px 16px;}
.card .n {font-size: 2rem; font-weight: 700; color: #38bdf8; line-height: 1.1;}
.card .l {color: #94a3b8; font-size: .85rem;}
.card.bad .n {color: #f87171;} .card.good .n {color: #34d399;}
.badge {display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: .78rem; font-weight: 600;}
.b-ok {background: #064e3b; color: #6ee7b7;} .b-bad {background: #7f1d1d; color: #fecaca;}
.b-warn {background: #78350f; color: #fde68a;} .b-info {background: #0c4a6e; color: #bae6fd;}
.step {display: flex; gap: 10px; margin: 6px 0 16px 0;}
.step div {flex: 1; text-align: center; padding: 8px; border-radius: 10px; background: #1e293b;
           color: #94a3b8; font-weight: 600; font-size: .9rem; border: 1px solid #334155;}
.step div.on {background: #0284c7; color: #fff; border-color: #0284c7;}
.step div.done {background: #064e3b; color: #6ee7b7; border-color: #065f46;}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

STATUS_ROTULO = {
    "IDENTIFICADO": ("Identificado", "info"), "VALIDADO": ("Validado", "info"),
    "CRIPTOGRAFADO": ("Criptografado", "info"), "CONCLUIDO": ("Concluído", "ok"),
    "ENVIO_PARCIAL": ("Envio parcial", "warn"), "FALHA_CRIPTO": ("Falha na criptografia", "bad"),
    "BLOQUEADO": ("Bloqueado", "bad"), "ENVIADO": ("Enviado", "ok"), "FALHA": ("Falha", "bad"),
    "TESTE_CRIPTO": ("Teste: só criptografado", "warn"), "TESTE": ("Teste", "warn"),
    "AVISO": ("Aviso", "warn"),
}


def badge(status):
    rot, cor = STATUS_ROTULO.get(status, (status, "info"))
    return f'<span class="badge b-{cor}">{escape(rot)}</span>'


def card(valor, rotulo, tom=""):
    return f'<div class="card {tom}"><div class="n">{valor}</div><div class="l">{escape(rotulo)}</div></div>'


@st.cache_resource
def _aud(db):
    return Auditoria(db)


cfg = configuracao.carregar()
dist.configurar_log(cfg.dir_logs)
aud = _aud(str(cfg.db_path))

if LOGO.is_file():  # coloque o logo da sua equipe em assets/logo.png (opcional)
    col_logo, col_titulo = st.columns([1, 11], vertical_alignment="center")
    col_logo.image(str(LOGO), width=64)
else:
    col_titulo = st.container()
col_titulo.title("Distribuidor de Relatórios")
col_titulo.caption("CSIRT · Cifra cada relatório (AES-256-GCM + chave pública do responsável) e envia o arquivo .enc à unidade.")
st.divider()

# ---------------- barra lateral ----------------
st.sidebar.title("Menu")
# A Distribuição é a função principal: é a primeira opção e abre por padrão.
pagina = st.sidebar.radio("Ir para", ["📤 Distribuição", "📊 Painel", "👥 Unidades", "🕑 Histórico"],
                          label_visibility="collapsed")
if st.sidebar.button("🔄 Recarregar planilha e chaves", width="stretch"):
    st.rerun()

cifrador_ok = True  # cifra feita pela biblioteca cryptography (sem ferramenta externa)
from utilidades import email_valido as _email_ok
smtp_ok = bool(cfg.smtp_server and _email_ok(cfg.smtp_from))
smtp_sem_tls = cfg.smtp_excecao_sem_tls
st.sidebar.markdown("**Ambiente**")
for ok, txt in [(cifrador_ok, "Criptografia (cryptography)"),
                (smtp_ok, "Servidor de e-mail" + ("" if _email_ok(cfg.smtp_from) or not cfg.smtp_server else " (SMTP_FROM inválido)")),
                (cfg.planilha.is_file(), "Planilha de Unidades")]:
    st.sidebar.markdown(f"{'✅' if ok else '❌'} {txt}")
if smtp_sem_tls:
    st.sidebar.warning(f"⚠️ E-mail SEM TLS (exceção autorizada para {cfg.smtp_server}). "
                       "O .enc segue cifrado; assunto e destinatários trafegam em claro.")
if not (cifrador_ok and smtp_ok):
    st.sidebar.caption("Ajuste config/.env (veja config/.env.example).")

try:
    cad = Cadastro.carregar(cfg.planilha, cfg.dir_chaves,
                            permitir_vencido=cfg.permitir_certificado_vencido)
except ErroCadastro as e:
    st.error(f"Não foi possível ler a planilha: {e}")
    st.info("Crie o modelo com:  python3 gerar_planilha_modelo.py")
    st.stop()

pasta = Path(st.session_state.get("pasta_entrada", str(cfg.dir_entrada)))


def situacao_txt(c):
    return "; ".join(c.problemas) if c.problemas else "Tudo certo"


# ---------------- PAINEL ----------------
if pagina.endswith("Painel"):
    rels = dist.listar_relatorios(pasta)
    ids = {dist.identificar_unidade(r.name) for r in rels} - {None}
    est = aud.estatisticas()
    itens = [(len(rels), "Relatórios na pasta de entrada", ""), (len(ids), "Unidades identificadas", ""),
             (cad.total_responsaveis(), "Responsáveis cadastrados", ""),
             (est["criptografados"], "Documentos criptografados", "good"),
             (est["emails_enviados"], "E-mails enviados", "good"),
             (est["falhas"], "Falhas", "bad" if est["falhas"] else "")]
    st.markdown('<div class="cards">' + "".join(card(v, r, t) for v, r, t in itens) + "</div>",
                unsafe_allow_html=True)

    st.markdown("### Como usar")
    st.markdown("1. Mantenha **responsáveis e chaves** atualizados na planilha (aba *Unidades* mostra a situação).\n"
                "2. Coloque os relatórios `UN-NOME.pdf` na pasta de entrada.\n"
                "3. Em **Distribuição**: confira os destinatários, marque a confirmação e **envie**.")
    probs = [c for c in cad.listar() if c.problemas]
    if probs:
        st.warning(f"{len(probs)} unidade(s) com pendências no cadastro: "
                   + ", ".join(c.nome for c in probs) + ". Veja a aba Unidades.")
    else:
        st.success("Cadastro sem pendências.")
    ops = aud.operacoes(5)
    if ops:
        st.markdown("### Últimas operações")
        st.dataframe(pd.DataFrame([{"Data/hora": o["criado_em"], "Unidade": o["unidade"],
                                    "Arquivo": o["arquivo_original"],
                                    "Status": STATUS_ROTULO.get(o["status"], (o["status"],))[0]}
                                   for o in ops]), width="stretch", hide_index=True)

# ---------------- Unidades ----------------
elif pagina.endswith("Unidades"):
    st.subheader("Unidades cadastradas")
    todos = cad.listar()
    prontos = sum(1 for c in todos if not c.problemas)
    sem_resp = sum(1 for c in todos if not c.responsaveis)
    st.markdown('<div class="cards">' + "".join([card(len(todos), "Unidades na planilha"), card(prontos, "Prontos para envio", "good"),
                         card(len(todos) - prontos, "Com pendência", "bad" if prontos < len(todos) else ""),
                         card(sem_resp, "Sem responsável", "bad" if sem_resp else "")]) + "</div>",
                unsafe_allow_html=True)

    def _cert_txt(c, r):
        if not r or not r.chave_path:
            return "❌ falta"
        if any("VENCIDO" in p for p in c.problemas):
            return f"⛔ vencido {r.cert.fim:%d/%m/%Y}" if r.cert else "⛔ vencido"
        if c.somente_teste and r.cert:
            return f"🧪 TESTE: {r.cert.cn.split(' - ')[0]} (matrícula {r.cert.matricula})"
        if any("VENCIDO" in a_ for a_ in c.avisos):
            return f"⚠️ VENCIDO {r.cert.fim:%d/%m/%Y} (usado)" if r.cert else "⚠️ vencido (usado)"
        if any(("Certificado" in p or "ilegível" in p) for p in c.problemas):
            return "⛔ problema"
        if r.cert:
            return ("⚠️" if c.avisos else "✅") + f" até {r.cert.fim:%d/%m/%Y}"
        return "✅"

    def _resumo(c):
        r = c.responsaveis[0] if c.responsaveis else None
        info = r.info if r else {}
        return {"Unidade": c.nome, "Responsável": r.nome if r else "—", "Cargo": info.get("CARGO", ""),
                "Matrícula": info.get("MATRICULA", ""), "Região": c.info.get("REGIAO", ""),
                "E-mail da unidade": c.email_unidade or "—",
                "Certificado": _cert_txt(c, r),
                "Situação": "🧪 só teste" if (c.somente_teste and not c.problemas) else "✅ pronto" if not c.problemas else f"⚠️ {len(c.problemas)} pendência(s)"}

    f1, f2, f3 = st.columns([3, 2, 1])
    busca = f1.text_input("Buscar unidade, responsável, matrícula ou e-mail", placeholder="ex.: ALFA")
    regiaos = sorted({d.strip() for c in todos for d in c.info.get("REGIAO", "").split(",") if d.strip()})
    regiao = f2.selectbox("Região", ["Todos"] + regiaos) if regiaos else "Todos"
    so_prob = f3.checkbox("Só com pendências")

    def _passa(c):
        texto = " ".join([c.nome, c.email_unidade, c.info.get("REGIAO", "")]
                         + [f"{x.nome} {x.email} {' '.join(x.info.values())}" for x in c.responsaveis]).lower()
        if busca and busca.lower() not in texto:
            return False
        if regiao != "Todos" and regiao not in c.info.get("REGIAO", ""):
            return False
        return not (so_prob and not c.problemas)

    filtrados = [c for c in todos if _passa(c)]
    if filtrados:
        st.dataframe(pd.DataFrame([_resumo(c) for c in filtrados]), width="stretch", hide_index=True)
    st.markdown("#### Detalhe por unidade")
    n = 0
    for c in filtrados:
        r = c.responsavel
        n += 1
        marca = badge("BLOQUEADO") if c.problemas else '<span class="badge b-ok">Pronto</span>'
        with st.expander(f"{c.nome}  —  {'⚠️ pendência' if c.problemas else '✅ pronto'}"):
            st.markdown(marca, unsafe_allow_html=True)
            for p in c.problemas:
                st.error(p)
            for a_ in c.avisos:
                st.warning(a_)
            if r and r.info.get("OBS_RESPONSAVEL"):
                st.warning("Observação da escolha do responsável: " + r.info["OBS_RESPONSAVEL"])
            a, b = st.columns(2)
            a.markdown(f"**E-mail da unidade:** {c.email_unidade or '—'}")
            if c.info.get("REGIAO"):
                a.markdown(f"**Região (painel):** {c.info['REGIAO']}"
                           + (f" · {c.info['USUARIOS']} usuários" if c.info.get("USUARIOS") else ""))
            if r:
                linhas = [f"**Responsável:** {r.nome}"]
                if r.info.get("NOME_COMPLETO"):
                    linhas.append(f"**Nome completo:** {r.info['NOME_COMPLETO']}")
                if r.info.get("CARGO") or r.info.get("MATRICULA"):
                    linhas.append(f"**Cargo:** {r.info.get('CARGO', '—')} · **Matrícula:** {r.info.get('MATRICULA', '—')}")
                if r.email:
                    linhas.append(f"**E-mail do responsável:** {r.email}")
                if r.info.get("FONTE_RESPONSAVEL"):
                    linhas.append(f"**Fonte:** {r.info['FONTE_RESPONSAVEL']}")
                a.markdown("  \n".join(linhas))
                b.markdown(f"**Chave:** `{r.chave_ref or '—'}` — "
                           f"{'encontrada' if r.chave_path else '**NÃO encontrada**'}")
                if r.cert and not c.excecao_matricula:
                    b.markdown(f"**Certificado:** {r.cert.cn}  \n**Emissor:** {r.cert.emissor}  \n"
                               f"**Validade:** {r.cert.inicio:%d/%m/%Y} a {r.cert.fim:%d/%m/%Y}  \n"
                               f"**Curva:** {r.cert.curva or r.cert.algoritmo} · **Matrícula no certificado:** {r.cert.matricula}")
                if r.fingerprint:
                    b.markdown("**Fingerprint (SHA-256):**")
                    b.code(r.fingerprint, language=None)
            else:
                for x in c.responsaveis:
                    a.markdown(f"- {x.nome} ({x.email})")
    if n == 0:
        st.info("Nenhuma unidade encontrada com esse filtro.")
    st.caption("O fingerprint é o SHA-256 do arquivo da chave pública. Compare com o valor homologado por canal "
               "administrativo confiável e registre-o na coluna FINGERPRINT_ESPERADO da planilha: "
               "divergência bloqueia o envio.")

# ---------------- DISTRIBUIÇÃO ----------------
elif pagina.endswith("Distribuição"):
    cab1, cab2 = st.columns([4, 1])
    cab1.subheader("Distribuição de relatórios")
    p = st.text_input("Pasta de entrada", str(pasta))
    st.session_state["pasta_entrada"] = p

    # ---- Limpar: desistir desta distribuição ou preparar uma nova ----
    na_entrada = [f for f in Path(p).iterdir() if f.is_file() and not f.name.startswith(".")] \
        if Path(p).is_dir() else []
    tem_estado = any(st.session_state.get(k) for k in ("resumo", "teste_cripto"))
    if cab2.button("🧹 Limpar", width="stretch", disabled=not (na_entrada or tem_estado),
                   help="Remove os relatórios da pasta de entrada e zera os resultados "
                        "desta tela. Não altera nada já cifrado/enviado nem o histórico."):
        st.session_state["confirmar_limpeza"] = True
    if st.session_state.get("confirmar_limpeza"):
        with st.container(border=True):
            st.warning(f"**Limpar a distribuição?** Serão removidos {len(na_entrada)} relatório(s) da pasta "
                       "de entrada (sobrescrita + exclusão) e zerados os resultados desta tela. "
                       "Os arquivos .enc já gerados em processados/, o histórico e a auditoria NÃO são apagados.")
            if na_entrada:
                st.caption("Arquivos: " + ", ".join(f.name for f in na_entrada))
            b1, b2, _ = st.columns([1, 1, 3])
            if b1.button("Sim, limpar", type="primary"):
                removidos = dist.limpar_entrada(Path(p))
                aud.evento("-", "LIMPEZA", f"{len(removidos)} relatório(s) removido(s) da entrada pelo operador: "
                           + ", ".join(removidos))
                for k in ("resumo", "teste_cripto", "assinatura", "confirmar_limpeza"):
                    st.session_state.pop(k, None)
                st.session_state["upload_n"] = st.session_state.get("upload_n", 0) + 1
                st.session_state["limpeza_msg"] = (f"Distribuição limpa: {len(removidos)} relatório(s) removido(s) "
                                                   "da pasta de entrada. Pronto para uma nova distribuição.")
                st.rerun()
            if b2.button("Cancelar"):
                st.session_state.pop("confirmar_limpeza", None)
                st.rerun()
    if st.session_state.get("limpeza_msg"):
        st.success(st.session_state.pop("limpeza_msg"))

    # ---- seleção dos relatórios pela interface ----
    with st.container(border=True):
        st.markdown("#### 📂 Selecionar relatórios")
        st.caption("Escolha um ou mais arquivos no padrão UN-<NOME>.<ext> (ex.: UN-ALFA.pdf). "
                   "Eles são copiados para a pasta de entrada acima; nada é cifrado ou enviado nesta etapa.")
        chave_up = f"upload_{st.session_state.get('upload_n', 0)}"
        enviados = st.file_uploader("Relatórios", accept_multiple_files=True, key=chave_up,
                                    label_visibility="collapsed")
        if enviados:
            previa = []
            for f in enviados:
                nome_unidade = dist.identificar_unidade(Path(f.name).name)
                c = cad.obter(nome_unidade) if nome_unidade else None
                r = c.responsaveis[0] if c and c.responsaveis else None
                previa.append({"Arquivo": Path(f.name).name, "Unidade": nome_unidade or "— fora do padrão",
                               "No cadastro": "✅" if c else "❌", "Responsável": r.nome if r else "—",
                               "E-mail da unidade": c.email_unidade if c and c.email_unidade else "—",
                               "Tamanho": f"{f.size / 1024:,.0f} KB"})
            st.dataframe(pd.DataFrame(previa), width="stretch", hide_index=True)
            if st.button(f"📥 Adicionar {len(enviados)} arquivo(s) à pasta de entrada", type="primary"):
                msgs = []
                for f in enviados:
                    ok, m = dist.adicionar_relatorio(Path(p), f.name, f.getvalue())
                    msgs.append((ok, Path(f.name).name, m))
                st.session_state["upload_msgs"] = msgs
                st.session_state["upload_n"] = st.session_state.get("upload_n", 0) + 1  # limpa o seletor
                st.rerun()
        for ok, n, m in st.session_state.pop("upload_msgs", []):
            (st.success if ok else st.error)(f"{n}: {m}")

    rels = dist.listar_relatorios(Path(p))
    if not rels:
        st.info("Nenhum relatório na pasta de entrada. Selecione os arquivos acima.")
        st.stop()
    planos = [dist.planejar(cfg, cad, r) for r in rels]
    assinatura = tuple((x.name, x.stat().st_mtime) for x in rels)
    if st.session_state.get("assinatura") != assinatura:  # entrada mudou: exige nova confirmação
        st.session_state["assinatura"] = assinatura
        st.session_state["confirma_n"] = st.session_state.get("confirma_n", 0) + 1
    chave_conf = f"confirmo_{st.session_state.get('confirma_n', 0)}"
    confirmado = bool(st.session_state.get(chave_conf))

    def stepper(e):
        nomes = ["1 · Conferir", "2 · Enviar"]
        cls = ["done" if i + 1 < e else "on" if i + 1 == e else "" for i in range(len(nomes))]
        return '<div class="step">' + "".join(f'<div class="{c}">{n}</div>' for c, n in zip(cls, nomes)) + "</div>"

    st.markdown(stepper(2 if confirmado else 1), unsafe_allow_html=True)

    # ---------------- 1 · Conferir ----------------
    st.markdown("#### 1 · Conferir")
    prontos = [pl for pl in planos if pl.ok]
    st.caption(f"{len(prontos)} de {len(planos)} relatório(s) prontos. Os com pendência não serão enviados.")
    selecionados = []
    for pl in planos:
        with st.container(border=True):
            c1, c2 = st.columns([4, 1])
            c1.markdown(f"**{escape(pl.arquivo.name)}** → unidade **{escape(pl.unidade or '?')}**")
            if pl.ok:
                if c2.checkbox("Enviar", value=True, key=f"sel_{pl.arquivo.name}"):
                    selecionados.append(pl)
                r = pl.responsavel
                st.markdown(f'<span class="badge b-ok">Pronto</span> &nbsp; Cifra para **{escape(r.nome)}** '
                            f"(chave `{escape(r.chave_ref)}`)", unsafe_allow_html=True)
                st.markdown("Envio para: " + ", ".join(f"`{escape(d)}`" for d in pl.destinatarios_email))
                st.markdown(f'<span class="small">Anexo: {escape(Path(pl.enc_previsto).name)}</span>',
                            unsafe_allow_html=True)
                for a in pl.avisos:
                    if "EXCEÇÃO DE TESTE" in a:
                        st.warning("🧪 " + a)
                    elif "VENCIDO" in a:
                        st.warning("⚠️ " + a + ". O responsável só conseguirá abrir o .enc se ainda "
                                   "tiver a chave privada desse certificado.")
                    else:
                        st.caption("ℹ️ " + a)
            else:
                st.markdown('<span class="badge b-bad">Bloqueado</span>', unsafe_allow_html=True)
                for pr in pl.problemas:
                    st.error(pr)

    # ---- Prévia do e-mail (o mesmo texto que será enviado) ----
    if selecionados:
        with st.expander("👁️ Prévia do e-mail"):
            import base64
            from envio_email import montar_html
            escolhido = st.selectbox("UNIDADE", [pl.unidade for pl in selecionados], key="previa_unidade")
            pl_p = next(pl for pl in selecionados if pl.unidade == escolhido)
            assunto_p, corpo_p = dist._assunto_corpo(cfg, pl_p.unidade)
            st.markdown(f"**De:** {escape(cfg.smtp_from or '—')}  \n**Para:** "
                        + ", ".join(escape(x) for x in pl_p.destinatarios_email)
                        + (f"  \n**Cc:** {escape(cfg.email_copia)}" if cfg.email_copia else "")
                        + f"  \n**Assunto:** {escape(assunto_p)}  \n**Anexo:** {escape(Path(pl_p.enc_previsto).name)}")
            if cfg.assinatura_html:
                h = montar_html(corpo_p, cfg.assinatura_html, "logo_previa" if cfg.logo else "")
                if cfg.logo:
                    b64 = base64.b64encode(Path(cfg.logo).read_bytes()).decode()
                    h = h.replace("cid:logo_previa", f"data:image/{Path(cfg.logo).suffix[1:]};base64,{b64}")
                # o e-mail chega em fundo branco: a prévia mostra igual
                st.html('<div style="background:#fff;color:#111;padding:16px;border-radius:10px">' + h + "</div>")
            else:
                st.text(corpo_p)

    # ---- TESTE: só criptografar, sem e-mail ----
    with st.expander("🧪 Teste: só criptografar (sem enviar e-mail)"):
        st.caption("Cifra com as chaves reais e grava o .enc em processados/TESTE/ para você "
                   "baixar e conferir. Nenhum e-mail é enviado, e o teste não impede o envio real depois.")
        if st.button("🔐 Só criptografar (teste)", disabled=not (cifrador_ok and selecionados)):
            barra, saida = st.progress(0.0), []
            for i, pl in enumerate(selecionados, 1):
                with st.spinner(f"Criptografando {pl.arquivo.name}…"):
                    r = dist.executar(cfg, cad, aud, pl, None, apenas_criptografar=True)
                saida.append((pl.arquivo.name, r.status, "; ".join(r.erros), str(r.enc) if r.enc else ""))
                barra.progress(i / len(selecionados))
            st.session_state["teste_cripto"] = saida
            st.rerun()
        for n, s_, e, enc in st.session_state.get("teste_cripto", []):
            st.markdown(f"**{escape(n)}** &nbsp; {badge(s_)} &nbsp; {escape(e)}", unsafe_allow_html=True)
            if enc and Path(enc).is_file():
                dados = Path(enc).read_bytes()
                c1, c2 = st.columns([3, 1])
                c1.caption(f"{Path(enc).name} · {len(dados):,} bytes · em {Path(enc).parent}")
                c2.download_button("⬇️ Baixar .enc", dados, file_name=Path(enc).name,
                                   mime="application/octet-stream", key=f"dl_{enc}")

    # ---------------- 2 · Enviar ----------------
    st.markdown("#### 2 · Enviar")
    if not smtp_ok:
        st.error("Servidor de e-mail não configurado (SMTP_SERVER e SMTP_FROM).")
    if smtp_sem_tls:
        st.warning(f"⚠️ O servidor {cfg.smtp_server} não oferece TLS: o envio será SEM TLS "
                   "(exceção autorizada). O anexo .enc continua cifrado, mas remetente, "
                   "destinatários, assunto e corpo do e-mail trafegam em claro na rede.")
    envio_real = [pl for pl in selecionados if not pl.somente_teste]
    sel_venc = [pl for pl in envio_real if any("VENCIDO" in a for a in pl.avisos)]
    if sel_venc:
        st.warning("⚠️ **Certificado vencido** em " + ", ".join(pl.unidade for pl in sel_venc)
                   + ". Esses relatórios serão cifrados e enviados mesmo assim; o aviso fica registrado "
                   "na auditoria.")
    n_dest = sum(len(pl.destinatarios_email) for pl in envio_real)
    if envio_real:
        st.markdown(f"Serão cifrados **{len(envio_real)}** relatório(s) e enviados **{n_dest}** e-mail(s): "
                    + ", ".join(f"`{escape(pl.unidade)}`" for pl in envio_real)
                    + (f" — cada e-mail com cópia para `{escape(cfg.email_copia)}`" if cfg.email_copia else ""),
                    unsafe_allow_html=True)
    else:
        st.info("Nenhum relatório selecionado para envio.")
    ok = st.checkbox("Conferi os destinatários e confirmo a criptografia e o envio"
                     + (" (sem TLS, exceção autorizada)" if smtp_sem_tls else "")
                     + (f", inclusive com certificado vencido ({len(sel_venc)})" if sel_venc else ""),
                     key=chave_conf, disabled=not envio_real)
    go = st.button(f"🚀 Criptografar e enviar ({len(envio_real)})", type="primary",
                   disabled=not (ok and cifrador_ok and smtp_ok and envio_real))
    if go:
        env, barra, linhas = EnviadorEmail(cfg), st.progress(0.0), []
        for i, pl in enumerate(envio_real, 1):
            with st.spinner(f"Processando {pl.arquivo.name}…"):
                r = dist.executar(cfg, cad, aud, pl, env)
            linhas.append((pl.arquivo.name, r))
            barra.progress(i / len(envio_real))
        st.session_state["resumo"] = [(n, r.status, "; ".join(r.erros)) for n, r in linhas]
        st.session_state["confirma_n"] = st.session_state.get("confirma_n", 0) + 1  # nova confirmação
        st.rerun()
    if st.session_state.get("resumo"):
        with st.container(border=True):
            st.markdown("#### Resultado")
            for n, s, e in st.session_state["resumo"]:
                st.markdown(f"**{escape(n)}** &nbsp; {badge(s)} &nbsp; {escape(e)}", unsafe_allow_html=True)
            st.caption("Envio aceito pelo servidor não confirma recebimento nem leitura. Falhas podem ser "
                       "reenviadas no Histórico, sem nova criptografia. Use 🧹 Limpar para iniciar "
                       "uma nova distribuição.")

# ---------------- HISTÓRICO ----------------
else:
    st.subheader("Histórico")
    ops = aud.operacoes()
    if not ops:
        st.info("Ainda não há operações registradas.")
        st.stop()
    f1, f2 = st.columns(2)
    f_unidade = f1.selectbox("UNIDADE", ["Todos"] + sorted({o["unidade"] for o in ops}))
    f_st = f2.selectbox("Status", ["Todos"] + sorted({o["status"] for o in ops}))
    ops = [o for o in ops if (f_unidade == "Todos" or o["unidade"] == f_unidade) and (f_st == "Todos" or o["status"] == f_st)]
    st.caption(f"{len(ops)} operação(ões)")
    for o in ops:
        envs = aud.envios(o["id"])
        with st.expander(f"{o['criado_em']}  ·  {o['unidade']}  ·  {o['arquivo_original']}"):
            st.markdown(badge(o["status"]), unsafe_allow_html=True)
            if o["erros"]:
                st.error(o["erros"])
            a, b = st.columns(2)
            a.markdown(f"**Arquivo cifrado:** {o['arquivo_cifrado'] or '—'}  \n"
                       f"**Resultado da cifra:** {o['resultado_cripto'] or '—'}  \n"
                       f"**Destinatário da cifra:** {o['destinatario_cripto'] or '—'}")
            if envs:
                b.dataframe(pd.DataFrame([{"Destinatário": e["destinatario"],
                                           "Situação": STATUS_ROTULO.get(e["status"], (e["status"],))[0],
                                           "Tentativas": e["tentativas"], "Erro": e["erro"]} for e in envs]),
                            width="stretch", hide_index=True)
            if o["status"] == "ENVIO_PARCIAL":
                if st.button("🔁 Reenviar somente as falhas", key=f"re_{o['id']}"):
                    r = dist.reenviar_falhas(cfg, aud, o["id"], EnviadorEmail(cfg))
                    (st.success if r.status == "CONCLUIDO" else st.error)(f"{r.status} {'; '.join(r.erros)}")
            with st.popover("Linha do tempo"):
                for ev in aud.eventos(o["id"]):
                    st.write(f"{ev['quando']} — {STATUS_ROTULO.get(ev['etapa'], (ev['etapa'],))[0]} {ev['detalhe'] or ''}")
