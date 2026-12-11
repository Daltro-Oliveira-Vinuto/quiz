import { useState } from "react";
import { useAuth } from "./context/AuthContext";
import { Home } from "./pages/Home";
import { ImportPage } from "./pages/ImportPage";
import { Login } from "./pages/Login";
import { QuizPage } from "./pages/QuizPage";
import { Ranking } from "./pages/Ranking";

type View =
  | { page: "home" }
  | { page: "quiz"; quizId: number }
  | { page: "ranking"; quizId?: number }
  | { page: "login"; next?: View; reason?: string }
  | { page: "import" };

export default function App() {
  const { user, config } = useAuth();
  const [view, setView] = useState<View>({ page: "home" });

  const goHome = () => setView({ page: "home" });
  const goRanking = (quizId?: number) => setView({ page: "ranking", quizId });
  const goLogin = () => setView({ page: "login" });
  const goImport = () => setView({ page: "import" });

  const goQuiz = (quizId: number) => {
    // QUIZ_REQUIRE_LOGIN=True no backend: pede login antes de jogar
    if (config.login_required && !user) {
      setView({ page: "login", next: { page: "quiz", quizId }, reason: "Faça login para jogar." });
      return;
    }
    setView({ page: "quiz", quizId });
  };

  if (view.page === "login") {
    return (
      <Login
        reason={view.reason}
        onDone={() => setView(view.next ?? { page: "home" })}
        onBack={goHome}
      />
    );
  }

  if (view.page === "import") {
    return <ImportPage onBack={goHome} />;
  }

  if (view.page === "quiz") {
    return (
      <QuizPage
        quizId={view.quizId}
        onHome={goHome}
        onRanking={() => goRanking(view.quizId)}
      />
    );
  }

  if (view.page === "ranking") {
    return <Ranking quizId={view.quizId} onHome={goHome} />;
  }

  return <Home onStart={goQuiz} onRanking={() => goRanking()} onLogin={goLogin} onImport={goImport} />;
}
