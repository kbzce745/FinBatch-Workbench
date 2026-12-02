import { X } from "lucide-react";
import type { ToastMessage } from "../types/workbench";

interface ToastContainerProps {
  toasts: ToastMessage[];
  onDismiss: (id: string) => void;
}

const VARIANT_STYLES: Record<
  ToastMessage["variant"],
  { accent: string; titleColor: string }
> = {
  success: {
    accent: "bg-emerald-500",
    titleColor: "text-emerald-800",
  },
  error: {
    accent: "bg-rose-500",
    titleColor: "text-rose-800",
  },
  warning: {
    accent: "bg-amber-500",
    titleColor: "text-amber-800",
  },
  info: {
    accent: "bg-blue-600",
    titleColor: "text-slate-900",
  },
};

export function ToastContainer({ toasts, onDismiss }: ToastContainerProps) {
  if (toasts.length === 0) return null;

  return (
    <div
      className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-[380px] max-w-[calc(100vw-2rem)] flex-col gap-2"
      role="status"
      aria-live="polite"
    >
      {toasts.map((toast) => {
        const style = VARIANT_STYLES[toast.variant];
        return (
          <div
            key={toast.id}
            className="pointer-events-auto relative flex items-start gap-3 overflow-hidden rounded-xl border border-slate-200/90 bg-white/98 py-3 pl-4 pr-3 shadow-[0_10px_30px_rgba(15,23,42,0.10)] backdrop-blur-md transition-all"
          >
            <span className={`absolute bottom-0 left-0 top-0 w-1 ${style.accent}`} />
            <div className="min-w-0 flex-1">
              <p className={`text-xs font-semibold ${style.titleColor}`}>
                {toast.title}
              </p>
              {toast.description && (
                <p className="mt-1 break-words text-[11px] leading-relaxed text-slate-600 font-mono-num">
                  {toast.description}
                </p>
              )}
            </div>
            <button
              type="button"
              onClick={() => onDismiss(toast.id)}
              className="rounded-md p-1 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
              aria-label="关闭通知"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
