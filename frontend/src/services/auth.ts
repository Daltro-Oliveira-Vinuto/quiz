// Tokens JWT do login (guardados no localStorage do navegador).

export const API_BASE = (import.meta.env.VITE_API_URL ?? "http://localhost:8000/api").replace(/\/$/, "");

export interface User {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  display_name: string;
  is_staff: boolean;
}

export interface AuthConfig {
  google_enabled: boolean;
  login_required: boolean;
}

const ACCESS = "quiz_access";
const REFRESH = "quiz_refresh";

// localStorage pode lançar erro (modo privado, iframe sem permissão)
function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    /* ignora: o login dura só enquanto a aba estiver aberta */
  }
}

let memoryAccess: string | null = read(ACCESS);
let memoryRefresh: string | null = read(REFRESH);

export const tokens = {
  get access() {
    return memoryAccess;
  },
  get refresh() {
    return memoryRefresh;
  },
  set(access: string, refresh: string) {
    memoryAccess = access;
    memoryRefresh = refresh;
    write(ACCESS, access);
    write(REFRESH, refresh);
  },
  clear() {
    memoryAccess = null;
    memoryRefresh = null;
    write(ACCESS, null);
    write(REFRESH, null);
  },
};

async function errorMessage(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data?.detail === "string") return data.detail;
  } catch {
    /* resposta sem JSON */
  }
  if (res.status === 429) return "Muitas tentativas. Espere um minuto e tente de novo.";
  return `Erro ${res.status}`;
}

let refreshing: Promise<boolean> | null = null;

/** Troca o refresh token por um novo access token. Devolve false se não deu. */
export function refreshAccess(): Promise<boolean> {
  if (!memoryRefresh) return Promise.resolve(false);
  if (!refreshing) {
    refreshing = fetch(`${API_BASE}/auth/refresh/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh: memoryRefresh }),
    })
      .then(async (res) => {
        if (!res.ok) {
          tokens.clear();
          return false;
        }
        const data = await res.json();
        // ROTATE_REFRESH_TOKENS=True no backend: vem um refresh novo também
        tokens.set(data.access, data.refresh ?? memoryRefresh);
        return true;
      })
      .catch(() => false)
      .finally(() => {
        refreshing = null;
      });
  }
  return refreshing;
}

/**
 * fetch com o token de acesso. Se o token venceu, renova e tenta de novo;
 * se não der para renovar, sai do login e repete sem token (as rotas
 * públicas continuam funcionando).
 */
export async function authFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const send = () => {
    const headers = new Headers(options.headers);
    if (memoryAccess) headers.set("Authorization", `Bearer ${memoryAccess}`);
    return fetch(`${API_BASE}${path}`, { ...options, headers });
  };

  let res = await send();
  if (res.status === 401 && memoryAccess) {
    const ok = await refreshAccess();
    if (!ok) {
      tokens.clear();
      window.dispatchEvent(new Event("quiz:logout"));
    }
    res = await send();
  }
  return res;
}

export const authApi = {
  config: async (): Promise<AuthConfig> => {
    const res = await fetch(`${API_BASE}/auth/config/`);
    if (!res.ok) return { google_enabled: false, login_required: false };
    return res.json();
  },

  login: async (username: string, password: string): Promise<User> => {
    const res = await fetch(`${API_BASE}/auth/login/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    if (!res.ok) throw new Error(await errorMessage(res));
    const data = await res.json();
    tokens.set(data.access, data.refresh);
    return data.user as User;
  },

  me: async (): Promise<User | null> => {
    if (!memoryAccess) return null;
    const res = await authFetch("/auth/me/");
    if (!res.ok) return null;
    return res.json();
  },

  googleUrl: () => `${API_BASE}/auth/google/`,
};

/**
 * O login com Google volta para o site com o resultado no fragmento:
 *   https://site/#access=...&refresh=...   ou   https://site/#auth_error=...
 * Lê, guarda os tokens e limpa a barra de endereço.
 */
export function consumeAuthRedirect(): { error?: string } | null {
  const hash = window.location.hash.replace(/^#/, "");
  if (!hash) return null;
  const params = new URLSearchParams(hash);
  const access = params.get("access");
  const refresh = params.get("refresh");
  const error = params.get("auth_error");
  if (!access && !error) return null;

  window.history.replaceState(null, "", window.location.pathname + window.location.search);
  if (access && refresh) {
    tokens.set(access, refresh);
    return {};
  }
  return { error: error ?? "Falha no login." };
}

export { errorMessage };
