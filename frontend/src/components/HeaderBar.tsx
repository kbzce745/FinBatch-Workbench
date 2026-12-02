import { ChevronDown } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { TaskConfig, TransactionStats } from "../types/workbench";

interface HeaderBarProps {
  stats: TransactionStats | null;
  tasks: TaskConfig[];
  maxWorkers: number;
  failNodeId: string | null;
  isEvaluating: boolean;
  isRunning: boolean;
  isSeeding: boolean;
  onChangeMaxWorkers: (workers: number) => void;
  onChangeFailNode: (nodeId: string | null) => void;
  onOpenConfig: () => void;
  onDryRun: () => void;
  onExecute: () => void;
  onReseedData: (txCount: number) => void;
  onLoadPublicSample: () => void;
  onImportCsvFile: (file: File) => void;
}

const WORKER_OPTIONS = [1, 2, 3, 4, 6];
const TX_PRESETS = [1000, 3000, 5000];

export function HeaderBar({
  stats,
  tasks,
  maxWorkers,
  failNodeId,
  isEvaluating,
  isRunning,
  isSeeding,
  onChangeMaxWorkers,
  onChangeFailNode,
  onOpenConfig,
  onDryRun,
  onExecute,
  onReseedData,
  onLoadPublicSample,
  onImportCsvFile,
}: HeaderBarProps) {
  const [seedMenuOpen, setSeedMenuOpen] = useState(false);
  const [faultMenuOpen, setFaultMenuOpen] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const seedMenuRef = useRef<HTMLDivElement | null>(null);
  const faultMenuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!seedMenuOpen && !faultMenuOpen) return;
    const handleMouseDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (seedMenuRef.current && !seedMenuRef.current.contains(target)) {
        setSeedMenuOpen(false);
      }
      if (faultMenuRef.current && !faultMenuRef.current.contains(target)) {
        setFaultMenuOpen(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setSeedMenuOpen(false);
        setFaultMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handleMouseDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleMouseDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [seedMenuOpen, faultMenuOpen]);

  const selectedFailTask = tasks.find((t) => t.id === failNodeId);

  return (
    <header className="relative z-30 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/90 bg-white px-5 py-2.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
      {/* Brand + SQLite Data Pool Selector */}
      <div className="flex items-center gap-4">
        <div className="flex items-center gap-2.5">
          <span className="h-2.5 w-2.5 rounded-full bg-blue-600 shadow-[0_0_0_4px_rgba(37,99,235,0.14)]" />
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-semibold tracking-tight text-slate-900">
                FinBatch Workbench
              </h1>
              <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
                日终风控调度
              </span>
            </div>
          </div>
        </div>

        <div className="hidden h-5 w-px bg-slate-200 sm:block" />

        {/* Data Pool Dropdown */}
        <div ref={seedMenuRef} className="relative">
          <button
            type="button"
            disabled={isRunning || isSeeding}
            onClick={() => {
              setSeedMenuOpen((v) => !v);
              setFaultMenuOpen(false);
            }}
            className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50/70 px-2.5 py-1.5 text-xs text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-100/70 disabled:opacity-50"
          >
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
            <span className="font-mono-num font-medium text-slate-800">
              {stats ? `${stats.total_count.toLocaleString("en-US")} 笔流水` : "加载数据池..."}
            </span>
            {stats?.data_source && stats.data_source !== "SQLite 模拟流水" && (
              <span className="hidden whitespace-nowrap rounded bg-blue-50 px-1.5 py-0.2 text-[10px] font-medium text-blue-700 lg:inline">
                {stats.data_source}
              </span>
            )}
            <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
          </button>

          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,text/csv"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) {
                onImportCsvFile(file);
                e.target.value = "";
              }
            }}
          />

          {seedMenuOpen && (
            <div className="absolute left-0 top-full mt-1.5 w-68 rounded-xl border border-slate-200 bg-white p-1.5 shadow-[0_12px_32px_rgba(15,23,42,0.12)]">
              <p className="px-2.5 py-1.5 text-[10px] font-semibold tracking-wide text-slate-400">
                公开真实数据集 / CSV 导入
              </p>
              <div className="space-y-0.5">
                <button
                  type="button"
                  onClick={() => {
                    setSeedMenuOpen(false);
                    onLoadPublicSample();
                  }}
                  className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-xs font-medium text-blue-700 transition-colors hover:bg-blue-50"
                >
                  <span>载入 PaySim 公开集 (2,000 笔)</span>
                  <span className="rounded bg-blue-100/80 px-1.5 py-0.2 text-[9px] text-blue-700">
                    HF
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSeedMenuOpen(false);
                    fileInputRef.current?.click();
                  }}
                  className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-xs text-slate-700 transition-colors hover:bg-slate-100"
                >
                  <span>导入本地 CSV 文件...</span>
                  <span className="text-[10px] text-slate-400">.csv</span>
                </button>
              </div>

              <div className="my-1.5 border-t border-slate-100" />
              <p className="px-2.5 py-1 text-[10px] font-semibold tracking-wide text-slate-400">
                重置合成模拟流水
              </p>
              <div className="space-y-0.5">
                {TX_PRESETS.map((count) => (
                  <button
                    key={count}
                    type="button"
                    onClick={() => {
                      setSeedMenuOpen(false);
                      onReseedData(count);
                    }}
                    className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-xs text-slate-700 transition-colors hover:bg-slate-100"
                  >
                    <span className="font-mono-num font-medium">
                      {count.toLocaleString("en-US")} 条模拟流水
                    </span>
                    {stats?.total_count === count &&
                      stats?.data_source === "SQLite 模拟流水" && (
                        <span className="text-[10px] font-semibold text-blue-600">当前</span>
                      )}
                  </button>
                ))}
              </div>
              <p className="mt-1.5 border-t border-slate-100 px-2.5 pt-1.5 text-[10px] leading-relaxed text-slate-400">
                支持自动识别 PaySim 字段与中英文标准流水表头
              </p>
            </div>
          )}
        </div>
      </div>

      {/* Center: Scheduling Controls */}
      <div className="flex flex-wrap items-center gap-2.5">
        {/* Max Workers Segmented Control */}
        <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50/80 px-2.5 py-1">
          <span className="text-[11px] font-medium text-slate-500">并发上限</span>
          <div className="flex items-center gap-0.5">
            {WORKER_OPTIONS.map((w) => {
              const active = maxWorkers === w;
              return (
                <button
                  key={w}
                  type="button"
                  disabled={isRunning}
                  onClick={() => onChangeMaxWorkers(w)}
                  className={`h-6 min-w-[26px] rounded-md px-1.5 text-xs font-semibold font-mono-num transition-all disabled:opacity-50 ${
                    active
                      ? "bg-white text-blue-600 shadow-xs ring-1 ring-slate-200"
                      : "text-slate-500 hover:bg-slate-200/60 hover:text-slate-800"
                  }`}
                >
                  {w}
                </button>
              );
            })}
          </div>
        </div>

        {/* Fault Injection Custom Dropdown */}
        <div ref={faultMenuRef} className="relative">
          <button
            type="button"
            disabled={isRunning}
            onClick={() => {
              setFaultMenuOpen((v) => !v);
              setSeedMenuOpen(false);
            }}
            className={`flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors disabled:opacity-50 ${
              failNodeId
                ? "border-rose-300 bg-rose-50 text-rose-700"
                : "border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50"
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                failNodeId ? "bg-rose-500" : "bg-slate-300"
              }`}
            />
            <span>
              {selectedFailTask
                ? `模拟故障：${selectedFailTask.id} ${selectedFailTask.name}`
                : "模拟故障：无"}
            </span>
            <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
          </button>

          {faultMenuOpen && (
            <div className="absolute right-0 top-full mt-1.5 w-64 rounded-xl border border-slate-200 bg-white p-1.5 shadow-[0_12px_32px_rgba(15,23,42,0.12)]">
              <button
                type="button"
                onClick={() => {
                  setFaultMenuOpen(false);
                  onChangeFailNode(null);
                }}
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-xs transition-colors ${
                  failNodeId === null
                    ? "bg-emerald-50 font-medium text-emerald-700"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                <span>无故障（全链路正常执行）</span>
                {failNodeId === null && <span className="text-[10px]">当前</span>}
              </button>
              <div className="my-1 border-t border-slate-100" />
              {tasks.map((task) => {
                const selected = failNodeId === task.id;
                return (
                  <button
                    key={task.id}
                    type="button"
                    onClick={() => {
                      setFaultMenuOpen(false);
                      onChangeFailNode(task.id);
                    }}
                    className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-xs transition-colors ${
                      selected
                        ? "bg-rose-50 font-medium text-rose-700"
                        : "text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    <span className="flex items-center gap-2 truncate">
                      <span className="font-mono-num font-semibold text-rose-600">
                        {task.id}
                      </span>
                      <span className="truncate">{task.name}</span>
                    </span>
                    {selected && <span className="text-[10px] text-rose-600">故障源</span>}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Edit DAG Topology / Durations */}
        <button
          type="button"
          disabled={isRunning}
          onClick={onOpenConfig}
          className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50 disabled:opacity-50"
        >
          拓扑 / 耗时配置
        </button>
      </div>

      {/* Right: Primary Actions */}
      <div className="flex items-center gap-2">
        <button
          type="button"
          disabled={isRunning || isEvaluating}
          onClick={onDryRun}
          className="rounded-lg border border-slate-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-slate-700 transition-colors hover:bg-slate-50 disabled:opacity-50"
        >
          {isEvaluating ? "评估中..." : "调度评估"}
        </button>

        <button
          type="button"
          disabled={isRunning || isSeeding}
          onClick={onExecute}
          className={`flex items-center gap-2 rounded-lg px-4 py-1.5 text-xs font-semibold text-white shadow-xs transition-all disabled:cursor-not-allowed disabled:opacity-75 ${
            isRunning
              ? "bg-blue-500"
              : "bg-blue-600 hover:bg-blue-700"
          }`}
        >
          {isRunning && (
            <span className="h-2 w-2 animate-ping rounded-full bg-white" />
          )}
          <span>{isRunning ? "异步执行中..." : "启动执行"}</span>
        </button>
      </div>
    </header>
  );
}
