import { useCallback, useEffect, useRef, useState } from "react";
import { WorkbenchApiError, workbenchApi } from "./api/client";
import { DagCanvas } from "./components/DagCanvas";
import { GanttTimeline } from "./components/GanttTimeline";
import { HeaderBar } from "./components/HeaderBar";
import { KpiStrip } from "./components/KpiStrip";
import { RiskResultPanel } from "./components/RiskResultPanel";
import { TaskConfigDrawer } from "./components/TaskConfigDrawer";
import { ToastContainer } from "./components/ToastContainer";
import type {
  DryRunPlan,
  ExecutionEvent,
  RunSnapshot,
  TaskConfig,
  ToastMessage,
  TransactionStats,
} from "./types/workbench";

export default function App() {
  const [tasks, setTasks] = useState<TaskConfig[]>([]);
  const [stats, setStats] = useState<TransactionStats | null>(null);
  const [maxWorkers, setMaxWorkers] = useState<number>(2);
  const [failNodeId, setFailNodeId] = useState<string | null>(null);

  const [plan, setPlan] = useState<DryRunPlan | null>(null);
  const [cyclePath, setCyclePath] = useState<string[] | null>(null);
  const [activeRun, setActiveRun] = useState<RunSnapshot | null>(null);
  const [runHistory, setRunHistory] = useState<RunSnapshot[]>([]);
  const [events, setEvents] = useState<ExecutionEvent[]>([]);

  const [isEvaluating, setIsEvaluating] = useState(false);
  const [isRunning, setIsRunning] = useState(false);
  const [isSeeding, setIsSeeding] = useState(false);
  const [configOpen, setConfigOpen] = useState(false);
  const [hoveredTaskId, setHoveredTaskId] = useState<string | null>(null);
  const [elapsedLiveMs, setElapsedLiveMs] = useState(0);
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  const eventSourceRef = useRef<EventSource | null>(null);
  const runStartPerfRef = useRef<number | null>(null);

  const pushToast = useCallback(
    (
      variant: ToastMessage["variant"],
      title: string,
      description?: string,
      durationMs = 4500,
    ) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setToasts((prev) => [...prev.slice(-3), { id, variant, title, description }]);
      window.setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, durationMs);
    },
    [],
  );

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const refreshHistory = useCallback(async () => {
    try {
      const res = await workbenchApi.listRuns(12);
      setRunHistory(res.runs);
    } catch {
      // Non-blocking background refresh
    }
  }, []);

  const runDryRun = useCallback(
    async (
      workers: number,
      overrideTasks?: TaskConfig[],
      silentSuccess = false,
    ): Promise<DryRunPlan | null> => {
      setIsEvaluating(true);
      try {
        const result = await workbenchApi.dryRun(workers, overrideTasks);
        setPlan(result);
        setCyclePath(null);
        if (!silentSuccess) {
          pushToast(
            "info",
            "调度评估完成（Dry-Run）",
            `并行预估 ${result.parallel_total_ms} ms vs 串行 ${result.serial_total_ms} ms（加速 ${result.speedup_ratio.toFixed(2)}×）`,
            3600,
          );
        }
        return result;
      } catch (err) {
        if (err instanceof WorkbenchApiError && err.detail.code === "CYCLE_DETECTED") {
          setCyclePath(err.detail.cycle_path ?? []);
          setPlan(null);
          pushToast("error", "环检测拦截：存在循环依赖", err.detail.message, 6500);
        } else {
          const msg = err instanceof Error ? err.message : "未知错误";
          pushToast("error", "调度评估失败", msg, 5500);
        }
        return null;
      } finally {
        setIsEvaluating(false);
      }
    },
    [pushToast],
  );

  // Initial load on mount
  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      try {
        const [taskData, historyData] = await Promise.all([
          workbenchApi.getTasks(),
          workbenchApi.listRuns(12),
        ]);
        if (cancelled) return;
        setTasks(taskData.tasks);
        setStats(taskData.stats);
        setRunHistory(historyData.runs);
        await runDryRun(2, taskData.tasks, true);
      } catch (err) {
        if (cancelled) return;
        pushToast(
          "error",
          "无法连接后端服务",
          err instanceof Error ? err.message : "请确认 FastAPI 服务已启动（端口 8000）",
          7000,
        );
      }
    }
    bootstrap();

    return () => {
      cancelled = true;
      eventSourceRef.current?.close();
    };
  }, [pushToast, runDryRun]);

  // Smooth live elapsed millisecond ticker while running
  useEffect(() => {
    if (!isRunning) return;
    const timer = window.setInterval(() => {
      if (runStartPerfRef.current !== null) {
        setElapsedLiveMs(Math.round(performance.now() - runStartPerfRef.current));
      }
    }, 50);
    return () => window.clearInterval(timer);
  }, [isRunning]);

  const handleChangeMaxWorkers = async (workers: number) => {
    setMaxWorkers(workers);
    await runDryRun(workers, tasks, true);
  };

  const handleToggleFailNode = (taskId: string) => {
    if (isRunning) return;
    setFailNodeId((prev) => {
      const next = prev === taskId ? null : taskId;
      pushToast(
        next ? "warning" : "info",
        next ? `已设置模拟故障节点：${taskId}` : "已取消模拟故障注入",
        next
          ? "点击「启动执行」后该节点将触发失败并自动熔断其所有下游节点"
          : "下次执行将按正常全链路运行",
        3000,
      );
      return next;
    });
  };

  const handleSaveTasks = async (updated: TaskConfig[]) => {
    try {
      const res = await workbenchApi.updateTasks(updated);
      setTasks(res.tasks);
      setActiveRun(null);
      await runDryRun(maxWorkers, res.tasks, false);
    } catch (err) {
      pushToast(
        "error",
        "保存任务配置失败",
        err instanceof Error ? err.message : "请检查输入参数",
      );
    }
  };

  const handleResetTasks = async () => {
    const res = await workbenchApi.resetTasks();
    setTasks(res.tasks);
    setActiveRun(null);
    setFailNodeId(null);
    pushToast("success", "已恢复默认 6 任务配置", "所有依赖关系与预估耗时已重置");
    await runDryRun(maxWorkers, res.tasks, true);
  };

  const handleInjectCycleDemo = async () => {
    const cyclic = tasks.map((t) =>
      t.id === "T1"
        ? { ...t, dependencies: Array.from(new Set([...t.dependencies, "T6"])) }
        : t,
    );
    const res = await workbenchApi.updateTasks(cyclic);
    setTasks(res.tasks);
    setActiveRun(null);
    await runDryRun(maxWorkers, res.tasks, false);
  };

  const handleReseedData = async (txCount: number) => {
    setIsSeeding(true);
    try {
      const res = await workbenchApi.initData(txCount);
      setStats(res.stats);
      setTasks(res.tasks);
      setActiveRun(null);
      setEvents([]);
      pushToast(
        "success",
        "模拟金融流水数据已重建",
        `已写入 ${res.transaction_count.toLocaleString("en-US")} 条日终交易流水，T4 动态耗时已重新测算`,
      );
      await runDryRun(maxWorkers, res.tasks, true);
    } catch (err) {
      pushToast(
        "error",
        "初始化数据失败",
        err instanceof Error ? err.message : "未知错误",
      );
    } finally {
      setIsSeeding(false);
    }
  };

  const handleLoadPublicSample = async () => {
    setIsSeeding(true);
    try {
      const res = await workbenchApi.loadPublicSample();
      setStats(res.stats);
      setTasks(res.tasks);
      setActiveRun(null);
      setEvents([]);
      pushToast(
        "success",
        "已导入 Hugging Face PaySim 公开数据集",
        `成功载入 ${res.imported_count.toLocaleString("en-US")} 笔真实公开交易流水（格式：${res.detected_format}），T4 动态预估已更新`,
        5000,
      );
      await runDryRun(maxWorkers, res.tasks, true);
    } catch (err) {
      pushToast(
        "error",
        "载入公开数据集失败",
        err instanceof Error ? err.message : "未知错误",
      );
    } finally {
      setIsSeeding(false);
    }
  };

  const handleImportCsvFile = async (file: File) => {
    setIsSeeding(true);
    try {
      const csvText = await file.text();
      const res = await workbenchApi.importCsv(file.name, csvText);
      setStats(res.stats);
      setTasks(res.tasks);
      setActiveRun(null);
      setEvents([]);
      pushToast(
        "success",
        `CSV 数据导入成功（${file.name}）`,
        `已解析 ${res.imported_count.toLocaleString("en-US")} 条交易流水（识别格式：${res.detected_format}）`,
        5000,
      );
      await runDryRun(maxWorkers, res.tasks, true);
    } catch (err) {
      pushToast(
        "error",
        "CSV 导入失败",
        err instanceof Error ? err.message : "请确认表头格式正确",
        5500,
      );
    } finally {
      setIsSeeding(false);
    }
  };

  const handleExecute = async () => {
    if (isRunning) return;
    eventSourceRef.current?.close();
    setEvents([]);
    setElapsedLiveMs(0);

    try {
      // Ensure latest dry-run schedule matches current settings before running
      const checkedPlan = await runDryRun(maxWorkers, tasks, true);
      if (!checkedPlan) {
        return;
      }

      const initialRun = await workbenchApi.startRun(maxWorkers, failNodeId, tasks);
      setActiveRun(initialRun);
      setIsRunning(true);
      runStartPerfRef.current = performance.now();

      const es = new EventSource(`/api/runs/${initialRun.run_id}/events`);
      eventSourceRef.current = es;

      const handleIncomingEvent = (raw: MessageEvent) => {
        const ev = JSON.parse(raw.data) as ExecutionEvent;
        setEvents((prev) => [...prev, ev]);

        if (ev.node && ev.task_id) {
          setActiveRun((prev) =>
            prev
              ? {
                  ...prev,
                  nodes: {
                    ...prev.nodes,
                    [ev.task_id!]: ev.node!,
                  },
                }
              : prev,
          );
        }

        if (ev.type === "run_completed") {
          es.close();
          eventSourceRef.current = null;
          setIsRunning(false);
          runStartPerfRef.current = null;

          setActiveRun((prev) =>
            prev
              ? {
                  ...prev,
                  status: ev.status ?? prev.status,
                  actual_total_ms: ev.actual_total_ms ?? prev.actual_total_ms,
                  nodes: ev.nodes ?? prev.nodes,
                  risk_report: ev.risk_report ?? prev.risk_report,
                }
              : prev,
          );

          if (ev.status === "SUCCESS") {
            pushToast(
              "success",
              "日终风控调度执行完成",
              `实际总耗时 ${ev.actual_total_ms} ms，T4 共检出 ${ev.risk_report?.flagged_count ?? 0} 笔高风险异常交易`,
              5000,
            );
          } else {
            pushToast(
              "warning",
              "调度结束（已触发故障熔断）",
              `故障节点下游已全部标记 SKIPPED，无关并行分支已完成（总耗时 ${ev.actual_total_ms} ms）`,
              5500,
            );
          }

          // Refresh tasks (for calibrated T4 dynamic estimate) & history
          workbenchApi
            .getTasks()
            .then((d) => {
              setTasks(d.tasks);
              setStats(d.stats);
            })
            .catch(() => {});
          refreshHistory();
        }
      };

      const eventTypes: ExecutionEvent["type"][] = [
        "run_started",
        "node_started",
        "node_succeeded",
        "node_failed",
        "node_skipped",
        "run_completed",
      ];
      for (const evtName of eventTypes) {
        es.addEventListener(evtName, handleIncomingEvent);
      }

      es.onerror = async () => {
        es.close();
        eventSourceRef.current = null;
        // Fallback snapshot sync in case SSE closes right after completion
        try {
          const snap = await workbenchApi.getRun(initialRun.run_id);
          setActiveRun(snap);
          if (snap.status !== "RUNNING") {
            setIsRunning(false);
            runStartPerfRef.current = null;
            refreshHistory();
          }
        } catch {
          setIsRunning(false);
        }
      };
    } catch (err) {
      setIsRunning(false);
      if (err instanceof WorkbenchApiError && err.detail.code === "CYCLE_DETECTED") {
        setCyclePath(err.detail.cycle_path ?? []);
        pushToast("error", "无法启动执行：检测到循环依赖", err.detail.message, 6000);
      } else {
        pushToast(
          "error",
          "启动调度失败",
          err instanceof Error ? err.message : "未知错误",
        );
      }
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-[#F5F7FA] text-slate-900 xl:h-screen xl:overflow-hidden">
      <HeaderBar
        stats={stats}
        tasks={tasks}
        maxWorkers={maxWorkers}
        failNodeId={failNodeId}
        isEvaluating={isEvaluating}
        isRunning={isRunning}
        isSeeding={isSeeding}
        onChangeMaxWorkers={handleChangeMaxWorkers}
        onChangeFailNode={(nodeId) => setFailNodeId(nodeId)}
        onOpenConfig={() => setConfigOpen(true)}
        onDryRun={() => runDryRun(maxWorkers, tasks, false)}
        onExecute={handleExecute}
        onReseedData={handleReseedData}
        onLoadPublicSample={handleLoadPublicSample}
        onImportCsvFile={handleImportCsvFile}
      />

      <main className="flex min-h-0 flex-1 flex-col gap-3 p-3.5">
        <KpiStrip
          plan={plan}
          cyclePath={cyclePath}
          activeRun={activeRun}
          riskReport={activeRun?.risk_report ?? null}
          elapsedLiveMs={elapsedLiveMs}
        />

        <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 xl:grid-cols-12">
          {/* Left 7 Columns: DAG Topology + Dual-Track Gantt */}
          <div className="flex min-h-0 flex-col gap-3 xl:col-span-7">
            <DagCanvas
              tasks={tasks}
              plan={plan}
              runNodes={activeRun?.nodes ?? null}
              cyclePath={cyclePath}
              failNodeId={failNodeId}
              hoveredTaskId={hoveredTaskId}
              isRunning={isRunning}
              onHoverTask={setHoveredTaskId}
              onToggleFailNode={handleToggleFailNode}
            />

            <GanttTimeline
              tasks={tasks}
              plan={plan}
              runNodes={activeRun?.nodes ?? null}
              actualTotalMs={
                isRunning ? elapsedLiveMs : activeRun?.actual_total_ms ?? null
              }
              cyclePath={cyclePath}
              hoveredTaskId={hoveredTaskId}
              onHoverTask={setHoveredTaskId}
            />
          </div>

          {/* Right 5 Columns: T4 Risk Results + SSE Logs + Run History */}
          <div className="flex min-h-0 flex-col xl:col-span-5">
            <RiskResultPanel
              riskReport={activeRun?.risk_report ?? null}
              activeRun={activeRun}
              events={events}
              runHistory={runHistory}
              onSelectHistoryRun={(run) => {
                if (isRunning) return;
                setActiveRun(run);
                pushToast(
                  "info",
                  `已切换回看历史批次 ${run.run_id}`,
                  `状态：${run.status} · 实际耗时 ${run.actual_total_ms ?? "--"} ms`,
                  2800,
                );
              }}
              onExportReport={(runId, format) => {
                const url = `/api/runs/${encodeURIComponent(runId)}/report?format=${format}`;
                const link = document.createElement("a");
                link.href = url;
                link.download = `FinBatch_EOD_${runId}.${format}`;
                document.body.appendChild(link);
                link.click();
                document.body.removeChild(link);
                pushToast(
                  "success",
                  "T6 归档报表已开始导出",
                  `批次 ${runId}（格式：${format.toUpperCase()}）包含调度指标、T5 流动性评估与 T4 异常明细`,
                  3600,
                );
              }}
            />
          </div>
        </div>
      </main>

      <TaskConfigDrawer
        open={configOpen}
        tasks={tasks}
        onClose={() => setConfigOpen(false)}
        onSave={handleSaveTasks}
        onResetDefault={handleResetTasks}
        onInjectCycleDemo={handleInjectCycleDemo}
      />

      <ToastContainer toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}
