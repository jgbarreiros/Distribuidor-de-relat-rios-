# Distribuidor de Relatórios Cifrados

Aplicação em Python + Streamlit que **cifra relatórios de exposição de dados** com a chave pública
(certificado X.509) do responsável de cada unidade e **envia o arquivo cifrado por e-mail**, com
auditoria completa em SQLite. Feito para equipes de resposta a incidentes (CSIRT) que precisam
notificar várias unidades sem nunca expor o relatório original.

> Todos os nomes, unidades, e-mails, matrículas e chaves deste repositório são **fictícios**.

![Tela de distribuição](docs/distribuicao-escuro.png)

## Funcionalidades

- **Fluxo em duas etapas**: *Conferir* (unidade, responsável, chave, destinatário e anexo de cada
  relatório) e *Enviar* (com confirmação explícita, zerada a cada mudança na pasta de entrada).
- **Cifra híbrida** com a biblioteca [`cryptography`](https://cryptography.io): chave pública do
  responsável (EC ou RSA) + **AES-256-GCM**, sem ferramentas externas. O `.enc` precisa existir, não
  estar vazio, ser diferente do original e nunca sobrescreve outro arquivo.
- **Decifragem** por quem recebe com `decifrar.py` e a própria chave privada.
- **Validação de certificados** X.509: tipo e tamanho da chave, matrícula no campo UID igual à do
  responsável, validade (vencido gera aviso ou bloqueio, configurável) e fingerprint SHA-256 esperado.
- **E-mail** multipart (texto + HTML com assinatura e logo embutido), **TLS obrigatório** (STARTTLS ou SSL),
  uma mensagem por destinatário, cópia (Cc) opcional para a equipe e retentativas.
- **Bloqueios de segurança**: só anexa `.enc`, recusa anexo idêntico ao original, bloqueia duplicidade
  (o mesmo relatório para a mesma unidade), bloqueia unidade com mais de um responsável ativo.
- **Auditoria** (SQLite): operações, envios e eventos, com reenvio de falhas sem nova cifragem.
- **Modo teste**: "só criptografar", com download do `.enc` e sem envio de e-mail.
- Interface em português, sempre em modo escuro.

![Unidades cadastradas](docs/unidades-escuro.png)

## Formato do arquivo `.enc` (DRC1)

```
"DRC1" | tipo (1 byte) | len_kem (2 bytes) | kem | nonce (12 bytes) | cifrado + tag GCM (16 bytes)
```

| Chave do certificado | Troca de chave (`kem`) | Cifra do conteúdo |
|---|---|---|
| EC: P-256, P-384, P-521, brainpoolP256/384/512**r1** | ECDH com chave efêmera → HKDF-SHA256 | AES-256-GCM |
| RSA ≥ 2048 bits | chave AES aleatória com RSA-OAEP (SHA-256) | AES-256-GCM |

O cabeçalho entra como dado associado do GCM, então qualquer alteração no arquivo faz a
decifragem falhar. O nome original do relatório (com a extensão) viaja **dentro** da parte cifrada.
Cada execução gera um arquivo diferente, mesmo com o mesmo conteúdo e a mesma chave.

### Como a unidade decifra

```bash
pip install cryptography
python3 decifrar.py UN-ALFA.enc --chave minha_chave_privada.pem
```

O relatório é gravado ao lado do `.enc` com o nome original (ou em `--saida`). Se a chave privada
tiver senha, ela é pedida sem eco. A chave é lida só nesse momento e nunca é gravada.

## Segurança

- Chaves **privadas** nunca são aceitas nem armazenadas (arquivos com `PRIVATE KEY` são recusados).
- Senhas e conteúdo dos relatórios **não** vão para logs nem para o banco.
- Credenciais ficam só em `config/.env` (fora do Git). `configurar_smtp.py` pede a senha com `getpass`.
- Sem TLS, o envio é recusado. A única exceção é um relay interno declarado explicitamente
  em `SMTP_SEM_TLS_PERMITIDO_PARA`.
- A interface escuta só em `localhost` (veja `.streamlit/config.toml`).

## Estrutura

```
app.py                     interface Streamlit (Distribuição, Painel, Unidades, Histórico)
distribuicao.py            planejamento e execução (cifrar → validar → enviar → auditar)
criptografia.py            cifra híbrida DRC1 (cryptography: ECDH/RSA-OAEP + AES-256-GCM)
decifrar.py                decifragem de um .enc com a chave privada de quem recebe
certificados.py            leitura e validação de certificados X.509 (cryptography)
cadastro.py                planilha de unidades e responsáveis
envio_email.py             SMTP com TLS, montagem do e-mail e assinatura HTML
auditoria.py               banco SQLite de auditoria
configuracao.py            leitura de config/.env
importar_chaves.py         importa certificados para chaves_publicas/ e preenche a planilha
importar_emails_unidades.py preenche EMAIL_UNIDADE a partir de um CSV
configurar_smtp.py         configura SMTP autenticado sem exibir a senha
testar_smtp.py             diagnóstico de SMTP/TLS/login e envio de teste com confirmação
enviar_duplicado_uma_vez.py reenvio pontual de relatório já distribuído (com confirmação)
gerar_planilha_modelo.py   cria config/integrantes.xlsx de exemplo
tests/                     testes pytest (sem rede e sem chaves reais)
```

## Instalação

Requisito: Python 3.12+ (as dependências estão em `requirements.txt`).

```bash
cd distribuidor
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp config/.env.example config/.env && chmod 600 config/.env   # edite os valores
python3 gerar_planilha_modelo.py                               # planilha de exemplo
python3 configurar_smtp.py                                     # opcional: SMTP com usuário e senha
streamlit run app.py
```

Abra http://localhost:8501.

Para subir junto com o Notifica atrás do Nginx, use o `docker-compose.yml` da raiz (veja o [README principal](../README.md)).

## Planilha `config/integrantes.xlsx`

| Coluna | Obrigatória | Descrição |
|---|---|---|
| `UNIDADE` | sim | Nome da unidade (o relatório deve se chamar `UN-<UNIDADE>.<ext>`) |
| `NOME_RESPONSAVEL` | sim | Responsável que receberá a chave de cifra |
| `EMAIL_RESPONSAVEL` | sim* | E-mail do responsável (opcional se houver `EMAIL_UNIDADE`) |
| `CHAVE_PUBLICA` | sim | Arquivo em `chaves_publicas/` (PEM ou DER) |
| `EMAIL_UNIDADE` | sim* | E-mail institucional da unidade |
| `ATIVO` | não | `sim`/`não`; deve haver exatamente um responsável ativo por unidade |
| `FINGERPRINT_ESPERADO` | não | SHA-256 homologado da chave; divergência bloqueia o envio |
| `MATRICULA`, `CARGO`, `REGIAO` | não | Informativas; a matrícula é conferida com o UID do certificado |

## Modelos de e-mail

- `config/email_assunto.txt` e `config/email_corpo.txt` aceitam `{unidade}`.
- Assinatura HTML opcional: `config/email_assinatura.html` e logo em `config/email_logo.png`
  (embutido no e-mail como imagem inline).
- Logo opcional da interface: `assets/logo.png`.

## Testes

```bash
pytest -q
```

Os testes geram chaves e certificados de **teste** na hora (EC e RSA), cifram e decifram de
verdade (ida e volta, adulteração, chave errada) e usam um servidor SMTP falso para o envio.
