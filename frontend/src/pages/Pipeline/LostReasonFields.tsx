import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import type { LostReason } from '@/types';

export const LOST_REASONS: LostReason[] = [
  'price',
  'competitor',
  'budget',
  'no_need',
  'unfit',
  'unreachable',
  'other',
];

export const LOST_NOTE_MAX_LENGTH = 300;

export interface LostReasonErrors {
  reason: boolean;
  note: boolean;
}

export const NO_LOST_REASON_ERRORS: LostReasonErrors = { reason: false, note: false };

// requireReason is false only for a deal that was already lost without a reason (old data).
export function validateLostReason(
  reason: LostReason | null,
  note: string,
  requireReason: boolean,
): LostReasonErrors {
  return {
    reason: requireReason && !reason,
    note: reason === 'other' && note.trim() === '',
  };
}

interface Props {
  reason: LostReason | null;
  note: string;
  errors: LostReasonErrors;
  disabled?: boolean;
  onReasonChange: (reason: LostReason) => void;
  onNoteChange: (note: string) => void;
}

export default function LostReasonFields({
  reason,
  note,
  errors,
  disabled = false,
  onReasonChange,
  onNoteChange,
}: Props) {
  const { t } = useTranslation('common');
  const id = useId();
  const legendId = `${id}-reason`;
  const reasonErrorId = `${id}-reason-error`;
  const noteId = `${id}-note`;
  const noteErrorId = `${id}-note-error`;

  return (
    <div className="space-y-4">
      <fieldset
        aria-labelledby={legendId}
        aria-describedby={errors.reason ? reasonErrorId : undefined}
        disabled={disabled}
      >
        <legend id={legendId} className="block text-xs font-medium text-text-secondary mb-1.5">
          {t('lostReason.question')}
        </legend>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {LOST_REASONS.map((code) => {
            const checked = reason === code;
            return (
              <label
                key={code}
                className={`flex items-center gap-2.5 min-h-[44px] sm:min-h-[40px] px-3 py-2 rounded-lg border text-sm text-text-primary cursor-pointer transition-colors ${
                  checked
                    ? 'border-primary bg-primary/10'
                    : errors.reason
                      ? 'border-red-500 bg-dark-bg'
                      : 'border-dark-border bg-dark-bg hover:border-primary/40'
                }`}
              >
                <input
                  type="radio"
                  name={`${id}-reason-group`}
                  value={code}
                  checked={checked}
                  onChange={() => onReasonChange(code)}
                  aria-invalid={errors.reason || undefined}
                  aria-describedby={errors.reason ? reasonErrorId : undefined}
                  className="w-4 h-4 shrink-0 accent-primary"
                />
                <span>{t(`lostReasons.${code}`)}</span>
              </label>
            );
          })}
        </div>
        {errors.reason && (
          <p id={reasonErrorId} className="mt-1.5 text-xs text-red-600">
            {t('lostReason.reasonRequired')}
          </p>
        )}
      </fieldset>

      <div>
        <label htmlFor={noteId} className="block text-xs font-medium text-text-secondary mb-1.5">
          {reason === 'other' ? t('lostReason.noteRequired') : t('lostReason.noteOptional')}
        </label>
        <textarea
          id={noteId}
          value={note}
          onChange={(e) => onNoteChange(e.target.value)}
          maxLength={LOST_NOTE_MAX_LENGTH}
          rows={3}
          disabled={disabled}
          aria-invalid={errors.note || undefined}
          aria-describedby={errors.note ? noteErrorId : undefined}
          className={`w-full bg-dark-bg border rounded-lg px-3 py-2 text-sm text-text-primary resize-none focus:outline-none disabled:opacity-50 ${
            errors.note ? 'border-red-500 focus:border-red-500' : 'border-dark-border focus:border-primary/60'
          }`}
        />
        {errors.note && (
          <p id={noteErrorId} className="mt-1.5 text-xs text-red-600">
            {t('lostReason.noteRequiredError')}
          </p>
        )}
      </div>
    </div>
  );
}
