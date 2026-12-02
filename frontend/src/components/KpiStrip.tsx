import { formatCompactCurrency, formatMs } from "../api/client";
import type { DryRunPlan, RiskReport, RunSnapshot } from "../types/workbench";

interface KpiStripProps {
  plan: DryRunPlan | null;
  cyclePath: string[] | null;
  activeRun: RunSnapshot | null;
  riskReport: RiskReport | null;
  elapsedLiveMs: number;
}

export function KpiStrip({
  plan,
  cyclePath,
  activeRun,
  riskReport,
  elapsedLiveMs,
}: KpiStripProps) {
  const savedPct =
    plan && plan.serial_total_ms > 0
      ? Math.round((plan.time_saved_ms / plan.serial_total_ms) * 100)
      : 0;

  const usedWorkers = plan
    ? new Set(plan.schedule.map((item) => item.worker_slot)).size
    : 0;
  const hasIdleWorkers = Boolean(
    plan &&
      plan.parallel_total_ms === plan.theoretical_min_ms &&
      plan.max_workers > usedWorkers,
  );
  const workerBottleneckMs = plan
    ? Math.max(0, plan.parallel_total_ms - plan.theoretical_min_ms)
    : 0;

  const nodes = activeRun ? Object.values(activeRun.nodes) : [];
  const successCount = nodes.filter((n) => n.status === "SUCCESS").length;
  const failedCount = nodes.filter((n) => n.status === "FAILED").length;
  const skippedCount = nodes.filter((n) => n.status === "SKIPPED").length;

  const displayedActualMs =
    activeRun?.status === "RUNNING"
      ? elapsedLiveMs
      : activeRun?.actual_total_ms ?? null;

  const deltaMs =
    displayedActualMs !== null && activeRun && activeRun.status !== "RUNNING"
      ? displayedActualMs - activeRun.parallel_estimated_ms
      : null;

  return (
    <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {/* Card 1: Serial vs Parallel Dry-Run */}
      <div className="rounded-xl border border-slate-200/90 bg-white px-4 py-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium text-slate-500">
            并行 vs 串行预估耗时
          </span>
          {plan && (
            <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 ring-1 ring-inset ring-emerald-200 font-mono-num">
              {plan.speedup_ratio.toFixed(2)}× · 省 {savedPct}%
            </span>
          )}
        </div>
        <div className="mt-1.5 flex items-baseline gap-2.5">
          <span className="text-xl font-bold tracking-tight text-slate-900 font-mono-num">
            {plan ? formatMs(plan.parallel_total_ms) : "--"}
          </span>
          <span className="text-xs text-slate-400 font-mono-num">
            串行 {plan ? formatMs(plan.serial_total_ms) : "--"}
          </span>
        </div>
        <p className="mt-1 truncate text-[11px] text-slate-500 font-mono-num">
          {!plan
            ? "等待调度评估"
            : hasIdleWorkers
              ? `已达拓扑理论最优 · 峰值仅需 ${usedWorkers} 并发（多余 ${plan.max_workers - usedWorkers} 槽闲置）`
              : workerBottleneckMs > 0
                ? `受并发上限约束 · 理论最优 ${formatMs(plan.theoretical_min_ms)}（增配可再省 ${formatMs(workerBottleneckMs)}）`
                : `理论最优 ${formatMs(plan.theoretical_min_ms)} · 节省 ${formatMs(plan.time_saved_ms)}`}
        </p>
      </div>

      {/* Card 2: Critical Path / Cycle Alert */}
      <div
        className={`rounded-xl border px-4 py-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)] transition-colors ${
          cyclePath
            ? "border-rose-300 bg-rose-50/70"
            : "border-slate-200/90 bg-white"
        }`}
      >
        <div className="flex items-center justify-between">
          <span
            className={`text-xs font-medium ${
              cyclePath ? "text-rose-700" : "text-slate-500"
            }`}
          >
            {cyclePath ? "环检测异常（阻断调度）" : "关键路径 (Critical Path)"}
          </span>
          {!cyclePath && plan && (
            <span className="text-[10px] font-medium text-amber-700 font-mono-num">
              {plan.critical_path.length} 节点瓶颈链
            </span>
          )}
        </div>

        {cyclePath ? (
          <>
            <div className="mt-1.5 truncate text-sm font-bold text-rose-700 font-mono-num">
              {cyclePath.join(" → ")}
            </div>
            <p className="mt-1 text-[11px] text-rose-600">
              存在循环依赖，请在「拓扑 / 耗时配置」中解除环路
            </p>
          </>
        ) : (
          <>
            <div className="mt-1.5 flex flex-wrap items-center gap-1">
              {plan?.critical_path.map((tid, idx) => (
                <span key={`${tid}-${idx}`} className="flex items-center gap-1">
                  <span className="rounded-md bg-amber-50 px-1.5 py-0.5 text-xs font-semibold text-amber-800 ring-1 ring-inset ring-amber-300/80 font-mono-num">
                    {tid}
                  </span>
                  {idx < plan.critical_path.length - 1 && (
                    <span className="text-[10px] text-slate-400">→</span>
                  )}
                </span>
              )) ?? <span className="text-sm text-slate-400">--</span>}
            </div>
            <p className="mt-1 truncate text-[11px] text-slate-500 font-mono-num">
              {plan && plan.cpm_critical_path.join(",") !== plan.critical_path.join(",")
                ? `理论无并发受限路径：${plan.cpm_critical_path.join(" → ")}`
                : "决定整体最快完成时间的核心任务链路"}
            </p>
          </>
        )}
      </div>

      {/* Card 3: Live Execution Progress & Actual vs Estimated */}
      <div className="rounded-xl border border-slate-200/90 bg-white px-4 py-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium text-slate-500">
            实时执行耗时监控
          </span>
          {activeRun && (
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ring-1 ring-inset ${
                activeRun.status === "RUNNING"
                  ? "bg-blue-50 text-blue-700 ring-blue-200"
                  : activeRun.status === "SUCCESS"
                    ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                    : "bg-rose-50 text-rose-700 ring-rose-200"
              }`}
            >
              {activeRun.status === "RUNNING"
                ? "执行中"
                : activeRun.status === "SUCCESS"
                  ? "全部完成"
                  : "已触发熔断"}
            </span>
          )}
        </div>
        <div className="mt-1.5 flex items-baseline gap-2.5">
          <span className="text-xl font-bold tracking-tight text-slate-900 font-mono-num">
            {displayedActualMs !== null ? formatMs(displayedActualMs) : "待启动"}
          </span>
          {deltaMs !== null && (
            <span
              className={`text-xs font-medium font-mono-num ${
                deltaMs <= 120 ? "text-emerald-600" : "text-amber-600"
              }`}
            >
              {deltaMs >= 0 ? `+${deltaMs} ms` : `${deltaMs} ms`} vs 预估
            </span>
          )}
        </div>
        <div className="mt-1 flex items-center gap-3 text-[11px] font-medium font-mono-num text-slate-500">
          <span className="text-emerald-600">成功 {successCount}</span>
          <span className="text-rose-600">失败 {failedCount}</span>
          <span className="text-amber-600">熔断 {skippedCount}</span>
        </div>
      </div>

      {/* Card 4: T4 Risk Engine Scan Summary */}
      <div className="rounded-xl border border-slate-200/90 bg-white px-4 py-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium text-slate-500">
            T4 高风险规则命中摘要
          </span>
          {riskReport && (
            <span className="rounded-full bg-rose-50 px-2 py-0.5 text-[10px] font-semibold text-rose-700 ring-1 ring-inset ring-rose-200 font-mono-num">
              检出率 {riskReport.flagged_ratio_pct.toFixed(2)}%
            </span>
          )}
        </div>
        <div className="mt-1.5 flex items-baseline gap-2.5">
          <span className="text-xl font-bold tracking-tight text-slate-900 font-mono-num">
            {riskReport ? `${riskReport.flagged_count} 笔` : "--"}
          </span>
          <span className="text-xs font-semibold text-rose-600 font-mono-num">
            {riskReport ? formatCompactCurrency(riskReport.flagged_amount_total) : "待 T4 执行"}
          </span>
        </div>
        <p className="mt-1 text-[11px] text-slate-500 font-mono-num">
          {riskReport
            ? `扫描 ${riskReport.scanned_count.toLocaleString("en-US")} 笔 · 涉及 ${riskReport.affected_accounts_count} 个账户 (${riskReport.scan_elapsed_ms} ms)`
            : "启动调度后将实时扫描全量交易流水"}
        </p>
      </div>
    </section>
  );
}
