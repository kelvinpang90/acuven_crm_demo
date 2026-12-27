import { useDroppable } from '@dnd-kit/core';
import { SortableContext, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { useTranslation } from 'react-i18next';
import { formatMYR } from '@/utils/currency';
import PipelineCard from './PipelineCard';
import type { PipelineStage, PipelineStageDeal } from '@/services/pipeline';

interface Props {
  stage: PipelineStage;
  pendingDealId: string | null;
  returnTo: string;
  // At the highest limit there is no more to load; only a hint is shown (docs/pipeline-filter.md 5.4).
  capped: boolean;
  onEditDeal: (deal: PipelineStageDeal) => void;
  onShowMore: () => void;
}

const STATUS_COLORS: Record<string, string> = {
  lead: 'border-t-blue-500',
  following: 'border-t-cyan-500',
  negotiating: 'border-t-orange-500',
  won: 'border-t-green-500',
  lost: 'border-t-red-500',
};

export default function PipelineColumn({
  stage,
  pendingDealId,
  returnTo,
  capped,
  onEditDeal,
  onShowMore,
}: Props) {
  const { t } = useTranslation('common');
  const { setNodeRef, isOver } = useDroppable({ id: stage.status });
  const colorClass = STATUS_COLORS[stage.status] || 'border-t-gray-500';
  const ids = stage.deals.map((d) => d.id);
  const shown = stage.deals.length;

  return (
    <div
      ref={setNodeRef}
      className={`flex flex-col min-w-[260px] w-full bg-dark-card rounded-lg border border-dark-border border-t-2 ${colorClass} ${
        isOver ? 'ring-1 ring-primary/40' : ''
      }`}
    >
      {/* Header */}
      <div className="p-3 border-b border-dark-border">
        <div className="flex items-center justify-between">
          <h4 className="text-sm font-semibold text-text-primary">
            {t(`statusLabels.${stage.status}`, stage.status)}
          </h4>
          <span className="text-xs text-text-muted bg-dark-hover px-2 py-0.5 rounded-full">
            {stage.count}
          </span>
        </div>
        <p className="text-xs text-text-muted mt-1">
          {formatMYR(stage.total_value)}
        </p>
      </div>

      {/* Cards */}
      <div className="flex-1 p-2 space-y-2 overflow-y-auto max-h-[calc(100vh-380px)]">
        <SortableContext items={ids} strategy={verticalListSortingStrategy}>
          {stage.deals.map((d) => (
            <PipelineCard
              key={d.id}
              deal={d}
              showLostReason={stage.status === 'lost'}
              pending={d.id === pendingDealId}
              returnTo={returnTo}
              onEdit={onEditDeal}
            />
          ))}
        </SortableContext>
        {stage.deals.length === 0 && (
          <p className="text-xs text-text-muted text-center py-4">--</p>
        )}
      </div>

      {/* More than shown: stays at the bottom of the column, outside the scrolling cards */}
      {shown < stage.count && (
        <div className="relative shrink-0 mt-auto px-2 pt-1 pb-2 text-center text-xs text-text-secondary">
          <div className="pointer-events-none absolute inset-x-0 bottom-full h-8 bg-gradient-to-b from-transparent to-dark-card" />
          {capped ? (
            <p className="pt-1">{t('pipelineFilter.capped', { total: stage.count })}</p>
          ) : (
            <>
              <p className="pt-1">{t('pipelineFilter.shown', { total: stage.count, shown })}</p>
              <button
                type="button"
                className="btn-secondary w-full mt-2 text-xs min-h-[44px] md:min-h-[36px]"
                onClick={onShowMore}
              >
                {t('pipelineFilter.showMore')}
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
