import { useEffect, useState } from "react";
import { api } from "../api/client";
import { BellIcon } from "./ui";
import { useNotifications } from "./NotificationContext";

interface UnreadCount {
  unread: number;
}

export function NotificationBell() {
  const [unread, setUnread] = useState(0);
  const [showPrompt, setShowPrompt] = useState(false);
  const { pushAvailable, pushSubscribed, pushDenied, enablePush } = useNotifications();

  // Poll for unread count every 30 seconds
  useEffect(() => {
    const fetchUnread = async () => {
      try {
        const data = await api<UnreadCount>("/me/notifications/unread");
        setUnread(data.unread);
      } catch {
        // Silently fail - API might not support this endpoint yet
      }
    };

    void fetchUnread();
    const interval = setInterval(fetchUnread, 30000); // 30 seconds

    return () => clearInterval(interval);
  }, []);

  // Show push notification prompt if available but not subscribed
  useEffect(() => {
    if (pushAvailable && !pushSubscribed && !pushDenied) {
      // Show prompt after 3 seconds
      const timer = setTimeout(() => setShowPrompt(true), 3000);
      return () => clearTimeout(timer);
    }
  }, [pushAvailable, pushSubscribed, pushDenied]);

  return (
    <>
      <button
        className="relative rounded-lg p-2 text-ink-muted transition-colors hover:bg-brand-light hover:text-brand max-sm:p-3"
        aria-label={`Notifications${unread > 0 ? ` (${unread} unread)` : ""}`}
        title="Notifications"
      >
        <BellIcon />
        {unread > 0 && (
          <span className="absolute right-0 top-0 flex h-5 w-5 items-center justify-center rounded-full bg-brand text-[10px] font-bold text-white ring-2 ring-surface animate-pulse">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>

      {/* Push notification prompt */}
      {showPrompt && (
        <div className="fixed inset-x-4 top-20 z-50 mx-auto max-w-md animate-slide-down">
          <div className="rounded-xl border-2 border-brand bg-surface p-4 shadow-2xl">
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-brand text-white">
                <BellIcon />
              </div>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-bold text-ink">Enable push notifications?</p>
                <p className="mt-1 text-xs text-ink-muted">
                  Get real-time alerts for exam reminders, duty assignments, and schedule changes.
                </p>
              </div>
            </div>
            <div className="mt-4 flex gap-2">
              <button
                onClick={() => {
                  void enablePush();
                  setShowPrompt(false);
                }}
                className="flex-1 rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-brand-dark"
              >
                Enable
              </button>
              <button
                onClick={() => setShowPrompt(false)}
                className="rounded-lg border border-line px-4 py-2 text-sm font-semibold text-ink-muted transition-colors hover:bg-surface-alt"
              >
                Later
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
