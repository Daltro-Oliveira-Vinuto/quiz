import { useState } from "react";
import { useAuth } from "../context/AuthContext";
import { authFetch, errorMessage } from "../services/auth";
import styles from "./Auth.module.css";

interface Props {
  onBack: () => void;
}

interface ImportResult {
  dry_run: boolean;
  ok: boolean;
  linhas: number;
  quizzes_criados: string[];
  categorias_criadas: string[];
  questoes_criadas: number;
  questoes_puladas: number;
  erros: { linha: number; erro: string }[];
}

type Source = "file" | "url";

export function ImportPage({ onBack }: Props) {
  const { user } = useAuth();
  const [source, setSource] = useState<Source>("file");
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<ImportResult | null>(null);

  if (!user?.is_staff) {
    return (
      <div className={styles.page}>
        <div className={styles.card}>
          <p className={styles.error}>Só administradores podem importar planilhas.</p>
          <button className={styles.linkBtn} onClick={onBack}>← Voltar</button>
        </div>
      </div>
    );
  }

  const send = async (dryRun: boolean) => {
    setError("");
    setResult(null);
    setBusy(true);
    try {
      let res: Response;
      if (source === "file") {
        if (!file) throw new Error("Escolha um arquivo .xlsx, .csv ou .zip.");
        const form = new FormData();
        form.append("file", file);
        form.append("dry_run", String(dryRun));
        res = await authFetch("/admin/importar/", { method: "POST", body: form });
      } else {
        if (!url.trim()) throw new Error("Cole o link da planilha do Google.");
        res = await authFetch("/admin/importar/", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url: url.trim(), dry_run: dryRun }),
        });
      }

      const data = await res.json().catch(() => null);
      if (data && "linhas" in data) {
        setResult(data as ImportResult);
      } else if (!res.ok) {
        throw new Error(data?.detail ?? (await errorMessage(res)));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha na importação.");
    } finally {
      setBusy(false);
    }
  };

  const downloadTemplate = async () => {
    setError("");
    const res = await authFetch("/admin/modelo-planilha/");
    if (!res.ok) {
      setError(await errorMessage(res));
      return;
    }
    const blob = await res.blob();
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "modelo_quiz.xlsx";
    link.click();
    URL.revokeObjectURL(link.href);
  };

  return (
    <div className={styles.page}>
      <div className={`${styles.card} ${styles.wide}`}>
        <h2 className={styles.title}>Importar questões de planilha</h2>
        <p className={styles.hint}>
          Uma linha por questão. Quizzes e categorias que não existem são criados; questões que já
          existem no mesmo quiz são puladas, então dá para reenviar a mesma planilha.{" "}
          <button className={styles.inlineLink} onClick={downloadTemplate} type="button">
            Baixar modelo (.xlsx)
          </button>
        </p>

        <div className={styles.tabs} role="tablist">
          <button
            className={source === "file" ? styles.tabActive : styles.tab}
            onClick={() => setSource("file")}
            type="button"
          >
            Arquivo (.xlsx / .csv / .zip)
          </button>
          <button
            className={source === "url" ? styles.tabActive : styles.tab}
            onClick={() => setSource("url")}
            type="button"
          >
            Link do Google Sheets
          </button>
        </div>

        {source === "file" && (
          <input
            className={styles.input}
            type="file"
            accept=".xlsx,.csv,.zip,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv,application/zip"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setResult(null);
            }}
          />
        )}
        {source === "file" && (
          <p className={styles.small}>
            Imagens do computador: junte a planilha e as imagens num .zip e escreva na coluna
            imagem_url só o nome do arquivo.
          </p>
        )}
        {source === "url" && (
          <>
            <input
              className={styles.input}
              type="url"
              placeholder="https://docs.google.com/spreadsheets/d/…"
              value={url}
              onChange={(e) => {
                setUrl(e.target.value);
                setResult(null);
              }}
            />
            <p className={styles.small}>
              A planilha precisa estar compartilhada como “Qualquer pessoa com o link: Leitor”.
            </p>
          </>
        )}

        {error && <p className={styles.error}>{error}</p>}

        <div className={styles.row}>
          <button className={styles.secondaryBtn} disabled={busy} onClick={() => send(true)} type="button">
            {busy ? "Aguarde…" : "Validar"}
          </button>
          <button className={styles.primaryBtn} disabled={busy} onClick={() => send(false)} type="button">
            {busy ? "Aguarde…" : "Importar"}
          </button>
        </div>

        {result && <ResultBox result={result} />}

        <button className={styles.linkBtn} onClick={onBack} type="button">
          ← Voltar
        </button>
      </div>
    </div>
  );
}

function ResultBox({ result }: { result: ImportResult }) {
  if (!result.ok) {
    return (
      <div className={styles.resultError}>
        <strong>Nada foi gravado.</strong> Corrija as linhas abaixo e envie de novo:
        <ul>
          {result.erros.map((e, i) => (
            <li key={i}>
              Linha {e.linha}: {e.erro}
            </li>
          ))}
        </ul>
      </div>
    );
  }

  const verb = result.dry_run ? "seriam criadas" : "criadas";
  return (
    <div className={styles.resultOk}>
      <strong>{result.dry_run ? "Planilha válida (nada foi gravado ainda)." : "Importação concluída."}</strong>
      <ul>
        <li>
          {result.questoes_criadas} questões {verb}
          {result.questoes_puladas > 0 && `, ${result.questoes_puladas} já existiam e foram puladas`}
        </li>
        {result.quizzes_criados.length > 0 && <li>Quizzes novos: {result.quizzes_criados.join(", ")}</li>}
        {result.categorias_criadas.length > 0 && (
          <li>Categorias novas: {result.categorias_criadas.join(", ")}</li>
        )}
      </ul>
    </div>
  );
}
