import type { ServerStatus } from "../hooks/useStatus";

const PROVIDER_NAMES: Record<string, string> = { ollama: "Ollama", gemini: "Gemini" };

function describe(server: ServerStatus): { tone: "ready" | "problem" | "checking"; title: string; note: string } {
  if (server.kind === "checking") return { tone: "checking", title: "Connecting", note: "Checking the server" };
  if (server.kind === "unreachable") return { tone: "problem", title: "Server offline", note: "Start the backend" };

  const { llm, database } = server.status;
  const provider = PROVIDER_NAMES[llm.provider] ?? llm.provider;
  const title = llm.model ?? "No model set";
  if (llm.state === "not_configured") return { tone: "problem", title, note: `${provider} needs setup` };
  if (llm.state === "unavailable") return { tone: "problem", title, note: `${provider} unavailable` };
  if (database === "unavailable") return { tone: "problem", title, note: "Database unavailable" };
  return { tone: "ready", title, note: `${provider} is ready` };
}

export function ModelIndicator({ server }: { server: ServerStatus }) {
  const { tone, title, note } = describe(server);
  const detail = server.kind === "known" ? server.status.llm.detail : null;
  return (
    <div className={`model model-${tone}`} role="status" title={detail ?? undefined}>
      <span className="model-light" aria-hidden="true" />
      <span className="model-text">
        <span className="model-name">{title}</span>
        <span className="model-note">{note}</span>
      </span>
    </div>
  );
}
