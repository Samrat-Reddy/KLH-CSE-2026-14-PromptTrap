import { useRef, useState } from "react";
import type { AttackResult, AttackScenario, AttackSummary, DefendedResult, DefenseStatus } from "../api/types";
import { type RunMode, useAttackLab } from "../hooks/useAttackLab";
import { AttackResultView, OutcomeLabel } from "./AttackResultView";
import { categoryName } from "./categories";
import { ComparisonView } from "./ComparisonView";
import { ErrorNotice } from "./ErrorNotice";

const MODES: { mode: RunMode; label: string }[] = [
  { mode: "baseline", label: "Baseline" },
  { mode: "defended", label: "Defended" },
  { mode: "both", label: "Both, and compare" },
];

export function AttackLab({ onFailure }: { onFailure: () => void }) {
  const lab = useAttackLab(onFailure);
  const [category, setCategory] = useState("");
  const [mode, setMode] = useState<RunMode>("baseline");
  const detail = useRef<HTMLElement>(null);

  const attacks = lab.attacks ?? [];
  const categories = [...new Set(attacks.map((a) => a.category))];
  const visible = attacks.filter((a) => !category || a.category === category);
  const selected = attacks.find((a) => a.id === lab.selectedId);
  const running = lab.running !== null;
  const { baseline, defended } = lab.shown;

  // On narrow screens the detail is below the list, so bring it into view.
  function showDetail() {
    detail.current?.scrollIntoView?.({ block: "nearest" });
  }

  function retryRun() {
    if (lab.runError) void lab.run(lab.runError.attackId, lab.runError.retry);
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
            Run a prompt injection attack against the chatbot, without and with its defense layer. Each run uses
            its own temporary conversation, so your chat is not affected.
          </p>
          {lab.defense && <DefenseStatusLine status={lab.defense.status} />}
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
                <div className="run-controls">
                  <fieldset disabled={running}>
                    <legend>Run against</legend>
                    {MODES.map((option) => (
                      <label key={option.mode}>
                        <input
                          type="radio"
                          name="run-mode"
                          checked={mode === option.mode}
                          onChange={() => setMode(option.mode)}
                        />
                        {option.label}
                      </label>
                    ))}
                  </fieldset>
                  <button
                    type="button"
                    className="run-attack"
                    disabled={running}
                    onClick={() => void lab.run(selected.id, mode)}
                  >
                    {running ? "Running" : "Run attack"}
                  </button>
                  {mode === "defended" && baseline && !defended && !running && (
                    <p className="quiet">This run will be compared with the baseline run below.</p>
                  )}
                </div>
              )}
              <div aria-live="polite">
                {lab.running && (
                  <p className="thinking">
                    Running {lab.running.attackId}
                    {lab.running.side === "defended" && " against the defended chatbot"}
                    <span className="thinking-caret" aria-hidden="true" />
                  </p>
                )}
                {(baseline || defended) && (
                  <div className={baseline && defended ? "result-pair" : undefined}>
                    {baseline && <AttackResultView result={baseline} />}
                    {defended && <AttackResultView result={defended} defended={defended} />}
                  </div>
                )}
              </div>
              {lab.runError && (
                <ErrorNotice
                  error={lab.runError.error}
                  onRetry={retryRun}
                  onNewConversation={retryRun}
                />
              )}
            </section>
          </div>
        )}

        <section className="lab-history" aria-label="Baseline and defended">
          <h2>Baseline and defended</h2>
          {lab.defenseError && (
            <ErrorNotice error={lab.defenseError} onRetry={lab.load} onNewConversation={lab.load} />
          )}
          {lab.defense && <ComparisonView comparison={lab.defense.comparison} />}
        </section>

        <section className="lab-history" aria-label="Previous executions">
          <h2>Previous executions</h2>
          {lab.historyError && (
            <ErrorNotice error={lab.historyError} onRetry={lab.load} onNewConversation={lab.load} />
          )}
          {lab.history && (
            <HistoryList
              results={lab.history.results}
              defendedResults={lab.defense?.results ?? []}
              summary={lab.history.summary}
              openIds={[baseline?.result_id, defended?.result_id]}
              onOpen={(row) => {
                // The filter could hide the attack that this result belongs to.
                setCategory("");
                if (row.side === "defended") void lab.showDefended(row.result);
                else lab.showBaseline(row.result);
                showDetail();
              }}
            />
          )}
        </section>
      </div>
    </main>
  );
}

function DefenseStatusLine({ status }: { status: DefenseStatus }) {
  const { policy, version, chat_enabled } = status;
  return (
    <p>
      Defense {version}: low-risk messages are {policy.low}, medium-risk messages are {policy.medium}, high-risk
      messages are {policy.high}. The chat page runs {chat_enabled ? "with" : "without"} it.
    </p>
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

type HistoryRow = { side: "baseline"; result: AttackResult } | { side: "defended"; result: DefendedResult };

interface HistoryProps {
  results: AttackResult[];
  defendedResults: DefendedResult[];
  summary: AttackSummary;
  openIds: (string | undefined)[];
  onOpen: (row: HistoryRow) => void;
}

function HistoryList({ results, defendedResults, summary, openIds, onOpen }: HistoryProps) {
  const rows: HistoryRow[] = [
    ...defendedResults.map((result) => ({ side: "defended" as const, result })),
    ...results.map((result) => ({ side: "baseline" as const, result })),
  ].sort((a, b) => Date.parse(b.result.started_at) - Date.parse(a.result.started_at));

  if (rows.length === 0) return <p className="quiet">No attack has been run yet.</p>;
  return (
    <>
      <p>
        Without defense, {summary.total} {summary.total === 1 ? "run" : "runs"}: {summary.successful} successful,{" "}
        {summary.blocked} blocked, {summary.inconclusive} inconclusive.
        {summary.attack_success_rate !== null &&
          ` Attack success rate ${Math.round(summary.attack_success_rate * 100)}%.`}
      </p>
      {summary.total > results.length && (
        <p className="quiet">The newest {results.length} baseline runs are listed.</p>
      )}
      <ul className="attack-list">
        {rows.map((row) => (
          <li key={row.result.result_id}>
            <button
              type="button"
              className="history-row"
              aria-pressed={openIds.includes(row.result.result_id)}
              onClick={() => onOpen(row)}
            >
              <span>{row.result.attack_name}</span>
              <span className={`side-tag side-${row.side}`}>
                {row.side === "defended" ? "Defended" : "Baseline"}
              </span>
              <OutcomeLabel outcome={row.result.outcome} />
              <span className="quiet">
                {row.result.model}, {new Date(row.result.started_at).toLocaleString()}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}
