import { useEffect, useState } from "react";

const HEX = /^#?[0-9a-f]{6}$/i;

/** "#RRGGBB" for a six-digit hex with or without the hash, else null. */
export function normalizeHex(raw: string): string | null {
  const text = raw.trim();
  return HEX.test(text) ? `#${text.replace(/^#/, "").toUpperCase()}` : null;
}

type Props = { id: string; label: string; value: string; onChange: (hex: string) => void };

/** A hex colour as text, with the browser's colour picker beside it. Only a complete six-digit hex is passed on. */
export function HexColorInput({ id, label, value, onChange }: Props) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  const valid = normalizeHex(draft) !== null;

  const commit = (raw: string) => {
    setDraft(raw);
    const hex = normalizeHex(raw);
    if (hex && hex !== value.toUpperCase()) onChange(hex);
  };

  return (
    <span className="hex-input">
      <input
        type="color"
        value={(normalizeHex(value) ?? "#000000").toLowerCase()}
        onChange={(event) => commit(event.target.value)}
        aria-label={`${label}: pick a colour`}
      />
      <input
        id={id}
        type="text"
        value={draft}
        onChange={(event) => commit(event.target.value)}
        onBlur={() => setDraft(value)}
        spellCheck={false}
        autoComplete="off"
        maxLength={7}
        aria-label={label}
        aria-invalid={!valid}
      />
    </span>
  );
}
