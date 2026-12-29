<template>
  <section id="arena-show" ref="screen" lang="ru" aria-label="Показ турнира">
    <div class="show-window" :class="{ 'is-playing': playing }">
      <StageBackdrop v-if="!playing" :celebrate="phase === 'podium'" />
      <header class="show-mast">
        <RouterLink class="show-brand" :to="tournament" title="К турниру" aria-label="К турниру">
          <AppIcon name="back" /><ArenaBot /><span>Арена</span>
        </RouterLink>
        <span class="show-title">{{ playing ? game?.title : 'Показ турнира' }}</span>
        <span v-if="view && playing" class="show-title match-label">{{ view.title }}</span>
        <span v-if="playing && show?.paused_at" class="show-paused" role="status">Пауза</span>
        <div
          v-if="view"
          class="show-path"
          role="img"
          :aria-label="'Показано матчей ' + view.played + ' из ' + view.games.length"
        >
          <template v-if="view.games.length <= 10">
            <i
              v-for="match in view.games"
              :key="match.match_id"
              :class="{
                done: match.status === 'finished',
                now: match.match_id === show?.match_id && match.status !== 'finished' && phase !== 'intro',
              }"
            ></i>
          </template>
          <b v-else>{{ view.played }} / {{ view.games.length }}</b>
        </div>
        <MatchSound v-if="supportsGameSound(game?.slug)" ref="sound" :blizzard="blizzard" class="show-full" />
        <button
          v-if="fullscreenAvailable"
          type="button"
          class="show-full"
          :aria-label="fullscreenLabel"
          :title="fullscreenLabel"
          @click="toggleFullscreen"
        >
          <AppIcon :name="fullscreen ? 'restore' : 'expand'" />
        </button>
      </header>

      <div v-if="error || reconnecting" class="show-alert" role="alert">
        {{ reconnecting ? 'Восстанавливаем соединение…' : error }}
        <button v-if="!view && error" type="button" @click="connect">Повторить</button>
        <button v-else-if="error" aria-label="Закрыть сообщение" @click="error = ''">
          <AppIcon name="close" />
        </button>
      </div>
      <div v-if="view && show && game" class="show-main" ref="main">
        <ProjectedMatch
          v-if="phase === 'countdown' || playing"
          :key="view.match.match_id"
          :view="view"
          :game="game"
          :index="index"
          :frame="frame"
          @sound="sound?.play($event)"
        />
        <div v-if="!playing" :key="choosing ? 'lineup' : phase" class="show-scene" :class="{ dense: dense }">
          <template v-if="phase === 'intro'">
            <div class="show-kicker">{{ game.title }}</div>
            <h1>{{ view.competition.title }}</h1>
            <p class="show-sub">{{ view.intro }}</p>
            <div class="show-strip" :style="{ '--columns': Math.min(5, view.entrants.length) }">
              <div
                v-for="(id, i) in view.entrants"
                :key="id"
                class="show-crest"
                :style="{ '--team': view.color(id), '--i': Math.min(i, 8) }"
              >
                <TeamBadge :symbol="view.crest(id)" :index="view.badge(id)" />
                <strong>{{ view.name(id) }}</strong>
                <div v-if="view.members(id).length" class="show-people">
                  <span v-for="(member, j) in view.members(id)" :key="j">{{ member }}</span>
                </div>
              </div>
            </div>
          </template>
          <LineupDesk v-else-if="phase === 'lineup' || phase === 'selection'" :competition="view.competition" :public-only="staff">
            <div class="show-kicker">{{ choosing ? view.title : view.lineupMeta }}</div>
            <h1 v-if="choosing" class="selection-title">
              Закрытый выбор
              <span role="timer" :class="{ urgent: timeLeft <= 5 }">{{ show.paused_at ? 'Пауза' : timeLeft + ' с' }}</span>
            </h1>
            <h1 v-else>{{ view.title }}{{ revealed ? ' · Составы открыты' : '' }}</h1>
            <div class="show-pairs" :class="{ 'selecting-pairs': choosing || revealed, 'show-trio': view.match.team_ids.length === 3 && !choosing && !revealed }">
              <div
                v-for="(id, i) in view.match.team_ids"
                :key="id"
                class="show-flag"
                :style="{ '--seat': view.color(id), '--i': Math.min(i, 7) }"
              >
                <TeamBadge :symbol="view.crest(id)" :index="view.badge(id)" />
                <div>
                  <div v-if="view.series && view.played" class="show-seat">
                    <i></i>{{ view.standing(id) }}
                  </div>
                  <strong>{{ view.name(id) }}
                    <span v-if="leader === id" class="first-ready"><AppIcon name="bolt" />Инициатива</span>
                  </strong>
                  <div v-if="choosing && rules" class="selection-progress">
                    <div aria-hidden="true">
                      <i v-for="(_, j) of rules.slots" :key="j" :class="{ filled: j < ready(id) }"></i>
                    </div>
                    <b>{{ ready(id) }} / {{ rules.slots.length }}</b>
                  </div>
                  <div v-else-if="revealed && rules" class="revealed-squad">
                    <span v-for="(slot, j) of rules.slots" :key="slot">
                      {{ view.members(id)[j] || 'Бот' }}
                      <b>{{ rules.titles[revealed[id][slot]] }}</b>
                    </span>
                  </div>
                  <div v-else-if="view.members(id).length" class="show-people">
                    <span v-for="(member, j) in view.members(id)" :key="j">{{ member }}</span>
                  </div>
                </div>
              </div>
            </div>
            <div v-if="rules" class="selection-info" role="status">
              <template v-if="revealed && !leader">В этом матче никто не получил инициативу.</template>
              <template v-else>
                <b>{{ leader ? 'Инициатива у команды «' + view.name(leader) + '».' : 'Инициативу получит первая готовая команда.' }}</b>
                {{ rules.initiative }}
              </template>
            </div>
            <div class="show-bleacher" v-if="view.idle.length">
              <TeamBadge v-if="view.idle.length === 1" :symbol="view.crest(view.idle[0])" :index="view.badge(view.idle[0])" />
              <span
                >{{ view.idleLabel }} · <b>{{ view.idle.map(view.name).join(', ') }}</b></span
              >
            </div>
            <p v-if="view.competition.pending_reason" class="show-sub">
              {{ view.competition.pending_reason }}
            </p>
          </LineupDesk>
          <div v-else-if="phase === 'countdown'" class="show-timer">
            <div class="show-kicker">{{ view.title }}</div>
            <b :key="seconds">{{ seconds }}</b>
            <div v-if="show.paused_at" class="show-sub">Пауза</div>
          </div>
          <template v-else-if="phase === 'between_rounds'">
            <div class="show-kicker">Раунд {{ view.round.round_index }} завершён</div>
            <h1>Перерыв перед следующим раундом</h1>
            <p class="show-sub">Участники могут обновить свои программы.</p>
            <div class="show-note">
              Дальше проходят ·
              {{
                view.elimination
                  .filter((row) => row.advanced)
                  .map((row) => view?.name(row.id))
                  .join(', ')
              }}
            </div>
          </template>
          <template v-else-if="phase === 'issue'">
            <div class="show-kicker">{{ view.title }}</div>
            <h1>{{ failed ? 'Нужен повтор матча' : 'Кто проходит дальше?' }}</h1>
            <p class="show-sub">
              {{
                failed
                  ? 'Сбой при расчёте матча. Результат не засчитан.'
                  : staff
                    ? tieLimit === 1 ? 'Ничья. Выберите одного участника.' : 'Ничья. Выбрано ' + selected.length + ' из ' + tieLimit
                    : 'Ничья. Ждём решения ведущего.'
              }}
            </p>
            <div class="show-pairs">
              <label
                v-for="id in view.match.team_ids"
                :key="id"
                class="show-flag"
                :style="{ '--seat': view.color(id), '--i': 0 }"
              >
                <template v-if="staff && !failed">
                  <input v-if="tieLimit === 1" type="radio" name="winner" v-model="chosenWinner" :value="id" />
                  <input v-else type="checkbox" v-model="selected" :value="id"
                    :disabled="selected.length >= tieLimit && !selected.includes(id)" />
                </template>
                <TeamBadge :symbol="view.crest(id)" :index="view.badge(id)" />
                <strong>{{ view.name(id) }}</strong>
                <b v-if="!failed" class="show-score">{{ numberLabel(view.match.scores_by_team[id]) }}</b>
              </label>
            </div>
          </template>
          <ShowResults v-else :view="view" />
        </div>
      </div>
      <div v-else class="show-main">
        <p class="show-scene">{{ error ? 'Показ недоступен' : 'Загружаем турнир…' }}</p>
      </div>

      <footer v-if="view && show" class="show-tools" aria-label="Управление показом">
        <template v-if="staff && live">
          <template v-if="phase === 'intro'">
            <button class="show-cta" :disabled="busy" @click="act('begin')" aria-describedby="next-scene">
              <AppIcon name="viewer" />Начать показ
            </button>
            <span class="show-wait" id="next-scene">Дальше — представление {{ view.series ? 'команд' : 'участников' }}</span>
          </template>
          <template v-else-if="phase === 'lineup'">
            <button v-if="view.played" :disabled="busy" @click="act('table')">
              <AppIcon name="tasks" />Таблица
            </button>
            <button v-if="rules && !revealed" class="show-cta" :disabled="busy" @click="act('open_selection')">
              <AppIcon name="lock" />Открыть выбор · {{ rules.duration_ms / 1000 }} с
            </button>
            <button v-else class="show-cta" :disabled="busy || !show.frame_count" @click="act('start')">
              <AppIcon name="play" />{{ show.frame_count ? 'Начать матч ' + view.ordinal : 'Идёт расчёт…' }}
            </button>
          </template>
          <button v-else-if="phase === 'review'" class="show-cta" :disabled="busy" @click="act('back')">
            К участникам<AppIcon name="next" />
          </button>
          <button
            v-else-if="phase === 'between_rounds'"
            class="show-cta"
            :disabled="busy"
            @click="act('next')"
          >
            Подготовить раунд {{ view.round.round_index + 1 }}<AppIcon name="next" />
          </button>
          <template v-else-if="phase === 'issue'">
            <button v-if="failed" class="show-cta" :disabled="busy" @click="act('retry')">
              <AppIcon name="refresh" />Повторить матч
            </button>
            <button
              v-else
              class="show-cta"
              :disabled="busy || selected.length !== tieLimit"
              @click="act('resolve', undefined, selected)"
            >
              Подтвердить выбор
            </button>
          </template>
          <button v-else-if="phase === 'podium'" class="show-cta" :disabled="busy" @click="act('table')">
            <AppIcon name="tasks" />Итоговая таблица
          </button>
          <button v-else-if="phase === 'final'" :disabled="busy" @click="act('podium')">
            <AppIcon name="trophy" />Пьедестал
          </button>
          <button
            v-else-if="show.duration_ms"
            :disabled="busy"
            @click="act(show.paused_at ? 'resume' : 'pause')"
          >
            <AppIcon :name="show.paused_at ? 'play' : 'pause'" />{{ show.paused_at ? 'Продолжить' : 'Пауза' }}
          </button>
        </template>
        <span v-else-if="live" class="show-wait" role="status">{{ waiting }}</span>
        <span v-if="show.duration_ms" class="show-clock" aria-hidden="true"
          ><i :style="{ transform: 'scaleX(' + fraction + ')' }"></i
        ></span>
        <span v-if="playing && show.duration_ms" class="show-remaining" role="timer">
          <span>Осталось </span>{{ remainingTime(show.duration_ms, elapsed) }}
        </span>
        <template v-if="staff && live">
          <button v-if="phase === 'result' || phase === 'standings'" :disabled="busy" @click="act('next')">
            {{ nextLabel }} <AppIcon name="next" />
          </button>
          <button
            v-if="phase === 'lineup' || phase === 'countdown' || playing"
            :disabled="busy"
            title="Изменить скорость воспроизведения"
            aria-label="Скорость воспроизведения"
            @click="act('speed', show.speed === 8 ? 1 : show.speed * 2)"
          >
            {{ show.speed }}×
          </button>
        </template>
        <RouterLink v-if="phase === 'final'" :to="tournament" class="show-return"
          >К турниру<AppIcon name="next"
        /></RouterLink>
      </footer>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import AppIcon from '../components/AppIcon.vue';
