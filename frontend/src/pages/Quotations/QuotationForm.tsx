import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import toast from 'react-hot-toast';
import clsx from 'clsx';
import { quotationApiCode, quotationApiStatus, quotationsApi, saveBlob } from '@/services/quotations';
import { formatAmount, formatMYRFull } from '@/utils/currency';
import { useIsMobile } from '@/hooks/useBreakpoint';
import { usePermission } from '@/hooks/usePermission';
import type { Quotation, QuotationFieldsInput, QuotationPrefill } from '@/types';
import { dealSubtitle } from './index';
import LineItems, { type LineField } from './LineItems';
import IssueDialog from './IssueDialog';
import {
  ITEMS_MAX,
  MAX_LENGTH,
  calculate,
  centsToString,
  oneLine,
  parseCents,
  toNumberString,
  validate,
  type FormErrors,
  type LineForm,
  type QuotationFormValues,
} from './calc';

export type FormSource = { kind: 'new'; prefill: QuotationPrefill } | { kind: 'draft'; quotation: Quotation };

interface QuotationFormProps {
  source: FormSource;
  returnTo: string | null;
  // The first save made a draft; the page replaces its URL with the draft's.
  onCreated: (quotation: Quotation) => void;
  // Issued, or found issued on reloading: the page turns read-only.
  onIssued: (quotation: Quotation) => void;
}

type Banner = 'save_failed' | 'changed' | null;

let nextLineKey = 1;
const newLine = (fields: Omit<LineForm, 'key'>): LineForm => ({ key: nextLineKey++, ...fields });

function valuesFrom(src: QuotationPrefill | Quotation): QuotationFormValues {
  return {
    customer_name: src.customer_name,
    customer_company: src.customer_company,
    customer_address: src.customer_address,
    items: src.items.map((item) =>
      newLine({
        description: item.description,
        quantity: item.quantity,
        unit: item.unit,
        unit_price: item.unit_price,
      })
    ),
    discount: src.discount,
    tax_rate: src.tax_rate,
    validity_days: String(src.validity_days),
    terms: src.terms,
  };
}

// What counts for "unsaved changes": the values without the lines' keys.
function snapshot(values: QuotationFormValues): string {
  return JSON.stringify({
    ...values,
    items: values.items.map((line) => [line.description, line.quantity, line.unit, line.unit_price]),
  });
}

// Text the way the backend stores it, numbers as two-decimal strings.
function toInput(values: QuotationFormValues): QuotationFieldsInput {
  return {
    customer_name: values.customer_name.trim(),
    customer_company: values.customer_company.trim(),
    customer_address: oneLine(values.customer_address),
    items: values.items.map((line) => ({
      description: oneLine(line.description),
      quantity: toNumberString(line.quantity),
      unit: line.unit.trim(),
      unit_price: toNumberString(line.unit_price),
    })),
    discount: toNumberString(values.discount),
    tax_rate: toNumberString(values.tax_rate),
    validity_days: Number(values.validity_days.trim()),
    terms: values.terms.trim(),
  };
}

// "—" when it cannot be worked out (README: an error leaves the totals blank).
const money = (cents: bigint | null) => (cents === null ? '—' : formatMYRFull(centsToString(cents)));
const amount = (cents: bigint | null) => (cents === null ? '—' : formatAmount(centsToString(cents)));

