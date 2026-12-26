// Quotations of one deal (docs/quotation.md 4.3). Response envelope is
// { success, data, message }; we return `res.data.data`.
import axios from 'axios';
import api from './api';
import type { ApiResponse, Quotation, QuotationList } from '@/types';

// Status of a failed request, for picking a message; the backend's own
// English message is never shown. null when no answer came back.
export function quotationApiStatus(error: unknown): number | null {
  if (!axios.isAxiosError(error) || !error.response) return null;
  return error.response.status;
}

export const quotationsApi = {
  // Newest first, with the deal for the page title; 404 NOT_FOUND.
  list: async (dealId: string): Promise<QuotationList> => {
    const res = await api.get<ApiResponse<QuotationList>>('/quotations', { params: { deal_id: dealId } });
    return res.data.data;
  },

  get: async (id: number): Promise<Quotation> => {
    const res = await api.get<ApiResponse<Quotation>>(`/quotations/${id}`);
    return res.data.data;
  },

  // Through `api`, so the request carries the login token; only a successful
  // answer is a PDF, a failure rejects and is never saved.
  downloadPdf: async (id: number): Promise<Blob> => {
    const res = await api.get<Blob>(`/quotations/${id}/pdf`, { responseType: 'blob', timeout: 60000 });
    return res.data;
  },
};
