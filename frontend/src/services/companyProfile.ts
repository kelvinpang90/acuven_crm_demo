import api from './api';
import type { ApiResponse, CompanyProfile, CompanyProfileInput } from '@/types';

export const companyProfileApi = {
  get: () =>
    api.get<ApiResponse<CompanyProfile>>('/company-profile'),

  replace: (data: CompanyProfileInput) =>
    api.put<ApiResponse<CompanyProfile>>('/company-profile', data),
};
