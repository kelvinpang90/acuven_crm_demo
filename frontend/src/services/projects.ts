// Data layer for the (self-contained) project tracking module.
// Talks to the backend project API (/api/projects). Response envelope is
// { success, data, message }; we return `res.data.data` so components get the
// domain object directly.
import axios from 'axios';
import api from './api';
import type { ApiError, ApiResponse, Project, ProjectDealPrefill, ProjectInput } from '@/types';

// Status, error code and fields of a failed request, for picking a message;
// the backend's own English message is never shown.
export function projectApiError(error: unknown): {
  status: number | null;
  code: string | null;
  fields: Record<string, string | null> | null;
} {
  if (!axios.isAxiosError<ApiError>(error) || !error.response) return { status: null, code: null, fields: null };
  const body = error.response.data?.error;
  return { status: error.response.status, code: body?.code ?? null, fields: body?.fields ?? null };
}

export const projectsApi = {
  getProjects: async (): Promise<Project[]> => {
    const res = await api.get<ApiResponse<Project[]>>('/projects');
    return res.data.data;
  },

  // The only call that carries `deal` (the project's source).
  getProject: async (id: string): Promise<Project> => {
    const res = await api.get<ApiResponse<Project>>(`/projects/${encodeURIComponent(id)}`);
    return res.data.data;
  },

  createProject: async (data: ProjectInput): Promise<Project> => {
    const res = await api.post<ApiResponse<Project>>('/projects', data);
    return res.data.data;
  },

  // Prefill for a new project from a won deal; 404 NOT_FOUND, 400 DEAL_NOT_WON.
  getDealPrefill: async (dealId: string): Promise<ProjectDealPrefill> => {
    const res = await api.get<ApiResponse<ProjectDealPrefill>>(`/projects/from-deal/${encodeURIComponent(dealId)}`);
    return res.data.data;
  },

  // 409 PROJECT_EXISTS carries `fields.project_id`; 404 NOT_FOUND, 400 DEAL_NOT_WON.
  createProjectFromDeal: async (dealId: string, data: ProjectInput): Promise<Project> => {
    const res = await api.post<ApiResponse<Project>>(`/projects/from-deal/${encodeURIComponent(dealId)}`, data);
    return res.data.data;
  },

  updateProject: async (id: string, data: Partial<ProjectInput>): Promise<Project> => {
    const res = await api.put<ApiResponse<Project>>(`/projects/${id}`, data);
    return res.data.data;
  },

  deleteProject: async (id: string): Promise<void> => {
    await api.delete<ApiResponse<null>>(`/projects/${id}`);
  },

  // `confirmation` is only required by the backend when this advance lands on
  // step 12 (warranty_active) — see WarrantyConfirmModal.
  advanceStep: async (
    id: string,
    note: string | null = null,
    confirmation?: { satisfaction_score: number; customer_feedback?: string; signature_data: string }
  ): Promise<Project> => {
    const res = await api.post<ApiResponse<Project>>(`/projects/${id}/advance`, { note, ...confirmation });
    return res.data.data;
  },

  // Reset + reseed the demo data relative to now (handy before a demo).
  resetDemo: async (): Promise<void> => {
    await api.post<ApiResponse<{ seeded: number }>>('/projects/seed-demo');
  },
};
