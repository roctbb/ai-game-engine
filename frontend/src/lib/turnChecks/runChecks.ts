import loader from 'pyodide/pyodide.js?raw';
import asmUrl from 'pyodide/pyodide.asm.js?url';
import wasmUrl from 'pyodide/pyodide.asm.wasm?url';
import stdlibUrl from 'pyodide/python_stdlib.zip?url';
import lockUrl from 'pyodide/pyodide-lock.json?url';
import worker from './worker.js?raw';
import type { Layout } from './layout';
import runner from './scenario_runner.py?raw';
import botRuntime from '../../../../services/worker/src/worker_service/arena_bot_runtime.py?raw';
import forestScenarios from '../../../../games/enchanted_forest/scenarios.py?raw';
import sleighScenarios from '../../../../games/sleigh_chase/scenarios.py?raw';
import sleighEngine from '../../../../games/sleigh_chase/engine.py?raw';
import sleighChecks from '../../../../games/sleigh_chase/turn_checks.py?raw';
import forestEngine from '../../../../games/enchanted_forest/engine.py?raw';
import forestChecks from '../../../../games/enchanted_forest/turn_checks.py?raw';

const games = {
  sleigh_chase_v1: { engine: sleighEngine, checks: sleighChecks, scenarios: sleighScenarios },
  enchanted_forest_v1: { engine: forestEngine, checks: forestChecks, scenarios: forestScenarios },
};
export type CheckGame = keyof typeof games;

export type Point = [number, number];
export interface Turn {
  single?: number;
  timedOut?: boolean;
  title: string;
  prompt: string;
  start: Point;
  before: string[][];
  state: { actions: string[] };
  logs?: string[];
  error?: { kind: 'runtime' | 'compile' | 'command'; message: string; line?: number };
  command?: string;
  end?: Point;
  target?: Point;
  after?: string[][];
  note?: string;
  points?: number;
  available?: boolean;
  scenario?: { index: number; step: number; limit: number; shortest?: number };
  input?: Record<string, unknown>;
  post?: Record<string, unknown>;
  automatic?: boolean;
  progress?: boolean;
  won?: boolean;
  stop?: string;
}

// An opaque origin keeps the worker away from the application's storage.
// The parent supplies all assets. Only a private message port returns results.
const host = `<!doctype html>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' 'wasm-unsafe-eval' blob:; worker-src blob:">
<script>
addEventListener('message', ({data, ports: [port]}) => {
  const worker = new Worker(URL.createObjectURL(data.script));
  worker.onmessage = e => port.postMessage(e.data);
  worker.onerror = () => port.postMessage({failed:true});
  port.onmessage = () => worker.terminate();
  worker.postMessage(data.input);
}, {once:true});
</script>`;

async function asset(url: string, signal: AbortSignal) {
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error('Не удалось загрузить Python.');
  return response.blob();
}

export type Plan = { single: number } | { scenario: number; layout?: Layout };
export async function runChecks(game: CheckGame, code: string, role: string, signal: AbortSignal,
  receive: (turn: Turn) => void, progress: (turn: Turn) => void, catalog: (names: string[]) => void, plan?: Plan) {
  const { engine, checks, scenarios } = games[game];
  // Vite transforms .js requests in development. The classic worker needs
  // the original Emscripten script. In production cache it as a static asset.
  const [asm, wasm, stdlib, lock] = await Promise.all([
    import.meta.env.DEV
      ? import('pyodide/pyodide.asm.js?raw').then(module => module.default)
      : asset(asmUrl, signal),
    asset(wasmUrl, signal),
    asset(stdlibUrl, signal),
    asset(lockUrl, signal),
  ]);
  signal.throwIfAborted();
  const script = new Blob([loader, '\n', asm, '\n', worker], { type: 'text/javascript' });
  const files = {
    'pyodide.asm.wasm': wasm.slice(0, wasm.size, 'application/wasm'),
    'python_stdlib.zip': stdlib,
    'pyodide-lock.json': lock,
  };
  const frame = document.createElement('iframe');
  frame.hidden = true;
  frame.sandbox.add('allow-scripts');
  frame.srcdoc = host;
  const { port1, port2 } = new MessageChannel();
  let timer: number | undefined;
  try {
    await new Promise<void>((resolve, reject) => {
      const fail = () => reject(new Error('Не удалось запустить Python. Повторите проверку.'));
      timer = window.setTimeout(fail, 15000);
      signal.addEventListener('abort', () => reject(signal.reason), { once: true });
      port1.onmessage = ({ data }) => {
        if (signal.aborted) return;
        if (data.names) catalog(data.names);
        else if (data.running) {
          progress(data.running);
          window.clearTimeout(timer);
          timer = window.setTimeout(() => {
            receive({ ...data.running, timedOut: true, error: { kind: 'runtime', message: 'Превышено время проверки. Проверьте циклы.' } });
            resolve();
          }, 2000);
        } else if (data.result) receive(data.result);
        else if (data.done) resolve();
        else fail();
      };
      frame.onload = () => frame.contentWindow?.postMessage({ script, input: { files, botRuntime, engine, checks, scenarios, runner, code, role, plan } }, '*', [port2]);
      document.body.appendChild(frame);
    });
  } finally {
    window.clearTimeout(timer);
    port1.postMessage('stop');
    port1.close();
    frame.remove();
  }
}
