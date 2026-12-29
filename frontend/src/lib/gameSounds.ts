import { gameProfile } from './gameProfile';

// The renderer chooses the instant of impact. Only the player owns an AudioContext,
// so switching sandboxed renderers doesn't change the viewer's audio preference.
const preference = 'agp_game_sound';

export function supportsGameSound(slug?: string) {
  return Boolean(gameProfile(slug).sound);
}

export function hasWindSound(slug?: string, frame?: Record<string, unknown>) {
  const active = gameProfile(slug).sound?.ambient;
  if (!active) return false;
  const weather = frame?.weather;
  return frame?.event === active || (
    typeof weather === 'object' && weather !== null && 'kind' in weather && weather.kind === active
  );
}

export function soundEnabled(): boolean {
  try {
    return localStorage.getItem(preference) === 'on';
  } catch {
    return false;
  }
}

export function saveSound(enabled: boolean) {
  try {
    localStorage.setItem(preference, enabled ? 'on' : 'off');
  } catch {
    // The control still works for the current match in private browsing.
  }
}

const melodies = {
  pickup: [784, 1047],
  deliver: [523, 659, 784],
  light: [659, 784, 988, 1319],
  finish: [523, 659, 784, 1047, 1568],
};

function noise(ctx: AudioContext, seconds: number) {
  const buffer = ctx.createBuffer(1, Math.ceil(ctx.sampleRate * seconds), ctx.sampleRate);
  const samples = buffer.getChannelData(0);
  for (let i = 0; i < samples.length; i++) samples[i] = Math.random() * 2 - 1;
  const source = ctx.createBufferSource();
  source.buffer = buffer;
  return source;
}

// Two slowly shifting bands of noise keep the wind moving across a long spell.
export function startBlizzard(ctx: AudioContext) {
  const wind = noise(ctx, 3);
  wind.loop = true;
  const mix = ctx.createGain();
  mix.gain.value = 0;
  mix.gain.setTargetAtTime(0.13, ctx.currentTime, 0.22);
  mix.connect(ctx.destination);

  function band(hz: number, range: number, rate: number, resonance: number) {
    const filter = ctx.createBiquadFilter();
    filter.type = 'bandpass';
    filter.frequency.value = hz;
    filter.Q.value = resonance;
    const gust = ctx.createOscillator();
    const depth = ctx.createGain();
    gust.frequency.value = rate;
    depth.gain.value = range;
    gust.connect(depth).connect(filter.frequency);
    wind.connect(filter).connect(mix);
    gust.start();
    return gust;
  }

  const low = band(360, 170, 0.19, 0.7);
  const high = band(1050, 410, 0.31, 5);
  wind.start();
  return () => {
    const now = ctx.currentTime;
    mix.gain.setTargetAtTime(0, now, 0.085);
    for (const source of [wind, low, high]) source.stop(now + 0.5);
  };
}

export function playSound(ctx: AudioContext, cue: unknown) {
  if (ctx.state !== 'running') return;
  const now = ctx.currentTime;

  function tone(hz: number, endHz: number, seconds: number, level: number, offset = 0) {
    const source = ctx.createOscillator();
    const gain = ctx.createGain();
    const at = now + offset;
    source.frequency.setValueAtTime(hz, at);
    source.frequency.exponentialRampToValueAtTime(endHz, at + seconds);
    gain.gain.setValueAtTime(0, at);
    gain.gain.linearRampToValueAtTime(level, at + 0.008);
    gain.gain.exponentialRampToValueAtTime(0.0001, at + seconds);
    source.connect(gain).connect(ctx.destination);
    source.start(at);
    source.stop(at + seconds);
  }

  // Filtered noise gives snowballs a soft rush and walls a short crunchy impact.
  function snow(hz: number, endHz: number, seconds: number, attack: number, level = 0.28) {
    const source = noise(ctx, seconds);
    const filter = ctx.createBiquadFilter();
    filter.type = 'bandpass';
    filter.frequency.setValueAtTime(hz, now);
    filter.frequency.exponentialRampToValueAtTime(endHz, now + seconds);
    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0, now);
    gain.gain.linearRampToValueAtTime(level, now + attack);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + seconds);
    source.connect(filter).connect(gain).connect(ctx.destination);
    source.start(now);
  }

  switch (cue) {
    case 'bot_disabled':
      tone(740, 490, 0.085, 0.07);
      tone(440, 270, 0.09, 0.08, 0.095);
      tone(220, 95, 0.16, 0.085, 0.195);
      break;
    case 'bell':
      tone(392, 392, 0.88, 0.064);
      tone(793, 793, 0.54, 0.032);
      tone(1187, 1187, 0.26, 0.016);
      break;
    case 'snowfall':
      snow(5200, 2200, 0.85, 0.16, 0.065);
      tone(2093, 2093, 0.21, 0.018, 0.11);
      tone(1568, 1568, 0.3, 0.018, 0.25);
      break;
    case 'wind':
      snow(440, 2300, 0.68, 0.22, 0.16);
      tone(690, 1260, 0.46, 0.025, 0.1);
      break;
    case 'thaw':
      tone(520, 1080, 0.16, 0.065);
      tone(680, 1440, 0.2, 0.055, 0.15);
      break;
    case 'gift':
      tone(1319, 1319, 0.26, 0.032);
      tone(1760, 1760, 0.35, 0.026, 0.075);
      break;
    case 'fair':
      [392, 494, 587, 784].forEach((hz, i) => tone(hz, hz, 0.42, 0.045, 0.12 + i * 0.085));
      break;
    case 'throw':
      snow(480, 2000, 0.24, 0.09);
      break;
    case 'hit':
      snow(2600, 320, 0.22, 0.008);
      tone(205, 62, 0.19, 0.17);
      break;
    case 'block':
      snow(3300, 680, 0.21, 0.006);
      tone(1047, 880, 0.24, 0.07);
      break;
    case 'build':
      snow(540, 1450, 0.27, 0.035);
      tone(155, 110, 0.13, 0.14);
      tone(235, 180, 0.15, 0.13, 0.075);
      break;
    case 'pickup':
    case 'deliver':
    case 'light':
    case 'finish':
      melodies[cue].forEach((hz, i) => {
        const offset = i * (cue === 'pickup' ? 0.05 : 0.09);
        const duration = cue === 'finish' ? 1 : cue === 'pickup' ? 0.18 : 0.44;
        tone(hz, hz, duration, 0.075, offset);
        tone(hz * 2.003, hz * 2.003, duration * 0.45, 0.018, offset);
      });
  }
}
