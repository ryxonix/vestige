import type { ReactNode } from "react";
import { useState } from "react";

import { Icon } from "./Icon";

interface PageHeaderProps {
  kicker: ReactNode;
  title: ReactNode;
  lede?: ReactNode;
  actions?: ReactNode;
  meta?: ReactNode;
}

export function PageHeader({ kicker, title, lede, actions, meta }: PageHeaderProps) {
  return (
    <header className="page-head">
      <div className="page-head-copy">
        <div className="kicker">{kicker}</div>
        <h1>{title}</h1>
        {lede ? <p className="lede">{lede}</p> : null}
      </div>
      {actions || meta ? (
        <div className="page-head-side">
          {actions}
          {meta ? <div className="page-meta">{meta}</div> : null}
        </div>
      ) : null}
    </header>
  );
}

interface SectionHeadProps {
  index?: string;
  title: ReactNode;
  note?: ReactNode;
  aside?: ReactNode;
}

export function SectionHead({ index, title, note, aside }: SectionHeadProps) {
  return (
    <div className="section-head">
      <div className="section-head-title">
        {index ? <span className="section-index">{index}</span> : null}
        <h2>{title}</h2>
        {note ? <span className="section-note">{note}</span> : null}
      </div>
      {aside ? <div className="section-aside">{aside}</div> : null}
    </div>
  );
}

interface CopyButtonProps {
  value: string;
  label?: string;
  className?: string;
}

export function CopyButton({ value, label = "Copy", className = "" }: CopyButtonProps) {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
    } catch {
      const area = document.createElement("textarea");
      area.value = value;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      document.execCommand("copy");
      area.remove();
    }
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1400);
  };

  return (
    <button
      type="button"
      className={`copy-button ${copied ? "is-copied" : ""} ${className}`}
      onClick={copy}
      title={`Copy ${label.toLowerCase()}`}
    >
      <Icon name={copied ? "check" : "copy"} size={12} />
      <span>{copied ? "Copied" : label}</span>
    </button>
  );
}
