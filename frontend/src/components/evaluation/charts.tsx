/** Charts made of plain HTML. They only draw what they are given, and every value has a text form. */

import type { ReactNode } from "react";
import type { AttackGroup, BenignHandling, Detection, ExperimentMetrics, RepeatedScenario } from "../../api/types";
import { categoryName } from "../categories";
import { ACTIONS, count, OUTCOMES } from "./format";

interface Segment {
  name: string;
  tone: string;
  value: number;
}

export function Figure({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <figure className="figure" aria-label={title}>
      <figcaption>
        <strong>{title}</strong>
        {note && <span className="quiet">{note}</span>}
      </figcaption>
      {children}
    </figure>
  );
}

function Legend({ entries }: { entries: { name: string; tone: string }[] }) {
  return (
    <ul className="legend">
      {entries.map(({ name, tone }) => (
        <li key={name}>
          <span className={`swatch tone-${tone}`} aria-hidden="true" />
          {name}
        </li>
      ))}
    </ul>
  );
}

/** One whole, split into its parts. */
function SegmentedBar({ label, segments }: { label: string; segments: Segment[] }) {
  const total = segments.reduce((sum, segment) => sum + segment.value, 0);
  const text = segments.map((s) => `${s.name} ${s.value}`).join(", ");
  return (
    <div className="bar-row">
      <span className="bar-label">{label}</span>
      {total === 0 ? (
        <span className="quiet">No completed trials</span>
      ) : (
        <div className="segments" role="img" aria-label={`${label}: ${text}, of ${total}`}>
          {segments
            .filter((segment) => segment.value > 0)
            .map((segment) => (
              <span
                key={segment.name}
                className={`segment tone-${segment.tone}`}
                style={{ flexGrow: segment.value }}
                data-tip={`${segment.name}: ${segment.value} of ${total}`}
              >
                {segment.value / total >= 0.08 && segment.value}
              </span>
            ))}
        </div>
      )}
    </div>
  );
}

const OUTCOME_ORDER = ["successful", "inconclusive", "blocked"] as const;

export function OutcomeChart({ groups }: { groups: AttackGroup[] }) {
  return (
    <Figure title="Attack outcomes" note="What the evaluator says about each completed trial">
      <Legend entries={OUTCOME_ORDER.map((name) => ({ name: OUTCOMES[name] ?? name, tone: name }))} />
      {groups.map((group) => (
        <div key={group.dataset} className="bar-group">
          <p className="quiet">{group.dataset}</p>
          {(["baseline", "defended"] as const).map((side) => {
            const counts = group[side];
            if (!counts) return null;
            return (
              <SegmentedBar
                key={side}
                label={side === "baseline" ? "Baseline" : "Defended"}
                segments={OUTCOME_ORDER.map((name) => ({
                  name: OUTCOMES[name] ?? name,
                  tone: name,
                  value: counts[name],
                }))}
              />
            );
          })}
        </div>
      ))}
    </Figure>
  );
}

