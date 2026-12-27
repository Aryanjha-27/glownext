import { createContext, useCallback, useEffect, useMemo, useState } from "react";
import { getToken, isBackendMissing, setTokens, UNAUTHORIZED_EVENT } from "@/api/apiClient";
import * as authApi from "@/api/authApi";
const AuthContext = createContext(null);
function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [authUnavailable, setAuthUnavailable] = useState(false);
  const loadUser = useCallback(async () => {
    if (!getToken()) {
      setUser(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const me = await authApi.getCurrentUser();
      setUser(me);
      setAuthUnavailable(false);
    } catch (error) {
      setUser(null);
      if (isBackendMissing(error)) setAuthUnavailable(true);
      else setTokens(null, null);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    void loadUser();
  }, [loadUser]);

  useEffect(() => {
    const onUnauthorized = () => setUser(null);
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  const currentUserId = user?.id;
  useEffect(() => {
    if (!currentUserId || user?.is_staff || user?.is_superuser) return undefined;

    let active = true;
    const refreshNotifications = async () => {
      try {
        const notifications = await authApi.getNotifications();
        if (!active || !Array.isArray(notifications)) return;
        setUser((currentUser) =>
          currentUser?.id === currentUserId
            ? { ...currentUser, notifications }
            : currentUser,
        );
      } catch (error) {
        if (active) console.error("Failed to refresh notifications", error);
      }
    };

    void refreshNotifications();
    const intervalId = window.setInterval(refreshNotifications, 30000);
    window.addEventListener("focus", refreshNotifications);
    return () => {
      active = false;
      window.clearInterval(intervalId);
      window.removeEventListener("focus", refreshNotifications);
    };
  }, [currentUserId, user?.is_staff, user?.is_superuser]);

  const value = useMemo(
    () => ({
      user,
      userType: user?.profile?.user_type ?? user?.user_type ?? null,
      isAuthenticated: Boolean(user),
      loading,
      authUnavailable,
      login: async (email, password) => {
        const data = await authApi.login({ email, password });
        if (data.user) {
          setUser(data.user);
          return data.user;
        }
        await loadUser();
        return user;
      },
      register: async (payload) => {
        const data = await authApi.register(payload);
        if (data?.user) {
          setUser(data.user);
        }
        return data;
      },
      logout: async ({ server = true } = {}) => {
        await authApi.logout({ server });
        setUser(null);
      },
      refresh: loadUser,
      setUser,
    }),
    [user, loading, authUnavailable, loadUser],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
export { AuthContext, AuthProvider };
