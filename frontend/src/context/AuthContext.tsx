import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { useNavigate } from "react-router-dom";

import {
  apiClient,
  getStoredToken,
  setStoredToken,
  setUnauthorizedHandler,
} from "../lib/api";
import type { User } from "../types/api";

const PENDING_URL_KEY = "snipway_pending_url";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  publicBaseUrl: string;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  logout: () => void;
  setPendingUrl: (url: string) => void;
  consumePendingUrl: () => string;
  peekPendingUrl: () => string;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function getDefaultBaseUrl(): string {
  const envUrl = import.meta.env.VITE_PUBLIC_BASE_URL;
  if (typeof envUrl === "string" && envUrl.trim()) {
    return envUrl.trim().replace(/\/+$/, "");
  }
  if (typeof window !== "undefined") {
    return window.location.origin;
  }
  return "http://localhost:8000";
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(() => Boolean(getStoredToken()));
  const [publicBaseUrl, setPublicBaseUrl] = useState<string>(getDefaultBaseUrl);

  const logout = useCallback(() => {
    setStoredToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null);
      navigate("/login", { replace: true });
    });
    return () => setUnauthorizedHandler(null);
  }, [navigate]);

  useEffect(() => {
    let active = true;
    apiClient
      .getPublicConfig()
      .then((cfg) => {
        if (active && cfg.public_base_url) {
          setPublicBaseUrl(cfg.public_base_url);
        }
      })
      .catch(() => {
        // Keep fallback base URL
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setLoading(false);
      return;
    }

    let active = true;
    apiClient
      .getMe()
      .then((me) => {
        if (active) setUser(me);
      })
      .catch(() => {
        if (active) setUser(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const login = async (email: string, password: string) => {
    const tokenResp = await apiClient.login(email, password);
    setStoredToken(tokenResp.access_token);
    const me = await apiClient.getMe();
    setUser(me);
  };

  const register = async (email: string, password: string) => {
    await apiClient.register(email, password);
    await login(email, password);
  };

  const setPendingUrl = useCallback((url: string) => {
    try {
      if (url.trim()) {
        window.sessionStorage.setItem(PENDING_URL_KEY, url.trim());
      } else {
        window.sessionStorage.removeItem(PENDING_URL_KEY);
      }
    } catch {
      // Ignore storage errors
    }
  }, []);

  const peekPendingUrl = useCallback((): string => {
    try {
      return window.sessionStorage.getItem(PENDING_URL_KEY) || "";
    } catch {
      return "";
    }
  }, []);

  const consumePendingUrl = useCallback((): string => {
    try {
      const value = window.sessionStorage.getItem(PENDING_URL_KEY) || "";
      window.sessionStorage.removeItem(PENDING_URL_KEY);
      return value;
    } catch {
      return "";
    }
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        publicBaseUrl,
        login,
        register,
        logout,
        setPendingUrl,
        consumePendingUrl,
        peekPendingUrl,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
