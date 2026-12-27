import vue from '@vitejs/plugin-vue';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [vue()],
  build: {
    target: 'es2020',
    rollupOptions: {
      output: {
        manualChunks: {
          'vendor-codemirror': [
            'codemirror',
            '@codemirror/lang-python',
            '@codemirror/theme-one-dark',
          ],
          'vendor-vue': ['vue', 'vue-router', 'pinia'],
        },
      },
    },
  },
  server: {
    fs: { allow: [
      '../services/worker/src/worker_service/arena_bot_runtime.py',
      '.', '../games/sleigh_chase/engine.py', '../games/sleigh_chase/turn_checks.py',
      '../games/enchanted_forest/engine.py', '../games/enchanted_forest/turn_checks.py',
      '../games/enchanted_forest/scenarios.py', '../games/sleigh_chase/scenarios.py',
    ] },
    port: 5173,
    host: true,
    proxy: {
      '/api': {
        target: process.env.VITE_API_PROXY_TARGET ?? 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
});
