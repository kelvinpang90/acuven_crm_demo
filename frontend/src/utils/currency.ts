export function formatMYR(value: number): string {
  if (value >= 1_000_000) return `RM ${(value / 1_000_000).toFixed(1)}M`;
  if (value >= 1_000) return `RM ${(value / 1_000).toFixed(1)}K`;
  return `RM ${value.toLocaleString()}`;
}

const DECIMAL_STRING = /^(-?)(\d+)(?:\.(\d*))?$/;

// The full form for quotations, "36,870.00": two decimals and thousands
// separators, laid out from the decimal string itself so no amount passes
// through a float. Anything that is not such a string is shown as it came.
export function formatAmount(value: string): string {
  const match = DECIMAL_STRING.exec(value.trim());
  if (!match) return value;
  const [, sign, whole, fraction = ''] = match;
  const digits = whole.replace(/^0+(?=\d)/, '');
  const grouped = digits.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  const cents = fraction.padEnd(2, '0');
  return `${sign}${grouped}.${cents}`;
}

// "RM 38,880.00".
export function formatMYRFull(value: string): string {
  return `RM ${formatAmount(value)}`;
}

// True for "0", "0.00" and "-0.00".
export function isZeroAmount(value: string): boolean {
  const match = DECIMAL_STRING.exec(value.trim());
  if (!match) return false;
  return /^0+$/.test(match[2]) && /^0*$/.test(match[3] ?? '');
}

// A rate without the trailing zeros: "8.00" is "8", "6.50" is "6.5".
export function formatRate(value: string): string {
  const text = value.trim();
  if (!DECIMAL_STRING.test(text) || !text.includes('.')) return text;
  return text.replace(/0+$/, '').replace(/\.$/, '');
}
