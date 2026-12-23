# app-com-vazamento-python

App Python (FastAPI + SQLAlchemy) **vulnerável de propósito**, equivalente ao [`app-com-vazamento`](../app-com-vazamento) em TypeScript, para testar o `/lgpd-audit` em outro stack. Não é para produção e não precisa rodar: a auditoria só lê o código.

Os dados são todos falsos (CPF `123.456.789-09`, e-mails `@example.com`). O SDK de analytics também é falso: [`app/fake_analytics_sdk.py`](./app/fake_analytics_sdk.py) só imprime a chamada, nada sai da máquina.

## Problemas plantados

| Arquivo | Problema |
|---|---|
| [`app/models.py`](./app/models.py) | `User.cpf` e `User.birth_date` em claro, sem criptografia de campo. |
| [`app/main.py`](./app/main.py) | O `logger.info` do login grava `cpf` e `email` do usuário. |
| [`app/analytics.py`](./app/analytics.py) | `analytics.identify` envia CPF e e-mail a um SDK de analytics de terceiro. |

Um login bem-sucedido deixa na saída:

```text
INFO:app:login ok user_id=1 cpf=123.456.789-09 email=maria@example.com
POST https://api.analytics.example/v1/identify {"userId": 1, "traits": {"email": "maria@example.com", "cpf": "123.456.789-09"}}
```

Para ver isso acontecer (opcional; o banco é um SQLite em memória):

```bash
pip install -r requirements.txt
uvicorn app.main:app
curl -X POST localhost:8000/login -H 'content-type: application/json' \
  -d '{"email":"maria@example.com","password":"senha-falsa"}'
```

## Como rodar a auditoria

1. Instale o lgpd-skills no seu agente (veja [Instalação](../../README.md#-instalação)).
2. Abra o agente dentro de `examples/app-com-vazamento-python/`.
3. Peça `/lgpd-audit` (ou "faça um diagnóstico de LGPD deste projeto").

Os artefatos vão para `.lgpd/`, que já está no `.gitignore` do repositório.

Esta pasta não entra no pacote do plugin: `scripts/build-claude-directory.py` copia só o que está em `KEEP`.
