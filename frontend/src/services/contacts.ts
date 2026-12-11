import api from './api';
import type {
  ApiResponse,
  PaginatedResponse,
  Contact,
  Activity,
  ContactImportResult,
  DuplicateCheckRequest,
  DuplicateResult,
  AssignSuggestionRequest,
  AssignSuggestionResult,
  ClaimResult,
  ReplyClaim,
} from '@/types';

export interface WhatsAppHandover {
  wa_handover_active: boolean;
  wa_handover_expires_at: string | null;
  wa_handover_updated_at: string | null;
}

export interface ActiveClaim {
  userId: string;
  name: string;
  until: string;
}

// The claim in effect at `now`; an expired one reads as nobody. The name falls
// back to the id once the user is gone.
export function activeClaim(claim: ReplyClaim, now: number): ActiveClaim | null {
  const { reply_claimed_by: userId, reply_claimed_until: until } = claim;
  if (!userId || !until || new Date(until).getTime() <= now) return null;
  return { userId, name: claim.reply_claimed_by_name || userId, until };
}

export interface ContactListParams {
  search?: string;
  industry?: string;
  assigned_to?: string;
  page?: number;
  page_size?: number;
  sort_by?: string;
  order?: string;
  is_archived?: number;
  unassigned?: number;
}

export const contactsApi = {
  getContacts: (params: ContactListParams) =>
    api.get<ApiResponse<PaginatedResponse<Contact>>>('/contacts', { params }),

  getContact: (id: string) =>
    api.get<ApiResponse<Contact>>(`/contacts/${id}`),

  handbackWhatsApp: (id: string) =>
    api.post<ApiResponse<WhatsAppHandover>>(`/contacts/${id}/whatsapp/handback`),

  // The URL carries a one-time login token; never log it.
  createWorkbenchLink: (id: string) =>
    api.post<ApiResponse<{ url: string }>>(`/contacts/${id}/workbench-link`),

  claim: (id: string, takeover = false) =>
    api.post<ApiResponse<ClaimResult>>(`/contacts/${id}/claim`, { takeover }),

  releaseClaim: (id: string) =>
    api.delete<ApiResponse<ReplyClaim>>(`/contacts/${id}/claim`),

  checkDuplicates: (data: DuplicateCheckRequest) =>
    api.post<ApiResponse<DuplicateResult>>('/contacts/duplicate-check', data),

  getAssignSuggestion: (data: AssignSuggestionRequest) =>
    api.post<ApiResponse<AssignSuggestionResult>>('/contacts/assign-suggestion', data),

  getDuplicates: (id: string) =>
    api.get<ApiResponse<DuplicateResult>>(`/contacts/${id}/duplicates`),

  createContact: (data: Partial<Contact>) =>
    api.post<ApiResponse<Contact>>('/contacts', data),

  updateContact: (id: string, data: Partial<Contact>) =>
    api.put<ApiResponse<Contact>>(`/contacts/${id}`, data),

  deleteContact: (id: string) =>
    api.delete<ApiResponse<null>>(`/contacts/${id}`),

  archiveContact: (id: string, is_archived: boolean) =>
    api.patch<ApiResponse<Contact>>(`/contacts/${id}/archive`, { is_archived: is_archived ? 1 : 0 }),

  importContacts: (
    file: File,
    options?: { autoAssign?: boolean; assignStrategy?: string; columnMap?: string; skipDuplicates?: boolean },
  ) => {
    const formData = new FormData();
    formData.append('file', file);
    if (options?.autoAssign) {
      formData.append('auto_assign', 'true');
      formData.append('assign_strategy', options.assignStrategy ?? 'rules');
    }
    if (options?.columnMap) {
      formData.append('column_map', options.columnMap);
    }
    if (options?.skipDuplicates !== undefined) {
      formData.append('skip_duplicates', options.skipDuplicates ? 'true' : 'false');
    }
    return api.post<ApiResponse<ContactImportResult>>('/contacts/import', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },

  downloadTemplate: () =>
    api.get('/contacts/import/template', { responseType: 'blob' }),

  getActivities: (contactId: string) =>
    api.get<ApiResponse<Activity[]>>(`/contacts/${contactId}/activities`),

  createActivity: (contactId: string, data: { deal_id: string; type: string; content?: string; follow_date?: string }) =>
    api.post<ApiResponse<Activity>>(`/contacts/${contactId}/activities`, data),
};
