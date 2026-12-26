// The form's own check and running totals (docs/quotation.md 4.1). Amounts are
// whole cents in BigInt, each step rounded to the cent, half up, as the
// backend does; what is shown after a save is the backend's answer.

export const ITEMS_MAX = 50;
export const MAX_LENGTH = {
  customer_name: 100,
  customer_company: 200,
  customer_address: 300,
  description: 300,
  unit: 20,
  terms: 1000,
} as const;
const QUANTITY_MAX = 99_999_999n; // 999,999.99
const UNIT_PRICE_MAX = 999_999_999n; // 9,999,999.99
const SUBTOTAL_MAX = 999_999_999_999n; // 9,999,999,999.99
const TAX_RATE_MAX = 10_000n; // 100.00
const VALIDITY_DAYS_MIN = 1;
const VALIDITY_DAYS_MAX = 365;

// Up to two decimals; "-0" passes and counts as 0 (section 11 item 11).
const DECIMAL_PATTERN = /^(-?)(\d*)(?:\.(\d{0,2}))?$/;

export interface LineForm {
  key: number;
  description: string;
  quantity: string;
  unit: string;
  unit_price: string;
}

export interface QuotationFormValues {
  customer_name: string;
  customer_company: string;
  customer_address: string;
  items: LineForm[];
  discount: string;
  tax_rate: string;
  validity_days: string;
  terms: string;
}

// Keys of the copy under errors.*; a line's fields are "item.<key>.<field>".
export type FormErrors = Record<string, string>;

// Cents for a number with up to two decimals, null for anything else.
export function parseCents(text: string): bigint | null {
  const value = text.trim();
  const match = DECIMAL_PATTERN.exec(value);
  if (!match || (!match[2] && !match[3])) return null;
  const [, sign, whole, fraction = ''] = match;
  const cents = BigInt(whole || '0') * 100n + BigInt(fraction.padEnd(2, '0') || '0');
  return sign && cents !== 0n ? -cents : cents;
}

// "7770.00"; the value given to the API and to formatAmount.
export function centsToString(cents: bigint): string {
  const sign = cents < 0n ? '-' : '';
  const abs = cents < 0n ? -cents : cents;
  return `${sign}${abs / 100n}.${(abs % 100n).toString().padStart(2, '0')}`;
}

// n / d rounded half up, for n >= 0 and d > 0.
function divideRounded(n: bigint, d: bigint): bigint {
  return (n * 2n + d) / (d * 2n);
}

function lineCents(line: LineForm): bigint | null {
  const quantity = parseCents(line.quantity);
  const price = parseCents(line.unit_price);
  if (quantity === null || price === null) return null;
  if (quantity <= 0n || quantity > QUANTITY_MAX || price < 0n || price > UNIT_PRICE_MAX) return null;
  return divideRounded(quantity * price, 100n);
}

// A blank discount or rate is 0, as when it is not sent.
function optionalCents(text: string): bigint | null {
  return text.trim() ? parseCents(text) : 0n;
}

export interface Totals {
  lines: (bigint | null)[];
  subtotal: bigint | null;
  taxAmount: bigint | null;
  total: bigint | null;
}

// The four steps of 4.1; null wherever a value it needs is missing or wrong.
export function calculate(values: QuotationFormValues): Totals {
  const lines = values.items.map(lineCents);
  let subtotal: bigint | null = 0n;
  for (const cents of lines) subtotal = subtotal === null || cents === null ? null : subtotal + cents;
  const empty: Totals = { lines, subtotal, taxAmount: null, total: null };
  if (subtotal === null || subtotal > SUBTOTAL_MAX) return empty;
  const discount = optionalCents(values.discount);
  const rate = optionalCents(values.tax_rate);
  if (discount === null || discount < 0n || discount > subtotal) return empty;
  if (rate === null || rate < 0n || rate > TAX_RATE_MAX) return empty;
  const taxable = subtotal - discount;
  const taxAmount = divideRounded(taxable * rate, 10_000n);
  return { lines, subtotal, taxAmount, total: taxable + taxAmount };
}

function checkNumber(
  errors: FormErrors,
  field: string,
  text: string,
  inRange: (cents: bigint) => boolean,
  rangeKey: string,
  required: boolean
) {
  if (!text.trim()) {
    if (required) errors[field] = 'errors.required';
    return;
  }
  const cents = parseCents(text);
  if (cents === null) errors[field] = 'errors.number';
  else if (!inRange(cents)) errors[field] = rangeKey;
}

// The rules of 4.1, one message per field; empty when the form can be sent.
export function validate(values: QuotationFormValues): FormErrors {
  const errors: FormErrors = {};
  if (!values.customer_name.trim()) errors.customer_name = 'errors.required';
  for (const line of values.items) {
    const prefix = `item.${line.key}`;
    if (!oneLine(line.description)) errors[`${prefix}.description`] = 'errors.required';
    checkNumber(errors, `${prefix}.quantity`, line.quantity, (c) => c > 0n && c <= QUANTITY_MAX, 'errors.quantity', true);
    checkNumber(errors, `${prefix}.unit_price`, line.unit_price, (c) => c >= 0n && c <= UNIT_PRICE_MAX, 'errors.unit_price', true);
  }
  // A negative discount is not a valid amount here; above the subtotal is
  // checked once the subtotal is known.
  checkNumber(errors, 'discount', values.discount, (c) => c >= 0n, 'errors.number', false);
  checkNumber(errors, 'tax_rate', values.tax_rate, (c) => c >= 0n && c <= TAX_RATE_MAX, 'errors.tax_rate', false);
  const days = values.validity_days.trim();
  if (!days) errors.validity_days = 'errors.required';
  else if (!/^\d+$/.test(days) || Number(days) < VALIDITY_DAYS_MIN || Number(days) > VALIDITY_DAYS_MAX) {
    errors.validity_days = 'errors.validity_days';
  }

  const { subtotal } = calculate(values);
  if (subtotal !== null) {
    if (subtotal > SUBTOTAL_MAX) errors.subtotal = 'errors.subtotal_max';
    else if (!errors.discount) {
      const discount = optionalCents(values.discount);
      if (discount !== null && discount > subtotal) errors.discount = 'errors.discount_too_big';
    }
  }
  return errors;
}

// Newlines and runs of blanks become one space, as the backend stores it.
export function oneLine(text: string): string {
  return text.replace(/\s+/g, ' ').trim();
}

// Numbers as two-decimal strings; only call after validate found nothing.
export function toNumberString(text: string): string {
  return centsToString(optionalCents(text) ?? 0n);
}
