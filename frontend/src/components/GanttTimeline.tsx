import type { DryRunPlan, NodeExecutionState, TaskConfig } from "../types/workbench";

interface GanttTimelineProps {
  tasks: TaskConfig[];
  plan: DryRunPlan | null;
  runNodes: Record<string, NodeExecutionState> | null;
  actualTotalMs: number | null;
  cyclePath: string[] | null;
  hoveredTaskId: string | null;
  onHoverTask: (taskId: string | null) => void;
}

export function GanttTimeline({
  tasks,
  plan,
  runNodes,
  actualTotalMs,
  cyclePath,
  hoveredTaskId,
  onHoverTask,
}: GanttTimelineProps) {
  const maxAxisMs = Math.max(
    1000,
    plan?.parallel_total_ms ?? 0,
    actualTotalMs ?? 0,
    ...Object.values(runNodes ?? {}).map((n) => n.ended_offset_ms ?? 0),
  );

  const axisCeiling = Math.ceil(maxAxisMs / 500) * 500;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((ratio) => Math.round(axisCeiling * ratio));

  const scheduleMap = new Map(plan?.schedule.map((item) => [item.task_id, item]) ?? []);

  return (
    <div className="flex min-h-[215px] flex-col overflow-hidden rounded-xl border border-slate-200/90 bg-white shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-slate-900">
            排期与执行双轨时间轴（Gantt）
          </span>
          {plan && !cyclePath && (
            <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600 font-mono-num">
              max_workers = {plan.max_workers}
            </span>
          )}
        </div>

        <div className="flex items-center gap-3.5 text-[11px] text-slate-500">
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-4 rounded-sm border border-amber-400 bg-amber-100/80" />
            关键路径预估
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-4 rounded-sm border border-slate-300 bg-slate-200/70" />
            普通任务预估
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-4 rounded-sm bg-emerald-500" />
            实测执行条
          </span>
        </div>
      </div>

      {/* Body */}
      {cyclePath ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-1.5 px-4 py-6 text-center">
          <p className="text-xs font-semibold text-rose-600">
            检测到循环依赖（{cyclePath.join(" → ")}），已暂停生成排期甘特图
          </p>
          <p className="text-[11px] text-slate-500">
            请打开「拓扑 / 耗时配置」移除循环依赖或一键恢复默认配置
          </p>
        </div>
      ) : (
        <div className="flex flex-1 flex-col justify-between px-4 py-2.5">
          {/* Ruler */}
          <div className="mb-1.5 grid grid-cols-12 items-center gap-2 text-[10px] text-slate-400 font-mono-num">
            <div className="col-span-3 truncate font-medium">任务节点 / Worker</div>
            <div className="relative col-span-7 flex justify-between border-b border-slate-200 pb-1">
              {ticks.map((tick) => (
                <span key={tick}>{tick}ms</span>
              ))}
            </div>
            <div className="col-span-2 text-right font-medium">预估 / 实测</div>
          </div>

          {/* Task Rows */}
          <div className="space-y-1.5">
            {tasks.map((task) => {
              const sched = scheduleMap.get(task.id);
              const runtime = runNodes?.[task.id];

              const estLeftPct = sched
                ? (sched.scheduled_start_ms / axisCeiling) * 100
                : 0;
              const estWidthPct = sched
                ? Math.max(
                    1.5,
                    ((sched.scheduled_end_ms - sched.scheduled_start_ms) / axisCeiling) * 100,
                  )
                : 0;

              const hasActualBar =
                runtime &&
                runtime.started_offset_ms !== null &&
                runtime.status !== "PENDING" &&
                runtime.status !== "SKIPPED";

              const actLeftPct =
                hasActualBar && runtime.started_offset_ms !== null
                  ? (runtime.started_offset_ms / axisCeiling) * 100
                  : 0;
              const actEnd =
                runtime?.ended_offset_ms ??
                (runtime?.status === "RUNNING" && runtime.started_offset_ms !== null
                  ? Math.min(axisCeiling, runtime.started_offset_ms + task.estimated_ms)
                  : runtime?.started_offset_ms ?? 0);
              const actWidthPct = hasActualBar
                ? Math.max(
                    1.5,
                    ((actEnd - (runtime.started_offset_ms ?? 0)) / axisCeiling) * 100,
                  )
                : 0;

              const actualBarColor =
                runtime?.status === "FAILED"
                  ? "bg-rose-500"
                  : runtime?.status === "RUNNING"
                    ? "bg-blue-600 animate-pulse"
                    : "bg-emerald-500";

              const isHovered = hoveredTaskId === task.id;

              return (
                <div
                  key={task.id}
                  onMouseEnter={() => onHoverTask(task.id)}
                  onMouseLeave={() => onHoverTask(null)}
                  className={`grid grid-cols-12 items-center gap-2 rounded-md px-1 py-0.5 text-[11px] transition-colors ${
                    isHovered ? "bg-blue-50/80 ring-1 ring-blue-200/80" : "hover:bg-slate-50"
                  }`}
                >
                  {/* Task Label */}
                  <div className="col-span-3 flex items-center gap-1.5 truncate">
                    <span
                      className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                        sched?.is_effective_critical ? "bg-amber-500" : "bg-slate-300"
                      }`}
                    />
                    <span className="font-mono-num font-semibold text-slate-800">
                      {task.id}
                    </span>
                    <span className="truncate text-slate-600">{task.name}</span>
                    {sched && (
                      <span className="ml-auto hidden rounded bg-slate-100 px-1 text-[9px] font-medium text-slate-500 font-mono-num sm:inline">
                        W{sched.worker_slot + 1}
                      </span>
                    )}
                  </div>

                  {/* Dual Track Bar */}
                  <div className="relative col-span-7 h-5 overflow-hidden rounded-md bg-slate-100/90 ring-1 ring-inset ring-slate-200/80">
                    <div className="pointer-events-none absolute inset-0 flex justify-between">
                      {[0, 1, 2, 3, 4].map((i) => (
                        <div key={i} className="h-full w-px bg-slate-200/70" />
                      ))}
                    </div>

                    {/* Dry-Run Planned Bar */}
                    {sched && (
                      <div
                        title={`预估窗口：${sched.scheduled_start_ms}ms – ${sched.scheduled_end_ms}ms（松弛时间 Slack ${sched.slack_ms}ms）`}
                        style={{
                          left: `${estLeftPct}%`,
                          width: `${estWidthPct}%`,
                        }}
                        className={`absolute top-0.5 h-4 rounded-sm border transition-all duration-300 ${
                          sched.is_effective_critical
                            ? "border-amber-400 bg-amber-100/85"
                            : "border-slate-300 bg-slate-200/75"
                        }`}
                      />
                    )}

                    {/* Actual Execution Bar Overlay */}
                    {hasActualBar && (
                      <div
                        title={`实际执行：${runtime.started_offset_ms}ms – ${runtime.ended_offset_ms ?? "执行中"}ms（耗时 ${runtime.actual_ms ?? "--"}ms）`}
                        style={{
                          left: `${actLeftPct}%`,
                          width: `${actWidthPct}%`,
                        }}
                        className={`absolute bottom-0.5 h-2 rounded-sm transition-all duration-200 ${actualBarColor}`}
                      />
                    )}

                    {/* Skipped Marker */}
                    {runtime?.status === "SKIPPED" && (
                      <div className="absolute inset-0 flex items-center justify-center bg-amber-50/75">
                        <span className="rounded bg-white/90 px-1.5 py-0 text-[9px] font-medium text-amber-700 ring-1 ring-amber-300/80">
                          上游故障 · 已熔断跳过
                        </span>
                      </div>
                    )}
                  </div>

                  {/* Numeric Timing Readout */}
                  <div className="col-span-2 whitespace-nowrap text-right text-[10px] font-mono-num">
                    <span className="text-slate-500">{task.estimated_ms}</span>
                    <span className="mx-1 text-slate-300">/</span>
                    <span
                      className={
                        runtime?.status === "FAILED"
                          ? "font-semibold text-rose-600"
                          : runtime?.status === "SKIPPED"
                            ? "font-semibold text-amber-700"
                            : runtime?.actual_ms !== null && runtime?.actual_ms !== undefined
                              ? "font-semibold text-emerald-600"
                              : "text-slate-400"
                      }
                    >
                      {runtime?.status === "SKIPPED"
                        ? "SKIP"
                        : runtime?.actual_ms !== null && runtime?.actual_ms !== undefined
                          ? `${runtime.actual_ms}ms`
                          : "--"}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
