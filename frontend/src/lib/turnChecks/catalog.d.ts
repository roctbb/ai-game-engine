declare module 'virtual:arena-game-profiles' {
  const catalog: Record<string, import('../gameProfile').GameProfile>;
  export default catalog;
}

declare module 'virtual:arena-turn-catalog' {
  export interface CheckUI {
    shape: [number, number];
    grid: string;
    stateName?: string;
    empty?: string;
    commandsField?: string;
    vectors?: Record<string, [number, number]>;
    waitCommand?: string;
    editor?: import('./layout').EditorSchema;
    tiles?: Record<string, string>;
    names?: Record<string, string>;
    commandsTitle?: string;
    focus?: [number, number];
    units?: string;
    hidden?: string;
    steps?: string;
    cellFields?: string[];
    symbolFlags?: Record<string, string>;
    flags?: Record<string, Record<string, string>>;
    requirements?: { prefix: string; field: string; min: number; message: string }[];
    obstacles?: Record<string, string>;
    restricted?: { prefix: string; field: string; message: string };
    direction?: { field: string; requires: string; commands: string[]; message: string };
    distance?: {
      count: string; capacity: string; min: [number, number]; max: [number, number];
      turns: number; message: string;
    };
  }
  const catalog: { clients: Record<string, CheckUI>; nextFrame: string[] };
  export default catalog;
}

declare module 'virtual:arena-turn-sources' {
  const sources: Record<string, { engine: string; checks: string; scenarios: string }>;
  export default sources;
}
