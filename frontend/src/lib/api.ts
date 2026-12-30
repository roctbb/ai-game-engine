import { rendererAsset } from './gameProfile';
import { createRequestCache } from './requestCache';
import { proveInClassroom } from './guardProof';

const catalogCache = createRequestCache();

export type GameMode = 'single_task' | 'multiplayer' | 'small_match' | 'massive_lobby';
export type UserRole = 'student' | 'teacher' | 'admin';
export type AuthProvider = 'dev' | 'geekclass';

export interface GameVersionDto {
  team_play?: { frame_ms?: number; captain_fills_vacancies?: boolean; character_types: { key: string; title: string }[]; demo_lineup: string[] } | null;
  version_id: string;
  semver: string;
  required_slot_keys: string[];
  required_worker_labels: Record<string, string>;
}

export interface GameDto {
  game_id: string;
  slug: string;
  title: string;
  mode: GameMode;
  description: string | null;
  difficulty: string | null;
  learning_section: string | null;
  topics: string[];
  min_players_per_match: number | null;
  max_players_per_match: number | null;
  active_version_id: string;
  versions: GameVersionDto[];
}

export interface GameTopicsDto {
  game_id: string;
  topics: string[];
}

export interface GameSlotTemplateDto {
  slot_key: string;
  title?: string;
  language: string;
  code: string;
}

export interface GameDemoStrategyDto {
  strategy_id: string;
  slot_key: string;
  title: string;
  language: string;
  code: string;
  description: string | null;
}

export interface GameTemplatesDto {
  game_id: string;
  game_title?: string;
  game_slug: string;
  code_api_mode: string;
  player_instruction: string | null;
  templates: GameSlotTemplateDto[];
  demo_strategies: GameDemoStrategyDto[];
}

export interface GameDocumentationLinkDto {
  title: string;
  path: string;
  content: string | null;
}

export interface GameDocumentationContentDto {
  slug: string;
  player_instruction: string | null;
  links: GameDocumentationLinkDto[];
}

export interface GameDocumentationDto extends GameDocumentationContentDto {
  game_id: string;
}

export interface PublicGameDocumentationDto extends GameDocumentationContentDto {
  title: string;
}

export interface SingleTaskCatalogItemDto {
  game_id: string;
  slug: string;
  title: string;
  description: string | null;
  difficulty: string | null;
  learning_section: string | null;
  topics: string[];
  attempts_finished: number;
  solved_users: number;
  has_score_model: boolean;
}

export interface SingleTaskCatalogGroupDto {
  learning_section: string;
  items: SingleTaskCatalogItemDto[];
}

export interface SingleTaskSolvedSummaryEntryDto {
  place: number;
  user_id: string;
  solved_tasks_count: number;
  solved_game_ids: string[];
}

export interface SingleTaskSolvedSummaryDto {
  total_single_tasks: number;
  entries: SingleTaskSolvedSummaryEntryDto[];
}

export interface SingleTaskLeaderboardEntryDto {
  place: number;
  user_id: string;
  solved: boolean;
  solved_attempts: number;
  finished_attempts: number;
  best_score: number | null;
  best_run_id: string | null;
  last_finished_at: string | null;
}

export interface SingleTaskLeaderboardDto {
  game_id: string;
  leaderboard_kind: 'score' | 'solved';
  entries: SingleTaskLeaderboardEntryDto[];
}

export interface SingleTaskAttemptLogsDto {
  attempt_id: string;
  lines: string[];
}

export interface SlotStateDto {
  updated_at?: string | null;
  slot_key: string;
  state: 'filled' | 'empty' | 'dirty' | 'locked' | 'incompatible';
  required: boolean;
  code: string | null;
  revision: number | null;
}

export interface TeamWorkspaceDto {
  team_name: string;
  team_id: string;
  game_id: string;
  captain_user_id: string;
  version_id: string;
  slot_states: SlotStateDto[];
}

export interface TeamDto {
  team_id: string;
  game_id: string;
  name: string;
  captain_user_id: string;
}

export type GameSourceType = 'embedded' | 'git';
export type GameSourceStatus = 'active' | 'disabled';
export type GameSourceSyncStatus = 'never' | 'syncing' | 'finished' | 'failed';

