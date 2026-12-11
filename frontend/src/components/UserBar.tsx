import { useAuth } from "../context/AuthContext";
import styles from "./UserBar.module.css";

interface Props {
  onLogin: () => void;
  onImport: () => void;
}

/** Barra no topo: "Entrar" ou o nome de quem está logado. */
export function UserBar({ onLogin, onImport }: Props) {
  const { user, ready, logout, redirectError, clearRedirectError } = useAuth();

  return (
    <div className={styles.bar}>
      {redirectError && (
        <p className={styles.error} role="alert">
          {redirectError}
          <button onClick={clearRedirectError} aria-label="Fechar">×</button>
        </p>
      )}
      <div className={styles.actions}>
        {!ready ? null : user ? (
          <>
            <span className={styles.name}>Olá, {user.display_name}</span>
            {user.is_staff && (
              <button className={styles.btn} onClick={onImport}>
                📥 Importar planilha
              </button>
            )}
            <button className={styles.btnGhost} onClick={logout}>
              Sair
            </button>
          </>
        ) : (
          <button className={styles.btn} onClick={onLogin}>
            Entrar
          </button>
        )}
      </div>
    </div>
  );
}
