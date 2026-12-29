import { afterEach, describe, expect, it, vi } from 'vitest';
import { hasWindSound, playSound, saveSound, soundEnabled, startBlizzard, supportsGameSound } from './gameSounds';

describe('game sounds', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('only offers audio in the two winter games', () => {
    expect(supportsGameSound('enchanted_forest_v1')).toBe(true);
    expect(supportsGameSound('sleigh_chase_v1')).toBe(true);
    expect(supportsGameSound('tic_tac_toe_v1')).toBe(false);
    expect(supportsGameSound()).toBe(false);
  });

  it('starts muted and remembers both enabling and muting', () => {
    const prefs = new Map<string, string>();
    vi.stubGlobal('localStorage', { getItem: prefs.get.bind(prefs), setItem: prefs.set.bind(prefs) });
    expect(soundEnabled()).toBe(false);
    saveSound(true);
    expect(soundEnabled()).toBe(true);
    saveSound(false);
    expect(soundEnabled()).toBe(false);
  });

  it('works when preferences are unavailable', () => {
    vi.stubGlobal('localStorage', undefined);
    expect(soundEnabled()).toBe(false);
    expect(() => saveSound(true)).not.toThrow();
  });

  it('only plays wind for a current storm in either game, never for a forecast', () => {
    expect(hasWindSound('sleigh_chase_v1', { event: 'blizzard', next_event: 'snowfall' })).toBe(true);
    expect(hasWindSound('sleigh_chase_v1', { weather: { kind: 'blizzard', left: 1 } })).toBe(true);
    expect(hasWindSound('sleigh_chase_v1', { event: 'gifts', next_event: 'blizzard' })).toBe(false);
    expect(hasWindSound('sleigh_chase_v1', { weather: { kind: 'wind', next: 'blizzard' } })).toBe(false);
    expect(hasWindSound('sleigh_chase_v1', )).toBe(false);
  });

  it('fades the storm in and stops the entire loop after fading out', () => {
    const param = () => ({ value: 0, setTargetAtTime: vi.fn() });
    const node = () => ({
      gain: param(), frequency: param(), Q: param(), loop: false,
      connect: (target: unknown) => target, start: vi.fn(), stop: vi.fn(),
    });
    const wind = node();
    const mix = node();
    const gusts = [node(), node()];
    const ctx = {
      currentTime: 0, sampleRate: 8000, destination: node(),
      createGain: vi.fn(node).mockReturnValueOnce(mix),
      createBuffer: () => ({ getChannelData: () => new Float32Array(10) }),
      createBufferSource: () => wind, createBiquadFilter: node,
      createOscillator: vi.fn().mockReturnValueOnce(gusts[0]).mockReturnValueOnce(gusts[1]),
    };
    const fade = startBlizzard(ctx as unknown as AudioContext);
    expect(wind.loop).toBe(true);
    expect(mix.gain.setTargetAtTime.mock.calls[0][0]).toBeGreaterThan(0);
    ctx.currentTime = 8;
    fade();
    expect(mix.gain.setTargetAtTime).toHaveBeenLastCalledWith(0, 8, expect.any(Number));
    for (const source of [wind, ...gusts]) {
      expect(source.start).toHaveBeenCalledOnce();
      expect(source.stop.mock.calls[0][0]).toBeGreaterThan(8);
    }
  });

  it('ignores unknown cues and does not queue sounds while suspended', () => {
    const ctx = { state: 'running', createOscillator: vi.fn(), createBuffer: vi.fn() };
    playSound(ctx as unknown as AudioContext, 'unknown');
    ctx.state = 'suspended';
    playSound(ctx as unknown as AudioContext, 'hit');
    expect(ctx.createOscillator).not.toHaveBeenCalled();
    expect(ctx.createBuffer).not.toHaveBeenCalled();
  });
});
