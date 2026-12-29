<template>
  <div class="detail">
    <div class="detail-head">
      <RouterLink :to="{ path: route.path }" class="all-teams"><AppIcon name="back" />Все команды</RouterLink>
      <div v-if="botDuelAvailable" class="actions">
        <small v-if="!team.ready" id="bot-duel-requirement" class="text-muted">Опубликуйте все программы команды.</small>
        <button type="button" class="btn btn-primary" :disabled="busy || !team.ready"
          :aria-describedby="team.ready ? undefined : 'bot-duel-requirement'" @click="emit('botDuel')">
          Дуэль с ботами
        </button>
      </div>
      <button v-else-if="duelAvailable" class="btn btn-primary" :disabled="busy" @click="emit('duel')">
        Вызвать на дуэль
      </button>
      <small v-else-if="own && own !== team && !data.locked" class="text-muted">
        <template v-if="!captain">Другую команду может вызвать только капитан.</template>
        <template v-else-if="!own.ready">Для дуэли опубликуйте все программы своей команды.</template>
        <template v-else-if="!team.ready">Соперник ещё не опубликовал все программы.</template>
        <template v-else>Дуэль доступна в открытой тренировке, когда обе команды свободны.</template>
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
        <p v-if="data.staff" class="small text-muted mt-2 mb-0">Выберите участника, чтобы посмотреть доступные версии его программы.</p>
        <section v-for="(player, index) in players" :key="player.slot" class="player">
          <div class="detail-head">
            <div>
              <strong>{{
                team.bot
                  ? roleName(player.character)
                  : team.training_only
                    ? 'Место ' + (index + 1)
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
                :aria-label="'Смотреть код · ' + player.name + ' · ' + roleName(player.character)"
                @click="toggleSource(player.slot)"
              >
                <AppIcon name="code" /> Смотреть код
              </button>
              <button
                v-if="player.uid === data.me"
                class="btn btn-sm btn-outline-primary"
                :disabled="busy"
                @click="emit('edit', player.slot)"
              >
                {{ player.character ? 'Открыть редактор' : 'Выбрать роль' }}
              </button>
              <ActionMenu
                v-if="canManage && !team.training_only && player.uid && player.uid !== team.captain"
                compact
                :label="'Состав команды · ' + player.name"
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
          <div class="actions">
            <ActionMenu v-if="canManage" class="team-settings" label="Настройки команды"
              :items="settings" @select="manage">
              <AppIcon name="settings" /> Настройки команды ▾
            </ActionMenu>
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
        <p v-if="!current.length && !history.length && !tournaments.length" class="agp-card p-3 text-muted mb-0">
          {{ team.training_only || team.bot ? 'У команды пока нет тренировочных матчей.' : 'Здесь появятся тренировки, дуэли и турниры команды.' }}
        </p>
        <TeamMatchList
          v-if="history.length"
          heading="Тренировки и дуэли"
          :matches="history"
          :highlight="team.id"
        />
        <TeamTournaments
          v-if="tournaments.length"
          :tournaments="tournaments"
          :team-id="team.id"
        />
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
import TeamCrest from '../components/TeamCrest.vue';
import { teamActions } from '../lib/lobbyActions';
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
  duelAvailable: boolean;
  botDuelAvailable: boolean;
  busy: boolean;
  path: string;
  current: MatchRow[];
  history: MatchRow[];
  tournaments: TeamTournament[];
  status: string;
  roleName: (role?: string) => string;
  version: (p: Player) => string;
}>();
const emit = defineEmits<{ action: [action: string, extra: object]; manage: [action: string]; preview: [open: boolean]; duel: []; botDuel: []; edit: [slot: string] }>();
const route = useRoute(),
  slot = ref('');
const viewer = ref<InstanceType<typeof TeamCodePreview>>();
const vacancies = computed(() => props.data.size - props.players.filter(p => !p.covered).length);
const preview = computed(() => props.players.find((p) => p.slot === slot.value && p.character));
const canManage = computed(
  () => !props.data.locked && (props.data.staff || (props.own === props.team && props.captain)),
);
const settings = computed(() => teamActions(props.team, props.busy)
  .filter(action => props.team.bot || !['queue', 'stop'].includes(action.id)));
function manage(action: string) {
  if (action === 'refresh_demo') slot.value = '';
  emit('manage', action);
}
watch(() => !!preview.value && props.data.staff, (open) => emit('preview', open));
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
          ? ' Новому капитану нужно будет заново выбрать роли и опубликовать код за свободные места. Черновики останутся у прежнего капитана.'
          : '');
  if (window.confirm(question)) act(action, { target: player.uid });
}
function leave() {
  if (window.confirm('Выйти из команды «' + props.team.name + '»? Ваши черновики сохранятся.')) act('leave');
}
</script>
<style scoped>
.detail {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.actions :deep(.team-settings) {
  width: auto;
  margin-left: auto;
  padding-inline: .8rem;
  font-size: .85rem;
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
