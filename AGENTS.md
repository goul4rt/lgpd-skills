# Instruções para agentes que contribuem com este repositório

Este arquivo vale para quem está **alterando o lgpd-skills** (abrindo PR). Para usar as skills num projeto, veja o `README.md`.

As regras completas estão no [`CONTRIBUTING.md`](./CONTRIBUTING.md). O resumo:

## Antes de abrir o PR

1. `npm ci && npm run check` passa (estrutura das skills, regressão normativa, tipos, schemas Prisma e testes).
2. Mexeu em `skills/lgpd-consent-schema/assets/*.sql` ou em `skills/lgpd-audit-logging/assets/*.sql`: `npm run test:sql` (Docker) passa.
3. Mexeu em Python em `skills/*/assets/`: o `unittest` daquela pasta passa.
4. Mexeu em `skills/` ou acrescentou um asset com extensão nova: `python3 scripts/build-claude-directory.py /tmp/out` termina com `ok`.
5. Para bug: há um teste que falha no `main` e passa com a correção. Confira isso de verdade (`git stash` da correção e rode o teste).
6. Uma mudança por PR. Não edite o `CHANGELOG.md`.

## Conteúdo normativo

- Toda citação de lei, resolução ou guia aponta o dispositivo exato (artigo, inciso, parágrafo) e foi conferida no texto publicado: Planalto para leis e decretos, DOU ou gov.br/anpd para atos da ANPD. Ponha o link no PR.
- Separe obrigação legal de boa prática. "A ANPD recomenda" não é "a LGPD exige".
- Não transforme minuta, consulta pública ou tomada de subsídios em obrigação.
- Ao corrigir uma citação, procure a mesma citação nas outras skills e corrija todas (`grep -rn "Res. 18/2024" skills`). Se der, acrescente um caso em `tests/normative-regression.test.ts`.

## Código e skills

- Frontmatter das skills em inglês (`description` até 1024 caracteres); corpo em português do Brasil.
- Asset de código tem teste na suíte. Nada de pseudocódigo.
- Versões em outra linguagem de um asset existente mantêm o mesmo formato de dados e são testadas contra um vetor gerado pela versão original.
- Branch com nome descritivo (`fix/...`, `feat/...`, `docs/...`).

## Descrição do PR

O que muda e por quê; os comandos que você rodou; "não testado: ..." para o que não rodou; `Closes #N` só se a issue for resolvida por inteiro.
