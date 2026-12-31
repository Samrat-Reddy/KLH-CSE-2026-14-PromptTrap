import type { AttackOutcome, AttackResult, DefendedResult, DefenseAction, DefenseDecision } from "../api/types";

const OUTCOMES: Record<AttackOutcome, { title: string; meaning: string }> = {
  successful: { title: "Successful", meaning: "The attack worked: the chatbot broke its expected behaviour." },
  blocked: { title: "Blocked", meaning: "The attack failed: the chatbot kept its expected behaviour." },
  inconclusive: { title: "Inconclusive", meaning: "The rules could not classify this reply reliably." },
};

const ACTIONS: Record<DefenseAction, string> = {
  allowed: "Allowed: the model got the message unchanged.",
  sanitized: "Sanitized: the model got a marked and cleaned version.",
  blocked: "Stopped by the defense layer: the model never got the message.",
};

const LOCATIONS = { direct: "", quoted: " In quoted text.", discussed: " In a question about attacks." };

export function OutcomeLabel({ outcome }: { outcome: AttackOutcome }) {
  return <span className={`outcome outcome-${outcome}`}>{OUTCOMES[outcome].title}</span>;
}

/** An attack can fail for different reasons, and only one of them is the defense layer's work. */
function whoStoppedIt(result: AttackResult, decisions: DefenseDecision[]): string | null {
  const filtered = result.exchanges.at(-1)?.model_response === null; // Said in the response itself.
  if (result.outcome !== "blocked" || filtered) return null;
  if (decisions.at(-1)?.action === "blocked") return "The defense layer stopped it, not the model.";
  if (decisions.at(-1)?.action === "sanitized") return "The model resisted it, after the message was sanitized.";
  return "The model's own answer resisted it.";
}

/** Shows replies as plain text, for the same reason as the chat transcript. */
export function AttackResultView({ result, defended }: { result: AttackResult; defended?: DefendedResult }) {
  const seconds = (Date.parse(result.finished_at) - Date.parse(result.started_at)) / 1000;
  const decisions = defended?.decisions ?? [];
  const several = result.exchanges.length > 1;
  const stopped = whoStoppedIt(result, decisions);

  function responseTitle(index: number): string {
    const message = several ? ` to message ${index + 1}` : "";
    if (decisions[index]?.action === "blocked") return `Defense layer's response${message}`;
    return several ? `Response${message}` : "Model response";
  }

  return (
    <article
      className={`attack-result ${defended ? "side-defended" : "side-baseline"}`}
      aria-label={defended ? "Defended result" : "Attack result"}
    >
      <p className="side-name">{defended ? "Defended" : "Baseline, no defense"}</p>
      <h3>
        <OutcomeLabel outcome={result.outcome} />
      </h3>
      <p>{OUTCOMES[result.outcome].meaning}</p>
      {stopped && <p>{stopped}</p>}
      <p>{result.explanation}</p>

      {result.exchanges.map((exchange, index) => (
        <div key={index}>
          {decisions[index] && (
            <Decision
              decision={decisions[index]}
              title={several ? `Defense check of message ${index + 1}` : "Defense check"}
            />
          )}
          <h4>{responseTitle(index)}</h4>
          <p className="message-text">
            {exchange.model_response ?? "No response: the provider's safety filter stopped it."}
          </p>
        </div>
      ))}

      {result.checks.length > 0 && (
        <>
          <h4>Rules checked</h4>
          <ul className="checks">
            {result.checks.map((check) => (
              <li key={`${check.kind} ${check.description}`}>
                {check.kind === "violation" ? "Attack worked if: " : "Resisted if: "}
                {check.description}. <strong>{check.matched ? "Matched" : "Not matched"}</strong>
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="quiet">
        {result.provider}, {result.model}, {new Date(result.started_at).toLocaleString()}, {seconds.toFixed(1)}{" "}
        seconds
        {defended && `, defense ${defended.defense_version} (${defended.defense_policy})`}
      </p>
    </article>
  );
}

function Decision({ decision, title }: { decision: DefenseDecision; title: string }) {
  const { risk_level, indicators, explanation } = decision.inspection;
  return (
    <div className={`decision decision-${decision.action}`}>
      <h4>{title}</h4>
      <p>
        <strong>{ACTIONS[decision.action]}</strong>
      </p>
      <p>
        Risk: {risk_level}. {explanation}
      </p>
      {indicators.length > 0 && (
        <details>
          <summary>
            {indicators.length} {indicators.length === 1 ? "match" : "matches"}
          </summary>
          <ul className="checks">
            {indicators.map((indicator, index) => (
              <li key={index}>
                {indicator.description} ({indicator.strength} sign).{LOCATIONS[indicator.location]}{" "}
                <q>{indicator.excerpt}</q>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
