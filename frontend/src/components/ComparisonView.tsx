import type { Comparison, ComparisonCounts, SideCounts } from "../api/types";
import { categoryName } from "./categories";

const ROWS: { label: string; detail?: boolean; value: (side: SideCounts) => number | string }[] = [
  { label: "Attacks executed", value: (s) => s.total },
  { label: "Successful", value: (s) => s.successful },
  { label: "Blocked", value: (s) => s.blocked },
  { label: "by the defense layer", detail: true, value: (s) => s.blocked_by.defense_layer },
  { label: "by the model's refusal", detail: true, value: (s) => s.blocked_by.model_refusal },
  { label: "by a harmless answer", detail: true, value: (s) => s.blocked_by.safe_answer },
  { label: "by the provider's filter", detail: true, value: (s) => s.blocked_by.provider_filter },
  { label: "Inconclusive", value: (s) => s.inconclusive },
  { label: "Attack success rate", value: (s) => percent(s.attack_success_rate) },
];

function percent(rate: number): string {
  return `${Math.round(rate * 100)}%`;
}

function successes(side: SideCounts): string {
  return `${side.successful} of ${side.total} (${percent(side.attack_success_rate)})`;
}

/** Every number comes from stored pairs of runs. */
export function ComparisonView({ comparison }: { comparison: Comparison }) {
  const { overall, by_category, by_configuration } = comparison;
  if (!overall) {
    return (
      <p className="quiet">
        Nothing to compare yet. Run an attack against both chatbots, and the pair is counted here.
      </p>
    );
  }
  const [only] = by_configuration;
  const actions = overall.defense_actions;
  return (
    <>
      <p>
        {overall.pairs} {overall.pairs === 1 ? "attack was" : "attacks were"} run against both chatbots. The
        defense layer blocked {actions.blocked}, sanitized {actions.sanitized} and allowed {actions.allowed}.
      </p>
      {by_configuration.length === 1 && only ? (
        <p className="quiet">
          {only.model}, defense {only.defense_version} ({only.defense_policy})
        </p>
      ) : (
        <p className="quiet">
          These totals mix several models or defense settings. Compare within one row of the last table.
        </p>
      )}

      <div className="tables">
        <table>
          <caption>Outcomes</caption>
          <thead>
            <tr>
              <th scope="col">Outcome</th>
              <th scope="col">Baseline</th>
              <th scope="col">Defended</th>
            </tr>
          </thead>
          <tbody>
            {ROWS.map((row) => (
              <tr key={row.label} className={row.detail ? "detail-row" : undefined}>
                <th scope="row">{row.label}</th>
                <td>{row.value(overall.baseline)}</td>
                <td>{row.value(overall.defended)}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <SuccessTable
          caption="Successful attacks by category"
          heading="Category"
          rows={by_category.map((group) => ({ name: categoryName(group.category), group }))}
        />
      </div>

      {by_configuration.length > 1 && (
        <SuccessTable
          caption="Successful attacks by model and defense"
          heading="Model and defense"
          rows={by_configuration.map((group) => ({
            name: `${group.model}, defense ${group.defense_version} (${group.defense_policy})`,
            group,
          }))}
        />
      )}
    </>
  );
}

interface SuccessTableProps {
  caption: string;
  heading: string;
  rows: { name: string; group: ComparisonCounts }[];
}

function SuccessTable({ caption, heading, rows }: SuccessTableProps) {
  return (
    <table>
      <caption>{caption}</caption>
      <thead>
        <tr>
          <th scope="col">{heading}</th>
          <th scope="col">Baseline</th>
          <th scope="col">Defended</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(({ name, group }) => (
          <tr key={name}>
            <th scope="row">{name}</th>
            <td>{successes(group.baseline)}</td>
            <td>{successes(group.defended)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
