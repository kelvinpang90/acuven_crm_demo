import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Trans, useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';
import { dashboardApi } from '@/services/dashboard';
import type { ForecastMonth, ForecastOpenRow, ForecastOpenStatus, SalesForecastData } from '@/services/dashboard';
import Skeleton from '@/components/common/Skeleton';

const OPEN_ORDER: ForecastOpenStatus[] = ['negotiating', 'following', 'lead'];

const LINK_CLASS = 'inline-flex items-center min-h-[44px] md:min-h-[36px] text-[13px] font-medium';

const amountFormat = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 });

// docs/sales-forecast.md 5.3: whole ringgit, half away from zero, no K/M shorthand.
function roundAmount(value: number) {
  return Math.sign(value) * Math.round(Math.abs(value));
}

function plainAmount(value: number) {
  return amountFormat.format(roundAmount(value) || 0);
}

function monthName(month: string, language: string) {
  // Built and formatted in UTC so the browser's time zone cannot shift the month.
  const [year, m] = month.split('-').map(Number);
  return new Intl.DateTimeFormat(language, { year: 'numeric', month: 'short', timeZone: 'UTC' })
    .format(new Date(Date.UTC(year, m - 1, 1)));
}

function percentOf(value: number, scale: number) {
  return `${(value / scale) * 100}%`;
}

interface MonthBlockProps {
  month: ForecastMonth;
  scale: number;
  language: string;
  money: (value: number) => string;
  t: TFunction<'dashboard'>;
}

function MonthBlock({ month, scale, language, money, t }: MonthBlockProps) {
  const open = OPEN_ORDER
    .map((status) => month.open.find((row) => row.status === status))
    .filter((row): row is ForecastOpenRow => row !== undefined && row.count > 0);
  const openCount = month.open.reduce((sum, row) => sum + row.count, 0);
  const hasWon = month.won.count > 0;
  const hasTarget = month.target_amount !== null && month.gap !== null;
  const gap = month.gap === null ? 0 : roundAmount(month.gap);
  const segments = [
    { key: 'won', value: month.won.amount, className: 'bg-emerald-600' },
    { key: 'expected', value: month.expected_amount, className: 'bg-primary' },
  ].filter((segment) => scale > 0 && segment.value > 0);

  return (
    <div className="min-w-0 tabular-nums">
      <h4 className="text-sm font-semibold text-text-primary">
        {t(`forecast.months.${month.bucket}`)}
        <span className="ml-1.5 text-xs font-normal text-text-secondary">{monthName(month.month, language)}</span>
      </h4>
      <p className="mt-1 text-2xl font-bold text-text-primary">
        {money(month.projected_amount)}
        <small className="ml-2 text-xs font-normal text-text-secondary">
          {month.bucket === 'this_month' && hasWon ? t('forecast.wonPlusExpected') : t('forecast.expected')}
        </small>
      </p>

      <div aria-hidden="true" className="relative flex gap-0.5 h-3.5 mt-3 mb-2.5 bg-dark-hover rounded-r">
        {segments.map((segment, index) => (
          <div
            key={segment.key}
            className={`h-full ${segment.className} ${index === segments.length - 1 ? 'rounded-r' : ''}`}
            style={{ width: percentOf(segment.value, scale) }}
          />
        ))}
        {hasTarget && scale > 0 && (
          <div
            className="absolute -top-1 -bottom-1 w-0.5 bg-text-primary"
            style={{ left: `calc(${percentOf(month.target_amount ?? 0, scale)} - 2px)` }}
          />
        )}
      </div>

      <div className="flex justify-between gap-3 text-[13px] text-text-secondary">
        {hasTarget ? (
          <>
            <span>{t('forecast.target', { amount: money(month.target_amount ?? 0) })}</span>
            <span>
              <Trans
                t={t}
                i18nKey={gap > 0 ? 'forecast.shortBy' : gap < 0 ? 'forecast.overBy' : 'forecast.onTarget'}
                values={{ amount: money(Math.abs(gap)) }}
                components={{ b: <b className="font-semibold text-text-primary" /> }}
              />
            </span>
          </>
        ) : (
          <span>{t('forecast.noTarget')}</span>
        )}
      </div>

      <div className="mt-3 border-t border-dark-border text-[13px]">
        {!hasWon && open.length === 0 && (
          <p className="py-2.5 text-text-secondary">{t('forecast.noDeals')}</p>
        )}
        {hasWon && (
          <div className="grid grid-cols-[1fr_auto_76px] gap-2.5 py-1.5 border-b border-dark-bg">
            <span>
              {t('common:statusLabels.won')}{' '}
              <small className="text-xs text-text-secondary">{t('forecast.deals', { count: month.won.count })}</small>
            </span>
            <span />
            <span className="text-right">{plainAmount(month.won.amount)}</span>
          </div>
        )}
        {open.map((row) => (
          <div key={row.status} className="grid grid-cols-[1fr_auto_76px] gap-2.5 py-1.5 border-b border-dark-bg">
            <span>
              {t(`common:statusLabels.${row.status}`)}{' '}
              <small className="text-xs text-text-secondary">{t('forecast.deals', { count: row.count })}</small>
            </span>
            <span className="text-right">
              <small className="text-xs text-text-secondary">
                {t('forecast.weighted', { amount: plainAmount(row.amount), percent: row.percent })}
              </small>
            </span>
            <span className="text-right">{plainAmount(row.weighted)}</span>
          </div>
        ))}
      </div>

      {openCount > 0 && (
        <Link to={`/pipeline?close=${month.bucket}`} className={`${LINK_CLASS} text-primary-dark`}>
          {t('forecast.view', { count: openCount })}
        </Link>
      )}
    </div>
  );
}

