import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import axios from 'axios';
import clsx from 'clsx';
import { useAuthStore } from '@/store/authStore';
import { useIsMobile } from '@/hooks/useBreakpoint';
import type { ApiError } from '@/types';

// Same limits as the backend, docs/change-password.md 3.2: at least 8 code
// points, at most 72 UTF-8 bytes (bcrypt reads no further).
const MIN_CHARS = 8;
const MAX_BYTES = 72;

type FieldName = 'current' | 'next' | 'confirm';
type FieldError = { key: string; remaining?: number };
type FieldErrors = Partial<Record<FieldName, FieldError>>;
type Notice = { tone: 'good' | 'bad' | 'warn'; key: string };
type Failure = { fields?: FieldErrors; notice?: Notice };

const NOTICE_TONES = {
  good: 'bg-green-500/10 border-green-500/30 text-green-700',
  bad: 'bg-red-500/10 border-red-500/30 text-red-700',
  warn: 'bg-amber-500/10 border-amber-500/40 text-amber-800',
};

const UNSURE: Failure = { notice: { tone: 'warn', key: 'errors.unsure' } };

function validate(current: string, next: string, confirm: string): FieldErrors {
  const errors: FieldErrors = {};
  if (!current) errors.current = { key: 'errors.required' };
  if (!next) errors.next = { key: 'errors.required' };
  else if ([...next].length < MIN_CHARS) errors.next = { key: 'errors.PASSWORD_TOO_SHORT' };
  else if (new TextEncoder().encode(next).length > MAX_BYTES) errors.next = { key: 'errors.PASSWORD_TOO_LONG' };
  else if (next === current) errors.next = { key: 'errors.PASSWORD_UNCHANGED' };
  if (!confirm) errors.confirm = { key: 'errors.required' };
  else if (confirm !== next) errors.confirm = { key: 'errors.mismatch' };
  return errors;
}

// Only a reply carrying one of the codes of 3.2 means nothing was changed. No
// reply, a 5xx (a proxy says 502 while the backend restarts) or anything else
// may hide a change that went through.
function readFailure(error: unknown): Failure {
  if (!axios.isAxiosError<ApiError>(error) || !error.response || error.response.status >= 500) return UNSURE;
  const apiError = error.response.data?.error;
  if (!apiError) return UNSURE;
  switch (apiError.code) {
    case 'WRONG_PASSWORD': {
      const remaining: unknown = apiError.fields?.remaining;
      if (typeof remaining !== 'number') return UNSURE;
      return { fields: { current: { key: 'errors.WRONG_PASSWORD', remaining } } };
    }
    case 'PASSWORD_TOO_SHORT':
    case 'PASSWORD_TOO_LONG':
    case 'PASSWORD_INVALID':
    case 'PASSWORD_UNCHANGED':
      return { fields: { next: { key: `errors.${apiError.code}` } } };
    case 'ACCOUNT_LOCKED':
    case 'PASSWORD_CHANGED_ELSEWHERE':
      return { notice: { tone: 'bad', key: `errors.${apiError.code}` } };
    case 'DEMO_ACCOUNT':
      return { notice: { tone: 'bad', key: 'demoNotice' } };
    default:
      return UNSURE;
  }
}

export default function AccountPage() {
  const { t } = useTranslation('account');
  const { user, logout } = useAuthStore();
  const isMobile = useIsMobile();

  return (
    <div className="max-w-[560px]">
      <h1 className="text-2xl font-bold text-text-primary mb-4">{t('title')}</h1>
      <div className="space-y-4">
        {/* Nothing until the profile is in, so a demo account never sees the form flash. */}
        {user && (
          <>
            <section className="card md:p-6 flex items-center gap-4 min-w-0">
              <div className="w-12 h-12 rounded-full bg-gradient-to-br from-primary to-accent flex items-center justify-center text-white text-xl font-medium shrink-0">
                {user.name.charAt(0)}
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-base font-semibold text-text-primary truncate">{user.name}</p>
                <p className="text-sm text-text-secondary truncate">{user.email}</p>
              </div>
              <span className="shrink-0 px-2.5 py-0.5 rounded-full bg-primary/10 text-primary-dark text-xs font-medium">
                {t(`settings:userManagement.${user.role}`)}
              </span>
            </section>

            {user.is_demo_account ? (
              <section className="card md:p-6 flex items-start gap-4">
                <svg className="w-[22px] h-[22px] mt-[3px] shrink-0 text-text-secondary" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z" />
                </svg>
                <div>
                  <h2 className="text-lg font-semibold text-text-primary">{t('demoTitle')}</h2>
                  <p className="mt-1 text-sm text-text-secondary">{t('demoNote')}</p>
                </div>
              </section>
            ) : (
              <ChangePasswordForm username={user.email} />
            )}
          </>
        )}

        {isMobile && (
          <section className="card p-0 overflow-hidden divide-y divide-dark-border">
            {user?.role === 'admin' && (
              <Link to="/settings" className="flex items-center gap-3 min-h-[52px] px-4 text-[15px] text-text-primary">
                <svg className="w-5 h-5 shrink-0 text-text-secondary" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.066 2.573c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.573 1.066c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.066-2.573c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065zM15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                </svg>
                <span className="flex-1">{t('common:nav.settings')}</span>
                <svg className="w-4 h-4 shrink-0 text-text-secondary" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
                </svg>
              </Link>
            )}
            <button
              type="button"
              onClick={logout}
              className="flex items-center gap-3 w-full min-h-[52px] px-4 text-[15px] text-left text-red-600"
            >
              <svg className="w-5 h-5 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1" />
              </svg>
              <span className="flex-1">{t('common:logout')}</span>
            </button>
          </section>
        )}
      </div>
    </div>
  );
}

