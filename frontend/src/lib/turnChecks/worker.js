// Appended to the two Pyodide scripts in a disposable, offline worker.
self.onmessage = async ({ data: { files, botRuntime, engine, checks, scenarios, runner, code, role, plan } }) => {
  try {
    // Serve only the packaged Python runtime. Never request packages from a CDN.
    self.fetch = async (url) => {
      const file = files[new URL(url).pathname.slice(1)];
      if (!(file instanceof Blob)) throw new Error('Unknown runtime file');
      return new Response(file);
    };
    const py = await self.loadPyodide({ indexURL: 'https://offline.invalid/', jsglobals: {} });
    py.FS.writeFile('arena_bot_runtime.py', botRuntime);
    py.FS.writeFile('engine.py', engine);
    py.FS.writeFile('turn_checks.py', checks);
    py.FS.writeFile('scenarios.py', scenarios);
    py.runPython('import json\nfrom turn_checks import CASE_COUNT, prepare_turn, check_turn\nfrom scenarios import SCENARIOS\n' + runner);
    py.globals.set('draft', code);
    py.globals.set('role', role);
    const count = py.runPython('CASE_COUNT');
    const names = JSON.parse(py.runPython('json.dumps([s[0] for s in SCENARIOS[role]])'));
    self.postMessage({ names });
    // A saved attempt only contains a title. Resolve it against this version of the game.
    if (plan?.title) {
      const scenario = names.indexOf(plan.title);
      if (scenario < 0) return;
      plan = { scenario };
    }
    const all = !plan;
    for (let i = 0; i < count; i++) {
      if (!all && plan.single !== i) continue;
      py.globals.set('case_index', i);
      const running = JSON.parse(py.runPython('prepared = prepare_turn(role, case_index)\njson.dumps(prepared[2])'));
      running.single = i;
      self.postMessage({ running });
      const result = JSON.parse(py.runPython('json.dumps(check_turn(draft, role, case_index, prepared))'));
      result.single = i;
      self.postMessage({ result });
      if (result.error?.kind === 'compile') {
        self.postMessage({ done: true });
        return;
      }
    }
    py.globals.set('layout_json', JSON.stringify(plan?.layout ?? null));
    for (let i = plan?.layout ? -1 : 0; i < names.length; i++) {
      if (!all && plan.scenario !== i) continue;
      py.globals.set('case_index', i);
      py.runPython('steps = play_scenario(draft, role, case_index, json.loads(layout_json))');
      while (true) {
        const event = JSON.parse(py.runPython('json.dumps(next(steps, None))'));
        if (!event) break;
        self.postMessage({ [event[0]]: event[1] });
      }
    }
    self.postMessage({ done: true });
  } catch (error) {
    console.error(error);
    self.postMessage({ failed: true });
  }
};
