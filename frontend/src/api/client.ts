import type {
  ApiErrorDetail,
  DryRunPlan,
  RunSnapshot,
  TaskConfig,
  TransactionStats,
} from "../types/workbench";

export class WorkbenchApiError extends Error {
  public readonly status: number;
  public readonly detail: ApiErrorDetail;

  constructor(status: number, detail: ApiErrorDetail) {
    super(detail.message);
    this.name = "WorkbenchApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail: ApiErrorDetail =
      payload && typeof payload.detail === "object"
        ? payload.detail
        : {
            code: "HTTP_ERROR",
            message:
              typeof payload?.detail === "string"
                ? payload.detail
                : `请求失败（HTTP ${response.status}）`,
          };
    throw new WorkbenchApiError(response.status, detail);
  }
  return payload as T;
}

export const workbenchApi = {
  getTasks: () =>
    requestJson<{ tasks: TaskConfig[]; stats: TransactionStats }>("/api/tasks"),

  updateTasks: (tasks: TaskConfig[]) =>
    requestJson<{ tasks: TaskConfig[] }>("/api/tasks", {
      method: "PUT",
      body: JSON.stringify({
        tasks: tasks.map((t) => ({
          id: t.id,
          name: t.name,
          description: t.description,
          estimated_ms: t.estimated_ms,
          dependencies: t.dependencies,
        })),
      }),
    }),

  resetTasks: () =>
    requestJson<{ tasks: TaskConfig[] }>("/api/tasks/reset", {
      method: "POST",
    }),

  initData: (txCount: number) =>
    requestJson<{
      transaction_count: number;
      task_count: number;
      stats: TransactionStats;
      tasks: TaskConfig[];
    }>("/api/init", {
      method: "POST",
      body: JSON.stringify({ tx_count: txCount }),
    }),

  importCsv: (filename: string, csvText: string) =>
    requestJson<{
      imported_count: number;
      detected_format: string;
      data_source: string;
      stats: TransactionStats;
      tasks: TaskConfig[];
    }>("/api/transactions/import", {
      method: "POST",
      body: JSON.stringify({ filename, csv_text: csvText }),
    }),

  loadPublicSample: () =>
    requestJson<{
      imported_count: number;
      detected_format: string;
      data_source: string;
      stats: TransactionStats;
      tasks: TaskConfig[];
    }>("/api/transactions/load-public-sample", {
      method: "POST",
    }),

  dryRun: (maxWorkers: number, tasks?: TaskConfig[]) =>
    requestJson<DryRunPlan>("/api/dry-run", {
      method: "POST",
      body: JSON.stringify({
        max_workers: maxWorkers,
        tasks: tasks?.map((t) => ({
          id: t.id,
          name: t.name,
          description: t.description,
          estimated_ms: t.estimated_ms,
          dependencies: t.dependencies,
        })),
      }),
    }),

  startRun: (maxWorkers: number, failNodeId: string | null, tasks?: TaskConfig[]) =>
    requestJson<RunSnapshot>("/api/runs", {
      method: "POST",
      body: JSON.stringify({
        max_workers: maxWorkers,
        fail_node_id: failNodeId,
        tasks: tasks?.map((t) => ({
          id: t.id,
          name: t.name,
          description: t.description,
          estimated_ms: t.estimated_ms,
          dependencies: t.dependencies,
        })),
      }),
    }),

  getRun: (runId: string) => requestJson<RunSnapshot>(`/api/runs/${runId}`),

  listRuns: (limit = 12) =>
    requestJson<{ runs: RunSnapshot[] }>(`/api/runs?limit=${limit}`),
};

export function formatCurrency(amount: number): string {
  return new Intl.NumberFormat("zh-CN", {
    style: "currency",
    currency: "CNY",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(amount);
}

export function formatCompactCurrency(amount: number): string {
  if (amount >= 1e8) {
    return `¥${(amount / 1e8).toFixed(2)} 亿`;
  }
  if (amount >= 1e4) {
    return `¥${(amount / 1e4).toFixed(1)} 万`;
  }
  return formatCurrency(amount);
}

export function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "--";
  return `${Math.round(ms).toLocaleString("en-US")} ms`;
}
