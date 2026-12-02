import { useEffect, useMemo, useRef, useState } from "react";
import type {
  DryRunPlan,
  NodeExecutionState,
  TaskConfig,
  TaskStatus,
} from "../types/workbench";

interface DagCanvasProps {
  tasks: TaskConfig[];
  plan: DryRunPlan | null;
  runNodes: Record<string, NodeExecutionState> | null;
  cyclePath: string[] | null;
  failNodeId: string | null;
  hoveredTaskId: string | null;
  isRunning: boolean;
  onHoverTask: (taskId: string | null) => void;
  onToggleFailNode: (taskId: string) => void;
}

interface NodePosition {
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
  cx: number;
  cy: number;
}

const FALLBACK_LEVELS: Record<string, number> = {
  T1: 0,
  T2: 1,
  T3: 1,
  T4: 2,
  T5: 2,
  T6: 3,
};

const STATUS_META: Record<
  TaskStatus,
  {
    label: string;
    dotCls: string;
    badgeCls: string;
    borderCls: string;
    bgCls: string;
  }
> = {
  PENDING: {
    label: "等待中",
    dotCls: "bg-slate-400",
    badgeCls: "bg-slate-100 text-slate-600",
    borderCls: "border-slate-200/95",
    bgCls: "bg-white",
  },
  RUNNING: {
    label: "执行中",
    dotCls: "bg-blue-600 animate-pulse",
    badgeCls: "bg-blue-50 text-blue-700 ring-1 ring-inset ring-blue-200",
    borderCls: "border-blue-500 node-running-glow",
    bgCls: "bg-blue-50/40",
  },
  SUCCESS: {
    label: "成功",
    dotCls: "bg-emerald-500",
    badgeCls: "bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-200",
    borderCls: "border-emerald-400/90",
    bgCls: "bg-emerald-50/30",
  },
  FAILED: {
    label: "失败",
    dotCls: "bg-rose-500",
    badgeCls: "bg-rose-50 text-rose-700 ring-1 ring-inset ring-rose-200",
    borderCls: "border-rose-400 shadow-[0_4px_16px_rgba(225,29,72,0.12)]",
    bgCls: "bg-rose-50/50",
  },
  SKIPPED: {
    label: "已熔断",
    dotCls: "bg-amber-500",
    badgeCls: "bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-200",
    borderCls: "border-dashed border-amber-400",
    bgCls: "bg-amber-50/35",
  },
};

