import api from './api';
import type { ApiResponse } from '@/types';

export interface KpiItem {
  key: string;
  value: number;
  change?: number | null;
}

export interface FunnelStage {
  stage: string;
  count: number;
  amount: number;
}

export interface PipelineStage {
  stage: string;
  count: number;
  amount: number;
  last_updated: string | null;
}

export interface LeaderboardEntry {
  rank: number;
  user_id: string;
  user_name: string;
  avatar_url: string | null;
  deal_amount: number;
  deal_count: number;
  win_rate: number;
}

export interface GmvTrendPoint {
  label: string;
  value: number;
}

export interface ForecastTotal {
  count: number;
  amount: number;
}

export type ForecastOpenStatus = 'negotiating' | 'following' | 'lead';

export interface ForecastOpenRow {
  status: ForecastOpenStatus;
  count: number;
  amount: number;
  percent: number;
  weighted: number;
}

export type ForecastMonthBucket = 'this_month' | 'next_month' | 'third_month';

export interface ForecastMonth {
  month: string;
  bucket: ForecastMonthBucket;
  won: ForecastTotal;
  open: ForecastOpenRow[];
  expected_amount: number;
  projected_amount: number;
  target_amount: number | null;
  gap: number | null;
}

export interface SalesForecastData {
  as_of: string;
  months: ForecastMonth[];
  overdue: ForecastTotal;
  later: ForecastTotal;
  undated: ForecastTotal;
}

export const dashboardApi = {
  getAdmin: () =>
    api.get<ApiResponse<{ kpis: KpiItem[]; funnel: FunnelStage[] }>>('/dashboard/admin'),

  getManager: () =>
    api.get<ApiResponse<{ kpis: KpiItem[]; funnel: FunnelStage[] }>>('/dashboard/manager'),

  getSales: () =>
    api.get<ApiResponse<{ kpis: KpiItem[]; pipeline: PipelineStage[] }>>('/dashboard/sales'),

  getLeaderboard: (month: string) =>
    api.get<ApiResponse<{ month: string; entries: LeaderboardEntry[] }>>('/dashboard/leaderboard', { params: { month } }),

  getTeamLeaderboard: (month: string) =>
    api.get<ApiResponse<{ month: string; entries: LeaderboardEntry[] }>>('/dashboard/team-leaderboard', { params: { month } }),

  getGmvTrend: (period: 'month' | 'year') =>
    api.get<ApiResponse<{ period: string; data: GmvTrendPoint[] }>>('/dashboard/gmv-trend', { params: { period } }),

  getForecast: () =>
    api.get<ApiResponse<SalesForecastData>>('/dashboard/forecast'),
};
