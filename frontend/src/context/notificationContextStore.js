import { createContext, useContext } from "react";

const NotificationContext = createContext(null);

function useNotifications() {
  const context = useContext(NotificationContext);
  if (!context) throw new Error("useNotifications must be used within NotificationProvider.");
  return context;
}

export { NotificationContext, useNotifications };
