import { gameProfile } from './gameProfile';
import { record, type ReplayRecord } from './replayInsights';

type Participant = { team_id: string; display_name: string };
const number = (v: unknown) => typeof v === 'number' && Number.isFinite(v) ? v : null;
const text = (v: unknown) => typeof v === 'string' && v ? v : undefined;

// A judge may supply scores keyed by team, or by ordered slot. Archived
// recordings with no live score may declare their old counters in the package.
export function framePlayers(frame: ReplayRecord, participants: readonly Participant[], slug?: string) {
  const options = gameProfile(slug).scoreboard;
  const scores = record(frame.scores);
  const slotScores = record(frame.slot_scores);
  const source = frame[options?.entities ?? 'positions'];
  const entities = record(source);
  const roles = Array.isArray(source) ? source.filter((s): s is string => typeof s === 'string') : Object.keys(entities);
  const byTeam = Object.keys(scores).length > 0;
  if (!byTeam && !options && !Object.keys(slotScores).length) return [];
  const keys = byTeam ? Object.keys(scores) : roles.length ? roles : Object.keys(slotScores);
  return keys.map((role, i) => {
    const raw = record(entities[role]);
    const id = byTeam ? role : text(raw.team_id) ?? text(record(frame.team_ids)[role]);
    const label = text(raw.name) ?? text(record(frame.labels)[role]);
    const player = participants.find(p => p.team_id === (id ?? role)) ??
      (id ? undefined : participants.find(p => p.display_name === label) ?? participants[i]);
    const team = id ?? player?.team_id ?? role;
    const field = (key: string) => raw[key] ?? record(frame[key])[role];
    const details: ReplayRecord = {};
    for (const key of Object.keys(options?.labels ?? {})) details[key] = field(key);
    let score = number(scores[team]) ?? number(slotScores[role]) ?? number(raw.score);
    if (score === null && options?.legacyWeights) {
      let total = 0, found = false;
      for (const [key, weight] of Object.entries(options.legacyWeights)) {
        const value = typeof frame[key] === 'string' ? Number(frame[key] === role) : number(field(key));
        if (value !== null) {
          found = true;
          total += weight * value;
        }
      }
      if (found) score = Math.max(0, total);
    }
    const parts = options?.length && raw[options.length];
    const length = Array.isArray(parts) ? parts.length : null;
    const life = number(field(options?.life ?? 'life')) ?? number(raw.hp) ?? length;
    const stunned = options?.stun && Number(field(options.stun)) > 0;
    return {
      ...details, team_id: team, role, name: player?.display_name || label || role, score,
      life: life ?? (stunned ? 0 : null), shield: number(raw.shield), length,
      alive: typeof raw.alive === 'boolean' ? raw.alive : life !== 0,
    };
  });
}
