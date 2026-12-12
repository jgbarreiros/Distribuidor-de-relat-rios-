"""Auditoria em SQLite. Nunca grava senhas, chaves privadas ou conteúdo de relatórios."""
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS operacoes (
  id TEXT PRIMARY KEY, criado_em TEXT, arquivo_original TEXT, sha256_original TEXT,
  unidade TEXT, status TEXT, arquivo_cifrado TEXT, caminho_cifrado TEXT, sha256_cifrado TEXT,
  destinatario_cripto TEXT, resultado_cripto TEXT, erros TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS envios (
  id INTEGER PRIMARY KEY AUTOINCREMENT, op_id TEXT, destinatario TEXT, status TEXT,
  tentativas INTEGER DEFAULT 0, erro TEXT DEFAULT '', atualizado_em TEXT,
  UNIQUE(op_id, destinatario));
CREATE TABLE IF NOT EXISTS eventos (
  id INTEGER PRIMARY KEY AUTOINCREMENT, op_id TEXT, quando TEXT, etapa TEXT, detalhe TEXT);
"""


def agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Auditoria:
    def __init__(self, db_path):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(db_path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(_SCHEMA)

    def nova_operacao(self, arquivo, sha, unidade, status="IDENTIFICADO", erros="") -> str:
        op = uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO operacoes(id,criado_em,arquivo_original,sha256_original,unidade,status,erros)"
            " VALUES(?,?,?,?,?,?,?)", (op, agora(), arquivo, sha, unidade, status, erros))
        self.db.commit()
        self.evento(op, status, erros)
        return op

    def atualizar(self, op, **campos):
        cols = ", ".join(f"{k}=?" for k in campos)
        self.db.execute(f"UPDATE operacoes SET {cols} WHERE id=?", (*campos.values(), op))
        self.db.commit()
        if campos.get("status"):
            self.evento(op, campos["status"], campos.get("erros", ""))

    def evento(self, op, etapa, detalhe=""):
        self.db.execute("INSERT INTO eventos(op_id,quando,etapa,detalhe) VALUES(?,?,?,?)",
                        (op, agora(), etapa, detalhe))
        self.db.commit()

    def registrar_envio(self, op, destinatario, ok, tentativas, erro=""):
        self.db.execute(
            "INSERT INTO envios(op_id,destinatario,status,tentativas,erro,atualizado_em)"
            " VALUES(?,?,?,?,?,?) ON CONFLICT(op_id,destinatario) DO UPDATE SET "
            "status=excluded.status, tentativas=envios.tentativas+excluded.tentativas, "
            "erro=excluded.erro, atualizado_em=excluded.atualizado_em",
            (op, destinatario, "ENVIADO" if ok else "FALHA", tentativas, erro, agora()))
        self.db.commit()

    def ja_distribuido(self, sha_original, unidade) -> bool:
        return self.db.execute(
            "SELECT 1 FROM operacoes WHERE sha256_original=? AND unidade=? "
            "AND status IN ('CONCLUIDO','ENVIO_PARCIAL')", (sha_original, unidade)).fetchone() is not None

    def operacao(self, op):
        r = self.db.execute("SELECT * FROM operacoes WHERE id=?", (op,)).fetchone()
        return dict(r) if r else None

    def operacoes(self, limite=500):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM operacoes ORDER BY criado_em DESC LIMIT ?", (limite,))]

    def envios(self, op):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM envios WHERE op_id=? ORDER BY destinatario", (op,))]

    def todos_envios(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM envios ORDER BY id DESC")]

    def eventos(self, op):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM eventos WHERE op_id=? ORDER BY id", (op,))]

    def estatisticas(self) -> dict:
        q = lambda sql: self.db.execute(sql).fetchone()[0]  # noqa: E731
        return {
            "criptografados": q("SELECT COUNT(*) FROM operacoes WHERE sha256_cifrado IS NOT NULL"),
            "emails_enviados": q("SELECT COUNT(*) FROM envios WHERE status='ENVIADO'"),
            "falhas": q("SELECT COUNT(*) FROM envios WHERE status='FALHA'")
                      + q("SELECT COUNT(*) FROM operacoes WHERE status IN ('FALHA_CRIPTO','BLOQUEADO')"),
        }
