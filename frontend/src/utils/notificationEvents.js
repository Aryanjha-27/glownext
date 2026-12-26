const NOTIFICATION_EVENT = "glownext:notification";

function dispatchNotification(type, message) {
  if (typeof window === "undefined" || !message) return;
  window.dispatchEvent(new CustomEvent(NOTIFICATION_EVENT, {
    detail: { type, message: String(message) },
  }));
}

export { NOTIFICATION_EVENT, dispatchNotification };
