import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import {
  apiRequest,
  clearAuthTokens,
  getStoredActiveBusinessId,
  getStoredRefreshToken,
  refreshSession,
  setAccessToken,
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
  sessionExpiredMessage: boolean;
  clearSessionExpiredMessage: () => void;
  setActiveBusinessId: (id: string) => void;
  login: (payload: UserLoginRequest) => Promise<MeResponse>;
  register: (payload: UserRegisterRequest) => Promise<void>;
  logout: () => Promise<void>;
  refreshMe: () => Promise<MeResponse>;
}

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
  const [sessionExpiredMessage, setSessionExpiredMessage] = useState(false);

  const handleSessionExpired = useCallback(() => {
    clearAuthTokens();
    setUser(null);
    setActiveBusinessIdState(null);
    setSessionExpiredMessage(true);
  }, []);

  useEffect(() => {
    setOnSessionExpired(handleSessionExpired);
    return () => setOnSessionExpired(null);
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
      const ok = await refreshSession();
      if (!ok) {
        if (!cancelled) {
          clearAuthTokens();
          setUser(null);
          setIsRestoring(false);
        }
        return;
      }
      try {
        const me = await apiRequest<MeResponse>("/me");
        if (!cancelled) {
          setUser(me);
          setActiveBusinessIdState(
            pickActiveBusiness(me.memberships, getStoredActiveBusinessId())
          );
        }
      } catch {
        if (!cancelled) {
          clearAuthTokens();
          setUser(null);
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
