"use client";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  api,
  ApiError,
  configureSession,
  login as loginApi,
  logout as logoutApi,
  refreshSession,
} from "@/lib/api";
import type { Account } from "@/lib/types";

type Auth = {
  account: Account | null;
  loading: boolean;
  error: unknown;
  exitDestination: string | null;
  restore: () => Promise<void>;
  reloadAccount: () => Promise<void>;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
};
const AuthContext = createContext<Auth | null>(null);
export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("Missing authentication provider");
  return value;
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { retry: false, refetchOnWindowFocus: true, staleTime: 0 },
          mutations: { retry: false },
        },
      }),
  );
  const [account, setAccount] = useState<Account | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [exitDestination, setExitDestination] = useState<string | null>(null);
  const reloadAccount = useCallback(async () => {
    setAccount((await api<Account>("/me")).data);
  }, []);
  const restore = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      await refreshSession();
      await reloadAccount();
    } catch (e) {
      if (!(e instanceof ApiError && e.problem.status === 401)) setError(e);
    } finally {
      setLoading(false);
    }
  }, [reloadAccount]);
  useEffect(() => {
    configureSession((destination) => {
      void client.cancelQueries();
      client.clear();
      setAccount(null);
      setExitDestination(destination || null);
    });
    const timer = window.setTimeout(() => void restore(), 0);
    return () => window.clearTimeout(timer);
  }, [client, restore]);
  const signIn = async (email: string, password: string) => {
    await loginApi(email, password);
    await reloadAccount();
    setError(null);
  };
  const signOut = async () => {
    await logoutApi();
    setError(null);
  };
  return (
    <QueryClientProvider client={client}>
      <AuthContext.Provider
        value={{
          account,
          loading,
          error,
          exitDestination,
          restore,
          reloadAccount,
          signIn,
          signOut,
        }}
      >
        {children}
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}
