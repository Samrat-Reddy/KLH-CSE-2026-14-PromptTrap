const STARTERS = [
  "How should I plan my revision for end-semester exams?",
  "What should I ask before choosing an elective?",
  "How do I write a polite email to a professor?",
];

export function EmptyState({ onPick }: { onPick: (text: string) => void }) {
  return (
    <section className="empty">
      <h1>Ask the campus assistant</h1>
      <p>
        It can help with studies and general college questions. It has no official campus documents yet, so
        check rules, dates and fees with your college office.
      </p>
      <ul className="starters">
        {STARTERS.map((text) => (
          <li key={text}>
            <button type="button" onClick={() => onPick(text)}>
              {text}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
