import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import toast from 'react-hot-toast';
import { quotationsApi, quotationApiStatus } from '@/services/quotations';
import { formatAmount, formatMYRFull, formatRate, isZeroAmount } from '@/utils/currency';
import type { Quotation } from '@/types';
import Skeleton from '@/components/common/Skeleton';
import { QUOTATION_TOAST_ID, StatusBadge, dealSubtitle, readReturnTo } from './index';

// /quotations/<id>: one quotation, read-only. An issued one can be downloaded;
// a draft opened by its URL shows the same way with no buttons until the form
// comes with the next task. "Copy to new" comes with it too.
export default function QuotationDetailPage() {
  const { t } = useTranslation('quotations');
  const navigate = useNavigate();
  const location = useLocation();
  const { id: idParam } = useParams();
  const returnTo = readReturnTo(location.state);

  const [quotation, setQuotation] = useState<Quotation | null>(null);
  const [downloading, setDownloading] = useState(false);
  const downloadingRef = useRef(false);

  // A new id drops the old result, and an answer for an old id is ignored.
  // When it cannot be opened: a notice, then back without leaving this entry
  // (docs/quotation.md section 11 item 17).
  useEffect(() => {
    setQuotation(null);
    const leave = (message: string) => {
      toast.error(message, { id: QUOTATION_TOAST_ID });
      navigate(returnTo ?? '/pipeline', { replace: true });
    };
    if (!idParam || !/^\d+$/.test(idParam)) {
      leave(t('errors.quotation_not_found'));
      return;
    }
    let stale = false;
    quotationsApi
      .get(Number(idParam))
      .then((q) => {
        if (!stale) setQuotation(q);
      })
      .catch((err) => {
        if (stale) return;
        const status = quotationApiStatus(err);
        leave(t(status === 404 || status === 422 ? 'errors.quotation_not_found' : 'errors.open_failed'));
      });
    return () => {
      stale = true;
    };
  }, [idParam, returnTo, navigate, t]);

  // Back goes to this deal's list, carrying returnTo (section 6).
  const goBack = () => {
    if (!quotation) {
      navigate(returnTo ?? '/pipeline');
      return;
    }
    navigate(`/quotations?deal=${encodeURIComponent(quotation.deal_id)}`, { state: { returnTo } });
  };

  // Fetched through the API client so the login token goes along, then saved
  // as "<number>.pdf"; a failure only shows a notice.
  const download = async () => {
    if (!quotation || !quotation.number || downloadingRef.current) return;
    const { id, number } = quotation;
    downloadingRef.current = true;
    setDownloading(true);
    try {
      const blob = await quotationsApi.downloadPdf(id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `${number}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch {
      toast.error(t('errors.download_failed'));
    } finally {
      downloadingRef.current = false;
      setDownloading(false);
    }
  };

  const backButton = (
    <button
      type="button"
      onClick={goBack}
      className="mb-2 text-sm text-primary hover:underline max-md:min-h-[44px]"
    >
      {t('back')}
    </button>
  );

  if (!quotation) {
    return (
      <div>
        {backButton}
        <Skeleton rows={5} />
      </div>
    );
  }

  const issued = quotation.status === 'issued';
  const downloadButton = (className: string) => (
    <button
      type="button"
      onClick={download}
      disabled={downloading}
      aria-busy={downloading || undefined}
      className={`btn-primary inline-flex items-center justify-center gap-2 ${className}`}
    >
      {downloading && (
        <span className="w-4 h-4 rounded-full border-2 border-white/40 border-t-white animate-spin motion-reduce:animate-none" />
      )}
      {t('download_pdf')}
    </button>
  );

  return (
    <div className={issued ? 'max-md:pb-20' : undefined}>
      {backButton}

      {/* Header */}
      <div className="flex items-start gap-3 mb-4">
        <div className="min-w-0 flex-1">
          <h1 className="text-2xl font-bold text-text-primary">
            {quotation.number ?? t('draft')}{' '}
            <StatusBadge status={quotation.status} expired={quotation.expired} />
          </h1>
          <p className="text-sm text-text-secondary mt-0.5">{dealSubtitle(quotation.deal)}</p>
          <p className="text-sm text-text-secondary mt-0.5">
            {t('dates', { date: quotation.issue_date ?? '—', until: quotation.valid_until ?? '—' })}
          </p>
        </div>
        {issued && <div className="hidden md:flex gap-2">{downloadButton('')}</div>}
      </div>

      {/* Customer */}
      <section className="card mb-4">
        <h2 className="text-sm font-semibold text-text-primary mb-3">{t('customer')}</h2>
        <p className="text-text-primary">{quotation.customer_name}</p>
        {quotation.customer_company && <p className="text-text-secondary">{quotation.customer_company}</p>}
        {quotation.customer_address && <p className="text-text-secondary">{quotation.customer_address}</p>}
      </section>

      {/* Items and totals */}
      <section className="card mb-4">
        <h2 className="text-sm font-semibold text-text-primary mb-3">{t('items')}</h2>

        <table className="hidden md:table w-full text-sm">
          <thead>
            <tr className="border-b border-dark-border text-xs text-text-secondary">
              <th className="p-2 text-left font-medium">{t('item.description')}</th>
              <th className="p-2 text-right font-medium">{t('item.quantity')}</th>
              <th className="p-2 text-left font-medium">{t('item.unit')}</th>
              <th className="p-2 text-right font-medium">{t('item.unit_price')}</th>
              <th className="p-2 text-right font-medium">{t('item.amount')}</th>
            </tr>
          </thead>
          <tbody>
            {quotation.items.map((item, i) => (
              <tr key={i} className="border-b border-dark-border last:border-b-0 text-text-primary">
                <td className="p-2 break-words">{item.description}</td>
                <td className="p-2 text-right tabular-nums whitespace-nowrap">{formatAmount(item.quantity)}</td>
                <td className="p-2">{item.unit}</td>
                <td className="p-2 text-right tabular-nums whitespace-nowrap">{formatAmount(item.unit_price)}</td>
                <td className="p-2 text-right tabular-nums whitespace-nowrap">{formatAmount(item.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <div className="md:hidden">
          {quotation.items.map((item, i) => (
            <div key={i} className="py-2 border-b border-dark-border">
              <p className="text-text-primary break-words">{item.description}</p>
              <div className="mt-0.5 flex items-center justify-between gap-2 text-sm">
                <span className="text-text-muted tabular-nums">
                  {[formatAmount(item.quantity), item.unit].filter(Boolean).join(' ')} × {formatAmount(item.unit_price)}
                </span>
                <span className="font-semibold text-text-primary tabular-nums">{formatAmount(item.amount)}</span>
              </div>
            </div>
          ))}
        </div>

        {/* No discount line at 0 and no SST line at 0%, as on the PDF (section 11 item 15). */}
        <dl className="mt-2 md:ml-auto md:w-80 text-sm">
          <SumRow label={t('subtotal')} value={formatAmount(quotation.subtotal)} />
          {!isZeroAmount(quotation.discount) && (
            <SumRow label={t('discount')} value={`−${formatAmount(quotation.discount)}`} />
          )}
          {!isZeroAmount(quotation.tax_rate) && (
            <SumRow label={t('sst', { rate: formatRate(quotation.tax_rate) })} value={formatAmount(quotation.tax_amount)} />
          )}
          <div className="mt-1.5 pt-2.5 border-t border-dark-border flex items-center justify-between gap-2 text-base font-bold text-text-primary">
            <dt>{t('total')}</dt>
            <dd className="tabular-nums">{formatMYRFull(quotation.total)}</dd>
          </div>
        </dl>
      </section>

      {/* Terms */}
      {quotation.terms && (
        <section className="card mb-4">
          <h2 className="text-sm font-semibold text-text-primary mb-3">{t('terms')}</h2>
          <p className="text-text-primary whitespace-pre-line break-words">{quotation.terms}</p>
        </section>
      )}

      {/* Phone: the button sits above the bottom tab bar */}
      {issued && (
        <div className="md:hidden fixed inset-x-0 bottom-14 z-20 px-4 py-2.5 bg-dark-card border-t border-dark-border flex">
          {downloadButton('flex-1')}
        </div>
      )}
    </div>
  );
}

function SumRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-2 py-1 text-text-secondary">
      <dt>{label}</dt>
      <dd className="font-medium text-text-primary tabular-nums">{value}</dd>
    </div>
  );
}