export function DagCanvas({
  tasks,
  plan,
  runNodes,
  cyclePath,
  failNodeId,
  hoveredTaskId,
  isRunning,
  onHoverTask,
  onToggleFailNode,
}: DagCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [size, setSize] = useState({ width: 780, height: 290 });

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const w = Math.max(600, Math.floor(entry.contentRect.width));
        const h = Math.max(255, Math.floor(entry.contentRect.height));
        setSize({ width: w, height: h });
      }
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const criticalNodeSet = useMemo(
    () => new Set(plan?.critical_path ?? []),
    [plan],
  );

  const criticalEdgeSet = useMemo(() => {
    const set = new Set<string>();
    if (!plan) return set;
    const cp = plan.cpm_critical_path;
    for (let i = 0; i < cp.length - 1; i++) {
      set.add(`${cp[i]}->${cp[i + 1]}`);
    }
    return set;
  }, [plan]);

  const cycleEdgeSet = useMemo(() => {
    const set = new Set<string>();
    if (!cyclePath || cyclePath.length < 2) return set;
    for (let i = 0; i < cyclePath.length - 1; i++) {
      set.add(`${cyclePath[i]}->${cyclePath[i + 1]}`);
    }
    return set;
  }, [cyclePath]);

  const cycleNodeSet = useMemo(() => new Set(cyclePath ?? []), [cyclePath]);

  const { positions, edges } = useMemo(() => {
    const scheduleLevelMap = new Map<string, number>();
    if (plan) {
      for (const item of plan.schedule) {
        scheduleLevelMap.set(item.task_id, item.level);
      }
    }

    const columns = new Map<number, TaskConfig[]>();
    for (const task of tasks) {
      const lvl = scheduleLevelMap.get(task.id) ?? FALLBACK_LEVELS[task.id] ?? 0;
      const list = columns.get(lvl) ?? [];
      list.push(task);
      columns.set(lvl, list);
    }

    const sortedLevels = Array.from(columns.keys()).sort((a, b) => a - b);
    const colCount = Math.max(1, sortedLevels.length);
    const padX = 24;
    const padTop = cyclePath ? 46 : 24;
    const padBottom = 20;

    const cardW = Math.min(
      172,
      Math.max(136, Math.floor((size.width - padX * 2 - (colCount - 1) * 44) / colCount)),
    );
    const cardH = 92;

    const usableW = Math.max(cardW, size.width - padX * 2 - cardW);
    const usableH = Math.max(cardH, size.height - padTop - padBottom);

    const posMap = new Map<string, NodePosition>();
    sortedLevels.forEach((lvl, colIdx) => {
      const colTasks = columns.get(lvl) ?? [];
      const x =
        colCount === 1
          ? (size.width - cardW) / 2
          : padX + (usableW * colIdx) / (colCount - 1);

      const count = colTasks.length;
      const gapY =
        count > 1
          ? Math.min(28, Math.max(12, (usableH - count * cardH) / (count + 1)))
          : 0;
      const totalColH = count * cardH + (count - 1) * gapY;
      const startY = padTop + Math.max(0, (usableH - totalColH) / 2);

      colTasks.forEach((t, rowIdx) => {
        const y = startY + rowIdx * (cardH + gapY);
        posMap.set(t.id, {
          id: t.id,
          x,
          y,
          w: cardW,
          h: cardH,
          cx: x + cardW / 2,
          cy: y + cardH / 2,
        });
      });
    });

    const edgeList: Array<{ from: string; to: string }> = [];
    for (const task of tasks) {
      for (const dep of task.dependencies) {
        if (posMap.has(dep) && posMap.has(task.id)) {
          edgeList.push({ from: dep, to: task.id });
        }
      }
    }

    return { positions: posMap, edges: edgeList };
  }, [tasks, plan, size, cyclePath]);

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-slate-200/90 bg-white shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
      {/* Header + Clean Dot Legend */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-slate-900">
            DAG 任务依赖拓扑画布
          </span>
          <span className="hidden text-[11px] text-slate-400 md:inline">
            · 点击任意任务卡可快速切换模拟故障源
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-3.5 text-[11px] text-slate-500">
          <span className="flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-amber-500" />
            关键路径
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-blue-600" />
            运行中
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-emerald-500" />
            成功
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-rose-500" />
            失败 / 环路
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full border border-dashed border-amber-500" />
            熔断跳过
          </span>
        </div>
      </div>

      {/* Interactive Canvas */}
      <div
        ref={containerRef}
        className="dag-grid-bg relative min-h-[260px] flex-1 overflow-x-auto overflow-y-hidden"
      >
        <div
          className="relative h-full"
          style={{ minWidth: `${size.width}px`, minHeight: `${size.height}px` }}
        >
          {/* SVG Edge Layer */}
          <svg
            width={size.width}
            height={size.height}
            className="pointer-events-none absolute inset-0"
          >
            <defs>
              <marker
                id="arrow-default"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto-start-reverse"
              >
                <path d="M 0 1.5 L 8.5 5 L 0 8.5 z" fill="#94a3b8" />
              </marker>
              <marker
                id="arrow-critical"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="6.5"
                markerHeight="6.5"
                orient="auto-start-reverse"
              >
                <path d="M 0 1.5 L 8.5 5 L 0 8.5 z" fill="#d97706" />
              </marker>
              <marker
                id="arrow-active"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="6.5"
                markerHeight="6.5"
                orient="auto-start-reverse"
              >
                <path d="M 0 1.5 L 8.5 5 L 0 8.5 z" fill="#2563eb" />
              </marker>
              <marker
                id="arrow-success"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto-start-reverse"
              >
                <path d="M 0 1.5 L 8.5 5 L 0 8.5 z" fill="#059669" />
              </marker>
              <marker
                id="arrow-danger"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="7"
                markerHeight="7"
                orient="auto-start-reverse"
              >
                <path d="M 0 1.5 L 8.5 5 L 0 8.5 z" fill="#e11d48" />
              </marker>
            </defs>

            {edges.map(({ from, to }) => {
              const src = positions.get(from);
              const dst = positions.get(to);
              if (!src || !dst) return null;

              const key = `${from}->${to}`;
              const isCycleEdge = cycleEdgeSet.has(key);
              const isCritEdge = !cyclePath && criticalEdgeSet.has(key);
              const fromStatus = runNodes?.[from]?.status;
              const toStatus = runNodes?.[to]?.status;

              const isBreakerEdge =
                (fromStatus === "FAILED" || fromStatus === "SKIPPED") &&
                toStatus === "SKIPPED";
              const isFlowEdge =
                fromStatus === "SUCCESS" && toStatus === "RUNNING";
              const isDoneEdge =
                fromStatus === "SUCCESS" && toStatus === "SUCCESS";

              const isBackEdge = src.x >= dst.x;
              let d: string;
              if (from === to) {
                const loopX = src.cx;
                const loopY = src.y;
                d = `M ${loopX - 18} ${loopY} C ${loopX - 40} ${loopY - 40}, ${loopX + 40} ${loopY - 40}, ${loopX + 18} ${loopY - 2}`;
              } else if (isBackEdge) {
                const startX = src.cx;
                const startY = src.y;
                const endX = dst.cx;
                const endY = dst.y - 2;
                const arcY = Math.max(12, Math.min(startY, endY) - 38);
                d = `M ${startX} ${startY} C ${startX} ${arcY}, ${endX} ${arcY}, ${endX} ${endY}`;
              } else {
                const x1 = src.x + src.w;
                const y1 = src.cy;
                const x2 = dst.x - 4;
                const y2 = dst.cy;
                const dx = Math.max(32, (x2 - x1) * 0.48);
                d = `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
              }

              let stroke = "#cbd5e1";
              let strokeWidth = 1.6;
              let markerEnd = "url(#arrow-default)";
              let extraClass = "";

              if (isCycleEdge) {
                stroke = "#e11d48";
                strokeWidth = 2.4;
                markerEnd = "url(#arrow-danger)";
                extraClass = "edge-flow";
              } else if (isBreakerEdge) {
                stroke = "#e11d48";
                strokeWidth = 1.9;
                markerEnd = "url(#arrow-danger)";
              } else if (isFlowEdge) {
                stroke = "#2563eb";
                strokeWidth = 2.2;
                markerEnd = "url(#arrow-active)";
                extraClass = "edge-flow";
              } else if (isDoneEdge) {
                stroke = isCritEdge ? "#d97706" : "#10b981";
                strokeWidth = isCritEdge ? 2.2 : 1.8;
                markerEnd = isCritEdge ? "url(#arrow-critical)" : "url(#arrow-success)";
              } else if (isCritEdge) {
                stroke = "#f59e0b";
                strokeWidth = 2.1;
                markerEnd = "url(#arrow-critical)";
              }

              const isHoverRelated =
                hoveredTaskId !== null && (from === hoveredTaskId || to === hoveredTaskId);
              const isHoverDimmed = hoveredTaskId !== null && !isHoverRelated;

              return (
                <path
                  key={key}
                  d={d}
                  fill="none"
                  stroke={isHoverRelated && !isCycleEdge && !isBreakerEdge ? "#2563eb" : stroke}
                  strokeOpacity={isHoverDimmed ? 0.22 : 1}
                  strokeWidth={isHoverRelated ? Math.max(strokeWidth, 2.5) : strokeWidth}
                  strokeDasharray={isBreakerEdge ? "5 4" : undefined}
                  markerEnd={
                    isHoverRelated && !isCycleEdge && !isBreakerEdge
                      ? "url(#arrow-active)"
                      : markerEnd
                  }
                  className={extraClass}
                />
              );
            })}
          </svg>

          {/* Clean Typographic Node Cards */}
          {tasks.map((task) => {
            const pos = positions.get(task.id);
            if (!pos) return null;

            const nodeState = runNodes?.[task.id];
            const status: TaskStatus = nodeState?.status ?? "PENDING";
            const meta = STATUS_META[status];

            const isCritical = !cyclePath && criticalNodeSet.has(task.id);
            const isInCycle = cycleNodeSet.has(task.id);
            const isFailTarget = failNodeId === task.id;
            const isHovered = hoveredTaskId === task.id;
            const isLinkedToHover =
              hoveredTaskId !== null &&
              (isHovered ||
                task.dependencies.includes(hoveredTaskId) ||
                tasks.some(
                  (t) => t.id === hoveredTaskId && t.dependencies.includes(task.id),
                ));
            const scheduleItem = plan?.schedule.find((s) => s.task_id === task.id);

            const cardBorder = isInCycle
              ? "border-rose-500 ring-2 ring-rose-500/20"
              : isHovered
                ? "border-blue-500 ring-2 ring-blue-500/20 shadow-md"
                : status === "PENDING" && isCritical
                  ? "border-amber-400 shadow-[0_2px_10px_rgba(245,158,11,0.10)]"
                  : meta.borderCls;

            return (
              <button
                key={task.id}
                type="button"
                disabled={isRunning}
                onMouseEnter={() => onHoverTask(task.id)}
                onMouseLeave={() => onHoverTask(null)}
                onClick={() => onToggleFailNode(task.id)}
                title={
                  nodeState?.skip_reason ??
                  nodeState?.error_message ??
                  task.estimate_note ??
                  `${task.description}（点击切换为模拟故障源）`
                }
                style={{
                  left: `${pos.x}px`,
                  top: `${pos.y}px`,
                  width: `${pos.w}px`,
                  height: `${pos.h}px`,
                }}
                className={`group absolute flex flex-col justify-between rounded-xl border p-2.5 text-left shadow-[0_1px_3px_rgba(15,23,42,0.05)] transition-all hover:-translate-y-0.5 hover:shadow-md disabled:cursor-default disabled:hover:translate-y-0 ${meta.bgCls} ${cardBorder} ${
                  hoveredTaskId !== null && !isLinkedToHover ? "opacity-55" : "opacity-100"
                }`}
              >
                {/* Row 1: ID + Minimal Text Tags + Status Pill */}
                <div className="flex items-center justify-between gap-1">
                  <div className="flex items-center gap-1">
                    <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[11px] font-bold text-slate-800 font-mono-num">
                      {task.id}
                    </span>
                    {isCritical && (
                      <span className="rounded bg-amber-100/90 px-1 py-0.5 text-[9px] font-semibold text-amber-800">
                        关键
                      </span>
                    )}
                    {task.is_dynamic && (
                      <span className="rounded bg-blue-50 px-1 py-0.5 text-[9px] font-medium text-blue-600">
                        动态
                      </span>
                    )}
                    {isFailTarget && (
                      <span className="rounded bg-rose-100 px-1 py-0.5 text-[9px] font-semibold text-rose-700">
                        故障源
                      </span>
                    )}
                    {isInCycle && (
                      <span className="rounded bg-rose-100 px-1 py-0.5 text-[9px] font-semibold text-rose-700">
                        环路
                      </span>
                    )}
                  </div>

                  <span
                    className={`flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[10px] font-medium ${meta.badgeCls}`}
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${meta.dotCls}`} />
                    <span>{meta.label}</span>
                  </span>
                </div>

                {/* Row 2: Task Name */}
                <div className="min-w-0">
                  <p className="truncate text-xs font-semibold text-slate-900">
                    {task.name}
                  </p>
                </div>

                {/* Row 3: Timing Readout */}
                <div className="flex items-center justify-between gap-1.5 border-t border-slate-100 pt-1 text-[10px] font-mono-num">
                  <span className="whitespace-nowrap text-slate-500">
                    估 {task.estimated_ms}ms
                  </span>
                  {nodeState?.actual_ms !== null && nodeState?.actual_ms !== undefined ? (
                    <span
                      className={`whitespace-nowrap font-semibold ${
                        status === "FAILED"
                          ? "text-rose-600"
                          : status === "SKIPPED"
                            ? "text-amber-700"
                            : "text-emerald-600"
                      }`}
                    >
                      {status === "SKIPPED" ? "SKIP" : `实 ${nodeState.actual_ms}ms`}
                    </span>
                  ) : scheduleItem ? (
                    <span className="whitespace-nowrap text-slate-400">
                      W{scheduleItem.worker_slot + 1}
                    </span>
                  ) : (
                    <span className="text-slate-300">--</span>
                  )}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Subtle CPM Slack & Dependency Inspector Bar (Dagster-style hover telemetry) */}
      <div className="flex items-center justify-between gap-3 border-t border-slate-100 bg-slate-50/70 px-4 py-1.5 text-[11px]">
        {hoveredTaskId ? (
          (() => {
            const hTask = tasks.find((t) => t.id === hoveredTaskId);
            const hSched = plan?.schedule.find((s) => s.task_id === hoveredTaskId);
            return (
              <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 font-mono-num text-slate-600">
                <span className="font-sans font-semibold text-slate-900">
                  {hTask?.id} {hTask?.name}
                </span>
                {hSched ? (
                  <>
                    <span>
                      排期 {hSched.scheduled_start_ms}–{hSched.scheduled_end_ms}ms
                    </span>
                    <span>
                      CPM 最早 {hSched.earliest_start_ms}–{hSched.earliest_finish_ms}ms
                    </span>
                    <span
                      className={
                        hSched.slack_ms === 0
                          ? "font-semibold text-amber-700"
                          : "text-slate-600"
                      }
                    >
                      松弛时间 Slack {hSched.slack_ms}ms
                      {hSched.slack_ms === 0 ? "（零松弛关键节点）" : ""}
                    </span>
                    <span className="text-slate-400">
                      Worker W{hSched.worker_slot + 1}
                    </span>
                  </>
                ) : (
                  <span className="font-sans text-slate-500">
                    {hTask?.description}
                  </span>
                )}
              </div>
            );
          })()
        ) : (
          <span className="text-slate-400">
            悬停任意 DAG 节点或下方甘特图任务行，可联动高亮上下游依赖并查看 CPM 松弛时间（Slack）
          </span>
        )}
      </div>
    </div>
  );
}
