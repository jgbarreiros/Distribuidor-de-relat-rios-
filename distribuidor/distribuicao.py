"""Identificação da unidade e coordenação do fluxo: validar -> cifrar -> enviar."""
import logging
import re
import unicodedata
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import criptografia
from utilidades import email_valido, remover_seguro, sha256_arquivo

log = logging.getLogger("distribuidor")
_PADRAO = re.compile(r"^UN-(.+)$", re.IGNORECASE)


def configurar_log(dir_logs: Path):
    Path(dir_logs).mkdir(parents=True, exist_ok=True)
    if log.handlers:
        return
    from logging.handlers import RotatingFileHandler
    h = RotatingFileHandler(Path(dir_logs) / "distribuidor.log", maxBytes=2_000_000,
                            backupCount=5, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)
    log.setLevel(logging.INFO)


def identificar_unidade(nome_arquivo: str):
    """'UN-ALFA.pdf' -> 'ALFA'. None se fora do padrão."""
    m = _PADRAO.match(Path(nome_arquivo).stem)
    return unicodedata.normalize("NFC", m.group(1).strip()).upper() if m else None


@dataclass
class Plano:
    arquivo: Path
    unidade: str = None
    problemas: list = field(default_factory=list)
    responsavel: object = None
    destinatarios_email: list = field(default_factory=list)
    enc_previsto: str = ""
    avisos: list = field(default_factory=list)
    somente_teste: bool = False  # exceção de teste: só "Só criptografar (teste)"

    @property
    def ok(self):
        return not self.problemas


@dataclass
class Resultado:
    plano: Plano
    op_id: str = ""
    status: str = ""
    enc: Path = None
    envios: dict = field(default_factory=dict)  # destinatario -> (ok, erro)
    erros: list = field(default_factory=list)
    simulado: bool = False


