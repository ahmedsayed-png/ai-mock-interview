import { apiRequest } from './api';
import { ApiManagementOverview, ManagedKeyItem } from '../types/apiManagement';

export const apiManagementApi = {
  async getOverview(): Promise<ApiManagementOverview> {
    return apiRequest<ApiManagementOverview>('/api/v1/admin/api-management/overview', {
      method: 'GET',
    });
  },

  async updateKey(
    keyId: string,
    payload: { enabled?: boolean; token_budget?: number }
  ): Promise<ManagedKeyItem> {
    return apiRequest<ManagedKeyItem>(`/api/v1/admin/api-management/keys/${encodeURIComponent(keyId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  async updateConfig(payload: {
    warning_pct?: number;
    critical_pct?: number;
    stop_pct?: number;
    max_retries?: number;
    provider_priority?: string[];
    model_fallback_order?: string[];
  }): Promise<ApiManagementOverview['config']> {
    return apiRequest('/api/v1/admin/api-management/config', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },
};
