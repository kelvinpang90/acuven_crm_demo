import { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';

interface IssueDialogProps {
  // 'confirm' asks before issuing; 'no_company' says the company profile has
  // no name yet (docs/quotation.md section 6).
  mode: 'confirm' | 'no_company';
  total: string;
  // The deal-amount checkbox, left out for a won or lost deal.
  dealAmount: { next: string; current: string } | null;
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  busy: boolean;
  failed: boolean;
  isAdmin: boolean;
  onClose: () => void;
  onConfirm: () => void;
  onGoToSettings: () => void;
}

// Boards issue-desktop, issue-phone, issue-closed-deal and issue-no-company:
// one centred dialog on desktop and phone.
export default function IssueDialog({
  mode,
  total,
  dealAmount,
  checked,
  onCheckedChange,
  busy,
  failed,
  isAdmin,
  onClose,
  onConfirm,
  onGoToSettings,
}: IssueDialogProps) {
  const { t } = useTranslation('quotations');
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    panelRef.current?.focus();
  }, [mode]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [busy, onClose]);

  const noCompany = mode === 'no_company';
  const buttonClass = 'max-md:min-h-[44px] inline-flex items-center justify-center gap-2';

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="fixed inset-0 bg-black/50" onClick={busy ? undefined : onClose} />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="issue-dialog-title"
        tabIndex={-1}
        className="relative z-10 w-full max-w-md max-h-[90vh] flex flex-col bg-dark-card border border-dark-border rounded-xl focus:outline-none"
      >
        <header className="flex items-start justify-between gap-3 p-4 border-b border-dark-border">
          <h2 id="issue-dialog-title" className="text-base font-semibold text-text-primary">
            {t(noCompany ? 'no_company.title' : 'issue.title')}
          </h2>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            aria-label={t('issue.close')}
            className="text-text-muted hover:text-text-primary disabled:opacity-50 max-md:min-h-[44px] max-md:min-w-[44px] max-md:-m-2"
          >
            <span aria-hidden="true">✕</span>
          </button>
        </header>

        <div className="p-4 overflow-y-auto text-sm text-text-primary">
          {noCompany ? (
            <p>{t(isAdmin ? 'no_company.admin' : 'no_company.other')}</p>
          ) : (
            <>
              <p>{t('issue.body')}</p>
              <div className="mt-3.5 flex items-center justify-between gap-2">
                <span className="text-text-secondary">{t('issue.total')}</span>
                <span className="text-lg font-bold tabular-nums">{total}</span>
              </div>
              {dealAmount && (
                <label className="mt-3.5 flex gap-2.5 p-3 border border-dark-border rounded-lg cursor-pointer">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={(e) => onCheckedChange(e.target.checked)}
                    disabled={busy}
                    className="mt-0.5 w-[18px] h-[18px] flex-none accent-primary"
                  />
                  <span>
                    <span className="block font-semibold">{t('issue.update_amount', { amount: dealAmount.next })}</span>
                    <span className="block mt-0.5 text-xs text-text-muted">
                      {t('issue.update_amount_note', { current: dealAmount.current })}
                    </span>
                  </span>
                </label>
              )}
            </>
          )}
        </div>

        {/* A failure other than 409 or no company: the dialog stays, the message
            sits above the buttons (section 11 item 16). */}
        {failed && !noCompany && (
          <p
            role="alert"
            className="mx-4 mb-4 px-3 py-2.5 rounded-lg border border-red-500/30 bg-red-500/10 text-sm text-red-700"
          >
            {t('errors.issue_failed')}
          </p>
        )}

        <footer className="flex justify-end gap-2 p-4 border-t border-dark-border">
          {noCompany ? (
            isAdmin ? (
              <>
                <button type="button" onClick={onClose} className={`btn-secondary ${buttonClass}`}>
                  {t('issue.cancel')}
                </button>
                <button type="button" onClick={onGoToSettings} className={`btn-primary ${buttonClass}`}>
                  {t('no_company.admin_link')}
                </button>
              </>
            ) : (
              <button type="button" onClick={onClose} className={`btn-primary ${buttonClass}`}>
                {t('no_company.ok')}
              </button>
            )
          ) : (
            <>
              <button type="button" onClick={onClose} disabled={busy} className={`btn-secondary ${buttonClass}`}>
                {t('issue.cancel')}
              </button>
              <button
                type="button"
                onClick={onConfirm}
                disabled={busy}
                aria-busy={busy || undefined}
                className={`btn-primary ${buttonClass}`}
              >
                {busy && (
                  <span className="w-4 h-4 rounded-full border-2 border-white/40 border-t-white animate-spin motion-reduce:animate-none" />
                )}
                {t('issue.confirm')}
              </button>
            </>
          )}
        </footer>
      </div>
    </div>,
    document.body
  );
}
