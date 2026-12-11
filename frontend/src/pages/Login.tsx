import { useState } from "react";
import { useAuth } from "../context/AuthContext";
import styles from "./Auth.module.css";

interface Props {
  onDone: () => void;
  onBack: () => void;
  reason?: string;
}

export function Login({ onDone, onBack, reason }: Props) {
  const { login, loginWithGoogle, config } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await login(username.trim(), password);
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Não foi possível entrar.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className={styles.page}>
      <div className={styles.card}>
        <h2 className={styles.title}>Entrar</h2>
        {reason && <p className={styles.hint}>{reason}</p>}

        {error && <p className={styles.error}>{error}</p>}

        <form onSubmit={handleSubmit} className={styles.form}>
          <label className={styles.label} htmlFor="username">
            Usuário ou email
          </label>
          <input
            id="username"
            className={styles.input}
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
            autoFocus
          />

          <label className={styles.label} htmlFor="password">
            Senha
          </label>
          <input
            id="password"
            className={styles.input}
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />

          <button className={styles.primaryBtn} type="submit" disabled={loading}>
            {loading ? "Entrando…" : "Entrar"}
          </button>
        </form>

        {config.google_enabled && (
          <>
            <div className={styles.divider}>
              <span>ou</span>
            </div>
            <button className={styles.googleBtn} onClick={loginWithGoogle} type="button">
              <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
                <path fill="#FFC107" d="M43.6 20H24v8h11.3C33.6 33.1 29.3 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.1 7.9 3l5.7-5.7C34 6.5 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.7-.4-4z" />
                <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.5 16.1 18.9 13 24 13c3.1 0 5.8 1.1 7.9 3l5.7-5.7C34 6.5 29.3 4 24 4 16.3 4 9.6 8.3 6.3 14.7z" />
                <path fill="#4CAF50" d="M24 44c5.2 0 9.9-1.9 13.5-5.1l-6.2-5.3C29.4 35.2 26.8 36 24 36c-5.3 0-9.6-2.9-11.3-7.1L6 34c3.3 6.4 9.9 10 18 10z" />
                <path fill="#1976D2" d="M43.6 20H24v8h11.3c-1 2.8-2.9 5.1-5.5 6.6l6.2 5.3C39.9 36.4 44 30.7 44 24c0-1.3-.1-2.7-.4-4z" />
              </svg>
              Entrar com Google
            </button>
          </>
        )}

        <p className={styles.small}>
          Ainda não tem acesso? Peça ao administrador para cadastrar você.
        </p>

        <button className={styles.linkBtn} onClick={onBack} type="button">
          ← Voltar
        </button>
      </div>
    </div>
  );
}
