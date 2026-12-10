import { useEffect, useState } from "react";
import { DownloadIcon } from "./ui";

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

export function PWAInstallPrompt() {
  const [deferredPrompt, setDeferredPrompt] = useState<BeforeInstallPromptEvent | null>(null);
  const [showPrompt, setShowPrompt] = useState(false);
  const [isInstalled, setIsInstalled] = useState(false);

  useEffect(() => {
    // Check if already installed
    if (window.matchMedia("(display-mode: standalone)").matches) {
      setIsInstalled(true);
      return;
    }

    // Listen for the beforeinstallprompt event
    const handleBeforeInstallPrompt = (e: Event) => {
      e.preventDefault();
      const promptEvent = e as BeforeInstallPromptEvent;
      setDeferredPrompt(promptEvent);
      
      // Show the prompt after 10 seconds
      setTimeout(() => setShowPrompt(true), 10000);
    };

    window.addEventListener("beforeinstallprompt", handleBeforeInstallPrompt);

    // Detect when app is installed
    window.addEventListener("appinstalled", () => {
      setIsInstalled(true);
      setShowPrompt(false);
      setDeferredPrompt(null);
    });

    return () => {
      window.removeEventListener("beforeinstallprompt", handleBeforeInstallPrompt);
    };
  }, []);

  const handleInstallClick = async () => {
    if (!deferredPrompt) return;

    // Show the install prompt
    await deferredPrompt.prompt();

    // Wait for the user's response
    const { outcome } = await deferredPrompt.userChoice;

    if (outcome === "accepted") {
      console.log("User accepted the install prompt");
    }

    // Clear the prompt
    setDeferredPrompt(null);
    setShowPrompt(false);
  };

  const handleDismiss = () => {
    setShowPrompt(false);
    // Show again after 24 hours
    localStorage.setItem("pwa-install-dismissed", Date.now().toString());
  };

  // Don't show if already installed or no prompt available
  if (isInstalled || !showPrompt || !deferredPrompt) {
    return null;
  }

  // Check if dismissed recently (within 24 hours)
  const dismissed = localStorage.getItem("pwa-install-dismissed");
  if (dismissed && Date.now() - parseInt(dismissed) < 24 * 60 * 60 * 1000) {
    return null;
  }

  return (
    <div className="fixed bottom-4 left-4 right-4 z-50 mx-auto max-w-md animate-slide-down sm:left-auto sm:right-6">
      <div className="rounded-xl border-2 border-brand bg-surface p-5 shadow-2xl">
        <div className="flex items-start gap-4">
          <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-brand-gradient text-white">
            <DownloadIcon />
          </div>
          <div className="min-w-0 flex-1">
            <p className="text-base font-bold text-ink">Install KLE Exams</p>
            <p className="mt-1 text-sm text-ink-muted">
              Add this app to your home screen for quick access and offline support. Works like a native app!
            </p>
          </div>
        </div>
        <div className="mt-4 flex gap-3">
          <button
            onClick={handleInstallClick}
            className="flex-1 rounded-lg bg-brand px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-brand-dark"
          >
            Install App
          </button>
          <button
            onClick={handleDismiss}
            className="rounded-lg border border-line px-4 py-2.5 text-sm font-semibold text-ink-muted transition-colors hover:bg-surface-alt"
          >
            Not Now
          </button>
        </div>
        <p className="mt-3 text-xs text-center text-ink-muted">
          Available on Chrome, Edge, and Safari on iOS 16.4+
        </p>
      </div>
    </div>
  );
}
