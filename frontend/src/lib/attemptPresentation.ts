import type { RunDto } from "./api";
import { record } from "./replayInsights";

export function attemptPresentation(run: RunDto): {
  icon: string;
  tone: string;
  label: string;
  score: string;
} {
  const metrics = record(run.result_payload?.metrics);
  const score = metrics.score ?? run.result_payload?.score;
  const scoreText =
    typeof score === "number" ? String(Math.round(score * 100) / 100) : "—";
  if (metrics.compile_error || Number(metrics.bot_errors) > 0 || run.result_payload?.code_error)
    return { icon: "×", tone: "error", label: "Ошибка кода", score: scoreText };
  if (run.status === "failed")
    return {
      icon: "!",
      tone: "error",
      label: "Ошибка запуска",
      score: scoreText,
    };
  if (run.status === "timeout")
    return {
      icon: "!",
      tone: "error",
      label: "Лимит времени",
      score: scoreText,
    };
  if (run.status === "canceled")
    return {
      icon: "Ⅱ",
      tone: "partial",
      label: "Остановлено",
      score: scoreText,
    };
  if (run.status !== "finished")
    return {
      icon: "◌",
      tone: "partial",
      label: run.status === "running" ? "Выполняется" : "В очереди",
      score: scoreText,
    };
  const objective = [
    "solved",
    "success",
    "passed",
    "escaped",
    "reached_goal",
    "reached_exit",
    "completed",
  ].find((key) => typeof metrics[key] === "boolean");
  const solved = objective ? metrics[objective] === true : false;
  return {
    icon: solved ? "✓" : "○",
    tone: solved ? "success" : "partial",
    label: solved ? "Решено" : "Завершено",
    score: scoreText,
  };
}

export function attemptReason(run: RunDto): string {
  const diagnostic = record(run.result_payload?.code_error);
  const metrics = record(run.result_payload?.metrics);
  if (typeof diagnostic.message === "string") {
    return diagnostic.message + (typeof diagnostic.line === "number" ? " · строка " + diagnostic.line : "");
  }
  if (run.error_message) return run.error_message;
  if (typeof metrics.compile_error === "string") return metrics.compile_error;
  if (metrics.compile_error) return "Не удалось запустить программу";
  if (Number(metrics.bot_errors)) return "Ошибка при выполнении хода";
  return "";
}

export function codeErrorHint(message: string) {
  return /IndexError: list (?:assignment )?index out of range/.test(message)
    ? "В списке нет элемента с таким индексом." : "";
}

export function formatTime(value?: string | null): string {
  return value
    ? new Date(value).toLocaleString("ru-RU", {
        day: "2-digit",
        month: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";
}
