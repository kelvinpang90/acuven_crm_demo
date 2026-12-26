import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import toast from 'react-hot-toast';
import clsx from 'clsx';
import { quotationsApi, quotationApiStatus } from '@/services/quotations';
import { formatMYRFull } from '@/utils/currency';
import type { QuotationDeal, QuotationList, QuotationStatus, QuotationSummary } from '@/types';
import Skeleton from '@/components/common/Skeleton';

// One fixed id, so an effect run twice (dev StrictMode) shows one notice.
export const QUOTATION_TOAST_ID = 'quotations-url';

// Where "Back" ends up (docs/quotation.md section 6). Only a path inside the
// site counts: one leading slash, not "//host" or "/\host".
export function readReturnTo(state: unknown): string | null {
  const value = (state as { returnTo?: unknown } | null)?.returnTo;
  return typeof value === 'string' && /^\/(?![/\\])/.test(value) ? value : null;
}

// "仓库屋顶翻新 · Jason Lee"; a deal without a title shows the customer only.
export function dealSubtitle(deal: QuotationDeal): string {
  return [deal.title, deal.contact_name].filter(Boolean).join(' · ');
}

// The status as the backend gives it; an issued one past its date is expired.
export function StatusBadge({ status, expired }: { status: QuotationStatus; expired: boolean }) {
  const { t } = useTranslation('quotations');
  const key = status === 'draft' ? 'draft' : expired ? 'expired' : 'issued';
  return (
    <span
      className={clsx(
        'inline-block px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap align-middle',
        key === 'draft' && 'text-text-secondary bg-dark-hover',
        key === 'issued' && 'text-green-700 bg-status-following-bg',
        key === 'expired' && 'text-amber-700 bg-status-negotiating-bg'
      )}
    >
      {t(`status.${key}`)}
    </span>
  );
}

// /quotations?deal=<deal id>: every quotation of one deal, newest first. A
// draft opens the form, an issued one the read-only page.
export default function QuotationsPage() {
  const { t } = useTranslation('quotations');
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const dealId = searchParams.get('deal');
  const returnTo = readReturnTo(location.state);

  const [data, setData] = useState<QuotationList | null>(null);

  useEffect(() => {
    setData(null);
    if (!dealId) {
      toast.error(t('errors.deal_not_found'), { id: QUOTATION_TOAST_ID });
      navigate('/pipeline', { replace: true });
      return;
    }
    let stale = false;
    quotationsApi
      .list(dealId)
      .then((list) => {
        if (!stale) setData(list);
      })
      .catch((err) => {
        if (stale) return;
        if (quotationApiStatus(err) === 404) {
          toast.error(t('errors.deal_not_found'), { id: QUOTATION_TOAST_ID });
          navigate('/pipeline', { replace: true });
        } else {
          toast.error(t('errors.open_failed'), { id: QUOTATION_TOAST_ID });
          navigate(returnTo ?? '/pipeline', { replace: true });
        }
      });
    return () => {
      stale = true;
    };
  }, [dealId, returnTo, navigate, t]);

  // returnTo goes along to the form, the read-only page and back.
  const linkTo = (q: QuotationSummary) => `/quotations/${q.id}`;
  const linkState = { returnTo };
  const newTo = data ? `/quotations/new?deal=${encodeURIComponent(data.deal.id)}` : null;

  return (
    <div>
      <button
        type="button"
        onClick={() => navigate(returnTo ?? '/pipeline')}
        className="mb-2 text-sm text-primary hover:underline max-md:min-h-[44px]"
      >
        {t('back')}
      </button>
      <div className="mb-4 flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-2xl font-bold text-text-primary">{t('title')}</h1>
          {data && <p className="text-sm text-text-secondary mt-0.5">{dealSubtitle(data.deal)}</p>}
        </div>
        {newTo && (
          <Link to={newTo} state={linkState} className="hidden md:inline-flex btn-primary items-center">
            {t('new')}
          </Link>
        )}
      </div>
      {newTo && (
        <Link
          to={newTo}
          state={linkState}
          className="md:hidden btn-primary flex items-center justify-center w-full min-h-[44px] mb-3"
        >
          {t('new')}
        </Link>
      )}

      {!data ? (
        <Skeleton rows={4} />
      ) : data.quotations.length === 0 ? (
        <div className="card text-center py-12">
          <p className="font-semibold text-text-primary">{t('empty.title')}</p>
          <p className="mt-1 text-sm text-text-muted">{t('empty.hint')}</p>
        </div>
      ) : (
        <>
          {/* Desktop: a table */}
          <div className="hidden md:block bg-dark-card border border-dark-border rounded-xl overflow-hidden">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-dark-border text-xs text-text-secondary">
                  <th className="px-4 py-2 text-left font-medium">{t('column.number')}</th>
                  <th className="px-4 py-2 text-left font-medium">{t('column.date')}</th>
                  <th className="px-4 py-2 text-left font-medium">{t('column.valid_until')}</th>
                  <th className="px-4 py-2 text-left font-medium">{t('column.status')}</th>
                  <th className="px-4 py-2 text-right font-medium">{t('column.total')}</th>
                </tr>
              </thead>
              <tbody>
                {data.quotations.map((q) => (
                  <tr key={q.id} className="border-b border-dark-border last:border-b-0">
                    <td className="px-4 py-2.5">
                      <Link to={linkTo(q)} state={linkState} className="font-semibold text-primary hover:underline">
                        {q.status === 'issued' ? q.number : t('draft')}
                      </Link>
                    </td>
                    <td className="px-4 py-2.5 text-text-primary">{q.issue_date ?? '—'}</td>
                    <td className="px-4 py-2.5 text-text-primary">{q.valid_until ?? '—'}</td>
                    <td className="px-4 py-2.5">
                      <StatusBadge status={q.status} expired={q.expired} />
                    </td>
                    <td className="px-4 py-2.5 text-right text-text-primary tabular-nums">{formatMYRFull(q.total)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Phone: one card each */}
          <div className="md:hidden space-y-2.5">
            {data.quotations.map((q) => {
              const body = (
                <>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-primary">{q.status === 'issued' ? q.number : t('draft')}</span>
                    <StatusBadge status={q.status} expired={q.expired} />
                  </div>
                  <div className="mt-1 flex items-center justify-between gap-2 text-sm">
                    <span className="text-text-muted">
                      {q.status === 'issued' ? t('valid_until', { date: q.valid_until ?? '—' }) : t('not_issued')}
                    </span>
                    <span className="font-semibold text-text-primary tabular-nums">{formatMYRFull(q.total)}</span>
                  </div>
                </>
              );
              return (
                <Link
                  key={q.id}
                  to={linkTo(q)}
                  state={linkState}
                  className="block bg-dark-card border border-dark-border rounded-xl px-3.5 py-3 hover:bg-dark-hover"
                >
                  {body}
                </Link>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
