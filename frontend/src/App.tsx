import { useEffect, useRef, useState } from "react";
import { AttackLab } from "./components/AttackLab";
import { Composer } from "./components/Composer";
import { EmptyState } from "./components/EmptyState";
import { ErrorNotice } from "./components/ErrorNotice";
import { EvaluationPage } from "./components/evaluation/EvaluationPage";
import { Logo } from "./components/Logo";
import { ModelIndicator } from "./components/ModelIndicator";
import { Transcript } from "./components/Transcript";
import { useChat } from "./hooks/useChat";
import { useStatus } from "./hooks/useStatus";
import { useView } from "./hooks/useView";

export function App() {
  const chat = useChat();
  const { server, refresh } = useStatus();
  const view = useView();
  const [draft, setDraft] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  const isEmpty = chat.messages.length === 0;

  // An error often means that a service went down, so update the indicator too.
  useEffect(() => {
    if (chat.error) refresh();
  }, [chat.error, refresh]);

  function send() {
    void chat.send(draft.trim());
    setDraft("");
  }

  function startNewConversation() {
    chat.reset();
    setDraft("");
    input.current?.focus();
  }

  function pickStarter(text: string) {
    setDraft(text);
    input.current?.focus();
  }

  return (
    <div className="app">
      <header className="header">
        <div className="brand">
          <Logo />
          <span>PromptTrap</span>
        </div>
        <nav className="views" aria-label="Sections">
          <a href="#chat" aria-current={view === "chat" ? "page" : undefined}>
            Chat
          </a>
          <a href="#attack-lab" aria-current={view === "attack-lab" ? "page" : undefined}>
            Attack Lab
          </a>
          <a href="#evaluation" aria-current={view === "evaluation" ? "page" : undefined}>
            Evaluation
          </a>
        </nav>
        <ModelIndicator server={server} />
        {view === "chat" && (
          <button
            type="button"
            className="new-conversation"
            aria-label="New conversation"
            onClick={startNewConversation}
            disabled={isEmpty && !chat.historyMissing}
          >
            New<span className="wide-only"> conversation</span>
          </button>
        )}
      </header>

      {view === "attack-lab" && <AttackLab onFailure={refresh} />}
      {view === "evaluation" && <EvaluationPage onFailure={refresh} />}
      {view === "chat" && (
        <>
          <main className="main">
            <div className="column">
              {chat.phase === "loading-history" && <p className="loading">Loading your conversation</p>}
              {isEmpty && !chat.historyMissing && <EmptyState onPick={pickStarter} />}
              {!isEmpty && <Transcript messages={chat.messages} waiting={chat.phase === "waiting"} />}
              {chat.error && (
                <ErrorNotice error={chat.error} onRetry={chat.retry} onNewConversation={startNewConversation} />
              )}
            </div>
          </main>

          <footer className="column">
            <Composer
              value={draft}
              onChange={setDraft}
              onSend={send}
              disabled={chat.phase !== "idle" || chat.historyMissing}
              maxChars={server.kind === "known" ? server.status.max_message_chars : null}
              inputRef={input}
            />
          </footer>
        </>
      )}
    </div>
  );
}
