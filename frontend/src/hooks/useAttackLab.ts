import { useCallback, useEffect, useRef, useState } from "react";
import {
  type ApiError,
  executeAttack,
  executeDefendedAttack,
  getAttackResult,
  getAttackResults,
  getAttacks,
  getAttackSummary,
  getComparison,
  getDefendedResults,
  getDefenseStatus,
} from "../api/client";
import type {
  AttackResult,
  AttackScenario,
  AttackSummary,
  Comparison,
  DefendedResult,
  DefenseStatus,
} from "../api/types";
import { toApiError } from "./useChat";

export type Side = "baseline" | "defended";
export type RunMode = Side | "both";

interface History {
  results: AttackResult[];
  summary: AttackSummary;
}

interface DefenseData {
  status: DefenseStatus;
  results: DefendedResult[];
  comparison: Comparison;
}

/** The results on screen. When both are there, they belong together. */
interface Shown {
  baseline: AttackResult | null;
  defended: DefendedResult | null;
}

const NOTHING: Shown = { baseline: null, defended: null };

export function useAttackLab(onFailure: () => void) {
  const [attacks, setAttacks] = useState<AttackScenario[] | null>(null);
  const [attacksError, setAttacksError] = useState<ApiError | null>(null);
  const [history, setHistory] = useState<History | null>(null);
  const [historyError, setHistoryError] = useState<ApiError | null>(null);
  const [defense, setDefense] = useState<DefenseData | null>(null);
  const [defenseError, setDefenseError] = useState<ApiError | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [shown, setShown] = useState<Shown>(NOTHING);
  const [running, setRunning] = useState<{ attackId: string; side: Side } | null>(null);
  const [runError, setRunError] = useState<{ attackId: string; error: ApiError; retry: RunMode } | null>(null);
  const page = useRef<AbortController | null>(null);
  // Changes whenever something else is put on screen, so that a slow answer cannot replace it.
  const view = useRef(0);

  const loadAttacks = useCallback(async (signal: AbortSignal) => {
    try {
      const { attacks: loaded } = await getAttacks(signal);
      if (signal.aborted) return;
      setAttacks(loaded);
      setAttacksError(null);
      setSelectedId((current) => current ?? loaded[0]?.id ?? null);
    } catch (caught) {
      if (!signal.aborted) setAttacksError(toApiError(caught));
    }
  }, []);

  const loadHistory = useCallback(async (signal: AbortSignal) => {
    try {
      const [{ results }, summary] = await Promise.all([getAttackResults(signal), getAttackSummary(signal)]);
      if (signal.aborted) return;
      setHistory({ results, summary });
      setHistoryError(null);
    } catch (caught) {
      if (!signal.aborted) setHistoryError(toApiError(caught));
    }
  }, []);

  const loadDefense = useCallback(async (signal: AbortSignal) => {
    try {
      const [status, { results }, comparison] = await Promise.all([
        getDefenseStatus(signal),
        getDefendedResults(signal),
        getComparison(signal),
      ]);
      if (signal.aborted) return;
      setDefense({ status, results, comparison });
      setDefenseError(null);
    } catch (caught) {
      if (!signal.aborted) setDefenseError(toApiError(caught));
    }
  }, []);

  const load = useCallback(() => {
    const signal = page.current?.signal;
    if (!signal) return;
    void loadAttacks(signal);
    void loadHistory(signal);
    void loadDefense(signal);
  }, [loadAttacks, loadHistory, loadDefense]);

  useEffect(() => {
    const controller = new AbortController();
    page.current = controller;
    load();
    return () => controller.abort();
  }, [load]);

  const show = useCallback((attackId: string, next: Shown) => {
    view.current += 1;
    setSelectedId(attackId);
    setShown(next);
  }, []);

  const select = useCallback((attackId: string) => show(attackId, NOTHING), [show]);

  const showBaseline = useCallback(
    (earlier: AttackResult) => {
      const partner = defense?.results.find((r) => r.baseline_result_id === earlier.result_id) ?? null;
      show(earlier.attack_id, { baseline: earlier, defended: partner });
      setRunError(null);
    },
    [defense, show],
  );

  const showDefended = useCallback(
    async (earlier: DefendedResult) => {
      const id = earlier.baseline_result_id;
      const known = history?.results.find((r) => r.result_id === id) ?? null;
      show(earlier.attack_id, { baseline: known, defended: earlier });
      setRunError(null);
      const signal = page.current?.signal;
      if (!id || known || !signal) return;
      // The baseline is older than the newest 50, so it is not in the list.
      const opened = view.current;
      const baseline = await getAttackResult(id, signal).catch(() => null);
      if (baseline && opened === view.current) setShown({ baseline, defended: earlier });
    },
    [history, show],
  );

  const run = useCallback(
    async (attackId: string, mode: RunMode) => {
      const signal = page.current?.signal;
      if (!signal) return;
      setRunError(null);
      // A defended run joins the baseline on screen, if that one has no partner yet.
      let baseline = mode === "defended" && !shown.defended ? shown.baseline : null;
      show(attackId, { baseline, defended: null });
      let side: Side = "baseline";
      try {
        if (mode !== "defended") {
          setRunning({ attackId, side });
          baseline = await executeAttack(attackId, signal);
          if (signal.aborted) return;
          show(attackId, { baseline, defended: null });
          void loadHistory(signal);
        }
        if (mode !== "baseline") {
          side = "defended";
          setRunning({ attackId, side });
          const defended = await executeDefendedAttack(attackId, baseline?.result_id ?? null, signal);
          if (signal.aborted) return;
          show(attackId, { baseline, defended });
          void loadDefense(signal);
        }
      } catch (caught) {
        if (signal.aborted) return;
        const error = toApiError(caught);
        // After a finished baseline only the defended half is left, unless that baseline is unusable.
        const retry = error.code.startsWith("baseline_") ? "both" : side === "defended" ? "defended" : mode;
        setRunError({ attackId, error, retry });
        onFailure();
      }
      setRunning(null);
    },
    [shown, show, loadHistory, loadDefense, onFailure],
  );

  return {
    attacks,
    attacksError,
    history,
    historyError,
    defense,
    defenseError,
    selectedId,
    shown,
    running,
    runError: runError?.attackId === selectedId ? runError : null,
    load,
    select,
    showBaseline,
    showDefended,
    run,
  };
}
