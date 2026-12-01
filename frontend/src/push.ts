import { api } from "./api/client";

/** Web Push helpers. Push works only over HTTPS (or localhost) in browsers with service workers. */
export const pushSupported = (): boolean =>
  typeof window !== "undefined" && window.isSecureContext && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

export async function registerServiceWorker(): Promise<ServiceWorkerRegistration | null> {
  if (!pushSupported()) return null;
  try { return await navigator.serviceWorker.register("/sw.js"); } catch { return null; }
}

function keyBytes(base64url: string): ArrayBuffer {
  const pad = "=".repeat((4 - (base64url.length % 4)) % 4);
  const raw = atob((base64url + pad).replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out.buffer;
}

export interface PushState { available: boolean; subscribed: boolean; denied: boolean }

/** Whether this browser can subscribe (server enabled + browser support) and whether it already has. */
export async function pushState(): Promise<PushState> {
  if (!pushSupported()) return { available: false, subscribed: false, denied: false };
  const cfg = await api<{ enabled: boolean; public_key: string | null }>("/push/config").catch(() => ({ enabled: false, public_key: null }));
  if (!cfg.enabled) return { available: false, subscribed: false, denied: false };
  const reg = await navigator.serviceWorker.getRegistration();
  const sub = reg ? await reg.pushManager.getSubscription() : null;
  return { available: true, subscribed: !!sub, denied: Notification.permission === "denied" };
}

/** Ask permission, subscribe this browser and register the subscription with the server. */
export async function enablePush(): Promise<void> {
  const cfg = await api<{ enabled: boolean; public_key: string | null }>("/push/config");
  if (!cfg.enabled || !cfg.public_key) throw new Error("Push notifications are not enabled on this server.");
  if ((await Notification.requestPermission()) !== "granted") throw new Error("Notifications are blocked for this site in your browser settings.");
  const reg = (await navigator.serviceWorker.getRegistration()) ?? (await registerServiceWorker());
  if (!reg) throw new Error("This browser cannot receive push notifications.");
  const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(cfg.public_key) });
  const j = sub.toJSON() as { endpoint: string; keys: { p256dh: string; auth: string } };
  await api("/me/push-subscriptions", { method: "POST", json: { endpoint: j.endpoint, keys: j.keys } });
}

export async function disablePush(): Promise<void> {
  const reg = await navigator.serviceWorker.getRegistration();
  const sub = reg ? await reg.pushManager.getSubscription() : null;
  if (!sub) return;
  await api("/me/push-subscriptions/remove", { method: "POST", json: { endpoint: sub.endpoint } }).catch(() => undefined);
  await sub.unsubscribe();
}
