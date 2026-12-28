import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  isValidCnpj,
  isValidCpf,
  maskCnpj,
  maskCpf,
  maskEmail,
  maskPhone,
  redactPii,
} from "../skills/lgpd-audit-logging/assets/redact-pii.ts";

describe("redact-pii — mascaramento de CPF, CNPJ, e-mail e telefone", () => {
  it("mascara CPF com e sem pontuação", () => {
    assert.equal(maskCpf("123.456.789-09"), "***.***.***-**");
    assert.equal(maskCpf("12345678909"), "***********");
    assert.equal(isValidCpf("123.456.789-09"), true);
  });

  it("mascara e-mail preservando o primeiro caractere e o domínio", () => {
    assert.equal(maskEmail("maria.silva@example.com"), "m**********@example.com");
    assert.equal(maskEmail("a@example.com"), "*@example.com");
    assert.equal(maskEmail("nao-e-email"), "nao-e-email");
  });

  it("mascara telefone brasileiro com e sem DDD/+55", () => {
    assert.equal(maskPhone("+55 11 98765-4321"), "+** ** *****-****");
    assert.equal(maskPhone("+5511987654321"), "+*************");
    assert.equal(maskPhone("+55 (11) 98765-4321"), "+** (**) *****-****");
    assert.equal(maskPhone("(11) 98765-4321"), "(**) *****-****");
    assert.equal(maskPhone("11987654321"), "***********");
    assert.equal(maskPhone("98765-4321"), "*****-****");
    assert.equal(maskPhone("3333-4444"), "****-****");
    assert.equal(maskPhone("1133334444"), "**********");
  });

  it("mascara CNPJ numérico e o formato alfanumérico da IN RFB nº 2.229/2024", () => {
    // Exemplo oficial do Anexo XV (retificado em 25/10/2024): 12.ABC.345/01DE-35
    assert.equal(isValidCnpj("12.ABC.345/01DE-35"), true);
    assert.equal(isValidCnpj("12ABC34501DE35"), true);
    assert.equal(maskCnpj("12.ABC.345/01DE-35"), "**.***.***/****-**");
    assert.equal(maskCnpj("12abc34501de35"), "**************");

    assert.equal(isValidCnpj("11.222.333/0001-81"), true);
    assert.equal(maskCnpj("11.222.333/0001-81"), "**.***.***/****-**");
    assert.equal(maskCnpj("11222333000181"), "**************");
  });

  it("redactPii acha PII no texto livre de um log", () => {
    const line =
      'login ok cpf=123.456.789-09 email=maria.silva@example.com phone=+55 11 98765-4321 cnpj=12.ABC.345/01DE-35';
    assert.equal(
      redactPii(line),
      "login ok cpf=***.***.***-** email=m**********@example.com phone=+** ** *****-**** cnpj=**.***.***/****-**",
    );
  });

  it("redactPii mascara CPF e CNPJ sem pontuação quando o DV confere", () => {
    assert.equal(redactPii("titular 12345678909 autenticado"), "titular *********** autenticado");
    assert.equal(redactPii("empresa 12ABC34501DE35"), "empresa **************");
    assert.equal(redactPii("empresa 11222333000181"), "empresa **************");
  });

  it("não mascara número de pedido com 11 dígitos nem CPF com DV inválido", () => {
    // Escolha: 11 dígitos seguidos sem pontuação só são mascarados se o DV de
    // CPF for válido. Pedido 20241234567 não passa no DV; 12345678900 também não.
    // Celular sem +55/hífen fica de fora da varredura livre pelo mesmo motivo:
    // 11987654321 tem o mesmo formato de um pedido e de um CPF sem pontuação.
    assert.equal(isValidCpf("20241234567"), false);
    assert.equal(redactPii("pedido 20241234567 confirmado"), "pedido 20241234567 confirmado");
    assert.equal(redactPii("cpf 12345678900"), "cpf 12345678900");
    assert.equal(redactPii("contato 11987654321"), "contato 11987654321");
  });

  it("não mascara data ISO, UUID nem CNPJ alfanumérico com DV inválido", () => {
    assert.equal(redactPii("em 2024-10-16"), "em 2024-10-16");
    assert.equal(
      redactPii("id 550e8400-e29b-41d4-a716-446655440000"),
      "id 550e8400-e29b-41d4-a716-446655440000",
    );
    assert.equal(isValidCnpj("12.ABC.345/01DE-00"), false);
    assert.equal(redactPii("codigo 12ABC34501DE00"), "codigo 12ABC34501DE00");
  });

  it("mascara telefone formatado dentro de texto livre, inclusive sem DDD", () => {
    assert.equal(redactPii("ligar (11) 3333-4444"), "ligar (**) ****-****");
    assert.equal(redactPii("ramal 98765-4321"), "ramal *****-****");
    assert.equal(redactPii("whatsapp +5511987654321"), "whatsapp +*************");
  });
});