function ChangePasswordForm({ username }: { username: string }) {
  const { t } = useTranslation('account');
  const changePassword = useAuthStore((s) => s.changePassword);
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [errors, setErrors] = useState<FieldErrors>({});
  const [notice, setNotice] = useState<Notice | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const edit = (field: FieldName, setValue: (value: string) => void) => (value: string) => {
    setValue(value);
    setErrors((prev) => ({ ...prev, [field]: undefined }));
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    setNotice(null);
    const found = validate(current, next, confirm);
    setErrors(found);
    if (Object.keys(found).length > 0) return;

    setSubmitting(true);
    try {
      // The store writes the new tokens before this resolves.
      await changePassword({ current_password: current, new_password: next });
      setCurrent('');
      setNext('');
      setConfirm('');
      setNotice({ tone: 'good', key: 'saved' });
    } catch (error) {
      const failure = readFailure(error);
      setErrors(failure.fields ?? {});
      setNotice(failure.notice ?? null);
    } finally {
      setSubmitting(false);
    }
  };

  const message = (error?: FieldError) => {
    if (!error) return undefined;
    return error.remaining === undefined ? t(error.key) : t(error.key, { remaining: error.remaining });
  };

  return (
    <section className="card md:p-6">
      <h2 className="text-lg font-semibold text-text-primary">{t('changePassword')}</h2>
      <p className="mt-1 text-sm text-text-secondary">{t('changeNote')}</p>
      {notice && (
        <div
          role={notice.tone === 'good' ? 'status' : 'alert'}
          className={clsx('mt-4 p-3 rounded-lg border text-sm', NOTICE_TONES[notice.tone])}
        >
          {t(notice.key)}
        </div>
      )}
      <form onSubmit={handleSubmit} noValidate>
        {/* Tells password managers which account these passwords belong to. */}
        <input
          type="text"
          name="username"
          autoComplete="username"
          value={username}
          readOnly
          tabIndex={-1}
          aria-hidden="true"
          className="hidden"
        />
        <PasswordField
          id="current-password"
          label={t('currentPassword')}
          autoComplete="current-password"
          value={current}
          onChange={edit('current', setCurrent)}
          error={message(errors.current)}
          disabled={submitting}
        />
        <PasswordField
          id="new-password"
          label={t('newPassword')}
          autoComplete="new-password"
          value={next}
          onChange={edit('next', setNext)}
          error={message(errors.next)}
          hint={t('newPasswordHint')}
          disabled={submitting}
        />
        <PasswordField
          id="confirm-password"
          label={t('confirmPassword')}
          autoComplete="new-password"
          value={confirm}
          onChange={edit('confirm', setConfirm)}
          error={message(errors.confirm)}
          disabled={submitting}
        />
        <button
          type="submit"
          disabled={submitting}
          className="btn-primary mt-6 min-w-[140px] h-11 inline-flex items-center justify-center gap-2 max-md:w-full"
        >
          {submitting && (
            <span className="w-[18px] h-[18px] rounded-full border-2 border-white/40 border-t-white animate-spin motion-reduce:animate-none" />
          )}
          {submitting ? t('saving') : t('changePassword')}
        </button>
      </form>
    </section>
  );
}

interface PasswordFieldProps {
  id: string;
  label: string;
  autoComplete: 'current-password' | 'new-password';
  value: string;
  onChange: (value: string) => void;
  error?: string;
  hint?: string;
  disabled: boolean;
}

function PasswordField({ id, label, autoComplete, value, onChange, error, hint, disabled }: PasswordFieldProps) {
  const { t } = useTranslation('account');
  const [visible, setVisible] = useState(false);
  const describedBy = error || hint ? `${id}-note` : undefined;

  return (
    <div className="mt-5">
      <label htmlFor={id} className="block mb-1.5 text-sm font-medium text-text-secondary">
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          name={id}
          type={visible ? 'text' : 'password'}
          autoComplete={autoComplete}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          disabled={disabled}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy}
          className={clsx('input pr-11 disabled:opacity-60', error && 'border-red-500')}
        />
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          disabled={disabled}
          aria-label={visible ? t('hidePassword') : t('showPassword')}
          className="absolute right-0 top-0 h-full w-11 flex items-center justify-center text-text-muted hover:text-text-secondary disabled:cursor-not-allowed"
        >
          <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
            {visible ? (
              <path strokeLinecap="round" strokeLinejoin="round" d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21" />
            ) : (
              <path strokeLinecap="round" strokeLinejoin="round" d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8zM15 12a3 3 0 11-6 0 3 3 0 016 0z" />
            )}
          </svg>
        </button>
      </div>
      {error ? (
        <p id={describedBy} className="mt-1 text-sm text-red-600">
          {error}
        </p>
      ) : (
        hint && (
          <p id={describedBy} className="mt-1 text-[13px] text-text-secondary">
            {hint}
          </p>
        )
      )}
    </div>
  );
}
