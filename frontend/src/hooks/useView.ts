import { useEffect, useState } from "react";

export type View = "chat" | "attack-lab" | "evaluation";

function currentView(): View {
  const name = window.location.hash.slice(1);
  return name === "attack-lab" || name === "evaluation" ? name : "chat";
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
