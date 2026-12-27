import { useState, useEffect, useId, useRef, type RefObject } from 'react';
import { useTranslation } from 'react-i18next';
import { dealsApi, type DealUpdateParams } from '@/services/deals';
import { usersApi } from '@/services/users';
import { useAuthStore } from '@/store/authStore';
import type { PipelineStageDeal } from '@/services/pipeline';
import type { User, DealStatus } from '@/types';
import DealAiNextStep from './DealAiNextStep';
import LostReasonFields, {
  NO_LOST_REASON_ERRORS,
  validateLostReason,
  type LostReasonErrors,
} from './LostReasonFields';

const STATUSES: DealStatus[] = ['lead', 'following', 'negotiating', 'won', 'lost'];
const PRIORITIES = ['high', 'mid', 'low'];

// The expected close date, shared with the new deal form in the contact detail (docs/sales-forecast.md 5.1).
export const CLOSE_DATE_MIN = '2000-01-01';
export const CLOSE_DATE_MAX = '2099-12-31';

export type CloseDateError = 'incomplete' | 'yearRange' | null;

// A half-typed date reads as an empty value and a two-digit year as year 27, so the browser's own
// validity is checked before saving; a hidden box (no input) is not checked.
export function checkCloseDate(input: HTMLInputElement | null): CloseDateError {
  if (!input) return null;
  if (input.validity.badInput) return 'incomplete';
  if (input.validity.rangeUnderflow || input.validity.rangeOverflow) return 'yearRange';
  return null;
}

interface CloseDateFieldProps {
  label: string;
  value: string;
  error: CloseDateError;
  inputRef: RefObject<HTMLInputElement>;
  disabled?: boolean;
  // Layout and colours of the surrounding form, without the border colour.
  inputClassName: string;
  onChange: (value: string) => void;
}

export function CloseDateField({ label, value, error, inputRef, disabled = false, inputClassName, onChange }: CloseDateFieldProps) {
  const { t } = useTranslation('common');
  const id = useId();
  const errorId = `${id}-error`;
  return (
    <div>
      <label htmlFor={id} className="block text-xs text-text-muted mb-1">{label}</label>
      <input
        ref={inputRef}
        id={id}
        type="date"
        min={CLOSE_DATE_MIN}
        max={CLOSE_DATE_MAX}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : undefined}
        className={`${inputClassName} min-h-[44px] md:min-h-0 ${
          error ? 'border-red-500 focus:border-red-500' : 'border-dark-border'
        }`}
      />
      {error && (
        <p id={errorId} role="alert" className="mt-1.5 text-xs text-red-700">
          {t(`dealCloseDate.${error}`)}
        </p>
      )}
    </div>
  );
}

const showsCloseDate = (status: DealStatus) => status !== 'won' && status !== 'lost';

interface Props {
  deal: PipelineStageDeal;
  onClose: () => void;
  onSave: () => void;
}

