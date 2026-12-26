import { useEffect, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import toast from 'react-hot-toast';
import clsx from 'clsx';
import { companyProfileApi } from '@/services/companyProfile';
import type { CompanyProfile, CompanyProfileInput } from '@/types';

// Same limits as the backend, docs/quotation.md 3.2 and 4.1.
const MAX_LENGTH = {
  name: 100,
  address: 300,
  phone: 50,
  email: 100,
  sst_no: 50,
  default_terms: 1000,
} as const;
const TAX_RATE_MAX = 100;
// Up to two decimals; "-0" passes here and counts as 0 (section 11 item 11).
const DECIMAL_PATTERN = /^-?(\d+(\.\d{0,2})?|\.\d{1,2})$/;

type FieldName = keyof CompanyProfile;
type FieldErrors = Partial<Record<FieldName, string>>;

function validate(form: CompanyProfile): FieldErrors {
  const errors: FieldErrors = {};
  if (!form.name.trim()) errors.name = 'company.errors.required';
  const rate = form.default_tax_rate.trim();
  if (rate) {
    if (!DECIMAL_PATTERN.test(rate)) errors.default_tax_rate = 'company.errors.number';
    else {
      const value = Number(rate);
      if (value < 0 || value > TAX_RATE_MAX) errors.default_tax_rate = 'company.errors.taxRate';
    }
  }
  return errors;
}

// Text is trimmed by the backend too; a blank tax rate is not sent, so it is 0.
function toInput(form: CompanyProfile): CompanyProfileInput {
  const rate = form.default_tax_rate.trim();
  return {
    name: form.name.trim(),
    address: form.address.trim(),
    phone: form.phone.trim(),
    email: form.email.trim(),
    sst_no: form.sst_no.trim(),
    default_terms: form.default_terms.trim(),
    ...(rate ? { default_tax_rate: rate } : {}),
  };
}

export default function CompanyPage() {
  const { t } = useTranslation('settings');
  const [form, setForm] = useState<CompanyProfile | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    companyProfileApi
      .get()
      .then((res) => {
        if (!cancelled) setForm(res.data.data);
      })
      .catch(() => {
        if (!cancelled) setLoadFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const edit = (field: FieldName) => (value: string) => {
    setForm((prev) => (prev ? { ...prev, [field]: value } : prev));
    setErrors((prev) => ({ ...prev, [field]: undefined }));
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!form || saving) return;
    const found = validate(form);
    setErrors(found);
    if (Object.keys(found).length > 0) return;

    setSaving(true);
    try {
      const res = await companyProfileApi.replace(toInput(form));
      setForm(res.data.data);
      toast.success(t('company.saved'));
    } catch {
      // The backend's own message is English; the form keeps what was typed.
      toast.error(t('company.saveFailed'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div>
      {loadFailed ? (
        <div className="card">
          <h2 className="text-lg font-semibold text-text-primary mb-2">{t('company.title')}</h2>
          <p role="alert" className="text-sm text-red-600">
            {t('company.loadFailed')}
          </p>
        </div>
      ) : !form ? (
        <div className="animate-pulse h-32 bg-dark-card rounded-xl" />
      ) : (
        <form onSubmit={handleSubmit} noValidate>
          <fieldset disabled={saving} className="min-w-0">
            <div className="card mb-4">
              <h2 className="text-lg font-semibold text-text-primary">{t('company.title')}</h2>
              <p className="mt-1 mb-4 text-sm text-text-secondary">{t('company.note')}</p>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <Field
                  id="company-name"
                  label={t('company.name')}
                  required
                  value={form.name}
                  onChange={edit('name')}
                  maxLength={MAX_LENGTH.name}
                  error={errors.name && t(errors.name)}
                />
                <Field
                  id="company-sst-no"
                  label={t('company.sstNo')}
                  value={form.sst_no}
                  onChange={edit('sst_no')}
                  maxLength={MAX_LENGTH.sst_no}
                />
                <Field
                  id="company-address"
                  label={t('company.address')}
                  value={form.address}
                  onChange={edit('address')}
                  maxLength={MAX_LENGTH.address}
                  wide
                />
                <Field
                  id="company-phone"
                  label={t('company.phone')}
                  type="tel"
                  value={form.phone}
                  onChange={edit('phone')}
                  maxLength={MAX_LENGTH.phone}
                />
                <Field
                  id="company-email"
                  label={t('company.email')}
                  type="email"
                  value={form.email}
                  onChange={edit('email')}
                  maxLength={MAX_LENGTH.email}
                />
                <Field
                  id="company-tax-rate"
                  label={t('company.taxRate')}
                  inputMode="decimal"
                  value={form.default_tax_rate}
                  onChange={edit('default_tax_rate')}
                  error={errors.default_tax_rate && t(errors.default_tax_rate)}
                  alignRight
                />
                <div className="hidden md:block" />
                <Field
                  id="company-terms"
                  label={t('company.terms')}
                  value={form.default_terms}
                  onChange={edit('default_terms')}
                  maxLength={MAX_LENGTH.default_terms}
                  multiline
                  wide
                />
              </div>
            </div>
            <div className="flex justify-end">
              <button
                type="submit"
                className="btn-primary min-w-[120px] inline-flex items-center justify-center gap-2 max-md:w-full"
              >
                {saving && (
                  <span className="w-4 h-4 rounded-full border-2 border-white/40 border-t-white animate-spin motion-reduce:animate-none" />
                )}
                {t('company.save')}
              </button>
            </div>
          </fieldset>
        </form>
      )}
    </div>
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
  type?: 'text' | 'tel' | 'email';
  inputMode?: 'decimal';
  multiline?: boolean;
  wide?: boolean;
  alignRight?: boolean;
}

function Field({
  id,
  label,
  value,
  onChange,
  maxLength,
  error,
  required,
  type = 'text',
  inputMode,
  multiline,
  wide,
  alignRight,
}: FieldProps) {
  const errorId = error ? `${id}-error` : undefined;
  const className = clsx('input disabled:opacity-60', alignRight && 'text-right', error && 'border-red-500');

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
          type={type}
          inputMode={inputMode}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          maxLength={maxLength}
          required={required}
          aria-invalid={error ? true : undefined}
          aria-describedby={errorId}
          className={className}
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
