<template>
  <div class="show-backdrop" aria-hidden="true">
    <canvas ref="canvas"></canvas>
    <div v-for="side in 2" :key="side" class="spotlight">
      <i v-for="n in 3" :key="n" :style="{ '--beam': n }"></i>
    </div>
    <div v-if="celebrate" class="confetti">
      <i v-for="(style, i) in pieces" :key="i" :style="style"></i>
    </div>
  </div>
</template>
<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue';
defineProps<{ celebrate: boolean }>();
const canvas = ref<HTMLCanvasElement>();
const dark = window.matchMedia('(prefers-color-scheme: dark)');
const randomAt = (i: number) => {
  const f = Math.sin(38.1 * i + 92) * 57238.323;
  return f - Math.floor(f);
};
const pieces = Array.from({ length: 140 }, (_, i) => ({
  left: randomAt(i + 89) * 100 + '%',
  background: ['#ffd960', '#b394ff', '#21e3bc', '#ff7e99', '#5ea8ff'][i % 5],
  animationDelay: 0.95 + randomAt(i) * 1.25 + 's',
  animationDuration: 2.9 + randomAt(i + 10) * 1.5 + 's',
  '--drift': randomAt(i + 42) * 140 - 70 + 'px',
  '--spin': randomAt(i + 1) * 980 - 490 + 'deg',
}));
function draw() {
  const sky = canvas.value;
  const host = sky?.parentElement;
  if (!sky || !host) return;
  const rect = sky.getBoundingClientRect();
  const w = Math.round(rect.width),
    h = Math.round(rect.height);
  if (w < 1 || h < 1) return;
  const palette: Record<string, string> = {};
  const ratio = Math.min(1.75, window.devicePixelRatio || 1);
  sky.width = w * ratio;
  sky.height = h * ratio;
  const styles = getComputedStyle(host);
  for (const key of ['beam1', 'beam2', 'wire']) {
    const swatch = document.createElement('span');
    host.append(swatch);
    swatch.style.color = styles.getPropertyValue('--' + key);
    palette[key] = getComputedStyle(swatch).color;
    swatch.remove();
  }

  const c = sky.getContext('2d');
  if (!c) return;
  c.scale(ratio, ratio);
  const horizon = h * 0.78;
  const grid = c.createLinearGradient(0, horizon, 0, h);
  grid.addColorStop(0, 'transparent');
  grid.addColorStop(0.24, palette.wire);
  grid.addColorStop(1, palette.wire);
  c.strokeStyle = grid;
  c.lineWidth = 0.85;
  c.globalAlpha = 0.22;
  c.beginPath();
  for (let i = -16; i < 17; i++) {
    c.moveTo(w * 0.5 + w * i * 0.011, horizon);
    c.lineTo(w * 0.5 + w * i * 0.069, h);
  }
  for (let i = 0; i < 8; i++) {
    const y = horizon + ((h - horizon) * i * i) / 49;
    c.moveTo(0, y);
    c.lineTo(w, y);
  }
  c.stroke();
  for (const side of [0, 1]) {
    c.save();
    if (side) {
      c.translate(w, 0);
      c.scale(-1, 1);
    }
    for (let i = 0; i < 3; i++) {
      const start = w * (i * 0.037 - 0.105);
      c.fillStyle = i === 2 ? palette.beam1 : palette.beam2;
      c.globalAlpha = 0.12 + 0.05 * i;
      c.beginPath();
      c.moveTo(start, h * 0.04);
      c.lineTo(start + w * 0.124, h * 0.36);
      c.lineTo(start + w * 0.033, h * 0.63);
      c.lineTo(start, h * 0.59);
      c.lineTo(start + w * 0.077, h * 0.36);
      c.closePath();
      c.fill();
    }
    const step = Math.max(9, w * 0.014);
    for (let x = 0; x < 13; x++)
      for (let y = 0; y < 16; y++) {
        if (randomAt(30 * x + y + side) < 0.14 + 0.025 * x) continue;
        const size = step * (0.12 + 0.32 * randomAt(x * 93 + y));
        c.globalAlpha = (1 - x / 13) * 0.38;
        c.fillStyle = randomAt(x * 30 + y) > 0.35 ? palette.wire : palette.beam2;
        c.fillRect(x * step + 4, h * 0.58 + step * y, size, size);
      }
    c.restore();
  }
}
const observer = new ResizeObserver(draw);
onMounted(() => {
  if (canvas.value) observer.observe(canvas.value);
  dark.addEventListener('change', draw);
});
onUnmounted(() => {
  observer.disconnect();
  dark.removeEventListener('change', draw);
});
</script>
<style scoped>
canvas,
.spotlight,
.confetti {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  overflow: hidden;
}
.spotlight {
  --light: var(--beam1);
  background: radial-gradient(
    circle at 7% 79%,
    color-mix(in srgb, var(--light) 44%, transparent),
    transparent 25%
  );
}
.spotlight:nth-child(3) {
  transform: scaleX(-1);
  --light: var(--beam2);
}
.spotlight i {
  position: absolute;
  left: 7%;
  top: -12%;
  width: 25%;
  height: 91%;
  transform-origin: 0 100%;
  background: linear-gradient(to top, var(--light), transparent);
  opacity: calc(0.29 - var(--beam) * 0.051);
  clip-path: polygon(0 100%, 0 0, 100% 0, 3% 100%);
  animation: shine 5s ease-in-out infinite alternate;
  animation-delay: calc(-1s * var(--beam));
}
.spotlight:nth-child(3) i {
  animation-delay: calc(1.7s - 2s * var(--beam));
}
@keyframes shine {
  from {
    transform: skewX(calc(13deg - var(--beam) * 12deg));
  }
  to {
    transform: skewX(calc(4deg - var(--beam) * 12deg));
  }
}
.confetti i {
  position: absolute;
  top: -15px;
  width: 6px;
  height: 12px;
  animation: fall 3s ease-in both;
}
@keyframes fall {
  from {
    transform: translate(0, 0) rotate(0);
  }
  70% {
    opacity: 1;
  }
  to {
    opacity: 0;
    transform: translate(var(--drift), 110dvh) rotate(var(--spin));
  }
}
@media (prefers-reduced-motion: reduce) {
  .confetti {
    display: none;
  }
  .spotlight i {
    animation: none;
    transform: skewX(calc(9deg - var(--beam) * 12deg));
  }
}
</style>
