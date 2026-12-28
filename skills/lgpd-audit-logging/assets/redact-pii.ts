/**
 * Mascaramento de CPF, CNPJ, e-mail e telefone em logs.
 *
 * Funções puras para colar no logger da aplicação. O `redact` do pino cobre
 * caminhos de campo conhecidos; `redactPii` varre texto livre (mensagem,
 * serialização de erro, payload já convertido em string).
 *
 * CNPJ alfanumérico: IN RFB nº 2.229/2024, Art. 1º (IN RFB nº 2.119/2022,
 * Art. 2º, parágrafo único) e Anexo XV — 14 posições, DV numérico, módulo 11
 * com valor ASCII − 48.
 */

const CPF_FORMATTED = /\b\d{3}\.\d{3}\.\d{3}-\d{2}\b/g;
const CNPJ_FORMATTED = /\b[0-9A-Za-z]{2}\.[0-9A-Za-z]{3}\.[0-9A-Za-z]{3}\/[0-9A-Za-z]{4}-\d{2}\b/g;
const EMAIL = /\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b/gi;
const CNPJ_UNFORMATTED = /(?<![0-9A-Za-z])[0-9A-Za-z]{12}\d{2}(?![0-9A-Za-z])/g;
const CPF_UNFORMATTED = /(?<!\d)\d{11}(?!\d)/g;

/** Telefone com +55, DDD entre parênteses, hífen ou espaço. Sem pontuação, só com +55. */
const PHONE_PATTERNS: readonly RegExp[] = [
  /(?<!\d)(?:\+|00)55[\s.-]?(?:\(?\d{2}\)?[\s.-]?)(?:9?\d{4}|\d{4,5})[\s.-]?\d{4}(?!\d)/g,
  /(?<!\d)\(\d{2}\)\s?(?:9\d{4}|\d{4})-?\d{4}(?!\d)/g,
  /(?<!\d)\d{2}[\s.-](?:9\d{4}|\d{4})-\d{4}(?!\d)/g,
  /(?<!\d)(?:9\d{4}|\d{4})-\d{4}(?!\d)/g,
];

function maskKeepingPunctuation(value: string): string {
  return value.replace(/[0-9A-Za-z]/g, "*");
}

function cpfDigits(value: string): string | null {
  const digits = value.replace(/\D/g, "");
  return digits.length === 11 ? digits : null;
}

function cnpjBody(value: string): string | null {
  const cleaned = value.replace(/[.\-/]/g, "").toUpperCase();
  return /^[0-9A-Z]{12}\d{2}$/.test(cleaned) ? cleaned : null;
}

function isRepeatedChars(value: string): boolean {
  return value.length > 0 && [...value].every((ch) => ch === value[0]);
}

/** DV do CPF (módulo 11). Sequências com todos os dígitos iguais são inválidas. */
export function isValidCpf(value: string): boolean {
  const digits = cpfDigits(value);
  if (!digits || isRepeatedChars(digits)) return false;

  const nums = [...digits].map((d) => Number(d));
  const checkDigit = (length: number): number => {
    let sum = 0;
    for (let i = 0; i < length; i += 1) {
      sum += nums[i]! * (length + 1 - i);
    }
    const rest = (sum * 10) % 11;
    return rest === 10 ? 0 : rest;
  };

  return checkDigit(9) === nums[9] && checkDigit(10) === nums[10];
}

function cnpjCharValue(ch: string): number {
  return ch.toUpperCase().charCodeAt(0) - 48;
}

function cnpjCheckDigit(body: string): number {
  let weight = 2;
  let sum = 0;
  for (let i = body.length - 1; i >= 0; i -= 1) {
    sum += cnpjCharValue(body[i]!) * weight;
    weight = weight === 9 ? 2 : weight + 1;
  }
  const rest = sum % 11;
  return rest < 2 ? 0 : 11 - rest;
}

/**
 * DV do CNPJ numérico ou alfanumérico (Anexo XV da IN RFB nº 2.119/2022,
 * incluído pela IN RFB nº 2.229/2024). Aceita pontuação e letras minúsculas.
 */
export function isValidCnpj(value: string): boolean {
  const body = cnpjBody(value);
  if (!body) return false;
  if (/^\d{14}$/.test(body) && isRepeatedChars(body)) return false;

  const base = body.slice(0, 12);
  const dv1 = cnpjCheckDigit(base);
  const dv2 = cnpjCheckDigit(`${base}${dv1}`);
  return body.slice(12) === `${dv1}${dv2}`;
}

function nationalPhoneDigits(value: string): string | null {
  let digits = value.replace(/\D/g, "");
  if (digits.startsWith("55") && (digits.length === 12 || digits.length === 13)) {
    digits = digits.slice(2);
  }
  if (digits.length === 8 || digits.length === 9) return digits;
  if (digits.length === 10 || digits.length === 11) {
    const ddd = Number(digits.slice(0, 2));
    if (ddd >= 11 && ddd <= 99) return digits;
  }
  return null;
}

export function maskCpf(cpf: string): string {
  return cpfDigits(cpf) ? maskKeepingPunctuation(cpf) : cpf;
}

export function maskCnpj(cnpj: string): string {
  return cnpjBody(cnpj) ? maskKeepingPunctuation(cnpj) : cnpj;
}

export function maskEmail(email: string): string {
  const match = email.match(/^([A-Z0-9._%+-]+)@([A-Z0-9.-]+\.[A-Z]{2,})$/i);
  if (!match) return email;
  const local = match[1]!;
  const domain = match[2]!;
  if (local.length === 1) return `*@${domain}`;
  return `${local[0]}${"*".repeat(local.length - 1)}@${domain}`;
}

export function maskPhone(phone: string): string {
  return nationalPhoneDigits(phone) ? phone.replace(/\d/g, "*") : phone;
}

function replaceIf(text: string, pattern: RegExp, predicate: (match: string) => boolean, mask: (match: string) => string): string {
  return text.replace(pattern, (match) => (predicate(match) ? mask(match) : match));
}

/**
 * Localiza e mascara CPF, CNPJ, e-mail e telefone em texto livre.
 *
 * Escolha deliberada para 11 dígitos seguidos sem pontuação: só mascara quando
 * o DV de CPF é válido. Um celular sem DDD/+55/hífen colide com número de
 * pedido e com CPF; mascarar toda sequência de 11 dígitos apagaria pedidos.
 * Telefone sem formatação só entra na varredura quando vem com +55.
 */
export function redactPii(text: string): string {
  let out = text.replace(EMAIL, (match) => maskEmail(match));
  out = out.replace(CNPJ_FORMATTED, (match) => maskCnpj(match));
  out = out.replace(CPF_FORMATTED, (match) => maskCpf(match));

  for (const pattern of PHONE_PATTERNS) {
    out = out.replace(pattern, (match) => maskPhone(match));
  }

  out = replaceIf(out, CNPJ_UNFORMATTED, isValidCnpj, maskCnpj);
  out = replaceIf(out, CPF_UNFORMATTED, isValidCpf, maskCpf);
  return out;
}
