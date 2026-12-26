import { useState, useEffect } from 'react';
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
  const [form, setForm] = useState({
    title: deal.title ?? '',
    amount: initialAmount,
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

  useEffect(() => {
    if (canAssign) {
      usersApi.getUsers().then((res) => setUsers(res.data.data ?? [])).catch(() => {});
    }
  }, [canAssign]);

  const handleSave = async () => {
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
                  setForm((f) => ({ ...f, status: e.target.value as DealStatus }));
                  setLostErrors(NO_LOST_REASON_ERRORS);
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