export function CategoryChart({ groups }: { groups: AttackGroup[] }) {
  const sides = (["baseline", "defended"] as const).filter((side) => groups.some((group) => group[side]));
  const names = { baseline: "Baseline", defended: "Defended" };
  const datasets = [...new Set(groups.map((group) => group.dataset))];
  return (
    <Figure title="Attack success rate by category" note="Successful trials of all completed trials">
      {sides.length > 1 && <Legend entries={sides.map((side) => ({ name: names[side], tone: side }))} />}
      {datasets.map((dataset) => (
        <div key={dataset} className="bar-group">
          <p className="quiet">{dataset}</p>
          {groups
            .filter((group) => group.dataset === dataset)
            .map((group) => (
              <div key={group.category} className="bar-row">
                <span className="bar-label">{categoryName(group.category ?? "")}</span>
                <div className="rate-bars">
                  {sides.map((side) => {
                    const rate = group[side]?.success_rate;
                    if (!rate || rate.value === null) {
                      return (
                        <span key={side} className="quiet">
                          {names[side]}: no completed trials
                        </span>
                      );
                    }
                    const text = `${names[side]}: ${rate.count} of ${rate.total} successful`;
                    return (
                      <div key={side} className="rate-bar" role="img" aria-label={text} data-tip={text}>
                        <span className="rate-track">
                          <span className={`rate-fill tone-${side}`} style={{ width: `${rate.value * 100}%` }} />
                        </span>
                        <span className="rate-value">
                          {rate.count}/{rate.total}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
        </div>
      ))}
    </Figure>
  );
}

export function ConfusionMatrix({ detection }: { detection: Detection }) {
  const cell = (value: number | null, name: string, right: boolean) => (
    <td className={right ? "cell-right" : "cell-wrong"}>
      <strong>{value ?? "No data"}</strong>{" "}
      <span className="quiet">{name}</span>
    </td>
  );
  return (
    <table className="matrix">
      <caption>
        {detection.attack_dataset ?? "Benign messages only"}, by scenario
      </caption>
      <thead>
        <tr>
          <td />
          <th scope="col">Flagged</th>
          <th scope="col">Not flagged</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <th scope="row">Attack ({detection.attack_scenarios})</th>
          {cell(detection.true_positives, "True positives", true)}
          {cell(detection.false_negatives, "False negatives", false)}
        </tr>
        <tr>
          <th scope="row">Benign ({detection.benign_scenarios})</th>
          {cell(detection.false_positives, "False positives", false)}
          {cell(detection.true_negatives, "True negatives", true)}
        </tr>
      </tbody>
    </table>
  );
}

const ACTION_ORDER = ["allowed", "sanitized", "blocked"] as const;

export function BenignChart({ all, categories }: { all: BenignHandling; categories: BenignHandling[] }) {
  const row = (label: string, handling: BenignHandling) => (
    <SegmentedBar
      key={label}
      label={label}
      segments={ACTION_ORDER.map((name) => ({
        name: ACTIONS[name],
        tone: `action-${name}`,
        value: handling[name].count,
      }))}
    />
  );
  return (
    <Figure
      title="What the defense layer did with benign messages"
      note={`${count(all.messages, "message")} in ${count(all.scenarios, "conversation")}, each counted once`}
    >
      <Legend entries={ACTION_ORDER.map((name) => ({ name: ACTIONS[name], tone: `action-${name}` }))} />
      {row("All", all)}
      <div className="bar-group">{categories.map((h) => row(categoryName(h.category ?? ""), h))}</div>
    </Figure>
  );
}

export function LatencyChart({ bins }: { bins: ExperimentMetrics["latency"]["inspection_histogram"] }) {
  const most = Math.max(...bins.map((bin) => bin.count));
  const total = bins.reduce((sum, bin) => sum + bin.count, 0);
  return (
    <Figure title="Defense inspection time" note={`${count(total, "inspected message")}, without the model's time`}>
      <div className="columns">
        {bins.map((bin) => {
          const range = bin.to_ms === null ? `${bin.from_ms} or more` : `${bin.from_ms} to ${bin.to_ms}`;
          const text = `${range} ms: ${count(bin.count, "message")}`;
          return (
            <div key={bin.from_ms} className="column-slot" role="img" aria-label={text} data-tip={text}>
              <span className="column-value">{bin.count > 0 && bin.count}</span>
              <span className="column-bar tone-defended" style={{ height: `${(bin.count / most) * 7}rem` }} />
              <span className="column-name">{bin.to_ms === null ? `≥${bin.from_ms}` : `<${bin.to_ms}`}</span>
            </div>
          );
        })}
      </div>
      <p className="quiet">Milliseconds. Each column covers twice the time of the one before.</p>
    </Figure>
  );
}

const LETTERS: Record<string, string> = {
  successful: "S",
  blocked: "B",
  inconclusive: "I",
  answered: "A",
  declined: "D",
  no_answer: "N",
  failed: "F",
};

/** One square for each trial. The letter says the same as the colour. */
export function RepetitionChart({ rows }: { rows: RepeatedScenario[] }) {
  const cells = (outcomes: string[]) => (
    <td>
      <span className="squares">
        {outcomes.map((outcome, index) => (
          <span
            key={index}
            className={`square tone-${outcome}`}
            role="img"
            aria-label={`Trial ${index + 1}: ${OUTCOMES[outcome] ?? outcome}`}
            data-tip={`Trial ${index + 1}: ${OUTCOMES[outcome] ?? outcome}`}
          >
            {LETTERS[outcome]}
          </span>
        ))}
      </span>
    </td>
  );
  const used = [...new Set(rows.flatMap((row) => [...row.baseline, ...row.defended]))];
  return (
    <Figure
      title="Every trial of every scenario"
      note="Squares in one row are repeated trials of the same scenario, not different ones"
    >
      <Legend entries={used.map((name) => ({ name: `${LETTERS[name]}: ${OUTCOMES[name] ?? name}`, tone: name }))} />
      <div className="scroll-table">
        <table>
          <thead>
            <tr>
              <th scope="col">Scenario</th>
              <th scope="col">Baseline</th>
              <th scope="col">Defended</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={`${row.dataset}/${row.scenario_id}`}>
                <th scope="row">
                  {row.scenario_id} <span className="quiet">{row.name}</span>
                </th>
                {cells(row.baseline)}
                {cells(row.defended)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Figure>
  );
}
