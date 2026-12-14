const circle = (cx: number, cy: number, r: number) => `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0`;

const PATHS = {
  plus: ["M8 3v10M3 8h10"],
  x: ["M4 4l8 8M12 4l-8 8"],
  check: ["M3.5 8.5l3 3 6-7"],
  chevronDown: ["M4 6l4 4 4-4"],
  chevronUp: ["M4 10l4-4 4 4"],
  chevronLeft: ["M10 4L6 8l4 4"],
  chevronRight: ["M6 4l4 4-4 4"],
  arrowLeft: ["M13 8H3M7 4L3 8l4 4"],
  inbox: ["M2 9.5l1.7-5.3a1 1 0 0 1 1-.7h6.6a1 1 0 0 1 1 .7L14 9.5v3a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1z", "M2 9.5h3.5l1 1.5h3l1-1.5H14"],
  gear: [circle(8, 8, 2), circle(8, 8, 4.6), "M8 1.6v1.8M8 12.6v1.8M1.6 8h1.8M12.6 8h1.8M3.5 3.5l1.3 1.3M11.2 11.2l1.3 1.3M3.5 12.5l1.3-1.3M11.2 4.8l1.3-1.3"],
  chart: ["M2.5 13.5h11", "M4.5 11V8", "M8 11V4", "M11.5 11V6.5"],
  pulse: ["M1.5 8.5h3l2-4.5 3 8 2-3.5h3"],
  mail: ["M2 3.5h12v9H2z", "M2.5 4l5.5 4.5L13.5 4"],
  clip: ["M10.5 5l-4.6 4.6a1.4 1.4 0 0 0 2 2l5-5a2.8 2.8 0 0 0-4-4l-5 5a4.2 4.2 0 0 0 6 6l3.6-3.6"],
  clock: [circle(8, 8, 5.8), "M8 4.8V8l2.2 1.4"],
  filter: ["M2.5 3h11l-4.2 5v4.6l-2.6 1.4V8z"],
  save: ["M3 2.5h8l2.5 2.5v8.5H3z", "M5.5 2.5v3h4.5v-3", "M5.5 13.5V9.5h5v4"],
  list: ["M6 4.5h7.5M6 8h7.5M6 11.5h7.5", "M2.8 4.5h.1M2.8 8h.1M2.8 11.5h.1"],
  database: ["M3 4c0-1.1 2.2-2 5-2s5 .9 5 2-2.2 2-5 2-5-.9-5-2z", "M3 4v8c0 1.1 2.2 2 5 2s5-.9 5-2V4", "M3 8c0 1.1 2.2 2 5 2s5-.9 5-2"],
  plug: ["M6 2v3M10 2v3", "M4.5 5h7v2.5a3.5 3.5 0 0 1-7 0z", "M8 11v3"],
  outputs: ["M9 1.5H4v13h5", "M9 1.5l3 3v3", "M9 1.5v3h3", "M9.5 11.5H15M13 9.5l2 2-2 2"],
  cpu: ["M4.5 4.5h7v7h-7z", "M6.5 2v2.5M9.5 2v2.5M6.5 11.5V14M9.5 11.5V14M2 6.5h2.5M2 9.5h2.5M11.5 6.5H14M11.5 9.5H14"],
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
