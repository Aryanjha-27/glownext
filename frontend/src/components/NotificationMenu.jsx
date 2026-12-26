import { useEffect, useRef, useState } from "react";
import { apiClient } from "@/api/apiClient";
import { useAuth } from "@/hooks/useAuth";

function BellIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="h-4 w-4" aria-hidden="true">
      <path d="M15 17h5l-1.4-1.4A2 2 0 0 1 18 14.2V11a6 6 0 1 0-12 0v3.2a2 2 0 0 1-.6 1.4L4 17h5" />
      <path d="M10 20a2 2 0 0 0 4 0" />
    </svg>
  );
}

function NotificationMenu() {
  const { user, setUser } = useAuth();
  const [isOpen, setIsOpen] = useState(false);
  const menuRef = useRef(null);
  const notifications = Array.isArray(user?.notifications) ? user.notifications : [];
  const unreadCount = notifications.filter((notification) => !notification.read).length;

  useEffect(() => {
    if (!isOpen) return undefined;

    const closeOnOutsideClick = (event) => {
      if (!menuRef.current?.contains(event.target)) setIsOpen(false);
    };
    const closeOnEscape = (event) => {
      if (event.key === "Escape") setIsOpen(false);
    };

    document.addEventListener("pointerdown", closeOnOutsideClick);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnOutsideClick);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [isOpen]);

  const markAsRead = async (notificationId) => {
    if (!notificationId) return;
    try {
      await apiClient.patch(`/notifications/${notificationId}/`, { read: true });
      setUser((currentUser) => {
        if (!currentUser?.notifications) return currentUser;
        return {
          ...currentUser,
          notifications: currentUser.notifications.map((notification) =>
            notification.id === notificationId ? { ...notification, read: true } : notification,
          ),
        };
      });
    } catch (error) {
      console.error("Failed to mark notification as read", error);
    }
  };

  const toggleMenu = async () => {
    const nextState = !isOpen;
    setIsOpen(nextState);
    if (!nextState) return;

    const unreadNotifications = notifications.filter((notification) => !notification.read);
    if (unreadNotifications.length === 0) return;

    await Promise.all(
      unreadNotifications.map((notification) =>
        apiClient.patch(`/notifications/${notification.id}/`, { read: true }),
      ),
    );
    setUser((currentUser) => {
      if (!currentUser?.notifications) return currentUser;
      return {
        ...currentUser,
        notifications: currentUser.notifications.map((notification) =>
          unreadNotifications.some((unread) => unread.id === notification.id)
            ? { ...notification, read: true }
            : notification,
        ),
      };
    });
  };

  return (
    <div className="relative" ref={menuRef}>
      <button
        type="button"
        onClick={toggleMenu}
        className="relative inline-flex h-10 w-10 items-center justify-center rounded-full border border-border bg-muted text-foreground transition hover:bg-muted/80"
        aria-label="Toggle notifications"
        aria-expanded={isOpen}
      >
        <BellIcon />
        {unreadCount > 0 ? (
          <span className="absolute -right-1 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-bold text-primary-foreground">
            {unreadCount}
          </span>
        ) : null}
      </button>

      {isOpen ? (
        <div className="absolute right-0 top-full mt-2 w-80 rounded-xl border border-border bg-background shadow-xl">
          <div className="border-b border-border px-4 py-3 text-sm font-semibold text-foreground">
            Notifications
          </div>
          <div className="max-h-80 overflow-auto">
            {notifications.length > 0 ? (
              notifications.slice(0, 5).map((notification) => (
                <button
                  key={notification.id}
                  type="button"
                  onClick={() => markAsRead(notification.id)}
                  className="block w-full border-b border-border px-4 py-3 text-left last:border-b-0 hover:bg-muted/50"
                >
                  <div className="flex items-start justify-between gap-3">
                    <p className="text-sm text-foreground">{notification.message}</p>
                    {!notification.read ? <span className="mt-1 h-2.5 w-2.5 rounded-full bg-primary" /> : null}
                  </div>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    {notification.notification_type}
                    {notification.created_at ? ` • ${new Date(notification.created_at).toLocaleDateString()}` : ""}
                  </p>
                </button>
              ))
            ) : (
              <div className="px-4 py-3 text-sm text-muted-foreground">No new notifications.</div>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}

export { NotificationMenu };