// /quotations/new?deal= and a draft's /quotations/<id> (docs/quotation.md
// section 6; boards edit-*, issue-*). Totals follow the typing; after a save
// everything shown is what the backend returned.
export default function QuotationForm({ source, returnTo, onCreated, onIssued }: QuotationFormProps) {
  const { t } = useTranslation('quotations');
  const navigate = useNavigate();
  const mobile = useIsMobile();
  const { isAdmin } = usePermission();

  const initialSaved = source.kind === 'draft' ? source.quotation : null;
  const [values, setValues] = useState<QuotationFormValues>(() =>
    valuesFrom(source.kind === 'draft' ? source.quotation : source.prefill)
  );
  const [baseline, setBaseline] = useState(() => snapshot(values));
  const [saved, setSaved] = useState<Quotation | null>(initialSaved);
  const [errors, setErrors] = useState<FormErrors>({});
  const [banner, setBanner] = useState<Banner>(null);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [dialog, setDialog] = useState<'confirm' | 'no_company' | null>(null);
  const [issueFailed, setIssueFailed] = useState(false);
  const [updateAmount, setUpdateAmount] = useState(true);

  const deal = saved?.deal ?? (source.kind === 'new' ? source.prefill.deal : source.quotation.deal);
  const listUrl = `/quotations?deal=${encodeURIComponent(deal.id)}`;
  const dirty = snapshot(values) !== baseline;
  const totals = calculate(values);

  // Closing or reloading the tab with unsaved changes: the browser asks.
  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [dirty]);

  const applySaved = (q: Quotation) => {
    const next = valuesFrom(q);
    setValues(next);
    setBaseline(snapshot(next));
    setSaved(q);
    setErrors({});
  };

  // One request at a time; every writing button is off meanwhile.
  const run = async (task: () => Promise<void>) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    try {
      await task();
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  };

  // Checks first and sends nothing on an error; the form keeps what was typed
  // when the save fails.
  const saveNow = async (): Promise<Quotation | null> => {
    const found = validate(values);
    setErrors(found);
    if (Object.keys(found).length > 0) return null;
    setBanner(null);
    try {
      const body = toInput(values);
      const q = saved
        ? await quotationsApi.update(saved.id, body, saved.version)
        : await quotationsApi.create(deal.id, body);
      applySaved(q);
      if (!saved) onCreated(q);
      return q;
    } catch (err) {
      setBanner(quotationApiStatus(err) === 409 ? 'changed' : 'save_failed');
      return null;
    }
  };

  const handleSave = () =>
    run(async () => {
      await saveNow();
    });

  // Unsaved changes are saved first; the PDF only after that worked.
  const handlePreview = () =>
    run(async () => {
      let id = saved?.id;
      if (!saved || dirty) {
        const q = await saveNow();
        if (!q) return;
        id = q.id;
      }
      if (id === undefined) return;
      try {
        saveBlob(await quotationsApi.downloadPdf(id), 'quotation-draft.pdf');
      } catch {
        toast.error(t('errors.download_failed'));
      }
    });

  const handleIssueClick = () =>
    run(async () => {
      if (!saved || dirty) {
        const q = await saveNow();
        if (!q) return;
      }
      setIssueFailed(false);
      setUpdateAmount(true);
      setDialog('confirm');
    });

  const dealClosed = deal.status === 'won' || deal.status === 'lost';

  const confirmIssue = () =>
    run(async () => {
      if (!saved) return;
      setIssueFailed(false);
      try {
        const q = await quotationsApi.issue(saved.id, saved.version, !dealClosed && updateAmount);
        setDialog(null);
        toast.success(
          q.deal_amount_updated === false ? t('issue.done_deal_closed') : t('issue.done', { number: q.number ?? '' })
        );
        onIssued(q);
      } catch (err) {
        if (quotationApiStatus(err) === 409) {
          setDialog(null);
          setBanner('changed');
        } else if (quotationApiCode(err) === 'COMPANY_PROFILE_MISSING') {
          setDialog('no_company');
        } else {
          setIssueFailed(true);
        }
      }
    });

  const handleDelete = () => {
    if (!saved || busyRef.current || !window.confirm(t('form.delete_confirm'))) return;
    void run(async () => {
      try {
        await quotationsApi.remove(saved.id);
        navigate(listUrl, { replace: true, state: { returnTo } });
      } catch {
        toast.error(t('errors.delete_failed'));
      }
    });
  };

  // Only here are the unsaved changes dropped (409).
  const handleReload = () =>
    run(async () => {
      if (!saved) return;
      try {
        const q = await quotationsApi.get(saved.id);
        setBanner(null);
        if (q.status === 'issued') onIssued(q);
        else applySaved(q);
      } catch {
        toast.error(t('errors.open_failed'));
      }
    });

  const goBack = () => {
    if (dirty && !window.confirm(t('form.leave_confirm'))) return;
    navigate(listUrl, { state: { returnTo } });
  };

  const edit = (field: Exclude<keyof QuotationFormValues, 'items'>) => (value: string) => {
    setValues((prev) => ({ ...prev, [field]: value }));
    setErrors((prev) => {
      const next = { ...prev, [field]: '' };
      if (field === 'discount' || field === 'tax_rate') next.subtotal = '';
      return next;
    });
  };

  const editLine = (key: number, field: LineField, value: string) => {
    setValues((prev) => ({
      ...prev,
      items: prev.items.map((line) => (line.key === key ? { ...line, [field]: value } : line)),
    }));
    setErrors((prev) => {
      const next = { ...prev, [`item.${key}.${field}`]: '' };
      if (field === 'quantity' || field === 'unit_price') {
        next.subtotal = '';
        if (prev.discount === 'errors.discount_too_big') next.discount = '';
      }
      return next;
    });
  };

  const addLine = () =>
    setValues((prev) =>
      prev.items.length >= ITEMS_MAX
        ? prev
        : { ...prev, items: [...prev.items, newLine({ description: '', quantity: '', unit: '', unit_price: '' })] }
    );

  const removeLine = (key: number) => {
    setValues((prev) => (prev.items.length <= 1 ? prev : { ...prev, items: prev.items.filter((l) => l.key !== key) }));
    setErrors((prev) => ({ ...prev, subtotal: '', ...(prev.discount === 'errors.discount_too_big' ? { discount: '' } : {}) }));
  };

  const err = (field: string) => (errors[field] ? t(errors[field]) : undefined);

  const bannerBox = banner && (
    <div
      role="alert"
      className="mb-3 px-3 py-2.5 rounded-lg border border-red-500/30 bg-red-500/10 text-sm text-red-700 flex items-start justify-between gap-3"
    >
      <span>{t(banner === 'changed' ? 'errors.changed' : 'errors.save_failed')}</span>
      {banner === 'changed' && (
        <button
          type="button"
          onClick={handleReload}
          disabled={busy}
          className="font-semibold text-primary hover:underline whitespace-nowrap disabled:opacity-50 max-md:min-h-[44px] max-md:-my-2.5"
        >
          {t('form.reload')}
        </button>
      )}
    </div>
  );

  const spinner = busy && (
    <span className="w-4 h-4 rounded-full border-2 border-current border-t-transparent animate-spin motion-reduce:animate-none" />
  );
  const actionClass = clsx('inline-flex items-center justify-center gap-2', mobile && 'flex-1 min-h-[44px] px-2');
  const actions = (
    <>
      <button type="button" onClick={handlePreview} disabled={busy} className={clsx('btn-secondary', actionClass)}>
        {t('form.preview_pdf')}
      </button>
      <button
        type="button"
        onClick={handleSave}
        disabled={busy}
        aria-busy={busy || undefined}
        className={clsx('btn-secondary', actionClass)}
      >
        {spinner}
        {t('form.save')}
      </button>
      <button type="button" onClick={handleIssueClick} disabled={busy} className={clsx('btn-primary', actionClass)}>
        {t('form.issue')}
      </button>
    </>
  );
  const deleteButton = saved && (
    <button
      type="button"
      onClick={handleDelete}
      disabled={busy}
      className={clsx('btn-secondary text-red-500', mobile && 'w-full min-h-[44px]')}
    >
      {t('form.delete')}
    </button>
  );

  const sums = (
    <div className="mt-2 md:ml-auto md:w-80 text-sm">
      <SumRow label={t('subtotal')} value={amount(totals.subtotal)} />
      {err('subtotal') && (
        <p role="alert" className="-mt-0.5 mb-1 text-right text-xs text-red-600">
          {err('subtotal')}
        </p>
      )}
      <SumInput
        id="quotation-discount"
        label={t('form.discount')}
        value={values.discount}
        onChange={edit('discount')}
        error={err('discount')}
        mobile={mobile}
      />
      <SumInput
        id="quotation-tax-rate"
        label={t('form.tax_rate')}
        value={values.tax_rate}
        onChange={edit('tax_rate')}
        error={err('tax_rate')}
        mobile={mobile}
      />
      <SumRow label={t('form.sst')} value={amount(totals.taxAmount)} />
      <div className="mt-1.5 pt-2.5 border-t border-dark-border flex items-center justify-between gap-2 text-base font-bold text-text-primary">
        <span>{t('total')}</span>
        <span className="tabular-nums">{totals.total === null ? 'RM —' : money(totals.total)}</span>
      </div>
    </div>
  );

  const lines = (
    <LineItems
      items={values.items}
      amounts={totals.lines}
      errors={errors}
      mobile={mobile}
      onChange={editLine}
      onAdd={addLine}
      onRemove={removeLine}
    />
  );

  const dealAmount = (() => {
    if (!saved || dealClosed) return null;
    const subtotal = parseCents(saved.subtotal);
    const discount = parseCents(saved.discount);
    if (subtotal === null || discount === null) return null;
    return { next: money(subtotal - discount), current: formatMYRFull(deal.amount) };
  })();

  return (
    <div className={mobile ? 'pb-44' : undefined}>
      <button
        type="button"
        onClick={goBack}
        className="mb-2 text-sm text-primary hover:underline max-md:min-h-[44px]"
      >
        {t('back')}
      </button>
      <div className="mb-4">
        <h1 className="text-2xl font-bold text-text-primary">{t('form.title')}</h1>
        <p className="text-sm text-text-secondary mt-0.5">{dealSubtitle(deal)}</p>
      </div>

      <form onSubmit={(e) => e.preventDefault()} noValidate>
        <fieldset disabled={busy} className="min-w-0">
          {/* Customer */}
          <section className="card mb-4">
            <h2 className="text-sm font-semibold text-text-primary mb-3">{t('customer')}</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <Field
                id="quotation-customer-name"
                label={t('form.customer_name')}
                required
                value={values.customer_name}
                onChange={edit('customer_name')}
                maxLength={MAX_LENGTH.customer_name}
                error={err('customer_name')}
                mobile={mobile}
              />
              <Field
                id="quotation-customer-company"
                label={t('form.customer_company')}
                value={values.customer_company}
                onChange={edit('customer_company')}
                maxLength={MAX_LENGTH.customer_company}
                mobile={mobile}
              />
              <Field
                id="quotation-customer-address"
                label={t('form.customer_address')}
                value={values.customer_address}
                onChange={edit('customer_address')}
                maxLength={MAX_LENGTH.customer_address}
                mobile={mobile}
                wide
              />
            </div>
          </section>

          {/* Items and totals: one card on desktop; on a phone each line is a
              card and the totals have their own. */}
          {mobile ? (
            <>
              <h2 className="text-sm font-semibold text-text-primary mb-2">{t('items')}</h2>
              {lines}
              <section className="card mt-2 mb-4">{sums}</section>
            </>
          ) : (
            <section className="card mb-4">
              <h2 className="text-sm font-semibold text-text-primary mb-3">{t('items')}</h2>
              {lines}
              {sums}
            </section>
          )}

          {/* Other */}
          <section className="card mb-4">
            <h2 className="text-sm font-semibold text-text-primary mb-3">{t('form.other')}</h2>
            <div className="space-y-3">
              <Field
                id="quotation-validity-days"
                label={t('form.validity_days')}
                inputMode="numeric"
                value={values.validity_days}
                onChange={edit('validity_days')}
                error={err('validity_days')}
                mobile={mobile}
                narrow
              />
              <Field
                id="quotation-terms"
                label={t('form.terms')}
                value={values.terms}
                onChange={edit('terms')}
                maxLength={MAX_LENGTH.terms}
                error={err('terms')}
                mobile={mobile}
                multiline
              />
            </div>
          </section>

          {mobile ? (
            <>
              {deleteButton}
              {/* Fixed above the bottom tab bar: the failure message, the total
                  and the three buttons. */}
              <div className="fixed inset-x-0 bottom-14 z-20 px-4 py-2.5 bg-dark-card border-t border-dark-border">
                {bannerBox}
                <div className="flex items-center justify-between gap-2 mb-2 font-bold text-text-primary">
                  <span>{t('total')}</span>
                  <span className="tabular-nums">{money(totals.total)}</span>
                </div>
                <div className="flex gap-2">{actions}</div>
              </div>
            </>
          ) : (
            <>
              {bannerBox}
              <div className="flex items-center justify-end gap-2">
                {deleteButton}
                <span className="flex-1" />
                {actions}
              </div>
            </>
          )}
        </fieldset>
      </form>

      {dialog && saved && (
        <IssueDialog
          mode={dialog}
          total={formatMYRFull(saved.total)}
          dealAmount={dealAmount}
          checked={updateAmount}
          onCheckedChange={setUpdateAmount}
          busy={busy}
          failed={issueFailed}
          isAdmin={isAdmin}
          onClose={() => setDialog(null)}
          onConfirm={confirmIssue}
          onGoToSettings={() => navigate('/settings/company')}
        />
      )}
    </div>
  );
}

function SumRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-2 py-1 text-text-secondary">
      <span>{label}</span>
      <span className="font-medium text-text-primary tabular-nums">{value}</span>
    </div>
  );
}

interface SumInputProps {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  error?: string;
  mobile: boolean;
}

function SumInput({ id, label, value, onChange, error, mobile }: SumInputProps) {
  return (
    <>
      <div className="flex items-center justify-between gap-2 py-1 text-text-secondary">
        <label htmlFor={id}>{label}</label>
        <input
            id={id}
            type="text"
            inputMode="decimal"
            value={value}
            onChange={(e) => onChange(e.target.value)}
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? `${id}-error` : undefined}
            className={clsx(
              'input w-[120px] text-right tabular-nums disabled:opacity-60',
              mobile && 'min-h-[44px]',
              error && 'border-red-500'
            )}
          />
      </div>
      {error && (
        <p id={`${id}-error`} role="alert" className="-mt-0.5 mb-1 text-right text-xs text-red-600">
          {error}
        </p>
      )}
    </>
  );
}

interface FieldProps {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  maxLength?: number;
  error?: string;
  required?: boolean;
  inputMode?: 'numeric';
  multiline?: boolean;
  wide?: boolean;
  narrow?: boolean;
  mobile: boolean;
}

function Field({
  id,
  label,
  value,
  onChange,
  maxLength,
  error,
  required,
  inputMode,
  multiline,
  wide,
  narrow,
  mobile,
}: FieldProps) {
  const errorId = error ? `${id}-error` : undefined;
  const className = clsx('input disabled:opacity-60', mobile && 'min-h-[44px]', error && 'border-red-500');

  return (
    <div className={clsx('min-w-0', wide && 'md:col-span-2')}>
      <label htmlFor={id} className="block mb-1 text-sm text-text-secondary">
        {label}
        {required && <span className="ml-1 text-red-400">*</span>}
      </label>
      {multiline ? (
        <textarea
          id={id}
          rows={4}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          maxLength={maxLength}
          aria-invalid={error ? true : undefined}
          aria-describedby={errorId}
          className={clsx(className, 'resize-y')}
        />
      ) : (
        <input
          id={id}
          type="text"
          inputMode={inputMode}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          maxLength={maxLength}
          required={required}
          aria-invalid={error ? true : undefined}
          aria-describedby={errorId}
          className={clsx(className, narrow && 'md:w-40')}
        />
      )}
      {error && (
        <p id={errorId} role="alert" className="mt-1 text-sm text-red-600">
          {error}
        </p>
      )}
    </div>
  );
}