def adicionar_relatorio(dir_entrada, nome_original: str, dados: bytes):
    """Grava na pasta de entrada um relatório escolhido na interface.
    Devolve (ok, mensagem). Nunca sobrescreve: nome igual com conteúdo igual é ignorado,
    com conteúdo diferente é recusado. Permissão 0600 (só o dono lê)."""
    import hashlib
    import os
    nome = Path(str(nome_original).replace("\\", "/")).name  # descarta qualquer caminho
    if not nome or nome.startswith("."):
        return False, "Nome de arquivo inválido"
    if not identificar_unidade(nome):
        return False, "Nome fora do padrão 'UN-<NOME>.<ext>'"
    if not dados:
        return False, "Arquivo vazio"
    dir_entrada = Path(dir_entrada)
    dir_entrada.mkdir(parents=True, exist_ok=True)
    destino = dir_entrada / nome
    if destino.exists():
        if sha256_arquivo(destino) == hashlib.sha256(dados).hexdigest():
            return True, "Já estava na pasta de entrada (mesmo conteúdo)"
        return False, "Já existe outro arquivo com esse nome na pasta de entrada; nada foi sobrescrito"
    fd = os.open(destino, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(dados)
    return True, "Adicionado à pasta de entrada"


def limpar_entrada(dir_entrada) -> list:
    """Remove (sobrescrita + exclusão, melhor esforço) os relatórios da pasta de entrada.
    Usado pelo botão "Limpar" quando o operador desiste da distribuição ou vai preparar outra.
    Não toca em processados/, no banco nem em arquivos ocultos (ex.: .gitkeep).
    Devolve os nomes removidos."""
    removidos = []
    d = Path(dir_entrada)
    if not d.is_dir():
        return removidos
    for f in sorted(d.iterdir()):
        if f.is_file() and not f.name.startswith("."):
            remover_seguro(f)
            if not f.exists():
                removidos.append(f.name)
    return removidos


def listar_relatorios(dir_entrada):
    if not Path(dir_entrada).is_dir():
        return []
    return sorted(p for p in Path(dir_entrada).iterdir()
                  if p.is_file() and not p.name.startswith("."))


def planejar(cfg, cadastro, arquivo) -> Plano:
    arquivo = Path(arquivo)
    pl = Plano(arquivo)
    pl.unidade = identificar_unidade(arquivo.name)
    if not pl.unidade:
        pl.problemas.append("Nome fora do padrão 'UN-<NOME>.<ext>'")
        return pl
    c = cadastro.obter(pl.unidade)
    if not c:
        pl.problemas.append(f"Unidade '{pl.unidade}' não existe no cadastro")
        return pl
    pl.problemas.extend(c.problemas)
    pl.avisos.extend(c.avisos)
    pl.somente_teste = c.somente_teste
    if c.responsavel:
        r = c.responsavel
        pl.responsavel = r
        dest = [r.email] if r.email else []
        # O e-mail da unidade é o destino principal quando o responsável não tem e-mail cadastrado.
        if c.email_unidade and c.email_unidade not in dest and (cfg.enviar_para_email_unidade or not dest):
            dest.append(c.email_unidade)
            if not c.excecao_matricula:
                dono = (r.cert.cn if (c.somente_teste and getattr(r, "cert", None)) else r.nome)
                pl.avisos.append(
                    "O e-mail institucional recebe o .enc, mas SOMENTE o dono do certificado "
                    f"({dono}) possui a chave privada para decifrá-lo.")
        pl.destinatarios_email = [d for d in dest if email_valido(d)]
        if not pl.destinatarios_email:
            pl.problemas.append("Nenhum e-mail de destino válido")
    pl.enc_previsto = f"processados/UN-{pl.unidade}/UN-{pl.unidade}.enc"
    return pl


def _assunto_corpo(cfg, unidade):
    return cfg.assunto.format(unidade=unidade), cfg.corpo.format(unidade=unidade)


def executar(cfg, cadastro, aud, plano: Plano, enviador, *, dry_run=False, forcar=False,
             cifrar_fn=criptografia.cifrar, apenas_criptografar=False) -> Resultado:
    """apenas_criptografar=True: TESTE. Cifra de verdade e grava o .enc em
    processados/TESTE/, sem enviar e-mail (status TESTE_CRIPTO, que não conta como
    distribuído e não bloqueia o envio real depois)."""
    res = Resultado(plano, simulado=dry_run)
    if dry_run:
        res.status = "SIMULACAO_OK" if plano.ok else "SIMULACAO_BLOQUEADA"
        res.erros = list(plano.problemas)
        return res

    sha = sha256_arquivo(plano.arquivo) if plano.arquivo.is_file() else ""
    if not plano.ok:
        res.erros = list(plano.problemas)
        res.op_id = aud.nova_operacao(plano.arquivo.name, sha, plano.unidade or "?",
                                      "BLOQUEADO", "; ".join(res.erros))
        res.status = "BLOQUEADO"
        log.warning("Bloqueado %s: %s", plano.arquivo.name, res.erros)
        return res
    if plano.somente_teste and not apenas_criptografar:
        res.erros = ["Exceção de TESTE nesta unidade (certificado de outro matrícula): envio real bloqueado. "
                     "Use 'Só criptografar (teste)' ou cadastre o certificado do responsável."]
        res.op_id = aud.nova_operacao(plano.arquivo.name, sha, plano.unidade, "BLOQUEADO", res.erros[0])
        res.status = "BLOQUEADO"
        return res
    if aud.ja_distribuido(sha, plano.unidade) and not forcar and not apenas_criptografar:
        res.erros = ["Este relatório já foi distribuído (duplicidade bloqueada)"]
        res.op_id = aud.nova_operacao(plano.arquivo.name, sha, plano.unidade,
                                      "BLOQUEADO", res.erros[0])
        res.status = "BLOQUEADO"
        return res

    op = aud.nova_operacao(plano.arquivo.name, sha, plano.unidade, "IDENTIFICADO")
    res.op_id = op
    r = plano.responsavel
    aud.atualizar(op, status="VALIDADO",
                  destinatario_cripto=f"{r.chave_ref} sha256={r.fingerprint}")
    for av in plano.avisos:
        if "VENCIDO" in av or "EXCEÇÃO DE TESTE" in av:
            aud.evento(op, "AVISO", av)

    tmp = Path(cfg.dir_temp) / op
    tmp.mkdir(parents=True, exist_ok=True)
    tmp.chmod(0o700)
    try:
        nome_enc = f"UN-{plano.unidade}.enc"
        cr = cifrar_fn(r.chave_path, plano.arquivo, tmp / nome_enc)
        if not cr.ok:
            res.erros = [f"Criptografia: {cr.mensagem}"]
            aud.atualizar(op, status="FALHA_CRIPTO", resultado_cripto=cr.mensagem,
                          erros=res.erros[0])
            res.status = "FALHA_CRIPTO"
            log.error("Falha de criptografia %s: %s", plano.arquivo.name, cr.mensagem)
            return res  # nenhum e-mail é enviado

        # O arquivo se chama sempre UN-<NOME>.enc (é o nome do anexo no e-mail).
        # Para não sobrescrever, testes e repetições ficam numa subpasta com o id da operação.
        if apenas_criptografar:
            destino = Path(cfg.dir_processados) / "TESTE" / op
        else:
            destino = Path(cfg.dir_processados) / f"UN-{plano.unidade}"
            if (destino / nome_enc).exists():
                destino = destino / op
        destino.mkdir(parents=True, exist_ok=True)
        final = destino / nome_enc
        shutil.move(str(tmp / nome_enc), final)
        res.enc = final
        aud.atualizar(op, status="CRIPTOGRAFADO", arquivo_cifrado=final.name,
                      caminho_cifrado=str(final), sha256_cifrado=cr.sha256_enc,
                      resultado_cripto="ok")
    finally:
        remover_seguro(tmp)

    if apenas_criptografar:
        res.status = "TESTE_CRIPTO"
        aud.atualizar(op, status="TESTE_CRIPTO")
        aud.evento(op, "TESTE", "somente criptografia (teste): nenhum e-mail enviado")
        log.info("Teste de criptografia %s (%s): %s", op, plano.unidade, final.name)
        return res

    _enviar_todos(cfg, aud, op, plano, enviador, res, plano.destinatarios_email, sha)
    return res


def _enviar_todos(cfg, aud, op, plano, enviador, res, destinatarios, sha_original):
    assunto, corpo = _assunto_corpo(cfg, plano.unidade)
    for d in destinatarios:
        ok, tent, erro = enviador.enviar(d, assunto, corpo, res.enc, proibir_sha=sha_original)
        aud.registrar_envio(op, d, ok, tent, erro)
        modo = getattr(enviador, "ultimo_modo", "")
        if ok and modo:
            cc = enviador.copia_para(d) if hasattr(enviador, "copia_para") else ""
            aud.evento(op, "ENVIO", f"{d}: transporte {modo}" + (f"; cópia para {cc}" if cc else ""))
        res.envios[d] = (ok, erro)
    falhou = [d for d, (ok, _) in res.envios.items() if not ok]
    if falhou:
        res.status = "ENVIO_PARCIAL"
        res.erros = [f"Falha no envio para {d}: {res.envios[d][1]}" for d in falhou]
        aud.atualizar(op, status="ENVIO_PARCIAL", erros="; ".join(res.erros))
    else:
        res.status = "CONCLUIDO"
        aud.atualizar(op, status="CONCLUIDO")
    log.info("Operação %s (%s): %s", op, plano.unidade, res.status)


def reenviar_falhas(cfg, aud, op_id, enviador) -> Resultado:
    """Reenvia só a quem falhou, SEM nova criptografia, após validar a integridade
    do .enc original (SHA-256 registrado)."""
    op = aud.operacao(op_id)
    pl = Plano(Path(op["arquivo_original"]), unidade=op["unidade"])
    res = Resultado(pl, op_id=op_id)
    enc = Path(op["caminho_cifrado"] or "")
    if not enc.is_file() or sha256_arquivo(enc) != op["sha256_cifrado"]:
        res.status = "REENVIO_RECUSADO"
        res.erros = ["Arquivo .enc ausente ou com integridade divergente; reenvio recusado"]
        aud.evento(op_id, "REENVIO_RECUSADO", res.erros[0])
        return res
    res.enc = enc
    pend = [e["destinatario"] for e in aud.envios(op_id) if e["status"] != "ENVIADO"]
    _enviar_todos(cfg, aud, op_id, pl, enviador, res, pend, op["sha256_original"])
    if all(e["status"] == "ENVIADO" for e in aud.envios(op_id)):
        aud.atualizar(op_id, status="CONCLUIDO", erros="")
        res.status = "CONCLUIDO"
    return res
