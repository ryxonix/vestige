import type { ReactElement, SVGProps } from "react";

export type IconName =
  | "arrow"
  | "arrowUpRight"
  | "close"
  | "plus"
  | "minus"
  | "copy"
  | "check"
  | "download"
  | "folder"
  | "search"
  | "trash"
  | "stop"
  | "refresh"
  | "alert"
  | "chevronRight"
  | "file"
  | "clock";

interface IconProps extends Omit<SVGProps<SVGSVGElement>, "name"> {
  name: IconName;
  size?: number;
}

const paths: Record<IconName, ReactElement> = {
  arrow: <path d="M2.5 8h11M9.5 4l4 4-4 4" />,
  arrowUpRight: <path d="M4.5 11.5l7-7M6 4.5h5.5V10" />,
  close: <path d="M4 4l8 8M12 4l-8 8" />,
  plus: <path d="M8 3v10M3 8h10" />,
  minus: <path d="M3 8h10" />,
  copy: (
    <>
      <rect x="5.5" y="5.5" width="8" height="8" />
      <path d="M3 10.5V3h7.5" />
    </>
  ),
  check: <path d="M3 8.5l3 3 7-7" />,
  download: <path d="M8 2.5v8M4.5 7L8 10.5 11.5 7M3 13.5h10" />,
  folder: <path d="M2 4.5h4.5l1.5 2H14v6.5H2z" />,
  search: (
    <>
      <circle cx="7" cy="7" r="4.5" />
      <path d="M10.5 10.5L14 14" />
    </>
  ),
  trash: <path d="M3 4.5h10M6 4.5V3h4v1.5M4.5 4.5l.6 9h5.8l.6-9" />,
  stop: <rect x="4.5" y="4.5" width="7" height="7" />,
  refresh: <path d="M13 8a5 5 0 1 1-1.5-3.6M13 2.5V6h-3.5" />,
  alert: (
    <>
      <path d="M8 2.5l6.5 11h-13z" />
      <path d="M8 6.5v3" />
      <path d="M8 11.6v.1" />
    </>
  ),
  chevronRight: <path d="M6 3.5L10.5 8 6 12.5" />,
  file: <path d="M3.5 2.5h6l3 3v8h-9zM9.5 2.5v3h3" />,
  clock: (
    <>
      <circle cx="8" cy="8" r="5.5" />
      <path d="M8 4.8V8l2.2 1.4" />
    </>
  ),
};

export function Icon({ name, size = 16, ...rest }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.4"
      strokeLinecap="square"
      strokeLinejoin="miter"
      aria-hidden="true"
      focusable="false"
      {...rest}
    >
      {paths[name]}
    </svg>
  );
}
