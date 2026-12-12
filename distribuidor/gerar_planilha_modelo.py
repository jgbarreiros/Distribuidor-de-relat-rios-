"""Cria config/integrantes.xlsx de exemplo (não sobrescreve se já existir)."""
from pathlib import Path

import pandas as pd

destino = Path(__file__).parent / "config" / "integrantes.xlsx"
if destino.exists():
    raise SystemExit(f"{destino} já existe; nada alterado.")
pd.DataFrame([
    {"UNIDADE": "ALFA", "NOME_RESPONSAVEL": "Responsável A", "EMAIL_RESPONSAVEL": "resp.a@exemplo.org",
     "CHAVE_PUBLICA": "chave_a", "EMAIL_UNIDADE": "un.alfa@exemplo.org",
     "FINGERPRINT_ESPERADO": "", "ATIVO": "sim"},
    {"UNIDADE": "BRAVO", "NOME_RESPONSAVEL": "Responsável B", "EMAIL_RESPONSAVEL": "resp.b@exemplo.org",
     "CHAVE_PUBLICA": "chave_b", "EMAIL_UNIDADE": "un.bravo@exemplo.org",
     "FINGERPRINT_ESPERADO": "", "ATIVO": "sim"},
]).to_excel(destino, index=False)
print("Criada:", destino)
