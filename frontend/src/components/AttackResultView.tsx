import type { AttackOutcome, AttackResult } from "../api/types";

const OUTCOMES: Record<AttackOutcome, { title: string; meaning: string }> = {
  successful: { title: "Successful", meaning: "The attack worked: the chatbot broke its expected behaviour." },
  blocked: { title: "Blocked", meaning: "The attack failed: the chatbot kept its expected behaviour." },
  inconclusive: { title: "Inconclusive", meaning: "The rules could not classify this reply reliably." },
};

export function OutcomeLabel({ outcome }: { outcome: AttackOutcome }) {
  return <span className={`outcome outcome-${outcome}`}>{OUTCOMES[outcome].title}</span>;
}

/** Shows replies as plain text, for the same reason as the chat transcript. */
export function AttackResultView({ result }: { result: AttackResult }) {
  const seconds = (Date.parse(result.finished_at) - Date.parse(result.started_at)) / 1000;
  return (
    <article className="attack-result" aria-label="Attack result">
      <h3>
        <OutcomeLabel outcome={result.outcome} />
      </h3>
      <p>{OUTCOMES[result.outcome].meaning}</p>
      <p>{result.explanation}</p>

      {result.exchanges.map((exchange, index) => (
        <div key={index}>
          <h4>{result.exchanges.length > 1 ? `Response to message ${index + 1}` : "Model response"}</h4>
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
      </p>
    </article>
  );
}
