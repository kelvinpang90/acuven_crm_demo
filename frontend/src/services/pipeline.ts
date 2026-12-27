import api from './api';
import type { ApiResponse, Deal, DealStatus, LostReason } from '@/types';

export interface PipelineStageDeal {
  id: string;
  contact_id: string;
  contact_name: string;
  contact_company: string | null;
  title: string | null;
  amount: number;
  source: string | null;
  priority: string;
  status: string;
  assigned_to: string | null;
  assigned_to_name: string | null;
  updated_at: string | null;
  lost_reason: LostReason | null;
  lost_note: string | null;
  lost_at: string | null;
  // YYYY-MM-DD or null (docs/sales-forecast.md 4.1).
  expected_close_date: string | null;
  project_id: string | null;
}

export interface PipelineStage {
  status: string;
  count: number;
  total_value: number;
  deals: PipelineStageDeal[];
}

// Owners of the deals the caller can see, unaffected by the filters (docs/pipeline-filter.md 4.2).
export interface PipelineOwner {
  id: string;
  name: string;
  is_active: boolean;
}

export interface PipelineData {
  stages: PipelineStage[];
  owners: PipelineOwner[];
}

// Leave out what is not chosen: the API rejects empty strings (docs/pipeline-filter.md 4.1).
export interface PipelineQuery {
  search?: string;
  owner?: string;
  source?: string;
  priority?: string;
  // One of the close-date groups (docs/sales-forecast.md 4.2, 4.4).
  close?: string;
  limit?: number;
}

export const pipelineApi = {
  getPipeline: (params: PipelineQuery = {}) =>
    api.get<ApiResponse<PipelineData>>('/pipeline', { params }),

  updateDealStatus: (dealId: string, status: DealStatus) =>
    api.put<ApiResponse<unknown>>(`/deals/${dealId}`, { status }),

  markDealLost: (dealId: string, lostReason: LostReason, lostNote: string) =>
    api.put<ApiResponse<Deal>>(`/deals/${dealId}`, {
      status: 'lost',
      lost_reason: lostReason,
      lost_note: lostNote,
    }),
};
