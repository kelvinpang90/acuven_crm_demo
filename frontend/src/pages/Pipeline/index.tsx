import { useState, useEffect, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import {
  DndContext,
  DragEndEvent,
  PointerSensor,
  useSensor,
  useSensors,
  closestCorners,
} from '@dnd-kit/core';
import { pipelineApi, type PipelineStage, type PipelineStageDeal } from '@/services/pipeline';
import type { Deal, DealStatus } from '@/types';
import PipelineColumn from './PipelineColumn';
import DealEditModal from './DealEditModal';
import LostReasonDialog from './LostReasonDialog';
import Skeleton from '@/components/common/Skeleton';

export default function PipelinePage() {
  const { t } = useTranslation('common');
  const [stages, setStages] = useState<PipelineStage[]>([]);
  const [loading, setLoading] = useState(true);
  const [editingDeal, setEditingDeal] = useState<PipelineStageDeal | null>(null);
  const [pendingLost, setPendingLost] = useState<PipelineStageDeal | null>(null);

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } })
  );

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await pipelineApi.getPipeline();
      setStages(res.data.data.stages);
    } catch { /* ignore */ }
    setLoading(false);
  }, []);

  useEffect(() => { load(); }, [load]);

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
    } catch {
      load();
    }
  };

  const moveDeal = (deal: PipelineStageDeal, updated: PipelineStageDeal) => {
    setStages((prev) => {
      const fromStatus = prev.find((s) => s.deals.some((d) => d.id === deal.id))?.status;
      if (!fromStatus || fromStatus === updated.status) return prev;
      return prev.map((s) => {
        if (s.status === fromStatus) {
          const filtered = s.deals.filter((d) => d.id !== deal.id);
          return {
            ...s,
            count: filtered.length,
            total_value: s.total_value - deal.amount,
            deals: filtered,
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
  };

  const handleLostCancel = (failedBefore: boolean) => {
    setPendingLost(null);
    // An earlier attempt may have reached the server (e.g. a timeout), so show what is stored.
    if (failedBefore) load();
  };

  return (
    <div>
      <h1 className="text-2xl font-bold text-text-primary mb-4">{t('nav.pipeline')}</h1>

      {loading ? (
        <Skeleton rows={6} />
      ) : (
        <DndContext
          sensors={sensors}
          collisionDetection={closestCorners}
          onDragEnd={handleDragEnd}
        >
          <div className="flex gap-3 overflow-x-auto pb-4">
            {stages.map((stage) => (
              <PipelineColumn
                key={stage.status}
                stage={stage}
                pendingDealId={pendingLost?.id ?? null}
                onEditDeal={setEditingDeal}
              />
            ))}
          </div>
        </DndContext>
      )}
      {editingDeal && (
        <DealEditModal
          deal={editingDeal}
          onClose={() => setEditingDeal(null)}
          onSave={() => { setEditingDeal(null); load(); }}
        />
      )}
      {pendingLost && (
        <LostReasonDialog
          key={pendingLost.id}
          deal={pendingLost}
          onCancel={handleLostCancel}
          onSaved={handleLostSaved}
        />
      )}
    </div>
  );
}