import LineupDesk from '../components/LineupDesk.vue';
import ArenaBot from '../components/ArenaBot.vue';
import MatchSound from '../components/MatchSound.vue';
import { hasWindSound, supportsGameSound } from '../lib/gameSounds';
import ProjectedMatch from '../components/show/ProjectedMatch.vue';
import StageBackdrop from '../components/show/StageBackdrop.vue';
import ShowResults from '../components/show/ShowResults.vue';
import TeamBadge from '../components/show/TeamBadge.vue';
import { numberLabel, remainingTime } from '../lib/competitionShow';
import { leadingTeams } from '../lib/competitionPresentation';
import { useCompetitionShow } from '../lib/useCompetitionShow';
import '../styles/competitionShow.css';

const id = String(useRoute().params.competitionId);
const tournament = { name: 'competition', params: { competitionId: id } };
const { view, show, game, frame, index, elapsed, busy, error, staff, reconnecting, act, connect } =
  useCompetitionShow(id);
const phase = computed(() => show.value?.phase);
const playing = computed(() => phase.value === 'playing');
const blizzard = computed(() => playing.value && !show.value?.paused_at && !reconnecting.value &&
  !error.value && hasWindSound(game.value?.slug, frame.value?.frame));
const rules = computed(() => view.value?.competition.lineup_rules);
const choosing = computed(() => phase.value === 'selection');
const timeLeft = computed(() => Math.max(0, Math.ceil(((show.value?.duration_ms ?? 0) - elapsed.value) / 1000)));
const selection = computed(() => view.value?.match.selection);
const revealed = computed(() => selection.value && !choosing.value ? selection.value.characters : null);
const leader = computed(() => selection.value?.initiative_team_id);
const ready = (id: string) => selection.value?.ready_counts[id] ?? 0;
const live = computed(() => view.value?.competition.status !== 'finished');
const failed = computed(() => view.value?.match.tie_break_reason?.startsWith('Сбой'));
const selected = ref<string[]>([]);
const tieLimit = computed(() => Math.min(view.value?.competition.advancement_top_k ?? 1, view.value?.match.team_ids.length ?? 0));
const chosenWinner = computed({
  get: () => selected.value[0],
  set: (id: string) => { selected.value = [id]; },
});
const sound = ref<InstanceType<typeof MatchSound>>();
const screen = ref<HTMLElement>();
const main = ref<HTMLElement>();
const dense = computed(() => {
  const v = view.value;
  if (!v) return false;
  if (phase.value === 'intro') return v.entrants.length > 5;
  if (phase.value === 'lineup') return v.match.team_ids.length > 4;
  return (v.series ? v.table : v.elimination).length > 6;
});
const seconds = computed(() => Math.max(1, Math.ceil((3000 - elapsed.value) / 1000)));
const fraction = computed(() => {
  const remaining = 1 - Math.min(1, elapsed.value / (show.value?.duration_ms || 1));
  return playing.value ? 1 - remaining : remaining;
});
const nextLabel = computed(() => {
  const v = view.value;
  if (v?.finished) return 'Награждение';
  if (phase.value === 'result') return v?.series ? 'Таблица' : 'Итоги раунда';
  if (v?.round.status === 'finished')
    return v.competition.code_policy === 'allowed_between_matches' ? 'Перерыв' : 'К новому раунду';
  return 'К участникам';
});
const waiting = computed(() => {
  if (show.value?.paused_at) return 'Показ на паузе';
  switch (phase.value) {
    case 'intro':
      return 'Показ начнёт ведущий, экран обновится сам';
    case 'lineup':
      if (rules.value && !revealed.value) return 'Ждём открытия выбора';
      return show.value?.frame_count ? 'Ждём начала показа матча' : 'Идёт расчёт матча';
    case 'selection':
      return 'Команды выбирают роли';
    case 'playing':
      return 'Идёт матч · ' + show.value?.speed + '×';
    case 'issue':
      return 'Ждём решения ведущего';
    case 'podium':
      return 'Награждение';
    case 'final':
      return 'Все матчи сыграны';
    default:
      return 'Показ с ведущим';
  }
});
const fullscreenAvailable = Boolean(document.fullscreenEnabled);
const fullscreen = ref(Boolean(document.fullscreenElement));
const fullscreenLabel = computed(() =>
  fullscreen.value ? 'Выйти из полноэкранного режима' : 'На весь экран',
);
function syncFullscreen() {
  fullscreen.value = Boolean(document.fullscreenElement);
}
async function toggleFullscreen() {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await screen.value?.requestFullscreen();
  } catch {
    error.value = 'Браузер не разрешил полноэкранный режим';
  }
}
watch(phase, () => {
  selected.value = phase.value === 'issue' && view.value && !failed.value
    ? leadingTeams(view.value.match, tieLimit.value) : [];
  main.value?.scrollTo(0, 0);
});
onMounted(() => document.addEventListener('fullscreenchange', syncFullscreen));
onUnmounted(() => document.removeEventListener('fullscreenchange', syncFullscreen));
</script>
