import { useTranslation } from 'react-i18next';
import clsx from 'clsx';
import { formatAmount } from '@/utils/currency';
import { ITEMS_MAX, MAX_LENGTH, centsToString, type FormErrors, type LineForm } from './calc';

export type LineField = 'description' | 'quantity' | 'unit' | 'unit_price';

interface LineItemsProps {
  items: LineForm[];
  // Each line's amount in cents, null when it cannot be worked out.
  amounts: (bigint | null)[];
  errors: FormErrors;
  mobile: boolean;
  onChange: (key: number, field: LineField, value: string) => void;
  onAdd: () => void;
  onRemove: (key: number) => void;
}

// The lines of a draft: a table on desktop, one card per line on a phone.
// At least one line stays and at most 50 can be added (docs/quotation.md 4.1).
export default function LineItems({ items, amounts, errors, mobile, onChange, onAdd, onRemove }: LineItemsProps) {
  const { t } = useTranslation('quotations');
  const full = items.length >= ITEMS_MAX;
  const single = items.length <= 1;

  const amountText = (i: number) => {
    const cents = amounts[i];
    return cents === null || cents === undefined ? '—' : formatAmount(centsToString(cents));
  };

  const input = (line: LineForm, field: LineField, label: string, extra?: string) => {
    const id = `item-${line.key}-${field}`;
    const errorKey = errors[`item.${line.key}.${field}`];
    const numeric = field === 'quantity' || field === 'unit_price';
    return (
      <>
        <input
          id={id}
          type="text"
          inputMode={numeric ? 'decimal' : undefined}
          aria-label={mobile ? undefined : label}
          value={line[field]}
          onChange={(e) => onChange(line.key, field, e.target.value)}
          maxLength={field === 'description' ? MAX_LENGTH.description : field === 'unit' ? MAX_LENGTH.unit : undefined}
          aria-invalid={errorKey ? true : undefined}
          aria-describedby={errorKey ? `${id}-error` : undefined}
          className={clsx(
            'input disabled:opacity-60',
            numeric && 'text-right tabular-nums',
            mobile && 'min-h-[44px]',
            errorKey && 'border-red-500',
            extra
          )}
        />
        {errorKey && (
          <p id={`${id}-error`} role="alert" className="mt-1 text-xs text-red-600">
            {t(errorKey)}
          </p>
        )}
      </>
    );
  };

  const removeButton = (line: LineForm, n: number) => (
    <button
      type="button"
      onClick={() => onRemove(line.key)}
      disabled={single}
      aria-label={t('item.remove', { n })}
      className={clsx(
        'inline-flex items-center justify-center rounded-lg text-text-muted hover:text-red-500 disabled:opacity-40 disabled:hover:text-text-muted',
        mobile ? 'w-11 h-11 -mr-2' : 'w-7 h-9'
      )}
    >
      <span aria-hidden="true">✕</span>
    </button>
  );

  const addRow = (
    <div className="flex items-center gap-3 py-1">
      <button
        type="button"
        onClick={onAdd}
        disabled={full}
        aria-describedby={full ? 'items-full' : undefined}
        className={clsx(
          'text-sm font-medium text-primary hover:underline disabled:text-text-muted disabled:no-underline',
          mobile ? 'min-h-[44px]' : 'px-1 py-2'
        )}
      >
        {t('form.add_line')}
      </button>
      {full && (
        <span id="items-full" className="text-sm text-text-muted">
          {t('form.max_lines')}
        </span>
      )}
    </div>
  );

  if (mobile) {
    return (
      <div>
        {items.map((line, i) => (
          <div key={line.key} className="bg-dark-card border border-dark-border rounded-xl px-3.5 py-3 mb-2.5">
            <div className="flex items-center justify-between gap-2 mb-1">
              <label htmlFor={`item-${line.key}-description`} className="text-sm text-text-secondary">
                {t('item.description')}
              </label>
              {removeButton(line, i + 1)}
            </div>
            {input(line, 'description', t('item.description'))}
            <div className="mt-2 grid grid-cols-[1fr_0.8fr_1fr] gap-2">
              <div className="min-w-0">
                <label htmlFor={`item-${line.key}-quantity`} className="block mb-1 text-sm text-text-secondary">
                  {t('item.quantity')}
                </label>
                {input(line, 'quantity', t('item.quantity'))}
              </div>
              <div className="min-w-0">
                <label htmlFor={`item-${line.key}-unit`} className="block mb-1 text-sm text-text-secondary">
                  {t('item.unit')}
                </label>
                {input(line, 'unit', t('item.unit'))}
              </div>
              <div className="min-w-0">
                <label htmlFor={`item-${line.key}-unit_price`} className="block mb-1 text-sm text-text-secondary">
                  {t('item.unit_price')}
                </label>
                {input(line, 'unit_price', t('item.unit_price'))}
              </div>
            </div>
            <div className="mt-2 flex items-center justify-between gap-2 text-sm">
              <span className="text-text-muted">{t('item.amount')}</span>
              <span className="font-semibold text-text-primary tabular-nums">{amountText(i)}</span>
            </div>
          </div>
        ))}
        {addRow}
      </div>
    );
  }

  return (
    <div>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-xs text-text-secondary">
            <th className="p-1 text-left font-medium">{t('item.description')}</th>
            <th className="p-1 text-right font-medium">{t('item.quantity')}</th>
            <th className="p-1 text-left font-medium">{t('item.unit')}</th>
            <th className="p-1 text-right font-medium">{t('item.unit_price')}</th>
            <th className="p-1 text-right font-medium">{t('item.amount')}</th>
            <th className="p-1" />
          </tr>
        </thead>
        <tbody>
          {items.map((line, i) => (
            <tr key={line.key} className="align-top">
              <td className="px-1 py-1.5 w-[46%]">{input(line, 'description', t('item.description'))}</td>
              <td className="px-1 py-1.5">{input(line, 'quantity', t('item.quantity'))}</td>
              <td className="px-1 py-1.5 w-[72px]">{input(line, 'unit', t('item.unit'))}</td>
              <td className="px-1 py-1.5">{input(line, 'unit_price', t('item.unit_price'))}</td>
              <td className="px-1 py-1.5 text-right text-text-primary tabular-nums whitespace-nowrap leading-9">
                {amountText(i)}
              </td>
              <td className="px-1 py-1.5 w-7 text-center">{removeButton(line, i + 1)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {addRow}
    </div>
  );
}
