#!/usr/bin/env bash
# Executa os triggers append-only do ledger de consentimento contra bancos reais
# (PostgreSQL 16 e MySQL 8, em containers) e confere que INSERT passa e que
# UPDATE, DELETE e (no PostgreSQL) TRUNCATE são recusados.
#
# Uso: scripts/test-sql-triggers.sh   (precisa de Docker)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ASSETS="$ROOT/skills/lgpd-consent-schema/assets"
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

echo "— PostgreSQL 16"
pg -c 'CREATE TABLE "ConsentEvent" (id serial PRIMARY KEY, purpose text NOT NULL)'
pg < "$ASSETS/consent-append-only.sql"
pg < "$ASSETS/consent-append-only.sql" # idempotente
set +e
pg -c "INSERT INTO \"ConsentEvent\" (purpose) VALUES ('marketing')"; expect_ok "INSERT" $?
out=$(pg -c "UPDATE \"ConsentEvent\" SET purpose = 'x'" 2>&1); expect_refused "UPDATE" $? "$out"
out=$(pg -c 'DELETE FROM "ConsentEvent"' 2>&1);             expect_refused "DELETE" $? "$out"
out=$(pg -c 'TRUNCATE "ConsentEvent"' 2>&1);                expect_refused "TRUNCATE" $? "$out"
set -e

echo "— MySQL 8"
mysql_ -e 'CREATE TABLE `ConsentEvent` (id INT AUTO_INCREMENT PRIMARY KEY, purpose VARCHAR(64) NOT NULL)'
mysql_ < "$ASSETS/consent-append-only.mysql.sql"
mysql_ < "$ASSETS/consent-append-only.mysql.sql" # idempotente
set +e
mysql_ -e "INSERT INTO \`ConsentEvent\` (purpose) VALUES ('marketing')"; expect_ok "INSERT" $?
out=$(mysql_ -e "UPDATE \`ConsentEvent\` SET purpose = 'x'" 2>&1); expect_refused "UPDATE" $? "$out"
out=$(mysql_ -e 'DELETE FROM `ConsentEvent`' 2>&1);              expect_refused "DELETE" $? "$out"
set -e

exit $fail

