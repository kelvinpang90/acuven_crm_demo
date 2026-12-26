// Quotations of one deal (docs/quotation.md 4.3). Response envelope is
// { success, data, message }; we return `res.data.data`.
import axios from 'axios';
import api from './api';
import type {
  ApiError,
  ApiResponse,
  IssuedQuotation,
  Quotation,
  QuotationFieldsInput,
  QuotationList,
  QuotationPrefill,
} from '@/types';

// Status of a failed request, for picking a message; the backend's own
// English message is never shown. null when no answer came back.
export function quotationApiStatus(error: unknown): number | null {
  if (!axios.isAxiosError(error) || !error.response) return null;
  return error.response.status;
}

// The backend's error code, such as "COMPANY_PROFILE_MISSING"; null otherwise.
export function quotationApiCode(error: unknown): string | null {
  if (!axios.isAxiosError(error) || !error.response) return null;
  const body = error.response.data as Partial<ApiError> | undefined;
  return typeof body?.error?.code === 'string' ? body.error.code : null;
}

export const quotationsApi = {
  // Newest first, with the deal for the page title; 404 NOT_FOUND.
  list: async (dealId: string): Promise<QuotationList> => {
    const res = await api.get<ApiResponse<QuotationList>>('/quotations', { params: { deal_id: dealId } });
    return res.data.data;
  },

  prefill: async (dealId: string): Promise<QuotationPrefill> => {
    const res = await api.get<ApiResponse<QuotationPrefill>>('/quotations/prefill', { params: { deal_id: dealId } });
    return res.data.data;
  },

  get: async (id: number): Promise<Quotation> => {
    const res = await api.get<ApiResponse<Quotation>>(`/quotations/${id}`);
    return res.data.data;
  },

  create: async (dealId: string, data: QuotationFieldsInput): Promise<Quotation> => {
    const res = await api.post<ApiResponse<Quotation>>('/quotations', { ...data, deal_id: dealId });
    return res.data.data;
  },

  // The whole draft; 409 QUOTATION_CHANGED when `version` is not the stored one.
  update: async (id: number, data: QuotationFieldsInput, version: number): Promise<Quotation> => {
    const res = await api.put<ApiResponse<Quotation>>(`/quotations/${id}`, { ...data, version });
    return res.data.data;
  },

  remove: async (id: number): Promise<void> => {
    await api.delete(`/quotations/${id}`);
  },

  // 400 COMPANY_PROFILE_MISSING, 409 QUOTATION_CHANGED.
  issue: async (id: number, version: number, updateDealAmount: boolean): Promise<IssuedQuotation> => {
    const res = await api.post<ApiResponse<IssuedQuotation>>(`/quotations/${id}/issue`, {
      version,
      update_deal_amount: updateDealAmount,
    });
    return res.data.data;
  },

  // A new draft of the same deal.
  copy: async (id: number): Promise<Quotation> => {
    const res = await api.post<ApiResponse<Quotation>>(`/quotations/${id}/copy`);
    return res.data.data;
  },

  // Through `api`, so the request carries the login token; only a successful
  // answer is a PDF, a failure rejects and is never saved.
  downloadPdf: async (id: number): Promise<Blob> => {
    const res = await api.get<Blob>(`/quotations/${id}/pdf`, { responseType: 'blob', timeout: 60000 });
    return res.data;
  },
};

// Saves a downloaded PDF under `filename`.
export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}
