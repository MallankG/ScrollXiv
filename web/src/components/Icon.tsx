const paths = {
  heart: 'M12 20.3S3.5 15.4 3.5 9.2A4.7 4.7 0 0 1 12 6.4a4.7 4.7 0 0 1 8.5 2.8c0 6.2-8.5 11.1-8.5 11.1Z',
  bookmark: 'M6 3.8h12v16.6l-6-4.4-6 4.4Z',
  quote: 'M4 5h16M4 10h16M4 15h9M4 20h6',
  share: 'M12 15V3.5M7.5 8 12 3.5 16.5 8M5 12.5v7.7h14v-7.7',
  hide: 'M4 4l16 16M9.9 5.4A9.6 9.6 0 0 1 12 5.2c5.6 0 9 6.8 9 6.8a15.6 15.6 0 0 1-3 3.8M6.3 7.4A15.4 15.4 0 0 0 3 12s3.4 6.8 9 6.8a9 9 0 0 0 4.4-1.2M9.9 9.9a3 3 0 0 0 4.2 4.2',
  play: 'M7.5 4.5v15l12-7.5Z',
  pause: 'M8 5v14M16 5v14',
  soundOff: 'M4 9.5v5h3.5L12 18.5v-13L7.5 9.5ZM16 9.5l5 5M21 9.5l-5 5',
  soundOn: 'M4 9.5v5h3.5L12 18.5v-13L7.5 9.5ZM15.5 9a4.2 4.2 0 0 1 0 6M18 6.2a8.2 8.2 0 0 1 0 11.6',
  captions: 'M3.5 5.5h17v13h-17ZM7 12h4M13.5 12H17M7 15.2h7M16 15.2h1',
  home: 'M4 4.5h16v11H4ZM8 19.5h8',
  new: 'M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.9 2.9M15.5 15.5l2.9 2.9M18.4 5.6l-2.9 2.9M8.5 15.5l-2.9 2.9',
  search: 'M10.5 17.5a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM15.6 15.6 20.5 20.5',
  settings: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 9.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5ZM9 19.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z',
  up: 'M5 15l7-7 7 7',
  down: 'M5 9l7 7 7-7',
  back: 'M15 5l-7 7 7 7',
  forward: 'M9 5l7 7-7 7',
  close: 'M5.5 5.5l13 13M18.5 5.5l-13 13',
  out: 'M9 5H5v14h14v-4M13 5h6v6M19 5l-8.5 8.5',
  info: 'M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17ZM12 11v5M12 7.8v.2',
  check: 'M4.5 12.5l5 5 10-11',
}
export type IconName = keyof typeof paths

export function Icon({ name, size = 24, filled = false }: { name: IconName; size?: number; filled?: boolean }) {
  return (
    <svg
      className="icon" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" focusable="false"
      fill={filled ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"
    >
      <path d={paths[name]} />
    </svg>
  )
}