export default function DealEditModal({ deal, onClose, onSave }: Props) {
  const { t } = useTranslation('common');
  const currentUser = useAuthStore((s) => s.user);
  const canAssign = currentUser?.role === 'admin' || currentUser?.role === 'manager';

  const initialStatus = deal.status as DealStatus;
  const initialNote = deal.lost_note ?? '';
  const initialAmount = String(deal.amount);
  const initialCloseDate = deal.expected_close_date ?? '';
  const [form, setForm] = useState({
    title: deal.title ?? '',
    amount: initialAmount,
    expected_close_date: initialCloseDate,
    priority: deal.priority,
    status: initialStatus,
    assigned_to: deal.assigned_to ?? '',
    lost_reason: deal.lost_reason,
    lost_note: initialNote,
  });
  const [users, setUsers] = useState<User[]>([]);
  const [saving, setSaving] = useState(false);
  const [lostErrors, setLostErrors] = useState<LostReasonErrors>(NO_LOST_REASON_ERRORS);
  const [failed, setFailed] = useState(false);
  const [closeDateError, setCloseDateError] = useState<CloseDateError>(null);
  const closeDateRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (canAssign) {
      usersApi.getUsers().then((res) => setUsers(res.data.data ?? [])).catch(() => {});
    }
  }, [canAssign]);

  const handleSave = async () => {
    const showsDate = showsCloseDate(form.status);
    if (showsDate) {
      const dateError = checkCloseDate(closeDateRef.current);
      setCloseDateError(dateError);
      if (dateError) return;
    }

    const isLost = form.status === 'lost';
    if (isLost) {
      // A deal already lost without a reason (old data) can be saved without adding one.
      const errors = validateLostReason(form.lost_reason, form.lost_note, initialStatus !== 'lost');
      setLostErrors(errors);
      if (errors.reason || errors.note) return;
    }

    // Amount, status, reason and note go out only when changed, so a stale dialog cannot undo someone
    // else's edit, such as a quotation issued while it was open (docs/quotation.md 6).
    const params: DealUpdateParams = {
      title: form.title || undefined,
      priority: form.priority,
      assigned_to: canAssign ? (form.assigned_to || undefined) : undefined,
    };
    if (form.amount !== initialAmount) params.amount = parseFloat(form.amount) || 0;
    if (form.status !== initialStatus) params.status = form.status;
    // The date goes out the same way; an empty string clears it (docs/sales-forecast.md 5.1).
    if (showsDate && form.expected_close_date !== initialCloseDate) {
      params.expected_close_date = form.expected_close_date;
    }
    if (isLost) {
      if (form.lost_reason && (params.status || form.lost_reason !== deal.lost_reason)) {
        params.lost_reason = form.lost_reason;
      }
      if (form.lost_note !== initialNote) params.lost_note = form.lost_note;
    }

    setSaving(true);
    setFailed(false);
    try {
      await dealsApi.updateDeal(deal.id, params);
      onSave();
    } catch {
      setFailed(true);
    }
    setSaving(false);
  };

  return (
    <>
      <div className="fixed inset-0 bg-black/50 z-50" onClick={onClose} />
      <div className="fixed inset-0 z-50 flex items-center justify-center p-4 pointer-events-none">
        <div className="bg-dark-card border border-dark-border rounded-xl w-full max-w-md max-h-[90vh] flex flex-col pointer-events-auto shadow-xl">
          {/* Header */}
          <div className="flex items-center justify-between p-4 border-b border-dark-border shrink-0">
            <h2 className="text-base font-semibold text-text-primary">
              {deal.contact_name}
            </h2>
            <button
              onClick={onClose}
              className="p-1 rounded hover:bg-dark-hover text-text-muted hover:text-text-primary transition-colors"
            >
              <svg xmlns="http://www.w3.org/2000/svg" className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" />
              </svg>
            </button>
          </div>

          {/* Body */}
          <div className="flex-1 min-h-0 overflow-y-auto">
          <div className="p-4 space-y-4">
            {/* Title */}
            <div>
              <label className="block text-xs text-text-muted mb-1">{t('dealFields.title', 'Title')}</label>
              <input
                type="text"
                value={form.title}
                onChange={(e) => setForm((f) => ({ ...f, title: e.target.value }))}
                className="w-full bg-dark-bg border border-dark-border rounded-lg px-3 py-2 text-sm text-text-primary focus:outline-none focus:border-primary/60"
                placeholder="Deal title"
              />
            </div>

            {/* Amount */}
            <div>
              <label className="block text-xs text-text-muted mb-1">{t('dealFields.amount', 'Amount (MYR)')}</label>
              <input
                type="number"
                value={form.amount}
                onChange={(e) => setForm((f) => ({ ...f, amount: e.target.value }))}
                className="w-full bg-dark-bg border border-dark-border rounded-lg px-3 py-2 text-sm text-text-primary focus:outline-none focus:border-primary/60"
                min="0"
                step="0.01"
              />
            </div>

            {/* Expected close date */}
            {showsCloseDate(form.status) && (
              <CloseDateField
                label={t('dealCloseDate.label')}
                value={form.expected_close_date}
                error={closeDateError}
                inputRef={closeDateRef}
                disabled={saving}
                inputClassName="w-full bg-dark-bg border rounded-lg px-3 py-2 text-sm text-text-primary focus:outline-none focus:border-primary/60"
                onChange={(value) => {
                  setForm((f) => ({ ...f, expected_close_date: value }));
                  setCloseDateError(null);
                }}
              />
            )}

            {/* Priority */}
            <div>
              <label className="block text-xs text-text-muted mb-1">{t('dealFields.priority', 'Priority')}</label>
              <div className="flex gap-2">
                {PRIORITIES.map((p) => (
                  <button
                    key={p}
                    onClick={() => setForm((f) => ({ ...f, priority: p }))}
                    className={`flex-1 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                      form.priority === p
                        ? 'bg-primary/20 border-primary text-primary'
                        : 'bg-dark-bg border-dark-border text-text-muted hover:border-primary/40'
                    }`}
                  >
                    {t(`priority.${p}`, p)}
                  </button>
                ))}
              </div>
            </div>

            {/* Status */}
            <div>
              <label className="block text-xs text-text-muted mb-1">{t('dealFields.status', 'Status')}</label>
              <select
                value={form.status}
                onChange={(e) => {
                  const status = e.target.value as DealStatus;
                  // When the date box goes away, a half-typed or out-of-range date goes back to the one it
                  // opened with; otherwise it would come back empty and clear the date on save (5.1).
                  const restoreDate = !showsCloseDate(status) && checkCloseDate(closeDateRef.current) !== null;
                  setForm((f) => ({
                    ...f,
                    status,
                    expected_close_date: restoreDate ? initialCloseDate : f.expected_close_date,
                  }));
                  setLostErrors(NO_LOST_REASON_ERRORS);
                  setCloseDateError(null);
                }}
                className="w-full bg-dark-bg border border-dark-border rounded-lg px-3 py-2 text-sm text-text-primary focus:outline-none focus:border-primary/60"
              >
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {t(`statusLabels.${s}`, s)}
                  </option>
                ))}
              </select>
            </div>

            {form.status === 'lost' && (
              <LostReasonFields
                reason={form.lost_reason}
                note={form.lost_note}
                errors={lostErrors}
                disabled={saving}
                onReasonChange={(code) => {
                  setForm((f) => ({ ...f, lost_reason: code }));
                  setLostErrors(NO_LOST_REASON_ERRORS);
                }}
                onNoteChange={(value) => {
                  setForm((f) => ({ ...f, lost_note: value }));
                  setLostErrors((prev) => ({ ...prev, note: false }));
                }}
              />
            )}

            {/* Assigned To (admin/manager only) */}
            {canAssign && (
              <div>
                <label className="block text-xs text-text-muted mb-1">{t('dealFields.assignedTo', 'Sales')}</label>
                <select
                  value={form.assigned_to}
                  onChange={(e) => setForm((f) => ({ ...f, assigned_to: e.target.value }))}
                  className="w-full bg-dark-bg border border-dark-border rounded-lg px-3 py-2 text-sm text-text-primary focus:outline-none focus:border-primary/60"
                >
                  <option value="">-- {t('unassigned', 'Unassigned')} --</option>
                  {users.map((u) => (
                    <option key={u.id} value={u.id}>{u.name}</option>
                  ))}
                </select>
              </div>
            )}
          </div>

          <DealAiNextStep dealId={deal.id} status={deal.status as DealStatus} />
          </div>

          {failed && (
            <p role="alert" className="mx-4 mb-4 shrink-0 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2.5 text-sm text-red-700">
              {t('lostReason.saveFailed')}
            </p>
          )}

          {/* Footer */}
          <div className="flex justify-end gap-2 p-4 border-t border-dark-border shrink-0">
            <button
              onClick={onClose}
              className="px-4 py-2 text-sm text-text-muted hover:text-text-primary transition-colors"
            >
              {t('cancel', 'Cancel')}
            </button>
            <button
              onClick={handleSave}
              disabled={saving}
              className="px-4 py-2 text-sm bg-primary text-white rounded-lg hover:bg-primary/90 disabled:opacity-50 transition-colors"
            >
              {saving ? t('saving', 'Saving...') : t('save', 'Save')}
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
