import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import {
  ApiError,
  apiRequest,
  clearAuthTokens,
  getStoredActiveBusinessId,
  getStoredRefreshToken,
  refreshSession,
  setAccessToken,
  setOnServerUnavailable,
  setOnSessionExpired,
  setStoredActiveBusinessId,
  setStoredRefreshToken,
} from "../api/client";
import type {
  MeResponse,
  MembershipSummary,
  Role,
  TokenResponse,
  UserLoginRequest,
  UserRegisterRequest,
} from "../api/types";

interface AuthContextValue {
  user: MeResponse | null;
  memberships: MembershipSummary[];
  activeBusinessId: string | null;
  activeMembership: MembershipSummary | null;
  activeRole: Role | null;
  isRestoring: boolean;
  serverWaking: boolean;
  retryConnection: () => Promise<void>;
  sessionExpiredMessage: boolean;
  clearSessionExpiredMessage: () => void;
  setActiveBusinessId: (id: string) => void;
  login: (payload: UserLoginRequest) => Promise<MeResponse>;
  register: (payload: UserRegisterRequest) => Promise<void>;
  logout: () => Promise<void>;
  refreshMe: () => Promise<MeResponse>;
}

const RETRY_DELAYS_MS = [5_000, 10_000, 20_000, 30_000];

const AuthContext = createContext<AuthContextValue | null>(null);

