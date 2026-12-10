import { createContext, useContext, useState, useCallback, useEffect, type ReactNode } from "react";
import { NotificationToast, type ToastNotification } from "./NotificationToast";
import { pushSupported, pushState, enablePush as enablePushNotifications } from "../push";

interface NotificationContextValue {
  notifications: ToastNotification[];
  addNotification: (notif: Omit<ToastNotification, "id">) => void;
  dismissNotification: (id: string) => void;
  pushAvailable: boolean;
  pushSubscribed: boolean;
  pushDenied: boolean;
  enablePush: () => Promise<void>;
  checkPushState: () => Promise<void>;
}

const NotificationContext = createContext<NotificationContextValue | null>(null);

export function NotificationProvider({ children }: { children: ReactNode }) {
  const [notifications, setNotifications] = useState<ToastNotification[]>([]);
  const [pushAvailable, setPushAvailable] = useState(false);
  const [pushSubscribed, setPushSubscribed] = useState(false);
  const [pushDenied, setPushDenied] = useState(false);

  const addNotification = useCallback((notif: Omit<ToastNotification, "id">) => {
    const id = `${Date.now()}-${Math.random()}`;
    setNotifications((prev) => [...prev, { ...notif, id }]);
  }, []);

  const dismissNotification = useCallback((id: string) => {
    setNotifications((prev) => prev.filter((n) => n.id !== id));
  }, []);

  const checkPushState = useCallback(async () => {
    if (!pushSupported()) {
      setPushAvailable(false);
      setPushSubscribed(false);
      setPushDenied(false);
      return;
    }

    try {
      const state = await pushState();
      setPushAvailable(state.available);
      setPushSubscribed(state.subscribed);
      setPushDenied(state.denied);
    } catch {
      setPushAvailable(false);
      setPushSubscribed(false);
      setPushDenied(false);
    }
  }, []);

  const enablePush = useCallback(async () => {
    try {
      await enablePushNotifications();
      await checkPushState();
      addNotification({
        title: "Push notifications enabled",
        message: "You'll receive real-time exam and duty reminders",
        type: "success",
      });
    } catch (error) {
      addNotification({
        title: "Failed to enable notifications",
        message: error instanceof Error ? error.message : "Please check your browser settings",
        type: "error",
      });
      await checkPushState();
    }
  }, [addNotification, checkPushState]);

  // Check push state on mount and when service worker updates
  useEffect(() => {
    void checkPushState();

    if (pushSupported()) {
      navigator.serviceWorker?.addEventListener("message", (event) => {
        if (event.data?.type === "PUSH_RECEIVED") {
          addNotification({
            title: event.data.title || "New notification",
            message: event.data.body || "",
            type: "info",
          });
        }
      });
    }
  }, [checkPushState, addNotification]);

  return (
    <NotificationContext.Provider
      value={{
        notifications,
        addNotification,
        dismissNotification,
        pushAvailable,
        pushSubscribed,
        pushDenied,
        enablePush,
        checkPushState,
      }}
    >
      {children}
      <NotificationToast notifications={notifications} onDismiss={dismissNotification} />
    </NotificationContext.Provider>
  );
}

export function useNotifications() {
  const context = useContext(NotificationContext);
  if (!context) {
    throw new Error("useNotifications must be used within NotificationProvider");
  }
  return context;
}
