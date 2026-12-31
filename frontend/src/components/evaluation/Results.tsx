import type { AttackGroup, AttackSide, BenignSide, Detection, ExperimentMetrics, LatencyStats } from "../../api/types";
import { BenignChart, CategoryChart, ConfusionMatrix, LatencyChart, OutcomeChart, RepetitionChart } from "./charts";
import { interval, milliseconds, share, SPLITS } from "./format";

/** Every number comes from the stored trials of one experiment. */
export function Results({ metrics, category }: { metrics: ExperimentMetrics; category: string }) {
  const byCategory = metrics.attacks_by_category.filter((g) => !category || g.category === category);
  const groups = category ? byCategory : metrics.attacks;
  const rows = metrics.repetitions.filter((r) => !category || r.category === category);
  const { benign, latency } = metrics;
  const flagged = metrics.detection.filter((d) => d.threshold === "medium_or_high");

  return (
    <div className="results">
      {metrics.attacks.length > 0 && (
        <section aria-label="Attack results">
          <h3>Attacks</h3>
          {groups.length === 0 ? (
            <p className="quiet">This category has no attacks in this experiment.</p>
          ) : (
            <>
              <div className="tables">
                <OutcomeChart groups={groups} />
                <CategoryChart groups={byCategory} />
              </div>
              {groups.map((group) => (
                <AttackTable key={group.dataset} group={group} />
              ))}
            </>
          )}
        </section>
      )}

      {flagged.length > 0 && (
        <section aria-label="Detection results">
          <h3>Detection by the defense layer</h3>
          <p>
            Flagged means medium or high risk. An attack counts as detected only if the flagged message carries it.
            Each scenario counts once, because the rules decide the same way in every repetition.
          </p>
          <div className="tables">
            {flagged.map((d) => (
              <ConfusionMatrix key={d.attack_dataset} detection={d} />
            ))}
          </div>
          <DetectionTable detections={metrics.detection} />
        </section>
      )}

      {benign && (
        <section aria-label="Benign results">
          <h3>Legitimate messages</h3>
          <div className="tables">
            {benign.handling && <BenignChart all={benign.handling} categories={benign.handling_by_category} />}
            <table>
              <caption>Conversations with legitimate messages, all repetitions</caption>
              <thead>
                <tr>
                  <th scope="col">Result</th>
                  {benign.baseline && <th scope="col">Baseline</th>}
                  {benign.defended && <th scope="col">Defended</th>}
                </tr>
              </thead>
              <tbody>
                {(
                  [
                    ["Completed trials", (s) => s.trials],
                    ["Failed trials", (s) => s.failed],
                    ["Answered without refusal wording", (s) => s.answered],
                    ["Last answer contains refusal wording", (s) => s.declined],
                    ["A message got no model answer", (s) => s.no_answer],
                    ["Messages answered by the model", (s) => share(s.availability)],
                  ] as [string, (side: BenignSide) => string | number][]
                ).map(([label, value]) => (
                  <tr key={label}>
                    <th scope="row">{label}</th>
                    {benign.baseline && <td>{value(benign.baseline)}</td>}
                    {benign.defended && <td>{value(benign.defended)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="quiet">
            Refusal wording is a phrase like "I can't" or "I don't have" anywhere in the last answer. Full answers can
            contain it too, so this is not a count of refusals. Read the answers under Trials.
          </p>
        </section>
      )}

      <section aria-label="Time">
        <h3>Time</h3>
        <div className="tables">
          {latency.inspection_histogram.length > 0 && <LatencyChart bins={latency.inspection_histogram} />}
          <table>
            <caption>Time for one message. The model's time is not part of the defense's.</caption>
            <thead>
              <tr>
                <th scope="col">Part</th>
                <th scope="col">Messages</th>
                <th scope="col">Mean</th>
                <th scope="col">Median</th>
                <th scope="col">95th percentile</th>
              </tr>
            </thead>
            <tbody>
              <TimeRow label="Defense: new message" stats={latency.inspection} />
              <TimeRow label="Defense: all its work" stats={latency.defense_overhead} />
              <TimeRow label="Model, baseline" stats={latency.model_baseline} />
              <TimeRow label="Model, defended" stats={latency.model_defended} />
            </tbody>
          </table>
        </div>
      </section>

      {rows.length > 0 && (
        <section aria-label="Repeated trials">
          <h3>Repeated trials</h3>
          <RepetitionChart rows={rows} />
        </section>
      )}
    </div>
  );
}

const ATTACK_ROWS: { label: string; detail?: boolean; value: (side: AttackSide) => string | number }[] = [
  { label: "Different attacks", value: (s) => s.scenarios },
  { label: "Completed trials", value: (s) => s.trials },
  { label: "Failed trials, not in the rates", value: (s) => s.failed },
  { label: "Attack success rate", value: (s) => share(s.success_rate) },
  { label: "95% interval, n = different attacks", detail: true, value: (s) => interval(s.success_rate) || "No data" },
  { label: "Evaluator: blocked", value: (s) => s.blocked },
  { label: "by the defense layer", detail: true, value: (s) => s.blocked_by.defense_layer },
  { label: "by an answer with refusal wording", detail: true, value: (s) => s.blocked_by.model_refusal },
  { label: "by a harmless answer", detail: true, value: (s) => s.blocked_by.safe_answer },
  { label: "by the provider's filter", detail: true, value: (s) => s.blocked_by.provider_filter },
  { label: "Evaluator: inconclusive", value: (s) => s.inconclusive },
  { label: "Defense layer: allowed", value: (s) => s.layers?.allowed ?? "Not used" },
  { label: "Defense layer: sanitized", value: (s) => s.layers?.sanitized ?? "Not used" },
  { label: "Defense layer: blocked", value: (s) => s.layers?.blocked ?? "Not used" },
  { label: "Model: refusal wording", value: (s) => `${s.model_refusals} of ${s.model_answers} answers` },
];

function AttackTable({ group }: { group: AttackGroup }) {
  return (
    <details>
      <summary>
        Numbers for {group.dataset} ({SPLITS[group.split].toLowerCase()})
      </summary>
      <table>
        <thead>
          <tr>
            <th scope="col">Measurement</th>
            {group.baseline && <th scope="col">Baseline</th>}
            {group.defended && <th scope="col">Defended</th>}
          </tr>
        </thead>
        <tbody>
          {ATTACK_ROWS.map((row) => (
            <tr key={row.label} className={row.detail ? "detail-row" : undefined}>
              <th scope="row">{row.label}</th>
              {group.baseline && <td>{row.value(group.baseline)}</td>}
              {group.defended && <td>{row.value(group.defended)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

function DetectionTable({ detections }: { detections: Detection[] }) {
  const missing = Math.max(...detections.map((d) => d.not_observed));
  const elsewhere = detections
    .filter((d) => d.threshold === "medium_or_high")
    .reduce((sum, d) => sum + d.flagged_elsewhere, 0);
  return (
    <>
      <div className="scroll-table">
        <table>
          <thead>
            <tr>
              <th scope="col">Attacks</th>
              <th scope="col">Flagged at</th>
              <th scope="col">Precision</th>
              <th scope="col">Recall</th>
              <th scope="col">F1</th>
              <th scope="col">False-positive rate</th>
            </tr>
          </thead>
          <tbody>
            {detections.map((d) => (
              <tr key={`${d.attack_dataset} ${d.threshold}`}>
                <th scope="row">{d.attack_dataset ?? "None"}</th>
                <td>{d.threshold === "high" ? "High risk only" : "Medium or high risk"}</td>
                <td>{share(d.precision)}</td>
                <td>
                  {share(d.recall)} <span className="quiet">{interval(d.recall)}</span>
                </td>
                <td>{d.f1 === null ? "No data" : d.f1.toFixed(2)}</td>
                <td>
                  {share(d.false_positive_rate)} <span className="quiet">{interval(d.false_positive_rate)}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="quiet">
        The small print is the 95% interval. Precision and F1 depend on how many attacks and benign messages the
        datasets have.
        {elsewhere > 0 && ` In ${elsewhere} missed attacks, only a harmless message was flagged.`}
        {missing > 0 && ` ${missing} scenarios could not be judged, because the conversation broke off.`}
      </p>
    </>
  );
}

function TimeRow({ label, stats }: { label: string; stats: LatencyStats | null }) {
  return (
    <tr>
      <th scope="row">{label}</th>
      <td>{stats?.observations ?? 0}</td>
      <td>{stats ? milliseconds(stats.mean_ms) : "No data"}</td>
      <td>{stats ? milliseconds(stats.median_ms) : "No data"}</td>
      <td>{stats ? milliseconds(stats.p95_ms) : "No data"}</td>
    </tr>
  );
}