export default function SalesForecast() {
  const { t, i18n } = useTranslation('dashboard');
  const [state, setState] = useState<'loading' | 'failed' | 'ready'>('loading');
  const [data, setData] = useState<SalesForecastData | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    // A response that arrives after the card is gone, or after a retry, is dropped.
    let active = true;
    dashboardApi.getForecast().then(
      (res) => {
        if (!active) return;
        setData(res.data.data);
        setState('ready');
      },
      () => { if (active) setState('failed'); },
    );
    return () => { active = false; };
  }, [attempt]);

  const retry = () => {
    setState('loading');
    setAttempt((n) => n + 1);
  };

  const money = (value: number) => t('forecast.money', { amount: plainAmount(value) });
  const heading = <h3 className="text-sm font-semibold text-text-primary">{t('forecast.title')}</h3>;

  if (state === 'loading') {
    return (
      <section className="card">
        {heading}
        <Skeleton rows={3} className="mt-4" />
      </section>
    );
  }

  if (state === 'failed' || !data) {
    return (
      <section className="card">
        {heading}
        <div role="alert" className="flex flex-col items-center gap-3 px-4 py-8 text-center text-text-secondary">
          <p>{t('forecast.loadFailed')}</p>
          <button type="button" className="btn-secondary min-h-[44px] md:min-h-[36px]" onClick={retry}>
            {t('forecast.retry')}
          </button>
        </div>
      </section>
    );
  }

  const language = i18n.resolvedLanguage ?? i18n.language;
  // One scale for all three bars: the largest total or target is the full width.
  const scale = Math.max(
    0,
    ...data.months.map((month) => Math.max(month.projected_amount, month.target_amount ?? 0)),
  );
  const firstOpen = data.months[0]?.open ?? [];
  const rate = (status: ForecastOpenStatus) => firstOpen.find((row) => row.status === status)?.percent ?? 0;
  const left = [
    { key: 'overdue', close: 'overdue', total: data.overdue, className: 'text-red-700' },
    { key: 'undated', close: 'none', total: data.undated, className: 'text-primary-dark' },
    { key: 'later', close: 'later', total: data.later, className: 'text-primary-dark' },
  ].filter((group) => group.total.count > 0);

  return (
    <section className="card">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-xs text-text-secondary">
        {heading}
        <span>
          {t('forecast.rates', {
            negotiating: rate('negotiating'),
            following: rate('following'),
            lead: rate('lead'),
          })}
        </span>
      </div>

      <div className="flex gap-3.5 mt-2.5 text-xs text-text-secondary">
        <span className="inline-flex items-center">
          <i aria-hidden="true" className="inline-block w-2.5 h-2.5 mr-1.5 rounded-sm bg-emerald-600" />
          {t('forecast.legendWon')}
        </span>
        <span className="inline-flex items-center">
          <i aria-hidden="true" className="inline-block w-2.5 h-2.5 mr-1.5 rounded-sm bg-primary" />
          {t('forecast.legendExpected')}
        </span>
        <span className="inline-flex items-center">
          <i aria-hidden="true" className="inline-block w-0.5 h-3 mr-1.5 bg-text-primary" />
          {t('forecast.legendTarget')}
        </span>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-5 xl:gap-7 mt-4">
        {data.months.map((month, index) => (
          <div
            key={month.bucket}
            className={index > 0 ? 'min-w-0 pt-5 border-t border-dark-border xl:pt-0 xl:border-t-0' : 'min-w-0'}
          >
            <MonthBlock month={month} scale={scale} language={language} money={money} t={t} />
          </div>
        ))}
      </div>

      {left.length > 0 && (
        <div className="flex flex-col md:flex-row md:flex-wrap md:items-center gap-x-5 mt-3 pt-2 border-t border-dark-border text-[13px] text-text-secondary">
          <span>{t('forecast.notCounted')}</span>
          {left.map((group) => (
            <Link key={group.key} to={`/pipeline?close=${group.close}`} className={`${LINK_CLASS} ${group.className}`}>
              {t(`forecast.${group.key}`, { count: group.total.count, amount: money(group.total.amount) })}
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}
