import type { ReactNode } from 'react'

const paths = {
  home: <path d="m4 11 8-7 8 7v9h-5.5v-6h-5v6H4z" />,
  back: <path d="m15 5-7 7 7 7" />,
  chevron: <path d="m9 5 7 7-7 7" />,
  check: <path d="m4 12 5 5L20 6" />,
  globe: <><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c5 5 5 13 0 18-5-5-5-13 0-18" /></>,
  user: <><circle cx="12" cy="8" r="4" /><path d="M4 21c1-4 4-6 8-6s7 2 8 6" /></>,
  book: <path d="M12 6c-3-2.5-7-2.5-9-1.5V19c3-1 6.5-1 9 1.5 2.5-2.5 6-2.5 9-1.5V4.5C19 3.5 15 3.5 12 6zm0 0v14.5" />,
  mic: <><rect x="9" y="3" width="6" height="12" rx="3" /><path d="M5 11v1a7 7 0 0 0 14 0v-1M12 19v2" /></>,
  play: <path d="m8 5 12 7-12 7z" />,
  pause: <path d="M8 5v14M16 5v14" />,
  sound: <path d="M5 9.5v5h3.5L13 18V6L8.5 9.5zM16.5 9a4 4 0 0 1 0 6M18.8 6.5a8 8 0 0 1 0 11" />,
  stop: <rect x="6" y="6" width="12" height="12" rx="1.5" />,
  document: <path d="M6 3h8l5 5v13H6zM14 3v5h5M9 13h7M9 17h7" />,
  search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-4-4" /></>,
  grid: <path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z" />,
  lock: <><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /></>,
  mail: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="m4 7 8 6 8-6" /></>,
  trash: <path d="M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6" />,
  signOut: <path d="M10 4H5v16h5M9 12h11M16 8l4 4-4 4" />,
  alert: <><circle cx="12" cy="12" r="9" /><path d="M12 7v6M12 16.5v.01" /></>,
  help: <><circle cx="12" cy="12" r="9" /><path d="M9.5 9.5a2.5 2.5 0 1 1 3.6 2.2c-.7.4-1.1.9-1.1 1.8M12 16.5v.01" /></>,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  send: <path d="M12 20V5m-6 6 6-6 6 6" />,
  inbox: <path d="M4 13 6.5 5h11L20 13v6H4zm0 0h5l1 2.5h4l1-2.5h5" />,
} satisfies Record<string, ReactNode>

export type IconName = keyof typeof paths

export default function Icon({ name, size = 24 }: { name: IconName; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[name]}
    </svg>
  )
}
