import { ChevronDown } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { formatCompactCurrency, formatCurrency, formatMs } from "../api/client";
import type {
  ExecutionEvent,
  RiskReport,
  RunSnapshot,
} from "../types/workbench";

interface RiskResultPanelProps {
  riskReport: RiskReport | null;
  activeRun: RunSnapshot | null;
  events: ExecutionEvent[];
  runHistory: RunSnapshot[];
  onSelectHistoryRun: (run: RunSnapshot) => void;
  onExportReport: (runId: string, format: "csv" | "md" | "json") => void;
}

type ActiveTab = "risk" | "logs" | "history";

const RISK_LEVEL_BADGE: Record<string, string> = {
  高: "bg-rose-50 text-rose-700 ring-1 ring-inset ring-rose-200",
  中: "bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-200",
  低: "bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-200",
};

const TX_TYPE_BADGE: Record<string, string> = {
  买入: "bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-200",
  卖出: "bg-blue-50 text-blue-700 ring-1 ring-inset ring-blue-200",
  转账: "bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-200",
};

export function RiskResultPanel({
  riskReport,
  activeRun,
  events,
  runHistory,
  onSelectHistoryRun,
  onExportReport,
}: RiskResultPanelProps) {
  const [activeTab, setActiveTab] = useState<ActiveTab>("risk");
  const [selectedRule, setSelectedRule] = useState<string>("ALL");
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const logEndRef = useRef<HTMLDivElement | null>(null);
  const exportMenuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!exportMenuOpen) return;
    const handleMouseDown = (e: MouseEvent) => {
      if (exportMenuRef.current && !exportMenuRef.current.contains(e.target as Node)) {
        setExportMenuOpen(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setExportMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handleMouseDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleMouseDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [exportMenuOpen]);

  useEffect(() => {
    if (activeTab === "logs") {
      logEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [events.length, activeTab]);

  useEffect(() => {
    setSelectedRule("ALL");
  }, [riskReport]);

  const filteredAnomalies = useMemo(() => {
    if (!riskReport) return [];
    if (selectedRule === "ALL") return riskReport.anomalies;
    return riskReport.anomalies.filter((a) => a.matched_rules.includes(selectedRule));
  }, [riskReport, selectedRule]);

  const t4Status = activeRun?.nodes?.T4?.status;
  const t6Status = activeRun?.nodes?.T6?.status;
  const canExportArchive = Boolean(activeRun && t6Status === "SUCCESS");

  return (
    <aside className="flex min-h-[380px] flex-1 flex-col overflow-hidden rounded-xl border border-slate-200/90 bg-white shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
      {/* Clean Typographic Tabs */}
      <div className="flex items-center justify-between border-b border-slate-100 px-3.5 pt-2.5">
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setActiveTab("risk")}
            className={`flex items-center gap-1.5 border-b-2 px-2.5 pb-2.5 text-xs font-semibold transition-colors ${
              activeTab === "risk"
                ? "border-blue-600 text-blue-600"
                : "border-transparent text-slate-500 hover:text-slate-800"
            }`}
          >
            <span>T4 风控明细</span>
            {riskReport && (
              <span className="rounded-full bg-rose-50 px-1.5 py-0.2 text-[10px] font-semibold text-rose-700 font-mono-num">
                {riskReport.flagged_count}
              </span>
            )}
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("logs")}
            className={`flex items-center gap-1.5 border-b-2 px-2.5 pb-2.5 text-xs font-semibold transition-colors ${
              activeTab === "logs"
                ? "border-blue-600 text-blue-600"
                : "border-transparent text-slate-500 hover:text-slate-800"
            }`}
          >
            <span>调度事件流</span>
            {events.length > 0 && (
              <span className="rounded-full bg-slate-100 px-1.5 py-0.2 text-[10px] font-semibold text-slate-600 font-mono-num">
                {events.length}
              </span>
            )}
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("history")}
            className={`flex items-center gap-1.5 border-b-2 px-2.5 pb-2.5 text-xs font-semibold transition-colors ${
              activeTab === "history"
                ? "border-blue-600 text-blue-600"
                : "border-transparent text-slate-500 hover:text-slate-800"
            }`}
          >
            <span>历史批次</span>
          </button>
        </div>

        <div className="flex items-center gap-2 pb-2">
          {canExportArchive && activeRun ? (
            <div ref={exportMenuRef} className="relative">
              <button
                type="button"
                onClick={() => setExportMenuOpen((v) => !v)}
                className="flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700 transition-colors hover:border-blue-300 hover:bg-blue-50/60 hover:text-blue-700"
              >
                <span>导出归档报表</span>
                <ChevronDown className="h-3 w-3 text-slate-400" />
              </button>
              {exportMenuOpen && (
                <div className="absolute right-0 top-full z-20 mt-1 w-48 rounded-xl border border-slate-200 bg-white p-1 shadow-[0_12px_32px_rgba(15,23,42,0.12)]">
                  <button
                    type="button"
                    onClick={() => {
                      setExportMenuOpen(false);
                      onExportReport(activeRun.run_id, "csv");
                    }}
                    className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-xs text-slate-700 hover:bg-slate-100"
                  >
                    <span>Excel 异常明细</span>
                    <span className="font-mono-num text-[10px] text-slate-400">.csv</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setExportMenuOpen(false);
                      onExportReport(activeRun.run_id, "md");
                    }}
                    className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-xs text-slate-700 hover:bg-slate-100"
                  >
                    <span>完整审计报告</span>
                    <span className="font-mono-num text-[10px] text-slate-400">.md</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setExportMenuOpen(false);
                      onExportReport(activeRun.run_id, "json");
                    }}
                    className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-xs text-slate-700 hover:bg-slate-100"
                  >
                    <span>结构化归档数据</span>
                    <span className="font-mono-num text-[10px] text-slate-400">.json</span>
                  </button>
                </div>
              )}
            </div>
          ) : activeRun && (t6Status === "SKIPPED" || t6Status === "FAILED") ? (
            <span className="rounded-md bg-amber-50 px-2 py-0.5 text-[10px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
              T6 未归档 · 禁止导出
            </span>
          ) : activeRun ? (
            <span className="hidden text-[10px] text-slate-400 font-mono-num sm:inline">
              {activeRun.run_id}
            </span>
          ) : null}
        </div>
      </div>

      {/* Tab 1: T4 Risk Results */}
      {activeTab === "risk" && (
        <div className="flex min-h-0 flex-1 flex-col">
          {!riskReport ? (
            <div className="flex flex-1 flex-col items-center justify-center gap-2 px-6 text-center">
              {t4Status === "SKIPPED" ? (
                <>
                  <span className="rounded-full bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-800 ring-1 ring-amber-200">
                    已触发故障熔断
                  </span>
                  <p className="mt-1 text-xs font-semibold text-slate-800">
                    T4 风控规则扫描已跳过
                  </p>
                  <p className="max-w-xs text-[11px] leading-relaxed text-slate-500">
                    {activeRun?.nodes?.T4?.skip_reason ??
                      "上游关键依赖节点执行失败，已自动阻断 T4 扫描以防止产生脏风控报表。"}
                  </p>
                </>
              ) : t4Status === "FAILED" ? (
                <>
                  <span className="rounded-full bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700 ring-1 ring-rose-200">
                    节点异常
                  </span>
                  <p className="mt-1 text-xs font-semibold text-slate-800">
                    T4 执行异常终止
                  </p>
                  <p className="max-w-xs text-[11px] text-slate-500">
                    {activeRun?.nodes?.T4?.error_message}
                  </p>
                </>
              ) : (
                <>
                  <p className="text-xs font-semibold text-slate-700">
                    等待 T4 高风险交易规则扫描执行
                  </p>
                  <p className="max-w-xs text-[11px] leading-relaxed text-slate-500">
                    点击右上角「启动执行」后，T4 将真实扫描全量交易流水，并在此展示命中规则的异常明细。
                  </p>
                </>
              )}
            </div>
          ) : (
            <>
              {/* Rule Breakdown Filter Chips */}
              <div className="border-b border-slate-100 bg-slate-50/70 px-3.5 py-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                  <span className="text-slate-500">
                    命中风控总额{" "}
                    <strong className="font-mono-num font-semibold text-rose-600">
                      {formatCompactCurrency(riskReport.flagged_amount_total)}
                    </strong>
                  </span>
                  <span className="font-mono-num text-[10px] text-slate-400">
                    扫描 {riskReport.scanned_count.toLocaleString("en-US")} 笔 · 耗时{" "}
                    {riskReport.scan_elapsed_ms} ms
                  </span>
                </div>

                <div className="mt-2 flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    onClick={() => setSelectedRule("ALL")}
                    className={`rounded-md border px-2 py-1 text-[10px] font-medium transition-colors ${
                      selectedRule === "ALL"
                        ? "border-blue-600 bg-blue-600 text-white"
                        : "border-slate-200 bg-white text-slate-600 hover:border-slate-300"
                    }`}
                  >
                    全部异常 ({riskReport.flagged_count})
                  </button>
                  {riskReport.rule_breakdown.map((item) => {
                    const active = selectedRule === item.rule;
                    return (
                      <button
                        key={item.rule}
                        type="button"
                        onClick={() => setSelectedRule(active ? "ALL" : item.rule)}
                        className={`rounded-md border px-2 py-1 text-[10px] font-medium transition-colors ${
                          active
                            ? "border-rose-500 bg-rose-50 text-rose-700"
                            : "border-slate-200 bg-white text-slate-600 hover:border-slate-300"
                        }`}
                      >
                        {item.rule}{" "}
                        <span className="font-mono-num font-semibold">{item.count}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Clean High-Density Anomaly Table */}
              <div className="min-h-0 flex-1 overflow-auto">
                <table className="w-full border-collapse text-left text-[11px]">
                  <thead className="sticky top-0 z-10 bg-slate-50 text-[10px] font-semibold tracking-wide text-slate-500">
                    <tr className="border-b border-slate-200/80">
                      <th className="whitespace-nowrap px-3 py-2">流水号 / 账户</th>
                      <th className="whitespace-nowrap px-1.5 py-2">类型</th>
                      <th className="whitespace-nowrap px-2 py-2 text-right">交易金额</th>
                      <th className="whitespace-nowrap px-1.5 py-2 text-center">风险</th>
                      <th className="whitespace-nowrap px-3 py-2">触发风控规则</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {filteredAnomalies.map((item) => (
                      <tr
                        key={item.tx_id}
                        className="transition-colors hover:bg-slate-50/90"
                      >
                        <td className="whitespace-nowrap px-3 py-2 align-middle">
                          <div className="font-mono-num text-[11px] font-medium text-slate-800">
                            {item.tx_id}
                          </div>
                          <div className="mt-0.5 flex items-center gap-1 text-[10px] text-slate-400 font-mono-num">
                            <span>{item.account_id}</span>
                            <span>·</span>
                            <span>{item.tx_time.slice(11)}</span>
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-1.5 py-2 align-middle">
                          <span
                            className={`inline-block whitespace-nowrap rounded px-1.5 py-0.5 text-[10px] font-medium ${
                              TX_TYPE_BADGE[item.tx_type] ??
                              "bg-slate-100 text-slate-600"
                            }`}
                          >
                            {item.tx_type}
                          </span>
                        </td>
                        <td className="whitespace-nowrap px-2 py-2 text-right align-middle font-mono-num font-semibold text-slate-900">
                          {formatCurrency(item.amount)}
                        </td>
                        <td className="whitespace-nowrap px-1.5 py-2 text-center align-middle">
                          <span
                            className={`inline-flex whitespace-nowrap items-center rounded px-1.5 py-0.5 text-[10px] font-semibold font-mono-num ${
                              RISK_LEVEL_BADGE[item.risk_level] ?? ""
                            }`}
                          >
                            {item.risk_level}·{item.risk_score}
                          </span>
                        </td>
                        <td className="px-3 py-2 align-middle">
                          <div className="flex flex-wrap gap-1">
                            {item.matched_rules.map((rule) => (
                              <span
                                key={rule}
                                className="whitespace-nowrap rounded bg-rose-50 px-1.5 py-0.5 text-[10px] font-medium text-rose-700 ring-1 ring-inset ring-rose-200/80"
                              >
                                {rule}
                              </span>
                            ))}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {riskReport.flagged_count > riskReport.anomalies.length && (
                  <p className="border-t border-slate-100 py-2 text-center text-[10px] text-slate-400">
                    按风险评分与金额降序展示前 {riskReport.anomalies.length} 条（共检出{" "}
                    {riskReport.flagged_count} 条高风险异常）
                  </p>
                )}
              </div>
            </>
          )}
        </div>
      )}

      {/* Tab 2: Real-Time SSE Event Stream */}
      {activeTab === "logs" && (
        <div className="min-h-0 flex-1 overflow-auto bg-slate-50/60 p-3 font-mono-num text-[11px]">
          {events.length === 0 ? (
            <div className="flex h-full items-center justify-center text-xs text-slate-400">
              暂无实时事件，点击「启动执行」观察状态机推送
            </div>
          ) : (
            <div className="space-y-1.5">
              {events.map((ev, idx) => {
                const style =
                  ev.type === "node_failed"
                    ? "border-l-rose-500 bg-rose-50/70 text-rose-800"
                    : ev.type === "node_skipped"
                      ? "border-l-amber-500 bg-amber-50/70 text-amber-900"
                      : ev.type === "node_succeeded" || ev.type === "run_completed"
                        ? "border-l-emerald-500 bg-white text-slate-700"
                        : "border-l-blue-500 bg-white text-slate-700";

                return (
                  <div
                    key={`${ev.run_id}-${ev.type}-${idx}`}
                    className={`flex items-start gap-2.5 rounded-r-md border border-slate-200/80 border-l-3 px-2.5 py-1.5 ${style}`}
                  >
                    <span className="shrink-0 text-[10px] text-slate-400">
                      +{String(ev.offset_ms).padStart(5, "0")}ms
                    </span>
                    <span className="min-w-0 flex-1 leading-relaxed">
                      {ev.message}
                    </span>
                  </div>
                );
              })}
              <div ref={logEndRef} />
            </div>
          )}
        </div>
      )}

      {/* Tab 3: Recent Run History */}
      {activeTab === "history" && (
        <div className="min-h-0 flex-1 overflow-auto p-3">
          {runHistory.length === 0 ? (
            <div className="flex h-full items-center justify-center text-xs text-slate-400">
              尚无历史调度批次记录
            </div>
          ) : (
            <div className="space-y-2">
              {runHistory.map((run) => {
                const isSelected = activeRun?.run_id === run.run_id;
                const dotColor =
                  run.status === "SUCCESS"
                    ? "bg-emerald-500"
                    : run.status === "PARTIAL_FAILED"
                      ? "bg-amber-500"
                      : "bg-rose-500";

                return (
                  <button
                    key={run.run_id}
                    type="button"
                    onClick={() => {
                      onSelectHistoryRun(run);
                      setActiveTab("risk");
                    }}
                    className={`flex w-full items-center justify-between rounded-lg border px-3 py-2.5 text-left transition-colors ${
                      isSelected
                        ? "border-blue-400 bg-blue-50/50"
                        : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/60"
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className={`h-2 w-2 shrink-0 rounded-full ${dotColor}`} />
                        <span className="font-mono-num text-xs font-semibold text-slate-800">
                          {run.run_id}
                        </span>
                        {run.fail_node_id && (
                          <span className="rounded bg-rose-50 px-1.5 py-0.2 text-[10px] font-medium text-rose-700 font-mono-num">
                            故障:{run.fail_node_id}
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-[10px] text-slate-500 font-mono-num">
                        并发 {run.max_workers} · 预估 {formatMs(run.parallel_estimated_ms)} · 实测{" "}
                        {formatMs(run.actual_total_ms)}
                      </p>
                    </div>
                    <span className="text-[11px] font-medium text-slate-500 font-mono-num">
                      {run.risk_report ? `${run.risk_report.flagged_count} 异常` : "无报表"}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
