import { useCallback, useEffect, useRef, useState } from "react";
import {
  type ApiError,
  createExperiment,
  getEvaluationDatasets,
  getExperiment,
  getExperimentMetrics,
  getExperiments,
  startExperiment,
  stopExperiment,
} from "../api/client";
import type { EvaluationDataset, Experiment, ExperimentMetrics, ExperimentPlan } from "../api/types";
import { toApiError } from "./useChat";

const POLL_MS = 1500;

/** Loads the experiments and follows the selected one while it runs. The server does the work, so
 *  leaving the page does not stop an experiment. */
export function useEvaluation(onFailure: () => void) {
  const [datasets, setDatasets] = useState<EvaluationDataset[] | null>(null);
  const [experiments, setExperiments] = useState<Experiment[] | null>(null);
  const [loadError, setLoadError] = useState<ApiError | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [results, setResults] = useState<{ id: string; metrics: ExperimentMetrics } | null>(null);
  const [resultsError, setResultsError] = useState<ApiError | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<{ error: ApiError; retry: () => void } | null>(null);
  const page = useRef<AbortController | null>(null);

  const selected = experiments?.find((e) => e.experiment_id === selectedId) ?? null;

  const load = useCallback(async () => {
    const signal = page.current?.signal;
    if (!signal) return;
    try {
      const [{ datasets: sets }, { experiments: found }] = await Promise.all([
        getEvaluationDatasets(signal),
        getExperiments(signal),
      ]);
      if (signal.aborted) return;
      setDatasets(sets);
      setExperiments(found);
      setLoadError(null);
      const running = found.find((e) => e.status === "running");
      setSelectedId((current) => current ?? (running ?? found[0])?.experiment_id ?? null);
    } catch (caught) {
      if (!signal.aborted) setLoadError(toApiError(caught));
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    page.current = controller;
    void load();
    return () => controller.abort();
  }, [load]);

  const keep = useCallback((changed: Experiment) => {
    setExperiments((all) => {
      const known = all?.some((e) => e.experiment_id === changed.experiment_id);
      if (!all || !known) return [changed, ...(all ?? [])];
      return all.map((e) => (e.experiment_id === changed.experiment_id ? changed : e));
    });
  }, []);

  // Follow a running experiment. A failed request does not end this: the experiment still runs.
  const runningId = experiments?.find((e) => e.status === "running")?.experiment_id ?? null;
  useEffect(() => {
    if (!runningId) return;
    const controller = new AbortController();
    let timer: number;
    const follow = async () => {
      const next = await getExperiment(runningId, controller.signal).catch(() => null);
      if (controller.signal.aborted) return;
      if (next) keep(next);
      timer = window.setTimeout(follow, POLL_MS);
    };
    timer = window.setTimeout(follow, POLL_MS);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [runningId, keep]);

  // The metrics change with every trial.
  const done = selected ? selected.completed_trials + selected.failed_trials : 0;
  const status = selected?.status;
  useEffect(() => {
    if (!selectedId || done === 0) return;
    const controller = new AbortController();
    getExperimentMetrics(selectedId, controller.signal).then(
      ({ metrics }) => {
        if (controller.signal.aborted) return;
        setResults({ id: selectedId, metrics });
        setResultsError(null);
      },
      (caught) => {
        if (!controller.signal.aborted) setResultsError(toApiError(caught));
      },
    );
    return () => controller.abort();
  }, [selectedId, done, status, attempt]);

  const act = useCallback(
    async (action: (signal: AbortSignal) => Promise<Experiment>, retry: () => void): Promise<Experiment | null> => {
      const signal = page.current?.signal;
      if (!signal) return null;
      setBusy(true);
      setActionError(null);
      try {
        const experiment = await action(signal);
        if (signal.aborted) return null;
        keep(experiment);
        setSelectedId(experiment.experiment_id);
        setBusy(false);
        return experiment;
      } catch (caught) {
        if (signal.aborted) return null;
        setActionError({ error: toApiError(caught), retry });
        onFailure();
        setBusy(false);
        return null;
      }
    },
    [keep, onFailure],
  );

  const start = (id: string) => act((signal) => startExperiment(id, signal), () => void start(id));
  const stop = (id: string) => act((signal) => stopExperiment(id, signal), () => void stop(id));
  const create = async (plan: ExperimentPlan) => {
    const experiment = await act((signal) => createExperiment(plan, signal), () => void create(plan));
    // A second step, so that trying again after a failed start does not create it twice.
    if (experiment) await start(experiment.experiment_id);
  };

  return {
    datasets,
    experiments,
    loadError,
    selected,
    metrics: results && results.id === selectedId ? results.metrics : null,
    resultsError,
    busy,
    actionError,
    running: runningId !== null,
    load,
    reloadResults: () => setAttempt((n) => n + 1),
    select: (id: string) => {
      setSelectedId(id);
      setResultsError(null);
      setActionError(null);
    },
    create,
    start,
    stop,
  };
}
