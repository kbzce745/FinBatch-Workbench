export type TaskStatus = "PENDING" | "RUNNING" | "SUCCESS" | "FAILED" | "SKIPPED";

export type RunStatus = "PENDING" | "RUNNING" | "SUCCESS" | "PARTIAL_FAILED" | "FAILED";

export interface TaskConfig {
  id: string;
  sort_order?: number;
  name: string;
  description: string;
  estimated_ms: number;
  is_dynamic: boolean;
  estimate_note?: string | null;
  dependencies: string[];
}

export interface TransactionStats {
  total_count: number;
  total_amount: number;
  unique_accounts: number;
  risk_distribution: Record<string, { count: number; amount: number }>;
  type_distribution: Record<string, number>;
  data_source?: string;
}

export interface TaskScheduleItem {
  task_id: string;
  name: string;
  estimated_ms: number;
  dependencies: string[];
  level: number;
  earliest_start_ms: number;
  earliest_finish_ms: number;
  latest_start_ms: number;
  latest_finish_ms: number;
  slack_ms: number;
  scheduled_start_ms: number;
  scheduled_end_ms: number;
  worker_slot: number;
  is_critical: boolean;
  is_effective_critical: boolean;
}

export interface DryRunPlan {
  max_workers: number;
  serial_total_ms: number;
  parallel_total_ms: number;
  theoretical_min_ms: number;
  time_saved_ms: number;
  speedup_ratio: number;
  critical_path: string[];
  cpm_critical_path: string[];
  topo_order: string[];
  schedule: TaskScheduleItem[];
  meta?: {
    tx_count?: number;
  };
}

export interface NodeExecutionState {
  task_id: string;
  name: string;
  estimated_ms: number;
  dependencies: string[];
  status: TaskStatus;
  actual_ms: number | null;
  started_offset_ms: number | null;
  ended_offset_ms: number | null;
  worker_slot: number | null;
  error_message: string | null;
  skip_reason: string | null;
  summary: Record<string, unknown> | null;
  is_dynamic?: boolean;
}

export interface RiskAnomaly {
  tx_id: string;
  account_id: string;
  tx_type: string;
  amount: number;
  risk_level: string;
  tx_time: string;
  matched_rules: string[];
  risk_score: number;
}

export interface RiskReport {
  scanned_count: number;
  flagged_count: number;
  flagged_ratio_pct: number;
  flagged_amount_total: number;
  affected_accounts_count: number;
  scan_elapsed_ms: number;
  rule_breakdown: Array<{ rule: string; count: number }>;
  risk_level_hits: Record<string, number>;
  anomalies: RiskAnomaly[];
}

export interface RunSnapshot {
  run_id: string;
  created_at: string;
  status: RunStatus;
  max_workers: number;
  fail_node_id: string | null;
  serial_estimated_ms: number;
  parallel_estimated_ms: number;
  actual_total_ms: number | null;
  t4_actual_ms: number | null;
  nodes: Record<string, NodeExecutionState>;
  risk_report: RiskReport | null;
}

export interface ExecutionEvent {
  type:
    | "run_started"
    | "node_started"
    | "node_succeeded"
    | "node_failed"
    | "node_skipped"
    | "run_completed";
  run_id: string;
  task_id?: string;
  offset_ms: number;
  message: string;
  status?: RunStatus;
  actual_total_ms?: number;
  node?: NodeExecutionState;
  nodes?: Record<string, NodeExecutionState>;
  risk_report?: RiskReport | null;
}

export interface ApiErrorDetail {
  code: string;
  message: string;
  cycle_path?: string[];
}

export interface ToastMessage {
  id: string;
  variant: "success" | "error" | "warning" | "info";
  title: string;
  description?: string;
}
