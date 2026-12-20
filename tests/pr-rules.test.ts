import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const SCRIPT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../scripts/pr-rules.mjs");

/** Repositório de rascunho com um commit base e um commit de PR; devolve os avisos do pr-rules. */
function conferir(arquivosPr: Record<string, string>, corpo: string, base: Record<string, string> = {}): string[] {
  const dir = mkdtempSync(path.join(tmpdir(), "pr-rules-"));
  const git = (...a: string[]) => execFileSync("git", a, { cwd: dir, encoding: "utf8" });
  const escrever = (arqs: Record<string, string>) => {
    for (const [rel, conteudo] of Object.entries(arqs)) {
      mkdirSync(path.dirname(path.join(dir, rel)), { recursive: true });
      writeFileSync(path.join(dir, rel), conteudo);
    }
  };
  git("init", "-q", "-b", "main");
  git("config", "user.email", "t@t");
  git("config", "user.name", "t");
  escrever({ "README.md": "x\n", ...base });
  git("add", "-A");
  git("commit", "-qm", "base");
  escrever(arquivosPr);
  git("add", "-A");
  git("commit", "-qm", "pr");
  const r = spawnSync("node", [SCRIPT], {
    cwd: dir,
    encoding: "utf8",
    env: { ...process.env, PR_BODY: corpo, BASE_SHA: "HEAD~1", HEAD_SHA: "HEAD", GITHUB_STEP_SUMMARY: "" },
  });
  assert.equal(r.status, 0, r.stderr);
  return r.stdout.split("\n").filter((l) => l.startsWith("::warning"));
}

describe("scripts/pr-rules.mjs (regras do CONTRIBUTING no PR)", () => {
  it("passa um PR que segue as regras", () => {
    const avisos = conferir(
      {
        "skills/lgpd-dsar/SKILL.md": "Prazo (Res. 2/2022, Art. 15).\n",
        "skills/lgpd-dsar/assets/dsar_sla.py": "x = 1\n",
        "skills/lgpd-dsar/assets/test_dsar_sla.py": "assert True\n",
      },
      "Rodei `npm run check`. Fonte: https://www.gov.br/anpd/pt-br/resolucao-2",
    );
    assert.deepEqual(avisos, []);
  });

  it("avisa CHANGELOG editado, descrição sem comandos e código sem teste", () => {
    const avisos = conferir({ "CHANGELOG.md": "- novo\n", "skills/a/assets/x.ts": "export {};\n" }, "corrige");
    assert.equal(avisos.length, 3);
    assert.match(avisos.join("\n"), /title=CHANGELOG/);
    assert.match(avisos.join("\n"), /title=Como testou/);
    assert.match(avisos.join("\n"), /title=Teste::.*skills\/a\/assets\/x\.ts/);
  });

  it("aponta a linha da citação normativa nova sem link oficial, mas não a citação que já existia", () => {
    const avisos = conferir(
      { "skills/a/SKILL.md": "intro\nSubstituto (Res. 18/2024, Art. 4º).\nLGPD Art. 8, texto novo.\n" },
      "`npm run check`",
      { "skills/a/SKILL.md": "intro\nSubstituto (Res. 18/2024, Art. 5º).\nLGPD Art. 8, texto antigo.\n" },
    );
    assert.equal(avisos.length, 1);
    assert.match(avisos[0] ?? "", /file=skills\/a\/SKILL\.md,line=2,title=Fonte oficial::.*Art\. 4º/);
  });
});
