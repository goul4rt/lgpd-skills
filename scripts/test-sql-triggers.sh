#!/usr/bin/env bash
# Executa os triggers append-only do ledger de consentimento e da trilha de
# auditoria contra bancos reais (PostgreSQL 16 e MySQL 8, em containers) e
# confere que INSERT passa e que UPDATE, DELETE e (no PostgreSQL) TRUNCATE
# são recusados.
#
# Uso: scripts/test-sql-triggers.sh   (precisa de Docker)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CONSENT_ASSETS="$ROOT/skills/lgpd-consent-schema/assets"
AUDIT_ASSETS="$ROOT/skills/lgpd-audit-logging/assets"
PG="lgpd-skills-pg-$$"
MY="lgpd-skills-mysql-$$"
fail=0

cleanup() { docker rm -f "$PG" "$MY" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker run -d --name "$PG" -e POSTGRES_PASSWORD=test postgres:16 >/dev/null
docker run -d --name "$MY" -e MYSQL_ROOT_PASSWORD=test -e MYSQL_DATABASE=ledger mysql:8 >/dev/null

wait_for() { # nome, comando...
  local name=$1; shift
  for _ in $(seq 1 90); do
    if "$@" >/dev/null 2>&1; then return 0; fi
    sleep 2
  done
  echo "✗ $name não ficou pronto"; docker logs "$name" | tail -20; exit 1
}
wait_for "$PG" docker exec "$PG" psql -U postgres -c "select 1"
wait_for "$MY" docker exec -e MYSQL_PWD=test "$MY" mysql -h127.0.0.1 -uroot ledger -e "select 1"

pg()     { docker exec -i "$PG" psql -U postgres -v ON_ERROR_STOP=1 -q "$@"; }
# Por TCP: na inicialização a imagem sobe um servidor temporário só por socket (--skip-networking),
# que responde ao select 1 e depois desliga.
mysql_() { docker exec -i -e MYSQL_PWD=test "$MY" mysql -h127.0.0.1 -uroot ledger "$@"; }

expect_ok() { # rótulo, status
  if [ "$2" -eq 0 ]; then echo "✓ $1"; else echo "✗ $1 (deveria passar)"; fail=1; fi
}
expect_refused() { # rótulo, status, saída
  if [ "$2" -ne 0 ] && grep -q "Append-only violation" <<<"$3"; then
    echo "✓ $1 recusado"
  else
    echo "✗ $1 deveria ser recusado pelo trigger"; echo "$3"; fail=1
  fi
}

assert_pg_append_only() { # tabela, arquivo sql
  local table=$1 sql=$2
  pg -c "CREATE TABLE \"$table\" (id serial PRIMARY KEY, purpose text NOT NULL)"
  pg < "$sql"
  pg < "$sql" # idempotente
  set +e
  pg -c "INSERT INTO \"$table\" (purpose) VALUES ('marketing')"; expect_ok "INSERT $table" $?
  out=$(pg -c "UPDATE \"$table\" SET purpose = 'x'" 2>&1); expect_refused "UPDATE $table" $? "$out"
  out=$(pg -c "DELETE FROM \"$table\"" 2>&1);             expect_refused "DELETE $table" $? "$out"
  out=$(pg -c "TRUNCATE \"$table\"" 2>&1);                expect_refused "TRUNCATE $table" $? "$out"
  set -e
}

assert_mysql_append_only() { # tabela, arquivo sql
  local table=$1 sql=$2
  mysql_ -e "CREATE TABLE \`$table\` (id INT AUTO_INCREMENT PRIMARY KEY, purpose VARCHAR(64) NOT NULL)"
  mysql_ < "$sql"
  mysql_ < "$sql" # idempotente
  set +e
  mysql_ -e "INSERT INTO \`$table\` (purpose) VALUES ('marketing')"; expect_ok "INSERT $table" $?
  out=$(mysql_ -e "UPDATE \`$table\` SET purpose = 'x'" 2>&1); expect_refused "UPDATE $table" $? "$out"
  out=$(mysql_ -e "DELETE FROM \`$table\`" 2>&1);              expect_refused "DELETE $table" $? "$out"
  set -e
}

echo "— PostgreSQL 16"
assert_pg_append_only "ConsentEvent" "$CONSENT_ASSETS/consent-append-only.sql"
assert_pg_append_only "AuditLogEntry" "$AUDIT_ASSETS/audit-log-append-only.sql"

echo "— MySQL 8"
assert_mysql_append_only "ConsentEvent" "$CONSENT_ASSETS/consent-append-only.mysql.sql"
assert_mysql_append_only "AuditLogEntry" "$AUDIT_ASSETS/audit-log-append-only.mysql.sql"

exit $fail
