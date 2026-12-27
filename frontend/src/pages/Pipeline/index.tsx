import { useState, useEffect, useMemo, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { NavigationType, useLocation, useNavigate, useNavigationType } from 'react-router-dom';
import {
  DndContext,
  DragEndEvent,
  PointerSensor,
  useSensor,
  useSensors,
  closestCorners,
} from '@dnd-kit/core';
import {
  pipelineApi,
  type PipelineOwner,
  type PipelineQuery,
  type PipelineStage,
  type PipelineStageDeal,
} from '@/services/pipeline';
import { useAuthStore } from '@/store/authStore';
import type { Deal, DealStatus } from '@/types';
import PipelineColumn from './PipelineColumn';
import PipelineFilters, {
  CLOSE_BUCKETS,
  OWNER_MAX,
  PRIORITIES,
  SEARCH_MAX,
  SOURCES,
  type PipelineFilterValues,
  type PipelineSelectField,
} from './PipelineFilters';
import DealEditModal from './DealEditModal';
import LostReasonDialog from './LostReasonDialog';
import Skeleton from '@/components/common/Skeleton';

// docs/pipeline-filter.md 5.4.
const FIRST_LIMIT = 100;
const LIMIT_STEP = 100;
const MAX_LIMIT = 500;

// Marks a URL replaced by this page's own filters, so the search box keeps what is being typed (5.3).
const OWN_CHANGE = 'pipelineFilterOwn';

type Role = 'admin' | 'manager' | 'sales' | undefined;

// Values the page does not accept count as not chosen and stay in the URL until the next change (5.2, 10.4).
function readFilters(search: string, role: Role): PipelineFilterValues {
  const params = new URLSearchParams(search);
  const owner = params.get('owner') ?? '';
  const source = params.get('source') ?? '';
  const priority = params.get('priority') ?? '';
  const close = params.get('close') ?? '';
  return {
    q: (params.get('q') ?? '').slice(0, SEARCH_MAX),
    owner: (role === 'manager' || role === 'admin') && owner.length <= OWNER_MAX ? owner : '',
    source: SOURCES.includes(source) || source === 'none' ? source : '',
    priority: PRIORITIES.includes(priority) ? priority : '',
    close: CLOSE_BUCKETS.includes(close) ? close : '',
  };
}

// Only what is chosen is sent; a search of blanks counts as none.
function toQuery(f: PipelineFilterValues): PipelineQuery {
  return {
    search: f.q.trim() || undefined,
    owner: f.owner || undefined,
    source: f.source || undefined,
    priority: f.priority || undefined,
    close: f.close || undefined,
  };
}

// The search text goes in as typed; trimming is the backend's job (5.2).
function toSearch(f: PipelineFilterValues): string {
  const params = new URLSearchParams();
  if (f.q) params.set('q', f.q);
  if (f.owner) params.set('owner', f.owner);
  if (f.source) params.set('source', f.source);
  if (f.priority) params.set('priority', f.priority);
  if (f.close) params.set('close', f.close);
  const s = params.toString();
  return s ? `?${s}` : '';
}

interface LoadMark {
  starts: number;
  pending: boolean;
}

export default function PipelinePage() {
  const { t } = useTranslation('common');
  const location = useLocation();
  const navigate = useNavigate();
  const navigationType = useNavigationType();
  const user = useAuthStore((s) => s.user);
  const role = user?.role;
  // Until the profile is in, it is unknown whether owner in the URL counts (5.3).
  const ready = !!user;

  const filters = useMemo(() => readFilters(location.search, role), [location.search, role]);
  const filterKey = JSON.stringify(toQuery(filters));

  // limit belongs to the filters: new filters start again from 100, in the same render, so one request (5.3).
  const [limitFor, setLimitFor] = useState({ key: filterKey, limit: FIRST_LIMIT });
  if (limitFor.key !== filterKey) setLimitFor({ key: filterKey, limit: FIRST_LIMIT });
  const limit = limitFor.key === filterKey ? limitFor.limit : FIRST_LIMIT;

  // Remount the search box on every new location except this page's own replace (5.3).
  const [seenKey, setSeenKey] = useState(location.key);
  const [searchKey, setSearchKey] = useState(0);
  if (seenKey !== location.key) {
    setSeenKey(location.key);
    const state = location.state as Record<string, unknown> | null;
    const own = navigationType === NavigationType.Replace && state?.[OWN_CHANGE] === true;
    if (!own) setSearchKey((k) => k + 1);
  }

  const [view, setView] = useState<'skeleton' | 'board' | 'failed'>('skeleton');
  const [busy, setBusy] = useState(false);
  const [stages, setStages] = useState<PipelineStage[]>([]);
  const [owners, setOwners] = useState<PipelineOwner[] | null>(null);
  // The filters and limit the board on screen was loaded with.
  const [shownWith, setShownWith] = useState({ filtered: false, close: false, limit: FIRST_LIMIT });
  const [refresh, setRefresh] = useState(0);
  const [editingDeal, setEditingDeal] = useState<PipelineStageDeal | null>(null);
  const [pendingLost, setPendingLost] = useState<PipelineStageDeal | null>(null);

  const requestSeq = useRef(0);
  const loadStarts = useRef(0);
  const loadPending = useRef(false);
  const lostMark = useRef<LoadMark | null>(null);
  const lostReloaded = useRef(false);

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } })
  );

  // Every reload goes through the refresh count, never through a load function holding old filters.
  const reload = () => setRefresh((n) => n + 1);

  // The only place that loads: filters, limit and the refresh count decide when.
  useEffect(() => {
    if (!ready) return;
    const seq = ++requestSeq.current;
    loadStarts.current += 1;
    loadPending.current = true;
    const query = JSON.parse(filterKey) as PipelineQuery;
    const filtered = Object.keys(query).length > 0;
    const close = !!query.close;
    setBusy(true);
    setView((v) => (v === 'failed' ? 'skeleton' : v));
    pipelineApi.getPipeline({ ...query, limit }).then(
      (res) => {
        // Only the latest request counts; an earlier one arriving late is dropped.
        if (seq !== requestSeq.current) return;
        loadPending.current = false;
        setStages(res.data.data.stages);
        setOwners(res.data.data.owners ?? []);
        setShownWith({ filtered, close, limit });
        setView('board');
        setBusy(false);
      },
      () => {
        if (seq !== requestSeq.current) return;
        loadPending.current = false;
        setView('failed');
        setBusy(false);
      },
    );
  }, [ready, filterKey, limit, refresh]);

  // A load running or started between the drop and the save's return may hold the old position (5.3).
  const markLoads = (): LoadMark => ({ starts: loadStarts.current, pending: loadPending.current });
  const overlapped = (mark: LoadMark) => mark.pending || loadStarts.current !== mark.starts;
  const reloadIfOverlapped = (mark: LoadMark) => {
    if (overlapped(mark)) reload();
  };

  const writeFilters = (next: PipelineFilterValues) => {
    navigate(
      { pathname: '/pipeline', search: toSearch(next) },
      { replace: true, state: { [OWN_CHANGE]: true } },
    );
  };

  // No mark: the search box is remounted so text not yet sent is dropped too (5.3).
  const clearFilters = () => {
    navigate({ pathname: '/pipeline', search: '' }, { replace: true });
  };

  const handleSearch = (q: string) => writeFilters({ ...filters, q });
  const handleSelect = (field: PipelineSelectField, value: string) =>
    writeFilters({ ...filters, [field]: value });

  const handleShowMore = () =>
    setLimitFor({ key: filterKey, limit: Math.min(limit + LIMIT_STEP, MAX_LIMIT) });

  const handleDragEnd = async (event: DragEndEvent) => {
    const { active, over } = event;
    if (!over) return;

    const dealId = active.id as string;

    const validStatuses = stages.map((s) => s.status);
    let targetStatus = over.id as string;
    if (!validStatuses.includes(targetStatus)) {
      const targetStage = stages.find((s) =>
        s.deals.some((d) => d.id === targetStatus)
      );
      if (!targetStage) return;
      targetStatus = targetStage.status;
    }

    const sourceStage = stages.find((s) =>
      s.deals.some((d) => d.id === dealId)
    );
    if (!sourceStage || sourceStage.status === targetStatus) return;

    const deal = sourceStage.deals.find((d) => d.id === dealId);
    if (!deal) return;

    // Lost needs a reason first; the card stays where it is until the save succeeds.
    if (targetStatus === 'lost') {
      setPendingLost(deal);
      return;
    }

    const mark = markLoads();

    // Optimistic update; leaving lost clears the reason on the server too.
    moveDeal(deal, {
      ...deal,
      status: targetStatus,
      lost_reason: null,
      lost_note: null,
      lost_at: null,
    });

    try {
      await pipelineApi.updateDealStatus(dealId, targetStatus as DealStatus);
      // A won deal no longer matches a board loaded with close, so load once either way
      // (docs/sales-forecast.md 5.4 and 10.5).
      if (targetStatus === 'won' && shownWith.close) reload();
      else reloadIfOverlapped(mark);
    } catch {
      reload();
    }
  };

  // Counts move by one: a column may hold more deals than it shows (5.4).
  const moveDeal = (deal: PipelineStageDeal, updated: PipelineStageDeal) => {
    setStages((prev) => {
      const fromStatus = prev.find((s) => s.deals.some((d) => d.id === deal.id))?.status;
      if (!fromStatus || fromStatus === updated.status) return prev;
      return prev.map((s) => {
        if (s.status === fromStatus) {
          return {
            ...s,
            count: s.count - 1,
            total_value: s.total_value - deal.amount,
            deals: s.deals.filter((d) => d.id !== deal.id),
          };
        }
        if (s.status === updated.status) {
          return {
            ...s,
            count: s.count + 1,
            total_value: s.total_value + updated.amount,
            deals: [...s.deals, updated],
          };
        }
        return s;
      });
    });
  };

  const handleLostSaveStart = () => {
    lostMark.current = markLoads();
    lostReloaded.current = false;
  };

  const handleLostSaveEnd = () => {
    const mark = lostMark.current;
    lostMark.current = null;
    lostReloaded.current = !!mark && overlapped(mark);
    if (lostReloaded.current) reload();
  };

  const handleLostSaved = (saved: Deal) => {
    const deal = pendingLost;
    setPendingLost(null);
    if (!deal) return;
    moveDeal(deal, {
      ...deal,
      status: 'lost',
      lost_reason: saved.lost_reason,
      lost_note: saved.lost_note,
      lost_at: saved.lost_at,
    });
    // Same as won; skipped when the save's end has already reloaded (docs/sales-forecast.md 10.5).
    if (shownWith.close && !lostReloaded.current) reload();
  };

  const handleLostCancel = (failedBefore: boolean) => {
    setPendingLost(null);
    // An earlier attempt may have reached the server (e.g. a timeout), so show what is stored.
    if (failedBefore) reload();
  };

  const total = stages.reduce((n, s) => n + s.count, 0);
  const returnTo = `/pipeline${location.search}`;

  return (
    <div>
      <h1 className="text-2xl font-bold text-text-primary mb-4">{t('nav.pipeline')}</h1>

      {!ready ? (
        <Skeleton rows={6} />
      ) : (
        <>
          <PipelineFilters
            values={filters}
            showOwner={role === 'manager' || role === 'admin'}
            showUnassigned={role === 'admin'}
            owners={owners}
            searchKey={searchKey}
            onSearch={handleSearch}
            onSelect={handleSelect}
          />

          {view === 'skeleton' && <Skeleton rows={6} />}

          {view === 'failed' && (
            <div role="alert" className="flex flex-col items-center gap-3 px-4 py-16 text-center text-text-secondary">
              <p>{t('pipelineFilter.loadFailed')}</p>
              <button type="button" className="btn-secondary min-h-[44px] md:min-h-[36px]" onClick={reload}>
                {t('pipelineFilter.retry')}
              </button>
            </div>
          )}

          {view === 'board' && (
            <div className={`transition-opacity ${busy ? 'opacity-50' : ''}`} aria-busy={busy}>
              {shownWith.filtered && total > 0 && (
                <div role="status" className="flex items-center gap-3 -mt-2 mb-1 md:-mt-1 md:mb-3 text-[13px] text-text-secondary">
                  <span>{t('pipelineFilter.found', { count: total })}</span>
                  <button
                    type="button"
                    className="text-primary font-medium min-h-[44px] md:min-h-0"
                    onClick={clearFilters}
                  >
                    {t('pipelineFilter.clear')}
                  </button>
                </div>
              )}

              {shownWith.filtered && total === 0 ? (
                <div role="status" className="flex flex-col items-center gap-3 px-4 py-16 text-center text-text-muted">
                  <svg className="w-12 h-12 opacity-40" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M20 13V6a2 2 0 00-2-2H6a2 2 0 00-2 2v7m16 0v5a2 2 0 01-2 2H6a2 2 0 01-2-2v-5m16 0h-2.586a1 1 0 00-.707.293l-2.414 2.414a1 1 0 01-.707.293h-3.172a1 1 0 01-.707-.293l-2.414-2.414A1 1 0 006.586 13H4" />
                  </svg>
                  <p>{t('pipelineFilter.noMatch')}</p>
                  <button type="button" className="btn-secondary min-h-[44px] md:min-h-[36px]" onClick={clearFilters}>
                    {t('pipelineFilter.clear')}
                  </button>
                </div>
              ) : (
                <DndContext
                  sensors={sensors}
                  collisionDetection={closestCorners}
                  onDragEnd={handleDragEnd}
                >
                  {/* While loading, the old board stays but cards cannot be clicked or dragged */}
                  <div className={`flex gap-3 overflow-x-auto pb-4 ${busy ? 'pointer-events-none' : ''}`}>
                    {stages.map((stage) => (
                      <PipelineColumn
                        key={stage.status}
                        stage={stage}
                        pendingDealId={pendingLost?.id ?? null}
                        returnTo={returnTo}
                        capped={shownWith.limit >= MAX_LIMIT}
                        onEditDeal={setEditingDeal}
                        onShowMore={handleShowMore}
                      />
                    ))}
                  </div>
                </DndContext>
              )}
            </div>
          )}
        </>
      )}
      {editingDeal && (
        <DealEditModal
          deal={editingDeal}
          onClose={() => setEditingDeal(null)}
          onSave={() => { setEditingDeal(null); reload(); }}
        />
      )}
      {pendingLost && (
        <LostReasonDialog
          key={pendingLost.id}
          deal={pendingLost}
          onCancel={handleLostCancel}
          onSaved={handleLostSaved}
          onSaveStart={handleLostSaveStart}
          onSaveEnd={handleLostSaveEnd}
        />
      )}
    </div>
  );
}