export interface GameSourceDto {
  source_id: string;
  source_type: GameSourceType;
  repo_url: string;
  default_branch: string;
  status: GameSourceStatus;
  last_sync_status: GameSourceSyncStatus;
  last_synced_commit_sha: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface GameSourceSyncDto {
  sync_id: string;
  source_id: string;
  requested_by: string;
  status: GameSourceSyncStatus;
  build_id: string | null;
  image_digest: string | null;
  error_message: string | null;
  commit_sha: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface GameSourceSyncResultDto {
  source: GameSourceDto;
  sync: GameSourceSyncDto;
}

export type WorkerStatus = 'online' | 'offline' | 'draining' | 'disabled';

export interface WorkerDto {
  connection_type?: "internal" | "external";
  token_status?: "pending" | "active" | "revoked" | "expired" | null;
  enrollment_expires_at?: string | null;
  worker_id: string;
  hostname: string;
  capacity_total: number;
  capacity_available: number;
  status: WorkerStatus;
  labels: Record<string, string>;
}

export type LobbyKind = 'training' | 'competition';
export type LobbyAccess = 'public' | 'code';
export type LobbyStatus = 'draft' | 'open' | 'running' | 'paused' | 'stopped' | 'updating' | 'closed';

export interface LobbyTeamStateDto {
  training_only?: boolean;
  is_bot: boolean;
  online: boolean;
  last_seen_at: string | null;
  team_id: string;
  ready: boolean;
  blocker_reason: string | null;
}

export interface LobbyParticipantStatsDto {
  team_id: string;
  captain_user_id: string;
  display_name: string;
  matches_total: number;
  wins: number;
  average_score: number | null;
  draws?: number;
  losses?: number;
  outcomes_unknown?: number;
}

export interface LobbyMatchGroupDto {
  participant_names?: Record<string, string>;
  kind?: 'training' | 'duel' | 'practice';
  group_id: string;
  batch_id: string;
  run_ids: string[];
  team_ids: string[];
  status: string;
  started_at: string | null;
  finished_at: string | null;
  replay_frame_count: number;
  replay_frame_index: number;
  winner_team_ids: string[];
  scores_by_team: Record<string, number>;
}

export type TutorModel = 'default' | 'gpt-6.1-sol' | 'gpt-6.1-terra';
export type TutorMode = 'off' | 'learn' | 'debug' | 'reference';
export interface LobbyDto {
  tutor_mode?: TutorMode | null;
  tutor_model?: TutorModel | null;
  team_play?: boolean;
  fair_mode?: boolean;
  guard_room_id?: string | null;
  guard_room_name?: string | null;
  lobby_id: string;
  game_id: string;
  game_version_id: string;
  title: string;
  kind: LobbyKind;
  access: LobbyAccess;
  status: LobbyStatus;
  max_teams: number;
  teams: LobbyTeamStateDto[];
  last_scheduled_run_ids: string[];
  my_team_id: string | null;
  my_status: 'not_in_lobby' | 'preparing' | 'queued' | 'playing' | string | null;
  current_run_id: string | null;
  playing_team_ids: string[];
  queued_team_ids: string[];
  preparing_team_ids: string[];
  current_run_ids: string[];
  archived_run_ids: string[];
  participant_stats: LobbyParticipantStatsDto[];
  cycle_phase: string;
  cycle_phase_label: string;
  cycle_message: string;
  cycle_started_at: string | null;
  replay_started_at: string | null;
  replay_until: string | null;
  result_until: string | null;
  cycle_frame_ms: number;
  cycle_replay_frame_index: number;
  cycle_replay_frame_count: number;
  cycle_winner_team_ids: string[];
  current_match_groups: LobbyMatchGroupDto[];
  archived_match_groups: LobbyMatchGroupDto[];
}

export interface LobbyCurrentRunDto {
  lobby_id: string;
  team_id: string | null;
  run_id: string | null;
  status: string;
}

export interface LobbyCompetitionDto {
  created_at?: string | null;
  participant_count?: number;
  rounds_played?: number;
  competition_id: string;
  title: string;
  status: string;
  winner_team_ids: string[];
}

export interface LobbyCompetitionArchiveDto {
  lobby_id: string;
  items: LobbyCompetitionDto[];
}

export type CompetitionFormat = 'single_elimination' | 'balanced_series';
export type TieBreakPolicy = 'manual' | 'shared_advancement' | 'replay_then_shared';
export type CompetitionCodePolicy =
  | 'locked_on_registration'
  | 'locked_on_start'
  | 'allowed_between_matches';
export type CompetitionStatus = 'draft' | 'running' | 'paused' | 'completed' | 'finished';
export type CompetitionRoundStatus = 'running' | 'finished';
export type CompetitionMatchStatus =
  | 'pending'
  | 'running'
  | 'finished'
  | 'awaiting_tiebreak'
  | 'auto_advanced';

export interface CompetitionEntrantDto {
  team_id: string;
  ready: boolean;
  banned: boolean;
  blocker_reason: string | null;
}

export interface LineupRules {
  slots: string[];
  titles: Record<string, string>;
  limits: Record<string, number>;
  duration_ms: number;
  initiative: string;
}

export interface PersonalLineup {
  match_id: string;
  team_id: string;
  slot: string;
  programs: Record<string, number>;
  programs_by_slot?: Record<string, Record<string, number>>;
  choices: Record<string, string>;
  confirmed: string[];
  remaining_ms: number | null;
  paused: boolean;
  sealed: boolean;
}

export interface CompetitionMatchDto {
  played_at?: string | null;
  selection?: {
    ready_counts: Record<string, number>;
    initiative_team_id: string | null;
    characters: Record<string, Record<string, string>>;
  } | null;
  replay_of_match_id?: string | null;
  replay_match_id?: string | null;
  attempt_number?: number;
  series_scores_by_team?: Record<string, number>;
  match_id: string;
  round_index: number;
  team_ids: string[];
  status: CompetitionMatchStatus;
  run_ids_by_team: Record<string, string>;
  scores_by_team: Record<string, number>;
  placements_by_team: Record<string, number>;
  advanced_team_ids: string[];
  tie_break_reason: string | null;
}

export interface CompetitionRoundDto {
  round_index: number;
  status: CompetitionRoundStatus;
  matches: CompetitionMatchDto[];
}

export type CompetitionPresentationMode = 'instant' | 'sequential' | 'hosted';
export type ShowPhase = 'intro' | 'selection' | 'lineup' | 'review' | 'countdown' | 'playing' | 'result' | 'standings'
  | 'between_rounds' | 'issue' | 'podium' | 'final';
export type ShowAction = 'begin' | 'open_selection' | 'start' | 'pause' | 'resume' | 'speed' | 'next' | 'table' | 'podium' | 'back';

export interface HostedShow {
  phase: ShowPhase;
  round_index: number;
  match_id: string;
  revision: number;
  started_at: string;
  paused_at: string | null;
  speed: number;
  duration_ms: number | null;
  frame_count: number;
  frame_ms: number;
  member_names: Record<string, string[]>;
  points_by_team: Record<string, number>;
  previous_ranks: Record<string, number>;
}

export interface ShowUpdate {
  competition?: CompetitionDto;
  game?: {
    slug: string;
    title: string;
    renderer_url: string | null;
    player_names?: Record<string, Record<string, string>>;
  };
  server_now: string;
  round_index: number;
  revision: number;
  index: number;
  frame?: { tick: number; phase: string; frame: Record<string, unknown> };
}

export interface CompetitionDto {
  lineup_rules?: LineupRules | null;
  created_at?: string;
  hosted_show?: HostedShow | null;
  standings?: {team_id:string; points:number; rank:number; played:number; score:number}[];
  presentation_mode?: CompetitionPresentationMode;
  broadcast?: { run_id: string; match_id: string; round_index: number; match_number: number; match_count: number; phase: 'preparing' | 'playing' | 'result' } | null;
  participant_names?: Record<string, string>;
  participant_crests?: Record<string, string>;
  competition_id: string;
  game_id: string;
  game_version_id: string;
  lobby_id: string | null;
  title: string;
  format: CompetitionFormat;
  tie_break_policy: TieBreakPolicy;
  code_policy: CompetitionCodePolicy;
  advancement_top_k: number;
  min_match_size: number;
  match_size: number;
  status: CompetitionStatus;
  entrants: CompetitionEntrantDto[];
  rounds: CompetitionRoundDto[];
  current_round_index: number | null;
  winner_team_ids: string[];
  pending_reason: string | null;
  last_scheduled_run_ids: string[];
}

export interface CompetitionRunItemDto {
  run_id: string;
  team_id: string;
  status: string;
  error_message: string | null;
  result_payload: Record<string, unknown> | null;
}

export interface AntiplagiarismWarningDto {
  warning_id: string;
  competition_id: string;
  team_a_id: string;
  team_b_id: string;
  slot_key: string;
  similarity: number;
  algorithm: string;
  run_a_id: string;
  run_b_id: string;
  created_at: string;
}

export interface RunDto {
  run_id: string;
  team_id: string;
  game_id: string;
  requested_by: string;
  run_kind: 'single_task' | 'training_match' | 'competition_match';
  lobby_id: string | null;
  target_version_id: string | null;
  status: 'created' | 'queued' | 'running' | 'finished' | 'failed' | 'timeout' | 'canceled';
  snapshot_id: string | null;
  snapshot_version_id: string | null;
  worker_id: string | null;
  revisions_by_slot: Record<string, number>;
  execution_options?: { duel_id?: string; practice?: boolean; seed?: string; repeat_run_id?: string; debug_trace?: boolean };
  result_payload: Record<string, unknown> | null;
  error_message: string | null;
  created_at: string;
  queued_at: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface RunWatchContextDto {
  frame_ms?: number | null;
  team_play?: boolean;
  run_id: string;
  game_id: string;
  game_slug: string;
  game_title: string;
  run_kind: 'single_task' | 'training_match' | 'competition_match';
  status: 'created' | 'queued' | 'running' | 'finished' | 'failed' | 'timeout' | 'canceled';
  renderer_entrypoint: string | null;
  renderer_url: string | null;
  renderer_protocol: string;
  server_now?: string;
  server_received_at?: string;
  first_show?: { started_at: string | null; frame_ms: number } | null;
  participants: Array<{
    run_id: string;
    team_id: string;
    display_name: string;
    captain_user_id: string;
    my_slots?: string[];
    names_by_slot?: Record<string, string>;
    is_current: boolean;
  }>;
}

export type StreamChannel = 'run' | 'lobby' | 'lobbies' | 'competition' | 'show';
export type StreamKind = 'snapshot' | 'terminal' | 'keepalive' | 'frame';

export interface StreamEnvelopeDto<TPayload = Record<string, unknown>> {
  channel: StreamChannel;
  entity_id: string;
  kind: StreamKind;
  emitted_at: string;
  status?: string;
  payload?: TPayload;
}

export interface ReplayDto {
  replay_id: string;
  run_id: string;
  game_id: string;
  run_kind: 'single_task' | 'training_match' | 'competition_match';
  status: 'created' | 'queued' | 'running' | 'finished' | 'failed' | 'timeout' | 'canceled';
  visibility: 'public' | 'private';
  frames: Record<string, unknown>[];
  events: Record<string, unknown>[];
  summary: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface RendererPreviewDto {
  tick: number;
  phase: string;
  frame: Record<string, unknown>;
}

export interface AuthOptionsDto {
  dev_login_enabled: boolean;
  geekclass_enabled: boolean;
}

export interface SessionDto {
  session_id: string;
  external_user_id: string;
  nickname: string;
  role: UserRole;
  provider: AuthProvider;
}

const API_BASE = '/api/v1';
const SESSION_STORAGE_KEY = 'agp_session_id';
let inMemorySessionId = '';

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly details: string,
    readonly code?: string,
  ) {
    super(`API ${status}: ${details}`);
    this.name = 'ApiError';
  }
}

export function isApiErrorStatus(error: unknown, ...statuses: number[]): boolean {
  return error instanceof ApiError && statuses.includes(error.status);
}

export function getStoredSessionId(): string {
  if (inMemorySessionId) return inMemorySessionId;
  try {
    inMemorySessionId = localStorage.getItem(SESSION_STORAGE_KEY) ?? '';
  } catch {
    inMemorySessionId = '';
  }
  return inMemorySessionId;
}

export function storeSessionId(sessionId: string): void {
  if (inMemorySessionId !== sessionId) catalogCache.clear();
  inMemorySessionId = sessionId;
  try {
    localStorage.setItem(SESSION_STORAGE_KEY, sessionId);
  } catch {
    // In-memory session still keeps the current tab usable.
  }
}

export function clearStoredSessionId(): void {
  catalogCache.clear();
  inMemorySessionId = '';
  try {
    localStorage.removeItem(SESSION_STORAGE_KEY);
  } catch {
    // Ignore restricted storage contexts.
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const sessionId = init?.credentials === 'omit' ? '' : getStoredSessionId();
  const headers = new Headers(init?.headers ?? undefined);
  headers.set('Content-Type', 'application/json');
  if (sessionId) {
    headers.set('X-Session-Id', sessionId);
  }
  let response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });
  // Guard rejects the request before any mutation. Its one-use proof is bound
  // to this exact operation, so retrying it cannot authorize another action.
  for (let attempt = 0; response.status === 428 && attempt < 4; attempt++) {
    const payload = await response.json();
    if (payload?.detail?.code !== 'guard_proof_required') break;
    const challenges = payload.detail.challenges || [payload.detail];
    const admissions = await Promise.all(challenges.map(async (challenge: Parameters<typeof proveInClassroom>[0] & { lobby_id: string }) => {
      const proofHeaders = new Headers(await proveInClassroom(challenge));
      return [challenge.lobby_id, { ticket: challenge.ticket, proof_ids: (proofHeaders.get('X-Guard-Proofs') || '').split(',') }];
    }));
    headers.set('X-Guard-Admissions', JSON.stringify(Object.fromEntries(admissions)));
    response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  }
  if (!response.ok) {
    let details = response.statusText;
    let code: string | undefined;
    try {
      const payload = await response.json();
      const errorBlock = payload?.error;
      code = errorBlock?.code || payload?.detail?.code;
      if (errorBlock?.message) {
        details = String(errorBlock.message);
      } else if (payload?.detail) {
        details = String(payload.detail);
      }
    } catch {
      // ignore parse errors and keep default status text
    }
    throw new ApiError(response.status, details, code);
  }
  if (init?.method && init.method !== 'GET') catalogCache.clear();
  if (response.status === 204 || response.headers.get('content-length') === '0') {
    return undefined as T;
  }
  const contentType = response.headers.get('content-type') ?? '';
  if (!contentType.includes('application/json')) {
    const text = await response.text();
    return (text || undefined) as T;
  }
  return (await response.json()) as T;
}

export function listGames(): Promise<GameDto[]> {
  return catalogCache.get(`${getStoredSessionId()}/games`, () => request<GameDto[]>('/games'));
}

export function listSingleTaskCatalog(): Promise<SingleTaskCatalogItemDto[]> {
  return catalogCache.get(`${getStoredSessionId()}/tasks`, () => request<SingleTaskCatalogItemDto[]>('/catalog/single-tasks'));
}

export function listSingleTaskCatalogGrouped(): Promise<SingleTaskCatalogGroupDto[]> {
  return request<SingleTaskCatalogGroupDto[]>('/catalog/single-tasks/grouped');
}

export function getSingleTaskSolvedSummary(limit = 10): Promise<SingleTaskSolvedSummaryDto> {
  return request<SingleTaskSolvedSummaryDto>(
    `/catalog/single-tasks/solved-summary?limit=${encodeURIComponent(String(limit))}`
  );
}

export function getSingleTaskLeaderboard(gameId: string, limit = 10): Promise<SingleTaskLeaderboardDto> {
  return request<SingleTaskLeaderboardDto>(
    `/single-tasks/${encodeURIComponent(gameId)}/leaderboard?limit=${encodeURIComponent(String(limit))}`
  );
}

export function listGameSources(): Promise<GameSourceDto[]> {
  return request<GameSourceDto[]>('/game-sources');
}

export function createGameSource(payload: {
  repo_url: string;
  default_branch: string;
  created_by: string;
}): Promise<GameSourceDto> {
  return request<GameSourceDto>('/game-sources', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function setGameSourceStatus(payload: {
  source_id: string;
  status: GameSourceStatus;
}): Promise<GameSourceDto> {
  return request<GameSourceDto>(`/game-sources/${encodeURIComponent(payload.source_id)}/status`, {
    method: 'PATCH',
    body: JSON.stringify({ status: payload.status }),
  });
}

export function triggerGameSourceSync(payload: {
  source_id: string;
  requested_by: string;
}): Promise<GameSourceSyncResultDto> {
  return request<GameSourceSyncResultDto>(`/game-sources/${encodeURIComponent(payload.source_id)}/sync`, {
    method: 'POST',
    body: JSON.stringify({ requested_by: payload.requested_by }),
  });
}

export function listGameSourceSyncHistory(sourceId: string): Promise<GameSourceSyncDto[]> {
  return request<GameSourceSyncDto[]>(`/game-sources/${encodeURIComponent(sourceId)}/sync-history`);
}

export function listWorkers(): Promise<WorkerDto[]> {
  return request<WorkerDto[]>('/workers');
}

export function setWorkerStatus(payload: {
  worker_id: string;
  status: WorkerStatus;
}): Promise<WorkerDto> {
  return request<WorkerDto>(`/workers/${encodeURIComponent(payload.worker_id)}/status`, {
    method: 'PATCH',
    body: JSON.stringify({ status: payload.status }),
  });
}

export function getAuthOptions(): Promise<AuthOptionsDto> {
  return request<AuthOptionsDto>('/auth/options');
}

export function devLogin(payload: { nickname: string; role: UserRole }): Promise<SessionDto> {
  return request<SessionDto>('/auth/dev-login', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function me(): Promise<SessionDto> {
  return request<SessionDto>('/me');
}

export function logout(): Promise<{ status: string }> {
  return request<{ status: string }>('/auth/logout', {
    method: 'POST',
  });
}

export function getGame(gameId: string): Promise<GameDto> {
  return request<GameDto>(`/games/${encodeURIComponent(gameId)}`);
}

export function patchGame(payload: {
  game_id: string;
  title?: string | null;
  description?: string | null;
  difficulty?: string | null;
  learning_section?: string | null;
  topics?: string[] | null;
}): Promise<GameDto> {
  const body: Record<string, unknown> = {};
  if (payload.title !== undefined) body.title = payload.title;
  if (payload.description !== undefined) body.description = payload.description;
  if (payload.difficulty !== undefined) body.difficulty = payload.difficulty;
  if (payload.learning_section !== undefined) body.learning_section = payload.learning_section;
  if (payload.topics !== undefined) body.topics = payload.topics;
  return request<GameDto>(`/games/${encodeURIComponent(payload.game_id)}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  });
}

export function listGameVersions(gameId: string): Promise<GameVersionDto[]> {
  return request<GameVersionDto[]>(`/games/${encodeURIComponent(gameId)}/versions`);
}

export function getGameVersion(gameId: string, versionId: string): Promise<GameVersionDto> {
  return request<GameVersionDto>(`/games/${encodeURIComponent(gameId)}/versions/${encodeURIComponent(versionId)}`);
}

export function getGameTopics(gameId: string): Promise<GameTopicsDto> {
  return request<GameTopicsDto>(`/games/${encodeURIComponent(gameId)}/topics`);
}

export function getGameTemplates(gameId: string): Promise<GameTemplatesDto> {
  return request<GameTemplatesDto>(`/games/${encodeURIComponent(gameId)}/templates`);
}

export function getPublicGameDocs(slug: string): Promise<PublicGameDocumentationDto> {
  return request<PublicGameDocumentationDto>(`/public/games/${encodeURIComponent(slug)}/docs`, {
    credentials: 'omit',
  });
}

export function getGameDocs(gameId: string): Promise<GameDocumentationDto> {
  return request<GameDocumentationDto>(`/games/${encodeURIComponent(gameId)}/docs`);
}

export async function getRendererPreview(gameSlug: string): Promise<RendererPreviewDto | null> {
  const url = rendererAsset(gameSlug, 'preview');
  return url ? request<RendererPreviewDto>(url) : null;
}

export function updateGameCatalogMetadata(payload: {
  game_id: string;
  description: string | null;
  difficulty: string | null;
  learning_section: string | null;
  topics: string[];
}): Promise<GameDto> {
  return request<GameDto>(`/games/${encodeURIComponent(payload.game_id)}/catalog-metadata`, {
    method: 'PATCH',
    body: JSON.stringify({
      description: payload.description,
      difficulty: payload.difficulty,
      learning_section: payload.learning_section,
      topics: payload.topics,
    }),
  });
}

export function createTeam(payload: {
  game_id: string;
  name: string;
  captain_user_id: string;
}): Promise<TeamDto> {
  return request<TeamDto>('/teams', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function listTeamsByGame(gameId: string): Promise<TeamDto[]> {
  return request<TeamDto[]>(`/teams?game_id=${encodeURIComponent(gameId)}`);
}

export function getWorkspace(teamId: string): Promise<TeamWorkspaceDto> {
  return request<TeamWorkspaceDto>(`/teams/${encodeURIComponent(teamId)}/workspace`);
}

export function updateSlotCode(payload: {
  team_id: string;
  slot_key: string;
  actor_user_id: string;
  code: string;
  expected_revision?: number;
}): Promise<TeamDto> {
  return request<TeamDto>(`/teams/${encodeURIComponent(payload.team_id)}/slots/${encodeURIComponent(payload.slot_key)}`, {
    method: 'PUT',
    body: JSON.stringify({
      actor_user_id: payload.actor_user_id,
      code: payload.code,
      expected_revision: payload.expected_revision,
    }),
  });
}

export function updateSlotCodeKeepalive(payload: {
  team_id: string;
  slot_key: string;
  actor_user_id: string;
  code: string;
  expected_revision?: number;
}): boolean {
  try {
    void request<TeamDto>(
      `/teams/${encodeURIComponent(payload.team_id)}/slots/${encodeURIComponent(payload.slot_key)}`,
      {
        method: 'PUT',
        body: JSON.stringify({
          actor_user_id: payload.actor_user_id,
          code: payload.code,
          expected_revision: payload.expected_revision,
        }),
        keepalive: true,
      },
    ).catch(() => {
      // The page may already be unloading; the local draft remains as fallback.
    });
    return true;
  } catch {
    return false;
  }
}

export function createRun(payload: {
  team_id: string;
  game_id: string;
  requested_by: string;
  run_kind: 'single_task' | 'training_match' | 'competition_match';
  lobby_id?: string | null;
}): Promise<RunDto> {
  return request<RunDto>('/runs', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function startSingleTaskRun(payload: {
  game_id: string;
  team_id: string;
  requested_by: string;
  repeat_run_id?: string;
  debug?: boolean;
}): Promise<RunDto> {
  return request<RunDto>(`/single-tasks/${encodeURIComponent(payload.game_id)}/run`, {
    method: 'POST',
    body: JSON.stringify({
      team_id: payload.team_id,
      requested_by: payload.requested_by,
      repeat_run_id: payload.repeat_run_id,
      debug: payload.debug,
    }),
  });
}

export function stopSingleTaskRun(payload: {
  game_id: string;
  run_id: string;
}): Promise<RunDto> {
  return request<RunDto>(`/single-tasks/${encodeURIComponent(payload.game_id)}/stop`, {
    method: 'POST',
    body: JSON.stringify({ run_id: payload.run_id }),
  });
}

export function listSingleTaskAttempts(payload: {
  game_id: string;
  requested_by?: string;
  status?: 'created' | 'queued' | 'running' | 'finished' | 'failed' | 'timeout' | 'canceled';
  limit?: number;
  offset?: number;
}): Promise<RunDto[]> {
  const query = new URLSearchParams();
  if (payload.requested_by) query.set('requested_by', payload.requested_by);
  if (payload.status) query.set('status', payload.status);
  if (typeof payload.limit === 'number') query.set('limit', String(payload.limit));
  if (typeof payload.offset === 'number') query.set('offset', String(payload.offset));
  const suffix = query.toString() ? `?${query.toString()}` : '';
  return request<RunDto[]>(`/single-tasks/${encodeURIComponent(payload.game_id)}/attempts${suffix}`);
}

export function getSingleTaskAttempt(attemptId: string): Promise<RunDto> {
  return request<RunDto>(`/single-task-attempts/${encodeURIComponent(attemptId)}`);
}

export function getSingleTaskAttemptLogs(attemptId: string): Promise<SingleTaskAttemptLogsDto> {
  return request<SingleTaskAttemptLogsDto>(`/single-task-attempts/${encodeURIComponent(attemptId)}/logs`);
}

export function queueRun(runId: string): Promise<RunDto> {
  return request<RunDto>(`/runs/${encodeURIComponent(runId)}/queue`, {
    method: 'POST',
  });
}

export function getRun(runId: string, options: { compactPayload?: boolean } = {}): Promise<RunDto> {
  const query = new URLSearchParams();
  if (options.compactPayload) query.set('compact_payload', 'true');
  const suffix = query.toString() ? `?${query.toString()}` : '';
  return request<RunDto>(`/runs/${encodeURIComponent(runId)}${suffix}`);
}

export function getRunWatchContext(runId: string): Promise<RunWatchContextDto> {
  return request<RunWatchContextDto>(`/runs/${encodeURIComponent(runId)}/watch-context`);
}

export function getRunReplay(runId: string): Promise<ReplayDto> {
  catalogCache.clear();
  return request<ReplayDto>(`/replays/runs/${encodeURIComponent(runId)}`);
}

export function listReplays(filters: {
  game_id?: string;
  run_kind?: 'single_task' | 'training_match' | 'competition_match';
  limit?: number;
} = {}): Promise<ReplayDto[]> {
  const query = new URLSearchParams();
  if (filters.game_id) query.set('game_id', filters.game_id);
  if (filters.run_kind) query.set('run_kind', filters.run_kind);
  if (typeof filters.limit === 'number') query.set('limit', String(filters.limit));
  const suffix = query.toString() ? `?${query.toString()}` : '';
  return request<ReplayDto[]>(`/replays${suffix}`);
}

export function listRuns(filters: {
  team_id?: string;
  game_id?: string;
  lobby_id?: string;
  run_kind?: 'single_task' | 'training_match' | 'competition_match';
  status?: 'created' | 'queued' | 'running' | 'finished' | 'failed' | 'timeout' | 'canceled';
} = {}): Promise<RunDto[]> {
  const query = new URLSearchParams();
  if (filters.team_id) query.set('team_id', filters.team_id);
  if (filters.game_id) query.set('game_id', filters.game_id);
  if (filters.lobby_id) query.set('lobby_id', filters.lobby_id);
  if (filters.run_kind) query.set('run_kind', filters.run_kind);
  if (filters.status) query.set('status', filters.status);
  const suffix = query.toString() ? `?${query.toString()}` : '';
  return request<RunDto[]>(`/runs${suffix}`);
}

export function cancelRun(runId: string): Promise<RunDto> {
  return request<RunDto>(`/runs/${encodeURIComponent(runId)}/cancel`, {
    method: 'POST',
  });
}

export function listLobbies(): Promise<LobbyDto[]> {
  return request<LobbyDto[]>('/lobbies');
}

export function getLobby(lobbyId: string): Promise<LobbyDto> {
  return request<LobbyDto>(`/lobbies/${encodeURIComponent(lobbyId)}`);
}

export function joinLobbyAsUser(payload: {
  lobby_id: string;
  access_code?: string | null;
}): Promise<LobbyDto> {
  return request<LobbyDto>(`/lobbies/${encodeURIComponent(payload.lobby_id)}/join`, {
    method: 'POST',
    body: JSON.stringify({ access_code: payload.access_code ?? null }),
  });
}

export function playLobby(payload: {
  lobby_id: string;
  access_code?: string | null;
}): Promise<LobbyDto> {
  return request<LobbyDto>(`/lobbies/${encodeURIComponent(payload.lobby_id)}/play`, {
    method: 'POST',
    body: JSON.stringify({ access_code: payload.access_code ?? null }),
  });
}

export type BotDifficulty = 'easy' | 'medium' | 'hard';
export type DuelOpponent = { opponent_team_id: string } | { bot_difficulty: BotDifficulty };

export function createLobbyDuel(
  lobbyId: string, opponent: DuelOpponent, practice = false, practiceCharacter?: string, practiceSlot?: string,
): Promise<{ run_id: string; run_ids: string[] }> {
  return request(`/lobbies/${encodeURIComponent(lobbyId)}/duels`, {
    method: 'POST', body: JSON.stringify({ ...opponent, practice, practice_character: practiceCharacter, practice_slot: practiceSlot }),
  });
}

export function stopLobby(lobbyId: string): Promise<LobbyDto> {
  return request<LobbyDto>(`/lobbies/${encodeURIComponent(lobbyId)}/stop`, {
    method: 'POST',
  });
}

export function getLobbyCurrentRun(lobbyId: string): Promise<LobbyCurrentRunDto> {
  return request<LobbyCurrentRunDto>(`/lobbies/${encodeURIComponent(lobbyId)}/current-run`);
}

export function createLobby(payload: {
  fair_mode?: boolean;
  guard_room_id?: string | null;
  game_id: string;
  title: string;
  kind: LobbyKind;
  access: LobbyAccess;
  access_code?: string | null;
  max_teams: number;
}): Promise<LobbyDto> {
  return request<LobbyDto>('/lobbies', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export interface GuardPresenceDto {
  participants: Array<{ user_id: string; state: string; checked_at: string | null }>;
  events: Array<{ id: string; user_id: string; kind: string; occurred_at: string; acknowledged: boolean }>;
}

export function listGuardRooms(): Promise<{ items: Array<{ id: string; name: string }> }> {
  return request('/lobbies/guard/rooms');
}

export function configureLobbyGuard(lobbyId: string, fair_mode: boolean, guard_room_id: string | null): Promise<LobbyDto> {
  return request(`/lobbies/${encodeURIComponent(lobbyId)}/guard/settings`, {
    method: 'PUT', body: JSON.stringify({ fair_mode, guard_room_id }),
  });
}

export function getLobbyGuardPresence(lobbyId: string): Promise<GuardPresenceDto> {
  return request(`/lobbies/${encodeURIComponent(lobbyId)}/guard/presence`);
}

export function acknowledgeGuardEvent(lobbyId: string, eventId: string): Promise<void> {
  return request(`/lobbies/${encodeURIComponent(lobbyId)}/guard/events/${encodeURIComponent(eventId)}/acknowledge`, { method: 'POST' });
}

export function updateLobby(payload: {
  tutor_mode?: TutorMode;
  tutor_model?: TutorModel;
  lobby_id: string;
  title?: string | null;
  access?: LobbyAccess | null;
  access_code?: string | null;
  max_teams?: number | null;
}): Promise<LobbyDto> {
  const { lobby_id, ...body } = payload;
  return request<LobbyDto>(`/lobbies/${encodeURIComponent(lobby_id)}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  });
}

export function deleteLobby(lobbyId: string): Promise<void> {
  return request<void>(`/lobbies/${encodeURIComponent(lobbyId)}`, {
    method: 'DELETE',
  });
}

export function joinLobby(payload: {
  lobby_id: string;
  team_id: string;
  access_code?: string | null;
}): Promise<LobbyDto> {
  return request<LobbyDto>(`/lobbies/${encodeURIComponent(payload.lobby_id)}/teams/${encodeURIComponent(payload.team_id)}/join`, {
    method: 'POST',
    body: JSON.stringify({
      access_code: payload.access_code ?? null,
    }),
  });
}

export function leaveLobby(payload: {
  lobby_id: string;
  team_id: string;
}): Promise<LobbyDto> {
  return request<LobbyDto>(`/lobbies/${encodeURIComponent(payload.lobby_id)}/teams/${encodeURIComponent(payload.team_id)}/leave`, {
    method: 'POST',
  });
}

export function addLobbyDemoBot(lobbyId: string): Promise<LobbyDto> {
  return request<LobbyDto>(`/lobbies/${encodeURIComponent(lobbyId)}/admin-bots`, {
    method: 'POST',
  });
}

export function setLobbyReady(payload: {
  lobby_id: string;
  team_id: string;
  ready: boolean;
}): Promise<LobbyDto> {
  return request<LobbyDto>(`/lobbies/${encodeURIComponent(payload.lobby_id)}/teams/${encodeURIComponent(payload.team_id)}/ready`, {
    method: 'POST',
    body: JSON.stringify({ ready: payload.ready }),
  });
}

export function setLobbyStatus(payload: {
  lobby_id: string;
  status: Extract<LobbyStatus, 'open' | 'paused' | 'stopped' | 'closed'>;
}): Promise<LobbyDto> {
  return request<LobbyDto>(`/lobbies/${encodeURIComponent(payload.lobby_id)}/status`, {
    method: 'POST',
    body: JSON.stringify({ status: payload.status }),
  });
}

export function runLobbyMatchmakingTick(payload: {
  lobby_id: string;
  requested_by: string;
}): Promise<LobbyDto> {
  return request<LobbyDto>(`/lobbies/${encodeURIComponent(payload.lobby_id)}/matchmaking/tick`, {
    method: 'POST',
    body: JSON.stringify({ requested_by: payload.requested_by }),
  });
}

export function listEligibleCompetitionTeams(lobbyId: string): Promise<string[]> {
  return request<string[]>(`/lobbies/${encodeURIComponent(lobbyId)}/competitions/eligible-teams`);
}

export function startLobbyCompetition(payload: {
  closed_lineups?: boolean;
  presentation_mode?: CompetitionPresentationMode;
  participant_selection?: 'queue' | 'selected' | 'all';
  team_ids?: string[];
  lobby_id: string;
  title: string;
  format?: CompetitionFormat;
  tie_break_policy?: TieBreakPolicy;
  code_policy?: CompetitionCodePolicy;
  advancement_top_k?: number;
  match_size?: number;
}): Promise<LobbyCompetitionDto> {
  return request<LobbyCompetitionDto>(`/lobbies/${encodeURIComponent(payload.lobby_id)}/competitions/start`, {
    method: 'POST',
    body: JSON.stringify({
      title: payload.title,
      presentation_mode: payload.presentation_mode ?? 'instant',
      closed_lineups: payload.closed_lineups,
      participant_selection: payload.participant_selection ?? 'queue',
      team_ids: payload.team_ids ?? [],
      format: payload.format ?? 'single_elimination',
      tie_break_policy: payload.tie_break_policy ?? 'manual',
      code_policy: payload.code_policy ?? 'locked_on_start',
      advancement_top_k: payload.advancement_top_k ?? 1,
      match_size: payload.match_size ?? 2,
    }),
  });
}

export function finishLobbyCompetition(payload: {
  lobby_id: string;
  competition_id: string;
}): Promise<LobbyCompetitionDto> {
  return request<LobbyCompetitionDto>(
    `/lobbies/${encodeURIComponent(payload.lobby_id)}/competitions/${encodeURIComponent(payload.competition_id)}/finish`,
    { method: 'POST' }
  );
}

export function listLobbyCompetitionArchive(lobbyId: string): Promise<LobbyCompetitionArchiveDto> {
  return request<LobbyCompetitionArchiveDto>(`/lobbies/${encodeURIComponent(lobbyId)}/competitions/archive`);
}

export function listCompetitions(filters: { lobby_id?: string } = {}): Promise<CompetitionDto[]> {
  const query = new URLSearchParams();
  if (filters.lobby_id) query.set('lobby_id', filters.lobby_id);
  const suffix = query.toString() ? `?${query.toString()}` : '';
  return request<CompetitionDto[]>(`/competitions${suffix}`);
}

export function myLineup(id: string): Promise<PersonalLineup | null> {
  return request(`/competitions/${encodeURIComponent(id)}/lineup`, { cache: 'no-store' });
}

export function chooseProgram(id: string, matchId: string, character: string, confirm: boolean, slot?: string): Promise<PersonalLineup> {
  return request(`/competitions/${encodeURIComponent(id)}/lineup`, {
    method: 'POST', body: JSON.stringify({ match_id: matchId, character, confirm, slot }),
  });
}

export function getCompetitionShow(competitionId: string): Promise<ShowUpdate> {
  return request<ShowUpdate>(`/competitions/${encodeURIComponent(competitionId)}/show`);
}

export function controlCompetitionShow(
  competitionId: string, show: HostedShow, action: ShowAction, speed?: number,
): Promise<CompetitionDto> {
  return request<CompetitionDto>(`/competitions/${encodeURIComponent(competitionId)}/show`, {
    method: 'POST',
    body: JSON.stringify({ action, speed, round_index: show.round_index, revision: show.revision }),
  });
}

export function getCompetition(competitionId: string): Promise<CompetitionDto> {
  return request<CompetitionDto>(`/competitions/${encodeURIComponent(competitionId)}`);
}

export function patchCompetition(payload: {
  presentation_mode?: CompetitionPresentationMode;
  competition_id: string;
  title?: string | null;
  tie_break_policy?: TieBreakPolicy | null;
  code_policy?: CompetitionCodePolicy | null;
  advancement_top_k?: number | null;
  match_size?: number | null;
}): Promise<CompetitionDto> {
  const body: Record<string, unknown> = {};
  if (payload.title !== undefined) body.title = payload.title;
  if (payload.presentation_mode !== undefined) body.presentation_mode = payload.presentation_mode;
  if (payload.tie_break_policy !== undefined) body.tie_break_policy = payload.tie_break_policy;
  if (payload.code_policy !== undefined) body.code_policy = payload.code_policy;
  if (payload.advancement_top_k !== undefined) body.advancement_top_k = payload.advancement_top_k;
  if (payload.match_size !== undefined) body.match_size = payload.match_size;
  return request<CompetitionDto>(`/competitions/${encodeURIComponent(payload.competition_id)}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  });
}

export function registerCompetitionTeam(payload: {
  competition_id: string;
  team_id: string;
}): Promise<CompetitionDto> {
  return request<CompetitionDto>(`/competitions/${encodeURIComponent(payload.competition_id)}/register`, {
    method: 'POST',
    body: JSON.stringify({ team_id: payload.team_id }),
  });
}

export function unregisterCompetitionTeam(payload: {
  competition_id: string;
  team_id: string;
}): Promise<CompetitionDto> {
  return request<CompetitionDto>(`/competitions/${encodeURIComponent(payload.competition_id)}/unregister`, {
    method: 'POST',
    body: JSON.stringify({ team_id: payload.team_id }),
  });
}

export function startCompetition(payload: {
  competition_id: string;
  requested_by: string;
}): Promise<CompetitionDto> {
  return request<CompetitionDto>(`/competitions/${encodeURIComponent(payload.competition_id)}/start`, {
    method: 'POST',
    body: JSON.stringify({ requested_by: payload.requested_by }),
  });
}

export function advanceCompetition(payload: {
  competition_id: string;
  requested_by: string;
}): Promise<CompetitionDto> {
  return request<CompetitionDto>(`/competitions/${encodeURIComponent(payload.competition_id)}/advance`, {
    method: 'POST',
    body: JSON.stringify({ requested_by: payload.requested_by }),
  });
}

export function resolveCompetitionMatchTie(payload: {
  competition_id: string;
  round_index: number;
  match_id: string;
  advanced_team_ids: string[];
}): Promise<CompetitionDto> {
  return request<CompetitionDto>(`/competitions/${encodeURIComponent(payload.competition_id)}/matches/resolve`, {
    method: 'POST',
    body: JSON.stringify({
      round_index: payload.round_index,
      match_id: payload.match_id,
      advanced_team_ids: payload.advanced_team_ids,
    }),
  });
}

export function setCompetitionEntrantNotReady(payload: {
  competition_id: string;
  team_id: string;
  reason?: string;
}): Promise<CompetitionDto> {
  return request<CompetitionDto>(`/competitions/${encodeURIComponent(payload.competition_id)}/moderation/not-ready`, {
    method: 'POST',
    body: JSON.stringify({
      team_id: payload.team_id,
      reason: payload.reason ?? null,
    }),
  });
}

export function setCompetitionEntrantBan(payload: {
  competition_id: string;
  team_id: string;
  banned: boolean;
  reason?: string;
}): Promise<CompetitionDto> {
  return request<CompetitionDto>(`/competitions/${encodeURIComponent(payload.competition_id)}/moderation/ban`, {
    method: 'POST',
    body: JSON.stringify({
      team_id: payload.team_id,
      banned: payload.banned,
      reason: payload.reason ?? null,
    }),
  });
}

export function pauseCompetition(competitionId: string): Promise<CompetitionDto> {
  return request<CompetitionDto>(`/competitions/${encodeURIComponent(competitionId)}/pause`, {
    method: 'POST',
  });
}

export function finishCompetition(competitionId: string): Promise<CompetitionDto> {
  return request<CompetitionDto>(`/competitions/${encodeURIComponent(competitionId)}/finish`, {
    method: 'POST',
  });
}

export function listCompetitionRuns(competitionId: string): Promise<CompetitionRunItemDto[]> {
  return request<CompetitionRunItemDto[]>(`/competitions/${encodeURIComponent(competitionId)}/runs`);
}

export function getCompetitionBracket(competitionId: string): Promise<CompetitionRoundDto[]> {
  return request<CompetitionRoundDto[]>(`/competitions/${encodeURIComponent(competitionId)}/bracket`);
}

export function getCompetitionRounds(competitionId: string): Promise<CompetitionRoundDto[]> {
  return request<CompetitionRoundDto[]>(`/competitions/${encodeURIComponent(competitionId)}/rounds`);
}

export function getCompetitionMatches(competitionId: string): Promise<CompetitionMatchDto[]> {
  return request<CompetitionMatchDto[]>(`/competitions/${encodeURIComponent(competitionId)}/matches`);
}

export function checkCompetitionAntiplagiarism(payload: {
  competition_id: string;
  similarity_threshold?: number;
  min_token_count?: number;
}): Promise<AntiplagiarismWarningDto[]> {
  const query = new URLSearchParams();
  if (typeof payload.similarity_threshold === 'number') {
    query.set('similarity_threshold', String(payload.similarity_threshold));
  }
  if (typeof payload.min_token_count === 'number') {
    query.set('min_token_count', String(payload.min_token_count));
  }
  const suffix = query.toString() ? `?${query.toString()}` : '';
  return request<AntiplagiarismWarningDto[]>(
    `/competitions/${encodeURIComponent(payload.competition_id)}/antiplagiarism/warnings${suffix}`
  );
}

export function getRunCode(runId: string): Promise<{ run_id: string; codes_by_slot: Record<string, string>; revisions_by_slot: Record<string, number>; captured_at: string }> {
  return request(`/runs/${encodeURIComponent(runId)}/code`);
}

export function heartbeatLobby(lobbyId: string): Promise<void> {
  return request<void>(`/lobbies/${encodeURIComponent(lobbyId)}/presence`, { method: 'POST' });
}

export function retryCompetitionMatch(competitionId: string, matchId: string): Promise<CompetitionDto> {
  return request<CompetitionDto>(`/competitions/${encodeURIComponent(competitionId)}/matches/${encodeURIComponent(matchId)}/retry`, { method: 'POST' });
}

export interface WorkerInstallationDto {
  worker: WorkerDto;
  expires_at: string;
  command: string;
}
export function addExternalWorker(payload: { name: string; slots: number; labels: Record<string, string> }): Promise<WorkerInstallationDto> {
  return request('/workers/external', { method: 'POST', body: JSON.stringify(payload) });
}
export function reconnectExternalWorker(workerId: string): Promise<WorkerInstallationDto> {
  return request(`/workers/${encodeURIComponent(workerId)}/connection`, { method: 'POST' });
}
export function revokeExternalWorker(workerId: string): Promise<WorkerDto> {
  return request(`/workers/${encodeURIComponent(workerId)}/revoke`, { method: 'POST' });
}
