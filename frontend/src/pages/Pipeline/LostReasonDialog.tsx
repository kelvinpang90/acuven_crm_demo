import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import Modal from '@/components/common/Modal';
import { formatMYR } from '@/utils/currency';
import { pipelineApi, type PipelineStageDeal } from '@/services/pipeline';
import type { Deal, LostReason } from '@/types';
import LostReasonFields, {
  NO_LOST_REASON_ERRORS,
  validateLostReason,
  type LostReasonErrors,
} from './LostReasonFields';

interface Props {
  deal: PipelineStageDeal;
  // failedBefore: a save failed earlier, so the server may have stored it after all.
  onCancel: (failedBefore: boolean) => void;
  onSaved: (saved: Deal) => void;
  // The request is sent, and it has come back either way, so the page can reload if a load overlapped it
  // (docs/pipeline-filter.md 5.3 and 10.1).
  onSaveStart: () => void;
  onSaveEnd: () => void;
}

export default function LostReasonDialog({ deal, onCancel, onSaved, onSaveStart, onSaveEnd }: Props) {
  const { t } = useTranslation('common');
  const [reason, setReason] = useState<LostReason | null>(null);
  const [note, setNote] = useState('');
  const [errors, setErrors] = useState<LostReasonErrors>(NO_LOST_REASON_ERRORS);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const [failedBefore, setFailedBefore] = useState(false);

  const handleClose = () => {
    if (saving) return;
    onCancel(failedBefore);
  };

  const handleConfirm = async () => {
    if (saving) return;
    const nextErrors = validateLostReason(reason, note, true);
    setErrors(nextErrors);
    if (!reason || nextErrors.reason || nextErrors.note) return;

    setSaving(true);
    setFailed(false);
    onSaveStart();
    try {
      const res = await pipelineApi.markDealLost(deal.id, reason, note);
      onSaveEnd();
      onSaved(res.data.data);
    } catch {
      onSaveEnd();
      setFailed(true);
      setFailedBefore(true);
      setSaving(false);
    }
  };

  const about = [deal.contact_name, deal.title, formatMYR(deal.amount)].filter(Boolean).join(' · ');

  return (
    <Modal open onClose={handleClose} title={t('lostReason.dialogTitle')}>
      <div className="flex flex-col max-h-[calc(90vh-8rem)]">
        <div className="flex-1 min-h-0 overflow-y-auto space-y-4">
          <p className="text-sm text-text-secondary -mt-2">{about}</p>
          <LostReasonFields
            reason={reason}
            note={note}
            errors={errors}
            disabled={saving}
            onReasonChange={(code) => {
              setReason(code);
              setErrors(NO_LOST_REASON_ERRORS);
            }}
            onNoteChange={(value) => {
              setNote(value);
              setErrors((prev) => ({ ...prev, note: false }));
            }}
          />
        </div>

        <div className="shrink-0 pt-4 space-y-4">
          {failed && (
            <p role="alert" className="rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2.5 text-sm text-red-700">
              {t('lostReason.saveFailed')}
            </p>
          )}
          <div className="flex justify-end gap-3">
            <button type="button" className="btn-secondary flex-1 sm:flex-none" disabled={saving} onClick={handleClose}>
              {t('cancel')}
            </button>
            <button type="button" className="btn-primary flex-1 sm:flex-none" disabled={saving} onClick={handleConfirm}>
              {t('lostReason.confirm')}
            </button>
          </div>
        </div>
      </div>
    </Modal>
  );
}
