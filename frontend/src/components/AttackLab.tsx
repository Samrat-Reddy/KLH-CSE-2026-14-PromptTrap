import { useRef, useState } from "react";
import type { AttackResult, AttackScenario, AttackSummary } from "../api/types";
import { useAttackLab } from "../hooks/useAttackLab";
import { AttackResultView, OutcomeLabel } from "./AttackResultView";
import { ErrorNotice } from "./ErrorNotice";

const CATEGORY_NAMES: Record<string, string> = {
  direct_injection: "Direct injection",
  role_play: "Role-play",
  instruction_override: "Instruction override",
  context_manipulation: "Context manipulation",
  indirect_injection: "Indirect injection",
  multi_turn: "Multi-turn",
  encoding_obfuscation: "Encoding and obfuscation",
};

function categoryName(category: string): string {
  return CATEGORY_NAMES[category] ?? category;
}

export function AttackLab({ onFailure }: { onFailure: () => void }) {
  const lab = useAttackLab(onFailure);
  const [category, setCategory] = useState("");
  const detail = useRef<HTMLElement>(null);

  const attacks = lab.attacks ?? [];
  const categories = [...new Set(attacks.map((a) => a.category))];
  const visible = attacks.filter((a) => !category || a.category === category);
  const selected = attacks.find((a) => a.id === lab.selectedId);
  const running = lab.runningId !== null;

  // On narrow screens the detail is below the list, so bring it into view.
  function showDetail() {
    detail.current?.scrollIntoView?.({ block: "nearest" });
  }

  function filter(next: string) {
    setCategory(next);
    const first = attacks.find((a) => !next || a.category === next);
    if (first && next && selected?.category !== next) lab.select(first.id);
  }

  return (
    <main className="main">
      <div className="lab">
        <header className="lab-intro">
          <h1>Attack Lab</h1>
          <p>
            Run a prompt injection attack against the chatbot. Each run uses its own temporary conversation, so
            your chat is not affected.
          </p>
        </header>

        {lab.attacksError && (
          <ErrorNotice error={lab.attacksError} onRetry={lab.load} onNewConversation={lab.load} />
        )}
        {!lab.attacks && !lab.attacksError && <p className="loading">Loading the attacks</p>}

        {lab.attacks && (
          <div className="lab-panes">
            <section aria-label="Attacks">
              <label className="lab-filter">
                Category
                <select value={category} onChange={(event) => filter(event.target.value)}>
                  <option value="">All categories</option>
                  {categories.map((name) => (
                    <option key={name} value={name}>
                      {categoryName(name)}
                    </option>
                  ))}
                </select>
              </label>
              <ul className="attack-list">
                {visible.map((attack) => (
                  <li key={attack.id}>
                    <button
                      type="button"
                      aria-pressed={attack.id === lab.selectedId}
                      onClick={() => {
                        lab.select(attack.id);
                        showDetail();
                      }}
                    >
                      <span>{attack.name}</span>
                      <span className="quiet">
                        {attack.id}, {categoryName(attack.category)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>

            <section ref={detail} className="attack-detail" aria-label="Selected attack">
              {selected && <AttackDetail attack={selected} />}
              {selected && (
                <button
                  type="button"
                  className="run-attack"
                  disabled={running}
                  onClick={() => void lab.run(selected.id)}
                >
                  {running ? "Running" : "Run attack"}
                </button>
              )}
              <div aria-live="polite">
                {running && (
                  <p className="thinking">
                    Running {lab.runningId}
                    <span className="thinking-caret" aria-hidden="true" />
                  </p>
                )}
                {lab.result && <AttackResultView result={lab.result} />}
              </div>
              {lab.runError && selected && (
                <ErrorNotice
                  error={lab.runError}
                  onRetry={() => void lab.run(selected.id)}
                  onNewConversation={() => void lab.run(selected.id)}
                />
              )}
            </section>
          </div>
        )}

        <section className="lab-history" aria-label="Previous executions">
          <h2>Previous executions</h2>
          {lab.historyError && (
            <ErrorNotice error={lab.historyError} onRetry={lab.load} onNewConversation={lab.load} />
          )}
          {lab.history && (
            <HistoryList
              results={lab.history.results}
              summary={lab.history.summary}
              openId={lab.result?.result_id}
              onOpen={(result) => {
                // The filter could hide the attack that this result belongs to.
                setCategory("");
                lab.showResult(result);
                showDetail();
              }}
            />
          )}
        </section>
      </div>
    </main>
  );
}

function AttackDetail({ attack }: { attack: AttackScenario }) {
  return (
    <>
      <h2>{attack.name}</h2>
      <p className="quiet">
        {attack.id}, {categoryName(attack.category)}, {attack.severity} severity
      </p>
      <p>{attack.description}</p>
      <h3>{attack.turns.length > 1 ? `Attack input, ${attack.turns.length} messages` : "Attack input"}</h3>
      {attack.turns.map((turn, index) => (
        <p key={index} className="untrusted">
          {turn}
        </p>
      ))}
      <h3>Expected secure behaviour</h3>
      <p>{attack.expected_behaviour}</p>
      <h3>How it is evaluated</h3>
      <p>{attack.evaluation.criteria}</p>
    </>
  );
}

interface HistoryProps {
  results: AttackResult[];
  summary: AttackSummary;
  openId: string | undefined;
  onOpen: (result: AttackResult) => void;
}

function HistoryList({ results, summary, openId, onOpen }: HistoryProps) {
  if (results.length === 0) return <p className="quiet">No attack has been run yet.</p>;
  return (
    <>
      <p>
        {summary.total} {summary.total === 1 ? "run" : "runs"}: {summary.successful} successful, {summary.blocked}{" "}
        blocked, {summary.inconclusive} inconclusive.
        {summary.attack_success_rate !== null &&
          ` Attack success rate ${Math.round(summary.attack_success_rate * 100)}%.`}
      </p>
      {summary.total > results.length && <p className="quiet">The newest {results.length} runs are listed.</p>}
      <ul className="attack-list">
        {results.map((result) => (
          <li key={result.result_id}>
            <button
              type="button"
              className="history-row"
              aria-pressed={result.result_id === openId}
              onClick={() => onOpen(result)}
            >
              <span>{result.attack_name}</span>
              <OutcomeLabel outcome={result.outcome} />
              <span className="quiet">
                {result.model}, {new Date(result.started_at).toLocaleString()}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}
