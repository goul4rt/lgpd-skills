#!/usr/bin/env node
// Confere um PR contra as regras do CONTRIBUTING.md e do AGENTS.md, sem rede e sem dependências.
// Só avisa (annotations de warning e resumo no job); nunca reprova o PR.
//
// No CI: PR_BODY, BASE_SHA e HEAD_SHA vêm do evento pull_request.
// À mão:  PR_BODY="$(gh pr view 15 --json body -q .body)" BASE_SHA=origin/main HEAD_SHA=HEAD node scripts/pr-rules.mjs
import { execFileSync } from "node:child_process";
import { appendFileSync, writeFileSync } from "node:fs";

const body = process.env.PR_BODY ?? "";
const base = process.env.BASE_SHA ?? "origin/main";
const head = process.env.HEAD_SHA ?? "HEAD";

const FONTES = /planalto\.gov\.br|in\.gov\.br|gov\.br\/anpd|lexml\.gov\.br|normas\.leg\.br|camara\.leg\.br|senado\.leg\.br|ipea\.gov\.br/i;
const NORMA = /\bArts?\.\s*\d+[º°o]?|\bRes(?:\.|olução)\s*(?:CD\/ANPD\s*)?(?:n[ºo°]\s*)?\d+\/\d{4}|\bDecreto\s+n|\bLei\s+n[ºo°]|\bEnunciado\b|\bGuia\s+(?:Orientativo|ANPD)/gi;
const COMANDO = /`[^`]*(npm|pytest|unittest|node |docker|python|bash|make|prisma)[^`]*`|```|npm run|python -m|unittest|pytest|docker run|test:sql/i;
const CODIGO = /^(skills\/[^/]+\/assets\/.+\.(ts|py|sql|sh|prisma)|scripts\/.+)$/;
const TESTE = /^tests\/|(^|\/)test_[^/]+\.py$|\.test\.ts$|^scripts\/test-/;

const git = (...a) => execFileSync("git", a, { encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
const arquivos = git("diff", "--name-only", `${base}...${head}`).split("\n").filter(Boolean);

// linhas acrescentadas (com o número na versão nova) e removidas, por arquivo
const mais = {}, menos = {};
let atual = null, linha = 0;
for (const l of git("diff", "--unified=0", `${base}...${head}`).split("\n")) {
  if (l.startsWith("+++ ")) { atual = l.startsWith("+++ b/") ? l.slice(6) : null; mais[atual] ??= []; menos[atual] ??= []; continue; }
  if (l.startsWith("--- ")) continue;
  const h = l.match(/^@@ -\d+(?:,\d+)? \+(\d+)/);
  if (h) { linha = Number(h[1]); continue; }
  if (!atual) continue;
  if (l.startsWith("+")) mais[atual].push([linha++, l.slice(1)]);
  else if (l.startsWith("-")) menos[atual].push(l.slice(1));
}

const citacoes = (s) => new Set([...s.matchAll(NORMA)].map((m) => m[0].replace(/\s+/g, " ")));
const avisos = []; // [regra, mensagem, arquivo?, linha?]

if (arquivos.includes("CHANGELOG.md")) {
  avisos.push(["CHANGELOG", "Não edite o CHANGELOG.md: a entrada é escrita na release, a partir do PR.", "CHANGELOG.md", mais["CHANGELOG.md"]?.[0]?.[0]]);
}

const soDocs = arquivos.every((a) => a.endsWith(".md"));
if (!COMANDO.test(body) && !soDocs) {
  avisos.push(["Como testou", "A descrição do PR não cita nenhum comando. Diga o que rodou (ex.: `npm run check`) e, se algo não rodou, escreva \"não testado: ...\"."]);
}

const temLink = FONTES.test(body) || Object.values(mais).some((ls) => ls.some(([, t]) => FONTES.test(t)));
if (!temLink) {
  for (const [arq, ls] of Object.entries(mais)) {
    if (!arq?.startsWith("skills/") || !arq.endsWith(".md")) continue;
    const antes = new Set(menos[arq].flatMap((t) => [...citacoes(t)]));
    for (const [n, t] of ls) {
      const novas = [...citacoes(t)].filter((c) => !antes.has(c));
      if (novas.length) {
        avisos.push(["Fonte oficial", `Citação normativa nova (${novas.join(", ")}) sem link da fonte oficial no PR. Ponha na descrição o link do Planalto, do DOU ou do gov.br/anpd.`, arq, n]);
      }
    }
  }
}

const codigo = arquivos.filter((a) => CODIGO.test(a) && !TESTE.test(a));
if (codigo.length && !arquivos.some((a) => TESTE.test(a))) {
  avisos.push(["Teste", `Código alterado sem teste junto: ${codigo.slice(0, 3).join(", ")}. Para bug, um teste que falha no main e passa com a correção.`]);
}

for (const [regra, msg, arq, n] of avisos) {
  const params = [arq && `file=${arq}`, arq && n && `line=${n}`, `title=${regra}`].filter(Boolean).join(",");
  console.log(`::warning ${params}::${msg}`);
}

const resumo = avisos.length
  ? ["### Conferência das regras do CONTRIBUTING", "", "Não reprova o PR: é um lembrete do que o mantenedor vai olhar.", "",
     "| Regra | O que falta |", "|---|---|", ...avisos.map(([r, m, a, n]) => `| ${r} | ${m}${a ? ` (\`${a}${n ? `:${n}` : ""}\`)` : ""} |`)].join("\n")
  : "### Conferência das regras do CONTRIBUTING\n\nTudo certo. ✅";
if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY, resumo + "\n");
// Para o comentário no PR (comunidade.yml): o resumo e quantos avisos houve.
if (process.env.PR_RULES_OUT) writeFileSync(process.env.PR_RULES_OUT, JSON.stringify({ avisos: avisos.length, resumo }));
console.log(resumo);
