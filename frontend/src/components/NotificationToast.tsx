import { useEffect, useState } from "react";
import { cx } from "./ui";

export interface ToastNotification {
  id: string;
  title: string;
  message: string;
  type: "info" | "success" | "warning" | "error";
  duration?: number;
}

interface NotificationToastProps {
  notifications: ToastNotification[];
  onDismiss: (id: string) => void;
}

export function NotificationToast({ notifications, onDismiss }: NotificationToastProps) {
  return (
    <div className="pointer-events-none fixed inset-0 z-[100] flex flex-col items-end justify-end gap-3 p-4 sm:p-6" aria-live="polite" aria-atomic="true">
      {notifications.map((notif) => (
        <Toast key={notif.id} notification={notif} onDismiss={onDismiss} />
      ))}
    </div>
  );
}

function Toast({ notification, onDismiss }: { notification: ToastNotification; onDismiss: (id: string) => void }) {
  const [isExiting, setIsExiting] = useState(false);

  useEffect(() => {
    const duration = notification.duration ?? (notification.type === "error" ? 8000 : 5000);
    const timer = setTimeout(() => {
      setIsExiting(true);
      setTimeout(() => onDismiss(notification.id), 300);
    }, duration);

    return () => clearTimeout(timer);
  }, [notification, onDismiss]);

  const styles = {
    info: "bg-info/95 border-info text-white",
    success: "bg-ok/95 border-ok text-white",
    warning: "bg-warn/95 border-warn text-white",
    error: "bg-brand/95 border-brand text-white shadow-[0_8px_32px_rgba(200,16,46,0.4)]",
  }[notification.type];

  const icons = {
    info: "ℹ️",
    success: "✓",
    warning: "⚠️",
    error: "!",
  };

  return (
    <div
      role="alert"
      className={cx(
        "pointer-events-auto w-full max-w-sm rounded-xl border-2 p-4 shadow-2xl backdrop-blur-md transition-all duration-300",
        styles,
        isExiting ? "translate-x-[120%] opacity-0" : "slide-in-right"
      )}
    >
      <div className="flex items-start gap-3">
        <div className={cx(
          "flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-bold",
          notification.type === "error" ? "bg-white/20 ring-2 ring-white/50 animate-pulse" : "bg-white/20"
        )}>
          {icons[notification.type]}
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-bold leading-tight">{notification.title}</p>
          {notification.message && (
            <p className="mt-1 text-xs opacity-95 leading-relaxed">{notification.message}</p>
          )}
        </div>
        <button
          onClick={() => {
            setIsExiting(true);
            setTimeout(() => onDismiss(notification.id), 300);
          }}
          className="shrink-0 rounded-lg p-1.5 transition-colors hover:bg-white/20"
          aria-label="Dismiss notification"
        >
          <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
          </svg>
        </button>
      </div>
    </div>
  );
}
