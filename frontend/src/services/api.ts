import type {
  DashboardSummary,
  PurchaseOrderDetail,
  PurchaseOrderSummary,
  RunDetail,
  RunSummary,
  StageEvent,
} from '../types/api';

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '';

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data && typeof data.detail === 'string') {
        detail = data.detail;
      }
    } catch {
      // keep default error text
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  listRuns(status?: string): Promise<RunSummary[]> {
    const query = status && status !== 'ALL' ? `?status=${encodeURIComponent(status)}` : '';
    return fetchJson<RunSummary[]>(`/api/runs${query}`);
  },

  getRun(runId: number): Promise<RunDetail> {
    return fetchJson<RunDetail>(`/api/runs/${runId}`);
  },

  getRunEvents(runId: number): Promise<StageEvent[]> {
    return fetchJson<StageEvent[]>(`/api/runs/${runId}/events`);
  },

  getRunDocumentUrl(runId: number): string {
    return `${API_BASE}/api/runs/${runId}/document`;
  },

  listPurchaseOrders(): Promise<PurchaseOrderSummary[]> {
    return fetchJson<PurchaseOrderSummary[]>('/api/purchase-orders');
  },

  getPurchaseOrder(poId: number): Promise<PurchaseOrderDetail> {
    return fetchJson<PurchaseOrderDetail>(`/api/purchase-orders/${poId}`);
  },

  getDashboardSummary(): Promise<DashboardSummary> {
    return fetchJson<DashboardSummary>('/api/dashboard/summary');
  },

  listSamples(): Promise<{ file_name: string; label: string; description: string }[]> {
    return fetchJson<{ file_name: string; label: string; description: string }[]>('/api/samples');
  },

  getSampleDownloadUrl(fileName: string): string {
    return `${API_BASE}/api/samples/${encodeURIComponent(fileName)}`;
  },

  async uploadInvoice(file: File): Promise<{ run_id: number; status: string }> {
    const formData = new FormData();
    formData.append('file', file);
    return fetchJson<{ run_id: number; status: string }>('/api/invoices/upload', {
      method: 'POST',
      body: formData,
    });
  },
};
