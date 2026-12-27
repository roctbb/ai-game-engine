<template>
  <div class="detail">
    <div class="detail-head">
      <RouterLink :to="{ path: route.path }" class="all-teams"><AppIcon name="back" />Все команды</RouterLink>
      <button v-if="canDuel" class="btn btn-primary" :disabled="busy" @click="emit('duel')">
        Вызвать на дуэль
      </button>
      <small v-else-if="own && own !== team && !data.locked" class="text-muted">
        <template v-if="!captain">На дуэль вызывает капитан вашей команды.</template>
        <template v-else-if="!own.ready">Для дуэли опубликуйте все программы своей команды.</template>
        <template v-else>Соперник ещё не опубликовал все программы.</template>
      </small>
    </div>
    <div class="layout">
      <section class="agp-card p-3 roster">
        <header class="detail-head">
          <h2 class="h4 mb-0 d-flex gap-2 align-items-center">
            <TeamCrest :symbol="team.crest" />{{ team.name }}
          </h2>
          <span class="agp-pill" :class="team.ready ? 'agp-pill--success' : 'agp-pill--neutral'">{{ status }}</span>
        </header>
        <p v-if="team.training_only" class="small text-muted mt-2 mb-0">
          Тренировочная команда · вне зачёта. Все программы пишет {{ players[0]?.name }}.
        </p>
        <p v-else-if="team.bot" class="small text-muted mt-2 mb-0">
          Демонстрационная команда для пробных матчей и дуэлей.
        </p>
        <section v-for="(player, index) in players" :key="player.slot" class="player">
          <div class="detail-head">
            <div>
              <strong>{{
                team.bot
                  ? roleName(player.character)
                  : team.training_only
                    ? 'Персонаж ' + (index + 1)
                    : player.covered ? 'Место ' + player.seatNumber + ' · ' + player.name : player.name
              }}</strong>
              <span v-if="!team.bot"> · {{ roleName(player.character) }}</span>
              <small v-if="!team.training_only && player.uid === team.captain" class="captain">Капитан</small>
              <p v-if="!team.bot" class="small text-muted mt-1 mb-0">{{ version(player) }}</p>
              <p v-else class="small text-muted mt-1 mb-0">
                {{ data.types.find((r) => r.key === player.character)?.description }}
              </p>
            </div>
            <div class="actions">
              <button
                v-if="data.staff && player.character"
                :aria-pressed="preview === player"
                class="btn btn-sm"
                :class="preview === player ? 'btn-primary' : 'btn-outline-primary'"
                :aria-label="'Код · ' + player.name + ' · ' + roleName(player.character)"
                @click="toggleSource(player.slot)"
              >
                <AppIcon name="code" /> Код
              </button>
              <button
                v-if="player.uid === data.me"
                class="btn btn-sm btn-outline-primary"
                :disabled="busy"
                @click="emit('edit', player.slot)"
              >
                {{ player.character ? 'Открыть редактор' : 'Выбрать персонажа' }}
              </button>
              <ActionMenu
                v-if="canManage && !team.training_only && player.uid && player.uid !== team.captain"
                compact
                :label="'Действия · ' + player.name"
                :items="[
                  { id: 'transfer', label: 'Сделать капитаном', disabled: busy },
                  { id: 'remove', label: 'Исключить', danger: true, disabled: busy },
                ]"
                @select="memberAction($event, player)"
              />
            </div>
          </div>
        </section>
        <p v-if="!team.training_only && vacancies > 0" class="mt-3 mb-0 small text-muted">
          Свободных мест · {{ vacancies }}. Капитан может пригласить участников из списка
          «Без команды». <template v-if="data.captain_fills_vacancies">Пока место свободно, программу для него пишет капитан.</template>
        </p>
        <footer v-if="canManage || (own === team && !data.locked)" class="player">
          <form v-if="canManage && !team.bot && renaming" class="actions mb-2" @submit.prevent="rename">
            <input
              v-model.trim="newName"
              class="form-control form-control-sm"
              maxlength="48"
              aria-label="Новое название команды"
            />
            <button
              class="btn btn-sm btn-outline-secondary"
              :disabled="!newName || newName === team.name || busy"
            >
              Переименовать
            </button>
          </form>
          <div class="actions">
            <button
              v-if="canManage && !team.bot"
              class="btn btn-sm btn-outline-secondary"
              :disabled="busy"
              @click="
                renaming = !renaming;
                newName = team.name;
              "
            >
              {{ renaming ? 'Отмена' : 'Изменить название' }}
            </button>
            <TeamCrestPicker
              v-if="canManage && !team.bot"
              :value="team.crest"
              :teams="data.teams"
              :own-id="team.id"
              :disabled="busy"
              @select="act('crest', { crest: $event })"
            />
            <template v-if="team.bot && canManage">
              <button
                class="btn btn-sm btn-outline-primary"
                :disabled="busy"
                @click="act(team.queued ? 'stop' : 'queue')"
              >
                {{ team.queued ? 'Убрать из очереди' : 'В очередь' }}
              </button>
              <button class="btn btn-sm btn-outline-secondary" :disabled="busy" @click="refreshDemo">
                Обновить программы бота
              </button>
            </template>
            <button v-if="canManage" class="btn btn-sm btn-outline-danger" :disabled="busy" @click="emit('disband')">
              {{ team.bot ? 'Убрать бота' : 'Распустить команду' }}
            </button>
            <button
              v-if="own === team && !captain"
              class="btn btn-sm btn-outline-secondary"
              :disabled="busy"
              @click="leave"
            >
              Выйти из команды
            </button>
          </div>
        </footer>
      </section>
      <TeamCodePreview
        v-if="preview && data.staff"
        ref="viewer"
        :key="preview.slot + ':' + preview.uid"
        :player="preview"
        :role="roleName(preview.character)"
        :team="team.id"
        :path="path"
        @close="slot = ''"
      />
      <div v-else class="match-column">
        <TeamMatchList
          v-if="current.length"
          heading="Сейчас играют"
          :matches="current"
          :highlight="team.id"
        />
        <TeamMatchList
          v-if="!tournaments.length || history.length"
          heading="Тренировки и дуэли"
          :matches="history"
          :highlight="team.id"
          empty="У команды пока нет сохранённых тренировок."
        />
        <TeamTournaments
          v-if="(!team.training_only && !team.bot) || tournaments.length"
          :tournaments="tournaments"
          :team-id="team.id"
        />
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
import TeamCrest from '../components/TeamCrest.vue';
import TeamCrestPicker from '../components/TeamCrestPicker.vue';
import { computed, nextTick, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import type { Roster, Player, Team, MatchRow, TeamTournament } from '../lib/teamLobby';
import AppIcon from './AppIcon.vue';
import ActionMenu from './ActionMenu.vue';
import TeamCodePreview from './TeamCodePreview.vue';
import TeamMatchList from './TeamMatchList.vue';
import TeamTournaments from './TeamTournaments.vue';

const props = defineProps<{
  team: Team;
  data: Roster;
  players: Player[];
  own?: Team;
  captain: boolean;
  busy: boolean;
  path: string;
  current: MatchRow[];
  history: MatchRow[];
  tournaments: TeamTournament[];
  status: string;
  roleName: (role?: string) => string;
  version: (p: Player) => string;
}>();
const emit = defineEmits<{ action: [action: string, extra: object]; disband: []; duel: []; edit: [slot: string] }>();
const route = useRoute(),
  newName = ref(props.team.name),
  slot = ref('');
const renaming = ref(false);
const viewer = ref<InstanceType<typeof TeamCodePreview>>();
const vacancies = computed(() => props.data.size - props.players.filter(p => !p.covered).length);
const preview = computed(() => props.players.find((p) => p.slot === slot.value && p.character));
const canManage = computed(
  () => !props.data.locked && (props.data.staff || (props.own === props.team && props.captain)),
);
const canDuel = computed(
  () =>
    !props.data.locked &&
    props.own &&
    props.own !== props.team &&
    props.captain &&
    props.own.ready &&
    props.team.ready,
);
watch(
  () => props.team.name,
  (value) => {
    newName.value = value;
    renaming.value = false;
  },
);
watch(
  () => preview.value?.uid,
  (uid, was) => {
    if (was && !uid) slot.value = '';
  },
);
async function toggleSource(key: string) {
  slot.value = slot.value === key ? '' : key;
  await nextTick();
  if (viewer.value && window.matchMedia('(max-width: 930px)').matches)
    viewer.value.$el.scrollIntoView({ block: 'start' });
}
function act(action: string, params: object = {}) {
  emit('action', action, { team_id: props.team.id, ...params });
}
function memberAction(action: string, player: Player) {
  const question =
    action === 'remove'
      ? 'Исключить участника «' + player.name + '» из команды?'
      : 'Передать капитанство участнику «' + player.name + '»?' +
        (props.players.some(p => p.covered && p.character)
          ? ' Новому капитану нужно будет заново выбрать героев и опубликовать код за свободные места. Черновики останутся у прежнего капитана.'
          : '');
  if (window.confirm(question)) act(action, { target: player.uid });
}
function refreshDemo() {
  slot.value = '';
  act('refresh_demo');
}
function leave() {
  if (window.confirm('Выйти из команды «' + props.team.name + '»? Ваши черновики сохранятся.')) act('leave');
}
function rename() {
  if (newName.value && newName.value !== props.team.name) act('rename', { name: newName.value });
}
</script>
<style scoped>
.detail {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.detail-head,
.actions,
.all-teams {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.detail-head {
  justify-content: space-between;
}
.all-teams {
  text-decoration: none;
  font-weight: 600;
}
.layout {
  display: grid;
  grid-template-columns: minmax(370px, 2fr) minmax(0, 3fr);
  gap: 14px;
  align-items: start;
}
.match-column {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 14px;
}
@media (min-width: 931px) and (min-height: 670px) {
  .roster {
    position: sticky;
    top: 12px;
  }
}
.roster {
  overflow-wrap: anywhere;
  min-width: 0;
}
.player {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--agp-border);
}
.captain {
  display: inline-block;
  margin-left: 8px;
  font-size: 12px;
  padding: 1px 6px;
  border-radius: 4px;
  color: var(--agp-primary);
  background: var(--agp-primary-soft);
}
.actions input {
  flex: 1 1 200px;
  max-width: 380px;
}
.btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
@media (max-width: 930px) {
  .layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
