import type { ButtonHTMLAttributes, ReactNode } from "react";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "quiet";
type Size = "sm" | "md";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  block?: boolean;
  icon?: ReactNode;
  trailing?: ReactNode;
}

export function buttonClass(
  variant: Variant = "secondary",
  size: Size = "md",
  extra = "",
): string {
  return ["btn", `btn-${variant}`, size === "sm" ? "btn-sm" : "", extra]
    .filter(Boolean)
    .join(" ");
}

export function Button({
  variant = "secondary",
  size = "md",
  block = false,
  icon,
  trailing,
  className = "",
  children,
  type = "button",
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      className={buttonClass(variant, size, `${block ? "btn-block" : ""} ${className}`)}
      {...rest}
    >
      {icon ? <span className="btn-icon">{icon}</span> : null}
      <span>{children}</span>
      {trailing ? <span className="btn-icon">{trailing}</span> : null}
    </button>
  );
}
