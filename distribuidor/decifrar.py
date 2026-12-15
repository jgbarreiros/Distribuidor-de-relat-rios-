"""Decifra um arquivo .enc recebido do Distribuidor de Relatórios.

Uso:
    python3 decifrar.py UN-ALFA.enc --chave minha_chave_privada.pem
    python3 decifrar.py UN-ALFA.enc --chave minha_chave_privada.pem --saida relatorio.pdf

Sem --saida, o relatório é gravado ao lado do .enc com o nome original. A senha da chave
privada (se houver) é pedida sem eco. A chave é lida só neste momento e nunca é gravada.
"""
import argparse
import getpass
import sys

import criptografia


def main(argv=None):
    ap = argparse.ArgumentParser(description="Decifra um arquivo .enc (formato DRC1).")
    ap.add_argument("arquivo", help="arquivo .enc recebido")
    ap.add_argument("--chave", required=True, help="sua chave PRIVADA (PEM ou DER)")
    ap.add_argument("--saida", help="onde gravar o relatório (padrão: nome original, ao lado do .enc)")
    a = ap.parse_args(argv)

    r = criptografia.decifrar(a.chave, a.arquivo, a.saida)
    if not r.ok and "exige senha" in r.mensagem:
        senha = getpass.getpass("Senha da chave privada: ").encode()
        r = criptografia.decifrar(a.chave, a.arquivo, a.saida, senha=senha)
    if not r.ok:
        print("[ERRO]", r.mensagem)
        return 1
    print("[OK] Relatório decifrado em", r.mensagem)
    return 0


if __name__ == "__main__":
    sys.exit(main())
