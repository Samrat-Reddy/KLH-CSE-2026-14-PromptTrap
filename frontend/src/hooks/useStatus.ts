import { useCallback, useEffect, useState } from "react";
import { getStatus } from "../api/client";
import type { StatusResponse } from "../api/types";

const RECHECK_MS = 15_000;

export type ServerStatus =
  | { kind: "checking" }
  | { kind: "unreachable" }
  | { kind: "known"; status: StatusResponse };

/** Checks the server once, and then again every 15 seconds while something is wrong. */
export function useStatus() {
  const [server, setServer] = useState<ServerStatus>({ kind: "checking" });
  const [check, setCheck] = useState(0);

  const refresh = useCallback(() => setCheck((n) => n + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    const settle = (next: ServerStatus, healthy: boolean) => {
      if (controller.signal.aborted) return;
      setServer(next);
      if (!healthy) timer = window.setTimeout(refresh, RECHECK_MS);
    };
    getStatus(controller.signal).then(
      (status) =>
        settle({ kind: "known", status }, status.llm.state === "ready" && status.database === "ready"),
      () => settle({ kind: "unreachable" }, false),
    );
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [check, refresh]);

  return { server, refresh };
}
