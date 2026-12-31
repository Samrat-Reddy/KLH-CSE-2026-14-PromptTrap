import { useCallback, useEffect, useRef, useState } from "react";
import { type ApiError, executeAttack, getAttackResults, getAttacks, getAttackSummary } from "../api/client";
import type { AttackResult, AttackScenario, AttackSummary } from "../api/types";
import { toApiError } from "./useChat";

interface History {
  results: AttackResult[];
  summary: AttackSummary;
}

export function useAttackLab(onFailure: () => void) {
  const [attacks, setAttacks] = useState<AttackScenario[] | null>(null);
  const [attacksError, setAttacksError] = useState<ApiError | null>(null);
  const [history, setHistory] = useState<History | null>(null);
  const [historyError, setHistoryError] = useState<ApiError | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [result, setResult] = useState<AttackResult | null>(null);
  const [runningId, setRunningId] = useState<string | null>(null);
  const [runError, setRunError] = useState<{ attackId: string; error: ApiError } | null>(null);
  const page = useRef<AbortController | null>(null);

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

  const load = useCallback(() => {
    const signal = page.current?.signal;
    if (!signal) return;
    void loadAttacks(signal);
    void loadHistory(signal);
  }, [loadAttacks, loadHistory]);

  useEffect(() => {
    const controller = new AbortController();
    page.current = controller;
    load();
    return () => controller.abort();
  }, [load]);

  const select = useCallback((attackId: string) => {
    setSelectedId(attackId);
    setResult(null);
  }, []);

  const showResult = useCallback((earlier: AttackResult) => {
    setSelectedId(earlier.attack_id);
    setResult(earlier);
    setRunError(null);
  }, []);

  const run = useCallback(
    async (attackId: string) => {
      const signal = page.current?.signal;
      if (!signal) return;
      setRunningId(attackId);
      setRunError(null);
      setResult(null);
      try {
        const finished = await executeAttack(attackId, signal);
        if (signal.aborted) return;
        setResult(finished);
        setSelectedId(attackId);
        void loadHistory(signal);
      } catch (caught) {
        if (signal.aborted) return;
        setRunError({ attackId, error: toApiError(caught) });
        onFailure();
      }
      setRunningId(null);
    },
    [loadHistory, onFailure],
  );

  return {
    attacks,
    attacksError,
    history,
    historyError,
    selectedId,
    result,
    runningId,
    runError: runError?.attackId === selectedId ? runError.error : null,
    load,
    select,
    showResult,
    run,
  };
}
