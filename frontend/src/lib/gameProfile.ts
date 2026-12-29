import { shallowReactive } from 'vue';
import catalog from 'virtual:arena-game-profiles';
import type { BotDifficulty } from './api';

export interface RouteStep { label: string; hint: string; order?: number }
export interface GameProfile {
  route?: RouteStep;
  replayDraws?: boolean;
  drawScore?: number;
  botLevels?: BotDifficulty[];
  botDescriptions?: Partial<Record<BotDifficulty, string>>;
  rendererEntry?: string | null;
  preview?: string | null;
  renderer?: { hud?: Record<string, string>; legend?: Record<string, string> };
  palette?: Record<string, string>;
  gridName?: string;
  reference?: {
    view?: string; position?: string; offsets?: [number, number][]; blocked?: number[];
    fields?: Record<string, string>; perPlayer?: Record<string, string>; equalsView?: Record<string, string>;
  };
  replay?: {
    metrics?: Record<string, string>; events?: Record<string, string>; effects?: Record<string, string>;
    problems?: string[]; trackLeader?: boolean;
  };
  sound?: { ambient?: string };
  turns?: number;
  scoreboard?: {
    entities?: string; length?: string; life?: string; stun?: string;
    labels?: Record<string, string>; legacyWeights?: Record<string, number>;
    lifeMax?: number; shieldMax?: number;
  };
}
// The bundled catalog is the fallback during a rolling update or when offline.
export const gameProfiles: Record<string, GameProfile> = shallowReactive(Object.assign(Object.create(null), catalog));
export function installProfiles(profiles: Record<string, GameProfile>) {
  for (const [slug, profile] of Object.entries(profiles)) {
    if (slug && profile && typeof profile === 'object') gameProfiles[slug] = profile;
  }
}
export function gameProfile(slug?: string | null): GameProfile {
  return slug && Object.hasOwn(gameProfiles, slug) ? gameProfiles[slug] : {};
}

export function rendererAsset(slug: string, key: 'rendererEntry' | 'preview'): string | null {
  const relative = gameProfile(slug)[key];
  if (!relative || relative.split('/').some(part => !part || part === '..')) return null;
  return '/renderers/' + encodeURIComponent(slug) + '/' + relative.split('/').map(encodeURIComponent).join('/');
}
