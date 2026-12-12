import { useState } from "react";

interface ExtensionMarkProps {
  name: string;
  iconUrl?: string | null;
  size?: "sm" | "md" | "lg";
}

export function ExtensionMark({ name, iconUrl, size = "md" }: ExtensionMarkProps) {
  const [failed, setFailed] = useState(false);
  const letter = (name || "?").trim().charAt(0).toUpperCase();

  return (
    <span className={`ext-mark ext-mark-${size}`} aria-hidden="true">
      {iconUrl && !failed ? (
        <img src={iconUrl} alt="" onError={() => setFailed(true)} />
      ) : (
        <span>{letter}</span>
      )}
    </span>
  );
}