function pickActiveBusiness(
  memberships: MembershipSummary[],
  preferredId: string | null
): string | null {
  if (memberships.length === 0) {
    setStoredActiveBusinessId(null);
    return null;
  }
  const match = preferredId
    ? memberships.find((m) => m.business_id === preferredId)
    : undefined;
  const chosen = match ? match.business_id : memberships[0]!.business_id;
  setStoredActiveBusinessId(chosen);
  return chosen;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<MeResponse | null>(null);
  const [activeBusinessId, setActiveBusinessIdState] = useState<string | null>(
    () => getStoredActiveBusinessId()
  );
  const [isRestoring, setIsRestoring] = useState<boolean>(
    () => Boolean(getStoredRefreshToken())
  );
  const [serverWaking, setServerWaking] = useState(false);
  const [sessionExpiredMessage, setSessionExpiredMessage] = useState(false);
  const [retryCount, setRetryCount] = useState(0);
  const userRef = useRef<MeResponse | null>(null);
  userRef.current = user;

  const handleSessionExpired = useCallback(() => {
    clearAuthTokens();
    setUser(null);
    setActiveBusinessIdState(null);
    setServerWaking(false);
    setSessionExpiredMessage(true);
  }, []);

  useEffect(() => {
    setOnSessionExpired(handleSessionExpired);
    setOnServerUnavailable(setServerWaking);
    return () => {
      setOnSessionExpired(null);
      setOnServerUnavailable(null);
    };
  }, [handleSessionExpired]);

  const refreshMe = useCallback(async (): Promise<MeResponse> => {
    const me = await apiRequest<MeResponse>("/me");
    setUser(me);
    const chosen = pickActiveBusiness(me.memberships, getStoredActiveBusinessId());
    setActiveBusinessIdState(chosen);
    return me;
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function restore() {
      const rt = getStoredRefreshToken();
      if (!rt) {
        setIsRestoring(false);
        return;
      }
      const outcome = await refreshSession();
      if (cancelled) return;
      if (outcome === "invalid") {
        clearAuthTokens();
        setUser(null);
        setActiveBusinessIdState(null);
        setServerWaking(false);
        setIsRestoring(false);
        return;
      }
      if (outcome === "unavailable") {
        setServerWaking(true);
        setIsRestoring(false);
        return;
      }
      try {
        const me = await apiRequest<MeResponse>("/me");
        if (!cancelled) {
          setUser(me);
          setActiveBusinessIdState(
            pickActiveBusiness(me.memberships, getStoredActiveBusinessId())
          );
          setServerWaking(false);
        }
      } catch (err) {
        if (!cancelled) {
          if (
            err instanceof ApiError &&
            (err.status === 0 || err.status >= 500)
          ) {
            setServerWaking(true);
          } else {
            clearAuthTokens();
            setUser(null);
          }
        }
      } finally {
        if (!cancelled) {
          setIsRestoring(false);
        }
      }
    }
    void restore();
    return () => {
      cancelled = true;
    };
  }, []);

  const retryConnection = useCallback(async () => {
    const outcome = await refreshSession();
    if (outcome === "ok") {
      if (!userRef.current) {
        try {
          await refreshMe();
        } catch (err) {
          if (
            err instanceof ApiError &&
            (err.status === 0 || err.status >= 500)
          ) {
            setServerWaking(true);
            return;
          }
          clearAuthTokens();
          setUser(null);
          setActiveBusinessIdState(null);
          setServerWaking(false);
          return;
        }
      }
      setServerWaking(false);
      setRetryCount(0);
    } else if (outcome === "invalid") {
      handleSessionExpired();
    } else {
      setServerWaking(true);
    }
  }, [handleSessionExpired, refreshMe]);

  useEffect(() => {
    if (!serverWaking) {
      setRetryCount(0);
      return;
    }
    if (retryCount >= RETRY_DELAYS_MS.length) {
      return;
    }
    const delay = RETRY_DELAYS_MS[retryCount]!;
    let timerId: ReturnType<typeof setTimeout> | null = null;
    let onVisChange: (() => void) | null = null;

    const triggerRetry = () => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        onVisChange = () => {
          if (document.visibilityState === "visible") {
            if (onVisChange) {
              document.removeEventListener("visibilitychange", onVisChange);
              onVisChange = null;
            }
            setRetryCount((c) => c + 1);
            void retryConnection();
          }
        };
        document.addEventListener("visibilitychange", onVisChange);
        return;
      }
      setRetryCount((c) => c + 1);
      void retryConnection();
    };

    timerId = setTimeout(triggerRetry, delay);

    return () => {
      if (timerId !== null) clearTimeout(timerId);
      if (onVisChange) {
        document.removeEventListener("visibilitychange", onVisChange);
      }
    };
  }, [serverWaking, retryCount, retryConnection]);

  const login = useCallback(
    async (payload: UserLoginRequest): Promise<MeResponse> => {
      const tokens = await apiRequest<TokenResponse>("/auth/login", {
        method: "POST",
        body: payload,
        skipAuth: true,
      });
      setAccessToken(tokens.access_token);
      setStoredRefreshToken(tokens.refresh_token);
      setSessionExpiredMessage(false);
      return refreshMe();
    },
    [refreshMe]
  );

  const register = useCallback(async (payload: UserRegisterRequest): Promise<void> => {
    await apiRequest("/auth/register", {
      method: "POST",
      body: payload,
      skipAuth: true,
    });
  }, []);

  const logout = useCallback(async (): Promise<void> => {
    const rt = getStoredRefreshToken();
    try {
      if (rt) {
        await apiRequest("/auth/logout", {
          method: "POST",
          body: { refresh_token: rt },
          skipAuth: true,
        });
      }
    } catch {
      // Clear local state regardless of server response
    } finally {
      clearAuthTokens();
      setStoredActiveBusinessId(null);
      setUser(null);
      setActiveBusinessIdState(null);
    }
  }, []);

  const setActiveBusinessId = useCallback((id: string) => {
    setStoredActiveBusinessId(id);
    setActiveBusinessIdState(id);
  }, []);

  const memberships = useMemo(() => user?.memberships ?? [], [user]);
  const activeMembership = useMemo(
    () => memberships.find((m) => m.business_id === activeBusinessId) ?? null,
    [memberships, activeBusinessId]
  );
  const activeRole = (activeMembership?.role as Role | undefined) ?? null;

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      memberships,
      activeBusinessId,
      activeMembership,
      activeRole,
      isRestoring,
      serverWaking,
      retryConnection,
      sessionExpiredMessage,
      clearSessionExpiredMessage: () => setSessionExpiredMessage(false),
      setActiveBusinessId,
      login,
      register,
      logout,
      refreshMe,
    }),
    [
      user,
      memberships,
      activeBusinessId,
      activeMembership,
      activeRole,
      isRestoring,
      serverWaking,
      retryConnection,
      sessionExpiredMessage,
      setActiveBusinessId,
      login,
      register,
      logout,
      refreshMe,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
