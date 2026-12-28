<template>
  <svg class="agp-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">
    <path v-for="(path, index) in paths[name] ?? paths.code" :key="index" :d="path" />
  </svg>
</template>

<script setup lang="ts">
defineProps<{ name: string }>();

const paths: Record<string, string[]> = {
  users: ['M15 20v-2a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v2M12.5 7.5a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0ZM16 4.5a3.5 3.5 0 0 1 0 6.5M18 14a4 4 0 0 1 3 4v2'],
  play: ['m8 5 11 7-11 7Z'],
  sound: ['M11 4 5 9H2v6h3l6 5Z', 'M15 8a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14'],
  muted: ['M11 4 5 9H2v6h3l6 5Z', 'm16 9 6 6m0-6-6 6'],
  pause: ['M8 5v14M16 5v14'],
  stop: ['M6 6h12v12H6Z'],
  previous: ['m14 6-6 6 6 6'],
  next: ['m10 6 6 6-6 6'],
  back: ['M19 12H5m6-6-6 6 6 6'],
  info: ['M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 11v5m0-9v.5'],
  plane: ['M21 3 3 10l7 3 3 8 8-18ZM10 13 21 3'],
  book: ['M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14'],
  send: ['M12 20V4m-7 7 7-7 7 7'],
  close: ['m6 6 12 12M6 18 18 6'],
  code: ['m8 7-5 5 5 5m8-10 5 5-5 5m-3-13-2 16'],
  split: ['M3 5h18v14H3ZM12 5v14'],
  viewer: ['M3 4h18v14H3Zm5 18h8m-4-4v4'],
  console: ['m5 7 5 5-5 5m8 0h6'],
  external: ['M14 4h6v6M20 4 10 14M10 5H5a1 1 0 0 0-1 1v13a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1v-5'],
  zoomIn: ['M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6M7 10h6m-3-3v6'],
  zoomOut: ['M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6M7 10h6'],
  expand: ['M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5'],
  restore: ['M3 8h5V3m8 0v5h5M8 21v-5H3m18 0h-5v5'],
  refresh: ['M20 7a9 9 0 1 0 1 8M20 3v5h-5'],
  tasks: ['M8 4h12v16H4V4h4m0-2h8v4H8Zm0 9h8m-8 4h5'],
  games: ['M7 8h10a5 5 0 0 1 5 5v3a3 3 0 0 1-5 2l-2-2H9l-2 2a3 3 0 0 1-5-2v-3a5 5 0 0 1 5-5Zm0 3v4m-2-2h4m7-1h.01m3 2h.01'],
  trophy: ['M7 3h10v6a5 5 0 0 1-10 0Zm0 2H3v2a5 5 0 0 0 5 5m9-7h4v2a5 5 0 0 1-5 5m-4 2v5m-4 2h8'],
  settings: ['M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2'],
  check: ['m5 12 4 4L19 6'],
  bolt: ['M14 2 4 14h7l-1 8 10-12h-7l1-8Z'],
  lock: ['M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3'],
  history: ['M3 11a9 9 0 1 1 3 8M3 4v7h7m2-5v6l4 2'],
};
</script>
