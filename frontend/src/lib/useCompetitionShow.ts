import { computed, onMounted, onUnmounted, ref, shallowRef } from 'vue';
import {
  controlCompetitionShow,
  getCompetitionShow,
  resolveCompetitionMatchTie,
  retryCompetitionMatch,
  type CompetitionDto,
  type ShowAction,
  type ShowUpdate,
  type StreamEnvelopeDto,
} from './api';
import { acceptsUpdate, elapsedMs, showView } from './competitionShow';
import { createResilientSSE } from './resilientSSE';
import { useSessionStore } from '../stores/session';

export function useCompetitionShow(id: string) {
  const session = useSessionStore();
  const staff = computed(() => session.role === 'teacher' || session.role === 'admin');
  const competition = shallowRef<CompetitionDto>();
  const show = computed(() => competition.value?.hosted_show);
  const view = computed(() =>
    competition.value && show.value ? showView(competition.value, show.value) : null,
  );
  const game = shallowRef<ShowUpdate['game']>();
  const frame = shallowRef<ShowUpdate['frame']>();
  const index = ref(-1);
  const elapsed = ref(0);
  const busy = ref(false);
  const error = ref('');
  const reconnecting = ref(false);
  let stream: ReturnType<typeof createResilientSSE> | undefined;
  let polling: ReturnType<typeof setTimeout> | undefined;
  let ticker: ReturnType<typeof setInterval> | undefined;
  let serverOffset = 0;
  let lastTime = 0;
  let closed = false;

  function tick() {
    if (show.value?.duration_ms) elapsed.value = elapsedMs(show.value, performance.now() + serverOffset);
  }

  function apply(data: ShowUpdate) {
    if (closed || !acceptsUpdate(show.value, data)) return;
    const time = Date.parse(data.server_now);
    if (!Number.isFinite(time) || time < lastTime) return;
    lastTime = time;
    serverOffset = time - performance.now();
    reconnecting.value = false;
    if (data.game) game.value = data.game;
    if (data.competition) competition.value = data.competition;
    frame.value = data.frame;
    index.value = data.index;
    tick();
    if (competition.value?.status === 'finished') stream?.close();
  }

  async function refresh() {
    apply(await getCompetitionShow(id));
  }

  async function poll() {
    if (closed) return;
    try {
      await refresh();
    } catch {
      reconnecting.value = true;
    }
    if (!closed && competition.value?.status !== 'finished') {
      polling = setTimeout(poll, show.value?.phase === 'playing' ? 150 : 800);
    }
  }

  async function connect() {
    error.value = '';
    try {
      await refresh();
    } catch (e) {
      error.value = e instanceof Error ? e.message : 'Не удалось открыть показ';
      return;
    }
    if (closed || competition.value?.status === 'finished') return;
    if (typeof EventSource === 'undefined') return void poll();
    stream = createResilientSSE({
      url: `/api/v1/competitions/${encodeURIComponent(id)}/show/stream?session_id=${encodeURIComponent(session.sessionId)}`,
      baseDelayMs: 350,
      maxRetries: 3,
      onOpen(source) {
        source.addEventListener('error', () => {
          reconnecting.value = true;
        });
        source.addEventListener('agp.update', (event: MessageEvent) => {
          try {
            const message = JSON.parse(event.data) as StreamEnvelopeDto<ShowUpdate>;
            if (message.channel === 'show' && message.payload) apply(message.payload);
          } catch {
            reconnecting.value = true;
          }
        });
      },
      onFallbackToPolling: () => void poll(),
    });
  }

  async function act(action: ShowAction | 'retry' | 'resolve', speed?: number, teams: string[] = []) {
    const current = show.value;
    if (!current || !staff.value || busy.value) return;
    busy.value = true;
    error.value = '';
    try {
      if (action === 'retry') await retryCompetitionMatch(id, current.match_id);
      else if (action === 'resolve') {
        await resolveCompetitionMatchTie({
          competition_id: id,
          round_index: current.round_index,
          match_id: current.match_id,
          advanced_team_ids: teams,
        });
      } else await controlCompetitionShow(id, current, action, speed);
    } catch (e) {
      error.value = e instanceof Error ? e.message : 'Не удалось изменить показ';
    } finally {
      try {
        await refresh();
      } catch {
        reconnecting.value = true;
      }
      busy.value = false;
    }
  }

  function visible() {
    if (!document.hidden && view.value)
      void refresh().catch(() => {
        reconnecting.value = true;
      });
  }

  onMounted(() => {
    void connect();
    ticker = setInterval(tick, 50);
    document.addEventListener('visibilitychange', visible);
  });
  onUnmounted(() => {
    closed = true;
    stream?.close();
    clearTimeout(polling);
    clearInterval(ticker);
    document.removeEventListener('visibilitychange', visible);
  });
  return { view, show, game, frame, index, elapsed, busy, error, staff, reconnecting, act, connect };
}
