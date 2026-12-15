"""Libera, UMA ÚNICA VEZ, o envio de relatórios bloqueados por duplicidade.

O app continua bloqueando duplicidade normalmente; este script não altera nenhuma
configuração. Ele envia os relatórios que estão em entrada/ (os mesmos que aparecem na
tela Distribuição), inclusive os já distribuídos, depois de você digitar ENVIAR.
Cada liberação fica registrada na auditoria (evento DUPLICIDADE_LIBERADA).

Uso:
    python3 enviar_duplicado_uma_vez.py              # mostra o que seria enviado e pede confirmação
    python3 enviar_duplicado_uma_vez.py UN-ALFA.pdf UN-DELTA.pdf   # só esses arquivos
"""
import sys

import configuracao
import distribuicao as dist
from auditoria import Auditoria
from cadastro import Cadastro
from envio_email import EnviadorEmail
from utilidades import sha256_arquivo


def main(argv):
    cfg = configuracao.carregar()
    dist.configurar_log(cfg.dir_logs)
    aud = Auditoria(str(cfg.db_path))
    cad = Cadastro.carregar(cfg.planilha, cfg.dir_chaves, permitir_vencido=cfg.permitir_certificado_vencido)

    rels = dist.listar_relatorios(cfg.dir_entrada)
    if argv:
        rels = [r for r in rels if r.name in set(argv)]
    if not rels:
        print(f"Nenhum relatório encontrado em {cfg.dir_entrada}.")
        return 1

    alvo = []
    print("Relatórios em", cfg.dir_entrada)
    for r in rels:
        pl = dist.planejar(cfg, cad, r)
        if not pl.ok:
            print(f"  [X] {r.name}: BLOQUEADO (cadastro) — {'; '.join(pl.problemas)}  [não será enviado]")
            continue
        if pl.somente_teste:
            print(f"  [X] {r.name}: exceção de teste — envio real bloqueado  [não será enviado]")
            continue
        dup = aud.ja_distribuido(sha256_arquivo(r), pl.unidade)
        cc = f"  (Cc: {cfg.email_copia})" if cfg.email_copia else ""
        print(f"  [OK] {r.name} -> {', '.join(pl.destinatarios_email)}{cc}"
              + ("   <- JÁ DISTRIBUÍDO, será reenviado" if dup else ""))
        alvo.append((pl, dup))

    if not alvo:
        print("Nada para enviar.")
        return 1
    print(f"\nSerão cifrados e enviados {len(alvo)} relatório(s) por {cfg.smtp_server}.")
    if input("Digite ENVIAR para confirmar (qualquer outra coisa cancela): ").strip() != "ENVIAR":
        print("Cancelado. Nada foi enviado.")
        return 1

    env, ok_total = EnviadorEmail(cfg), True
    for pl, dup in alvo:
        r = dist.executar(cfg, cad, aud, pl, env, forcar=dup)
        if dup and r.op_id:
            aud.evento(r.op_id, "DUPLICIDADE_LIBERADA",
                       "reenvio de relatório já distribuído autorizado pelo operador (uma vez)")
        print(f"  {pl.arquivo.name}: {r.status} {'; '.join(r.erros)}")
        ok_total &= r.status == "CONCLUIDO"
    print("\nPronto. O bloqueio de duplicidade continua ativo no app.")
    return 0 if ok_total else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
