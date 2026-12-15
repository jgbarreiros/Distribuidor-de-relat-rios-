# CSIRT · Notifica + Distribuidor

Portal web para uma equipe de resposta a incidentes (CSIRT) **tratar vazamentos de credenciais**
e **distribuir, cifrados, os relatórios** para a unidade responsável por cada usuário exposto.

> Todos os nomes, unidades, domínios (`exemplo.org`), IPs (`192.0.2.x`), e-mails e chaves deste
> repositório são **fictícios**. Nenhum dado real faz parte do projeto.

## O que faz

| Aba | Função |
|---|---|
| 🛡️ **Notifica** | Lê planilhas e TXT de vazamento (`login \| senha \| URL`), valida e normaliza os registros, consulta no **Elasticsearch** quem já foi notificado e os dados do usuário no SIEM, e gera um relatório `.docx`/`.pdf` **por unidade** (`UN-<UNIDADE>`), com senhas mascaradas e os sistemas afetados separados em internos e externos. |
| 🔐 **Distribuidor** | Recebe os relatórios `UN-<UNIDADE>.pdf`, cifra cada um com a **chave pública (X.509)** do responsável pela unidade (AES-256-GCM + ECDH/RSA-OAEP) e envia o `.enc` por e-mail, com conferência em duas etapas, bloqueio de reenvio e trilha de auditoria. |
| ◫ **Lado a lado** | Os dois sistemas na mesma tela. |

```
navegador ──HTTP:80──▶ nginx (allowlist de IPs) ─┬─ /               portal com as abas (HTML estático)
                                                 ├─ /notifica/      ▶ container notifica      (Streamlit)
                                                 └─ /distribuidor/  ▶ container distribuidor  (Streamlit)
```

## Telas

**Os dois sistemas lado a lado no portal:**

![Notifica e Distribuidor lado a lado](docs/lado-a-lado-escuro.png)

**Notifica:** resultado da consulta ao SIEM, com quem já foi notificado, quem falta notificar e quem não foi encontrado (senhas mascaradas).

![Notifica](docs/notifica-escuro.png)

**Distribuidor:** conferência antes do envio, com responsável, chave e destinatário de cada relatório.

![Distribuidor](distribuidor/docs/distribuicao-escuro.png)

> Telas geradas com dados fictícios.

## Destaques técnicos

- **Arquitetura:** 3 containers (`docker compose`). Cada app Streamlit fica isolado e publicado sob um
  prefixo (`baseUrlPath`) atrás de um nginx com WebSocket, allowlist de IPs e cabeçalhos de segurança.
  Os dois apps ficam carregados ao mesmo tempo (iframes same-origin), então trocar de aba não perde trabalho.
- **Containers endurecidos:** usuário sem privilégios (uid 1000), `cap_drop: ALL`, `no-new-privileges`,
  healthcheck e apps expostos só para o nginx.
- **Tratamento de vazamentos:** detecção automática das colunas, validação de matrícula e e-mail
  institucional (domínio configurável), limpeza de URLs (sessão, credenciais embutidas), descarte de contas
  genéricas e de duplicados, e deduplicação contra o histórico de notificações no Elasticsearch.
- **Cifra híbrida por destinatário:** um responsável ativo por unidade, uma chave, um `.enc`. O certificado
  é validado antes de cifrar (tipo e tamanho da chave, validade, matrícula do titular, fingerprint) e a saída
  é conferida (existe, não está vazia e não é cópia do original).
- **Envio seguro:** SMTP com TLS obrigatório; o anexo vai sempre cifrado.
- **Idempotência e auditoria:** SQLite com o SHA-256 do original impede reenvio duplicado, e cada etapa
  fica registrada.
- **Dados fora da imagem:** configuração, chaves, histórico e planilhas ficam em volumes; segredos só em
  `.env` (nunca versionados).
- **Testes:** suíte `pytest` do Distribuidor com certificados gerados na hora, cifra e decifra reais e SMTP falso.

## Como rodar (Docker)

Pré-requisitos: Docker e Docker Compose.

```bash
cp .env.example .env                                         # opcional: espelho de pacotes para o build
cp notifica/.env.example notifica/.env                       # Elasticsearch, índices, domínio e senha do Notifica
cp distribuidor/config/.env.example distribuidor/config/.env # SMTP
(cd distribuidor && python3 gerar_planilha_modelo.py)        # planilha de unidades de exemplo
chmod 600 notifica/.env distribuidor/config/.env
sudo chown -R 1000:1000 distribuidor saida                   # os containers rodam como uid 1000

docker compose up -d --build
```

Abra `http://localhost/`. Quem pode acessar é definido em [`nginx/allowed_ips.conf`](nginx/allowed_ips.conf)
(por padrão, só as redes privadas).

Para subir sozinho no boot (systemd): `sudo bash instalar_inicio_automatico.sh`.

### Elasticsearch esperado pelo Notifica

| Índice (configurável) | Uso | Campos |
|---|---|---|
| `usuarios` (`NOTIFICA_INDICE_USUARIOS`) | cadastro de usuários vindo do SIEM | `user.id`, `user.nome`, `user.email`, `setor.nome`, `unidade.nome`, `regiao.sigla` |
| `notificados` (`NOTIFICA_INDICE_NOTIFICADOS`) | histórico de quem já foi notificado | `data_notificacao`, `user_login`, `user_email`, `url`, `setor_nome`, `unidade_nome`, `regiao_sigla` |

## Rodar os testes

```bash
cd distribuidor
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python3 -m pytest -q
```

## Estrutura

```
├── docker-compose.yml          notifica, distribuidor, nginx
├── instalar_inicio_automatico.sh   serviço systemd para subir no boot
├── nginx/                      default.conf, allowed_ips.conf, portal/index.html (abas)
├── notifica/                   app Streamlit, conversor de planilhas/TXT, consulta ao Elasticsearch,
│                               geração de relatório (gerar_template.py cria um modelo neutro)
├── distribuidor/               app Streamlit, cadastro/certificados, cifra, envio SMTP, auditoria, testes
│                               (detalhes no README da pasta)
└── wheels/                     opcional: pacotes Python para build sem internet
```

## Stack

Python 3.12 · Streamlit · pandas · openpyxl · python-docx · LibreOffice (DOCX → PDF) · Elasticsearch 8 ·
cryptography (AES-256-GCM, ECDH, RSA-OAEP, X.509) · SQLite · nginx · Docker Compose · pytest
