import { useEffect, useState } from "react";

export type View = "chat" | "attack-lab";

function currentView(): View {
  return window.location.hash === "#attack-lab" ? "attack-lab" : "chat";
}

/** The section is in the address, so a reload and the back button keep working. */
export function useView(): View {
  const [view, setView] = useState(currentView);

  useEffect(() => {
    const update = () => setView(currentView());
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);

  return view;
}
