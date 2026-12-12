const circle = (cx: number, cy: number, r: number) => `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0`;

const PATHS = {
  plus: ["M8 3v10M3 8h10"],
  x: ["M4 4l8 8M12 4l-8 8"],
  check: ["M3.5 8.5l3 3 6-7"],
  chevronDown: ["M4 6l4 4 4-4"],
  chevronUp: ["M4 10l4-4 4 4"],
  arrowLeft: ["M13 8H3M7 4L3 8l4 4"],
  search: [circle(7, 7, 4.5), "M10.5 10.5L14 14"],
  upload: ["M8 10.5V2.5M4.5 6L8 2.5 11.5 6M3 13.5h10"],
  download: ["M8 2.5v8M4.5 7L8 10.5 11.5 7M3 13.5h10"],
  refresh: ["M13 8a5 5 0 1 1-1.6-3.7M13 2.5v3h-3"],
  copy: ["M6 5.5h6.5V13H6z", "M3.5 10.5V3h6.5"],
  trash: ["M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5"],
  alert: ["M8 2.5l6 10.5H2z", "M8 6.5v3", "M8 11.4v.1"],
  info: [circle(8, 8, 6), "M8 7.3v3.7", "M8 5.1v.1"],
  file: ["M4 1.5h5l3 3v10H4z", "M9 1.5v3h3"],
  calendar: ["M2.5 3.5h11v10h-11z", "M2.5 6.5h11", "M5.5 2v3M10.5 2v3"],
  sun: [circle(8, 8, 3), "M8 1v1.5M8 13.5V15M1 8h1.5M13.5 8H15M3 3l1 1M12 12l1 1M3 13l1-1M12 4l1-1"],
  moon: ["M13.5 9.5A6 6 0 0 1 6.5 2.5a6 6 0 1 0 7 7z"],
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  return (
    <svg
      viewBox="0 0 16 16"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {PATHS[name].map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  );
}
