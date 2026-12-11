import { createContext, useCallback, useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { authApi, consumeAuthRedirect, tokens } from "../services/auth";
import type { AuthConfig, User } from "../services/auth";

interface AuthContextType {
  user: User | null;
  config: AuthConfig;
  ready: boolean; // terminou de checar se já havia login salvo
  redirectError: string; // erro vindo do login com Google
  clearRedirectError: () => void;
  login: (username: string, password: string) => Promise<User>;
  loginWithGoogle: () => void;
  logout: () => void;
}

const AuthContext = createContext<AuthContextType | null>(null);

// Lido uma vez, quando a página abre: tokens ou erro que o login com
// Google deixou no endereço (#access=... ou #auth_error=...).
const initialRedirect = consumeAuthRedirect();

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [config, setConfig] = useState<AuthConfig>({ google_enabled: false, login_required: false });
  const [ready, setReady] = useState(false);
  const [redirectError, setRedirectError] = useState(initialRedirect?.error ?? "");

  useEffect(() => {
    authApi.config().then(setConfig).catch(() => {});
    authApi
      .me()
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setReady(true));

    // authFetch avisa quando a sessão expirou de vez
    const onLogout = () => setUser(null);
    window.addEventListener("quiz:logout", onLogout);
    return () => window.removeEventListener("quiz:logout", onLogout);
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const u = await authApi.login(username, password);
    setUser(u);
    return u;
  }, []);

  const loginWithGoogle = useCallback(() => {
    // redirecionamento de verdade (não fetch): o Google precisa da página inteira
    window.location.href = authApi.googleUrl();
  }, []);

  const logout = useCallback(() => {
    tokens.clear();
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        config,
        ready,
        redirectError,
        clearRedirectError: () => setRedirectError(""),
        login,
        loginWithGoogle,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth precisa estar dentro de <AuthProvider>");
  return ctx;
}
