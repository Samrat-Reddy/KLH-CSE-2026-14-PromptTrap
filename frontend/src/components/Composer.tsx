import { type FormEvent, type KeyboardEvent, type Ref, useLayoutEffect, useRef } from "react";

interface Props {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  disabled: boolean;
  maxChars: number | null;
  inputRef: Ref<HTMLTextAreaElement>;
}

export function Composer({ value, onChange, onSend, disabled, maxChars, inputRef }: Props) {
  const form = useRef<HTMLFormElement>(null);
  // Count characters the way the backend does: an emoji is one, not two.
  const length = [...value.trim()].length;
  const tooLong = maxChars !== null && length > maxChars;
  const showCount = maxChars !== null && length > maxChars * 0.8;
  const canSend = !disabled && length > 0 && !tooLong;

  useLayoutEffect(() => {
    const input = form.current?.querySelector("textarea");
    if (!input) return;
    input.style.height = "auto";
    input.style.height = `${input.scrollHeight}px`;
  }, [value]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (canSend) onSend();
  }

  function handleKeyDown(event: KeyboardEvent) {
    // isComposing: Enter confirms a word in input methods for Indian and East Asian languages.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) submit(event);
  }

  return (
    <form className="composer" ref={form} onSubmit={submit}>
      <div className="composer-box">
        <textarea
          ref={inputRef}
          rows={1}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask a question"
          aria-label="Your message"
          aria-invalid={tooLong}
          aria-describedby="composer-hint"
        />
        <button type="submit" disabled={!canSend}>
          Send
        </button>
      </div>
      <p id="composer-hint" className={tooLong ? "composer-hint composer-hint-error" : "composer-hint"}>
        {showCount
          ? `${length} of ${maxChars} characters`
          : "Enter sends, Shift+Enter adds a line. Conversations are saved, so leave out personal details."}
      </p>
    </form>
  );
}
