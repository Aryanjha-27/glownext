import { useCallback, useEffect, useRef, useState } from "react";
import { NOTIFICATION_EVENT } from "@/utils/notificationEvents";
import { NotificationContext } from "./notificationContextStore";

const notificationStyles = {
  success: {
    icon: "fa-circle-check",
    classes: "border-emerald-200 bg-emerald-50 text-emerald-900",
  },
  error: {
    icon: "fa-circle-exclamation",
    classes: "border-red-200 bg-red-50 text-red-900",
  },
  warning: {
    icon: "fa-triangle-exclamation",
    classes: "border-amber-200 bg-amber-50 text-amber-950",
  },
  info: {
    icon: "fa-circle-info",
    classes: "border-sky-200 bg-sky-50 text-sky-950",
  },
};

function NotificationProvider({ children }) {
  const [notifications, setNotifications] = useState([]);
  const [confirmation, setConfirmation] = useState(null);
  const notificationRef = useRef([]);
  const timers = useRef(new Map());
  const confirmationRef = useRef(null);
  const confirmationQueue = useRef([]);
  const nextId = useRef(0);
  const cancelButton = useRef(null);
  const confirmationDialog = useRef(null);
  const previousFocus = useRef(null);

  const dismiss = useCallback((id) => {
    window.clearTimeout(timers.current.get(id));
    timers.current.delete(id);
    const remaining = notificationRef.current.filter((item) => item.id !== id);
    notificationRef.current = remaining;
    setNotifications(remaining);
  }, []);

  const notify = useCallback((type, message) => {
    const safeType = notificationStyles[type] ? type : "info";
    const text = String(message ?? "").trim();
    if (!text || notificationRef.current.some((item) => item.type === safeType && item.message === text)) return;

    const item = { id: ++nextId.current, type: safeType, message: text };
    const next = [...notificationRef.current, item];
    while (next.length > 4) {
      const removed = next.shift();
      window.clearTimeout(timers.current.get(removed.id));
      timers.current.delete(removed.id);
    }
    notificationRef.current = next;
    setNotifications(next);
    timers.current.set(item.id, window.setTimeout(() => dismiss(item.id), 3600));
  }, [dismiss]);

  const requestConfirmation = useCallback((options) => new Promise((resolve) => {
    const item = {
      title: options.title ?? "Please confirm",
      message: options.message ?? "Are you sure you want to continue?",
      confirmLabel: options.confirmLabel ?? "Confirm",
      cancelLabel: options.cancelLabel ?? "Cancel",
      variant: options.variant ?? "default",
      resolve,
    };
    if (confirmationRef.current) {
      confirmationQueue.current.push(item);
    } else {
      previousFocus.current = document.activeElement;
      confirmationRef.current = item;
      setConfirmation(item);
    }
  }), []);

  const answerConfirmation = useCallback((answer) => {
    const current = confirmationRef.current;
    if (!current) return;
    current.resolve(answer);
    const next = confirmationQueue.current.shift() ?? null;
    confirmationRef.current = next;
    setConfirmation(next);
  }, []);

  useEffect(() => {
    const onNotification = (event) => {
      const detail = event.detail;
      if (detail) notify(detail.type, detail.message);
    };
    window.addEventListener(NOTIFICATION_EVENT, onNotification);
    return () => window.removeEventListener(NOTIFICATION_EVENT, onNotification);
  }, [notify]);

  useEffect(() => {
    if (!confirmation) {
      previousFocus.current?.focus?.();
      previousFocus.current = null;
      return undefined;
    }
    cancelButton.current?.focus();
    const handleDialogKeydown = (event) => {
      if (event.key === "Escape") answerConfirmation(false);
      if (event.key !== "Tab") return;
      const focusable = confirmationDialog.current?.querySelectorAll(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      );
      if (!focusable?.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", handleDialogKeydown);
    return () => window.removeEventListener("keydown", handleDialogKeydown);
  }, [answerConfirmation, confirmation]);

  useEffect(() => () => {
    timers.current.forEach((timer) => window.clearTimeout(timer));
    confirmationRef.current?.resolve(false);
    confirmationQueue.current.forEach((item) => item.resolve(false));
  }, []);

  return (
    <NotificationContext.Provider value={{ notify, confirm: requestConfirmation }}>
      {children}
      <div className="gn-notification-stack" aria-live="polite" aria-relevant="additions">
        {notifications.map((item) => {
          const style = notificationStyles[item.type];
          return (
            <div
              key={item.id}
              role={item.type === "error" || item.type === "warning" ? "alert" : "status"}
              className={`gn-notification-item pointer-events-auto flex items-start gap-3 rounded-xl border px-4 py-3 shadow-lg ${style.classes}`}
            >
              <i className={`fa-solid ${style.icon} mt-0.5 shrink-0`} aria-hidden="true" />
              <p className="min-w-0 flex-1 text-sm font-semibold">{item.message}</p>
              <button
                type="button"
                onClick={() => dismiss(item.id)}
                className="shrink-0 rounded p-1 opacity-70 hover:opacity-100 focus:outline-none focus:ring-2 focus:ring-current"
                aria-label="Dismiss notification"
              >
                <i className="fa-solid fa-xmark" aria-hidden="true" />
              </button>
            </div>
          );
        })}
      </div>

      {confirmation ? (
        <div
          className="gn-confirmation-backdrop"
          onClick={(event) => {
            if (event.target === event.currentTarget) answerConfirmation(false);
          }}
        >
          <section
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="gn-confirmation-title"
            aria-describedby="gn-confirmation-message"
            ref={confirmationDialog}
            className="w-full max-w-md rounded-2xl border border-border bg-background p-5 text-foreground shadow-2xl"
          >
            <div className="flex items-start gap-3">
              <span className="grid size-10 shrink-0 place-items-center rounded-full bg-amber-100 text-amber-700">
                <i className="fa-solid fa-triangle-exclamation" aria-hidden="true" />
              </span>
              <div>
                <h2 id="gn-confirmation-title" className="font-display text-xl">{confirmation.title}</h2>
                <p id="gn-confirmation-message" className="mt-1 text-sm text-muted-foreground">
                  {confirmation.message}
                </p>
              </div>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button
                ref={cancelButton}
                type="button"
                onClick={() => answerConfirmation(false)}
                className="gn-btn gn-btn-outline"
              >
                {confirmation.cancelLabel}
              </button>
              <button
                type="button"
                onClick={() => answerConfirmation(true)}
                className={`gn-btn ${confirmation.variant === "danger" ? "bg-red-600 text-white hover:bg-red-700" : "gn-btn-primary"}`}
              >
                {confirmation.confirmLabel}
              </button>
            </div>
          </section>
        </div>
      ) : null}
    </NotificationContext.Provider>
  );
}

export { NotificationProvider };
