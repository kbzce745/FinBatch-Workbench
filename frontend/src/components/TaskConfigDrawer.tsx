import { X } from "lucide-react";
import { useEffect, useState } from "react";
import type { TaskConfig } from "../types/workbench";

interface TaskConfigDrawerProps {
  open: boolean;
  tasks: TaskConfig[];
  onClose: () => void;
  onSave: (updated: TaskConfig[]) => Promise<void>;
  onResetDefault: () => Promise<void>;
  onInjectCycleDemo: () => Promise<void>;
}

export function TaskConfigDrawer({
  open,
  tasks,
  onClose,
  onSave,
  onResetDefault,
  onInjectCycleDemo,
}: TaskConfigDrawerProps) {
  const [draft, setDraft] = useState<TaskConfig[]>([]);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open) {
      setDraft(tasks.map((t) => ({ ...t, dependencies: [...t.dependencies] })));
    }
  }, [open, tasks]);

  if (!open) return null;

  const allIds = draft.map((t) => t.id);

  const updateDuration = (id: string, value: number) => {
    setDraft((prev) =>
      prev.map((t) =>
        t.id === id ? { ...t, estimated_ms: Math.max(0, Math.min(20000, value || 0)) } : t,
      ),
    );
  };

  const toggleDependency = (taskId: string, depId: string) => {
    setDraft((prev) =>
      prev.map((t) => {
        if (t.id !== taskId) return t;
        const exists = t.dependencies.includes(depId);
        return {
          ...t,
          dependencies: exists
            ? t.dependencies.filter((d) => d !== depId)
            : [...t.dependencies, depId],
        };
      }),
    );
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      await onSave(draft);
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/25 backdrop-blur-xs">
      <div className="flex h-full w-full max-w-lg flex-col border-l border-slate-200 bg-white shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              DAG 任务拓扑与耗时配置
            </h2>
            <p className="mt-0.5 text-[11px] text-slate-500">
              调整任务预估耗时或上下游依赖，实时验证关键路径与环路检测
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            aria-label="关闭配置面板"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Quick Demo Actions */}
        <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 bg-slate-50/80 px-5 py-2.5">
          <button
            type="button"
            disabled={saving}
            onClick={async () => {
              setSaving(true);
              try {
                await onInjectCycleDemo();
                onClose();
              } finally {
                setSaving(false);
              }
            }}
            className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-medium text-rose-700 transition-colors hover:bg-rose-100"
          >
            一键注入循环依赖 (T1 依赖 T6)
          </button>

          <button
            type="button"
            disabled={saving}
            onClick={async () => {
              setSaving(true);
              try {
                await onResetDefault();
                onClose();
              } finally {
                setSaving(false);
              }
            }}
            className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-100"
          >
            恢复默认 6 任务
          </button>
        </div>

        {/* Task List Editor */}
        <div className="flex-1 space-y-3 overflow-y-auto px-5 py-4">
          {draft.map((task) => (
            <div
              key={task.id}
              className="rounded-xl border border-slate-200 bg-slate-50/50 p-3.5"
            >
              <div className="flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="rounded-md bg-white px-1.5 py-0.5 text-xs font-bold text-slate-800 ring-1 ring-slate-200 font-mono-num">
                      {task.id}
                    </span>
                    <span className="truncate text-xs font-semibold text-slate-900">
                      {task.name}
                    </span>
                    {task.is_dynamic && (
                      <span className="rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-medium text-blue-700">
                        动态测算
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-[11px] text-slate-500">
                    {task.estimate_note ?? task.description}
                  </p>
                </div>

                {/* Duration Input */}
                <div className="shrink-0">
                  <label className="block text-[10px] font-medium text-slate-500">
                    预估耗时 (ms)
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={20000}
                    step={100}
                    disabled={task.is_dynamic}
                    value={task.estimated_ms}
                    onChange={(e) => updateDuration(task.id, Number(e.target.value))}
                    className="mt-0.5 w-24 rounded-lg border border-slate-300 bg-white px-2 py-1 text-right text-xs text-slate-900 font-mono-num focus:border-blue-500 focus:outline-none disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-400"
                  />
                </div>
              </div>

              {/* Dependencies Toggle Chips */}
              <div className="mt-3 border-t border-slate-200/70 pt-2.5">
                <span className="text-[10px] font-medium text-slate-500">
                  前置依赖（点击增删）：
                </span>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {allIds.map((candidateId) => {
                    const isSelf = candidateId === task.id;
                    const active = task.dependencies.includes(candidateId);
                    return (
                      <button
                        key={candidateId}
                        type="button"
                        onClick={() => toggleDependency(task.id, candidateId)}
                        className={`rounded-md border px-2 py-0.5 text-[11px] font-medium font-mono-num transition-colors ${
                          active
                            ? isSelf
                              ? "border-rose-400 bg-rose-50 text-rose-700"
                              : "border-blue-500 bg-blue-50 text-blue-700"
                            : "border-slate-200 bg-white text-slate-500 hover:border-slate-300 hover:text-slate-800"
                        }`}
                      >
                        {candidateId}
                        {isSelf ? " (自环)" : ""}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          ))}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-end gap-2.5 border-t border-slate-200 bg-slate-50/70 px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-300 bg-white px-3.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            取消
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={handleSave}
            className="rounded-lg bg-blue-600 px-4 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:opacity-60"
          >
            {saving ? "保存并评估中..." : "保存并重新评估"}
          </button>
        </div>
      </div>
    </div>
  );
}
