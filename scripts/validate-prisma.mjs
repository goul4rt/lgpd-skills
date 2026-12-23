import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

const prismaHeader = (provider, url) => `datasource db {
  provider = "${provider}"
  url      = "${url}"
}

generator client {
  provider = "prisma-client-js"
}
`;

// `adapt` aplica as trocas que os SKILL.md documentam para cada banco. Os assets não são alterados.
const PROVIDERS = [
  {
    name: "postgresql",
    header: prismaHeader("postgresql", "postgresql://postgres:postgres@localhost:5432/lgpd_test"),
    adapt: (body) => body,
  },
  {
    name: "mysql",
    header: prismaHeader("mysql", "mysql://root:root@localhost:3306/lgpd_test"),
    adapt: (body) =>
      body.replaceAll("@db.Inet", "@db.VarChar(45)").replace(/^(\s*userAgent\s+String\?)/gm, "$1 @db.Text"),
  },
];

const SCHEMA_ASSETS = [
  "skills/lgpd-consent-schema/assets/consent-schema.prisma",
  "skills/lgpd-audit-logging/assets/audit-log.prisma",
  "skills/lgpd-retention-erasure/assets/retention.prisma",
];

const tempDir = mkdtempSync(path.join(tmpdir(), "lgpd-skills-prisma-"));

try {
  const prismaBin = path.join(
    ROOT,
    "node_modules",
    ".bin",
    process.platform === "win32" ? "prisma.cmd" : "prisma",
  );

  const validate = (fileName, content) => {
    const schemaPath = path.join(tempDir, fileName);
    writeFileSync(schemaPath, content, "utf8");
    execFileSync(prismaBin, ["validate", "--schema", schemaPath], {
      cwd: ROOT,
      stdio: "pipe",
      env: { ...process.env, PRISMA_HIDE_UPDATE_MESSAGE: "1" },
    });
  };

  for (const { name, header, adapt } of PROVIDERS) {
    const combinedParts = [header];

    for (const relPath of SCHEMA_ASSETS) {
      const body = adapt(readFileSync(path.join(ROOT, relPath), "utf8"));
      combinedParts.push(`// --- Source: ${relPath} ---\n${body}`);
      validate(`${name}-${path.basename(relPath)}`, `${header}\n${body}`);
      console.log(`✓ Prisma schema valid (${name}): ${relPath}`);
    }

    validate(`${name}-unified.prisma`, combinedParts.join("\n\n"));
    console.log(`✓ Unified Prisma schema valid (${name}, zero model/enum collisions)`);
  }

  // Also test extract-prisma-annotations.sh against an annotated schema
  const annotatedFixturePath = path.join(tempDir, "annotated.prisma");
  writeFileSync(
    annotatedFixturePath,
    `/// @lgpd:activity=a001
/// @lgpd:purpose="autenticacao"
/// @lgpd:legal_basis="art_7_v"
model User {
  id    String @id @default(cuid())
  email String @unique /// @lgpd:pii=direct
}
`,
    "utf8",
  );

  const extractorPath = path.join(
    ROOT,
    "skills/lgpd-data-mapping/assets/extract-prisma-annotations.sh",
  );
  const extracted = execFileSync("bash", [extractorPath, annotatedFixturePath], {
    cwd: ROOT,
    encoding: "utf8",
  });

  if (!extracted.includes("## Model: User") || !extracted.includes("@lgpd:activity=a001")) {
    throw new Error("extract-prisma-annotations.sh failed to extract expected model annotations.");
  }
  console.log("✓ extract-prisma-annotations.sh verified");
} finally {
  rmSync(tempDir, { recursive: true, force: true });
}
