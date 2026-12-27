<template>
  <section v-if="mine && view && rules && !mine.sealed" class="lineup-desk agp-card" aria-label="Выбор программы на матч">
    <header>
      <div>
        <div class="overline"><AppIcon name="lock" />Закрытый выбор · {{ view.title }}</div>
        <h2>{{ view.name(mine.team_id) }}</h2>
      </div>
      <strong v-if="mine.paused" class="clock">Пауза</strong>
      <strong v-else-if="seconds !== null" class="clock" :class="{ urgent: seconds <= 5 }" role="timer">{{ seconds }} с</strong>
      <span v-else class="hint">Ведущий скоро откроет выбор</span>
    </header>
    <div v-if="seconds !== null" class="remaining" aria-hidden="true">
      <i :style="{ transform: 'scaleX(' + remaining / rules.duration_ms + ')' }"></i>
    </div>
    <div class="desk-grid">
      <div>
        <h3>{{ mySlots.length > 1 ? 'Мои программы' : 'Моя программа' }}</h3>
        <div v-if="mySlots.length > 1" class="choices mb-2" role="group" aria-label="Мои места">
          <button v-for="slot in mySlots" :key="slot" type="button" :disabled="sending"
            :aria-pressed="slot === mine.slot" @click="selectedSlot = slot">
            <strong>Место {{ rules.slots.indexOf(slot) + 1 }}</strong>
            <small>{{ rules.titles[mine.choices[slot]] }} {{ mine.confirmed.includes(slot) ? '✓' : '' }}</small>
          </button>
        </div>
        <div class="choices">
          <button v-for="program in programs" :key="program.key" type="button"
            :disabled="!canChoose || !!program.blocked"
            :aria-pressed="program.key === chosen" @click="vote(program.key, false)">
            <strong>{{ program.title }}</strong>
            <small>{{ program.blocked || 'Версия ' + program.revision }}</small>
          </button>
        </div>
        <div class="allies">
          <div v-for="(slot, i) of rules.slots" :key="slot" class="ally">
            <span>{{ view.members(mine.team_id)[i] || slot }}{{ mySlots.includes(slot) ? ' (вы)' : '' }}</span>
            <b>{{ rules.titles[mine.choices[slot]] }}</b>
            <span v-if="mine.confirmed.includes(slot)" class="ready"><AppIcon name="check" />Готов</span>
            <span v-else class="hint">{{ seconds === null ? 'Ждёт' : 'Выбирает' }}</span>
          </div>
        </div>
        <button v-if="!confirmed" type="button" class="confirm" :disabled="!canChoose" @click="vote(chosen, true)">
          <AppIcon name="check" />Я готов · {{ rules.titles[chosen] }}
        </button>
        <div v-else class="confirmed ready" role="status"><AppIcon name="lock" />Выбор зафиксирован · {{ rules.titles[chosen] }}</div>
        <p v-if="!confirmed" class="hint">После подтверждения сменить героя нельзя. Если время истечёт, сыграет выбранная программа.</p>
        <p v-if="problem" role="alert" class="problem">{{ problem }}</p>
      </div>
      <div>
        <h3>Соперники · прошлые матчи</h3>
        <div v-for="opponent in opponents" :key="opponent.id" class="opponent">
          <TeamCrest :symbol="view.crest(opponent.id)" />
          <div>
            <div class="opponent-head"><strong>{{ view.name(opponent.id) }}</strong>
              <span v-if="view.match.selection" class="hint">{{ view.match.selection.ready_counts[opponent.id] }} / {{ rules.slots.length }} готовы</span>
            </div>
            <span v-if="!opponent.games.length" class="hint">Первая игра в серии</span>
            <template v-else>
              <span class="hint">Последний состав · {{ opponent.games[0].roles }}</span>
              <details>
                <summary>{{ opponent.duel ? 'Последняя встреча · мы ' + opponent.duel.ourScore + ' — ' + opponent.duel.theirScore : 'Личных встреч ещё не было' }}</summary>
                <div v-for="game in opponent.games" :key="game.number" class="meeting">
                  <b>Матч {{ game.number }} · {{ game.place }}-е место</b>
                  <span>{{ game.roles }}</span>
                  <span>{{ game.ourScore === null ? 'Счёт соперника ' + game.theirScore : 'Мы ' + game.ourScore + ' — ' + game.theirScore }}</span>
                </div>
              </details>
            </template>
          </div>
        </div>
        <div class="advantage">
          <AppIcon name="bolt" />
          <div><strong>{{ leader ? 'Инициатива у команды «' + view.name(leader) + '»' : 'Инициатива у первой готовой команды' }}</strong>
            <div class="hint">{{ rules.initiative }}</div></div>
        </div>
      </div>
    </div>
  </section>
  <p v-else-if="problem && matchId" role="alert" class="alert alert-warning">{{ problem }}</p>
  <slot v-else />
</template>

<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, watch } from 'vue';
import { chooseProgram, myLineup, type CompetitionDto, type PersonalLineup } from '../lib/api';
import { showView } from '../lib/competitionShow';
import { availablePrograms, opponentHistory } from '../lib/lineups';
import AppIcon from './AppIcon.vue';
import TeamCrest from './TeamCrest.vue';

const props = defineProps<{ competition: CompetitionDto; publicOnly?: boolean }>();
const rules = computed(() => props.competition.lineup_rules);
const show = computed(() => props.competition.hosted_show);
const view = computed(() => show.value && showView(props.competition, show.value));
const matchId = computed(() => {
  const phase = show.value?.phase;
  if (props.publicOnly || !rules.value || (phase !== 'lineup' && phase !== 'selection')) return '';
  const match = view.value?.match;
  return match && !Object.keys(match.selection?.characters ?? {}).length ? match.match_id : '';
});
const ballot = shallowRef<PersonalLineup | null>(null);
const selectedSlot = ref('');
const mySlots = computed(() => {
  const view = ballot.value;
  if (!view) return [];
  return rules.value?.slots.filter(slot => view.programs_by_slot?.[slot] || slot === view.slot) ?? [];
});
const mine = computed(() => {
  const view = ballot.value;
  if (!view) return null;
  const slot = mySlots.value.includes(selectedSlot.value) ? selectedSlot.value : view.slot;
  return { ...view, slot, programs: view.programs_by_slot?.[slot] ?? view.programs };
});
const remaining = ref(0);
const sending = ref(false);
const problem = ref('');
const syncError = 'Не удалось обновить выбор. Пробуем снова…';
const seconds = computed(() => mine.value?.remaining_ms == null ? null : Math.ceil(remaining.value / 1000));
const chosen = computed(() => mine.value?.choices[mine.value.slot] ?? '');
const confirmed = computed(() => mine.value?.confirmed.includes(mine.value.slot));
const canChoose = computed(() => !sending.value && !confirmed.value && !mine.value?.paused && !!seconds.value);
const programs = computed(() => rules.value && mine.value ? availablePrograms(rules.value, mine.value) : []);
const leader = computed(() => view.value?.match.selection?.initiative_team_id);
const opponents = computed(() => {
  const v = view.value, ruleset = rules.value, team = mine.value?.team_id;
  if (!v || !ruleset || !team) return [];
  return v.match.team_ids.filter((id) => id !== team).map((id) => {
    const games = opponentHistory(v.games, v.match.match_id, ruleset, team, id);
    return { id, games, duel: games.find((game) => game.ourScore !== null) };
  });
});

let poll = 0, clock = 0, serial = 0;
function apply(result: PersonalLineup | null) {
  window.clearInterval(clock);
  ballot.value = result?.match_id === matchId.value ? result : null;
  remaining.value = mine.value?.remaining_ms ?? 0;
  if (remaining.value && !mine.value?.paused) {
    const end = performance.now() + remaining.value;
    clock = window.setInterval(() => { remaining.value = Math.max(0, end - performance.now()); }, 75);
  }
}
function schedule() {
  clearTimeout(poll);
  if (matchId.value && !mine.value?.sealed) {
    poll = window.setTimeout(sync, mine.value?.paused ? 1500 : 700);
  }
}
async function sync() {
  if (!matchId.value || sending.value) return;
  clearTimeout(poll);
  const stamp = ++serial;
  try {
    const result = await myLineup(props.competition.competition_id);
    if (stamp !== serial) return;
    apply(result);
    if (problem.value === syncError) problem.value = '';
    if (result && !result.sealed) schedule();
  } catch {
    if (stamp !== serial) return;
    problem.value = syncError;
    schedule();
  }
}
async function vote(character: string, confirm: boolean) {
  if (!canChoose.value || (!confirm && chosen.value === character)) return;
  const stamp = ++serial;
  sending.value = true;
  problem.value = '';
  try {
    const result = await chooseProgram(props.competition.competition_id, matchId.value, character, confirm, mine.value?.slot);
    if (stamp === serial) {
      apply(result);
      if (confirm) selectedSlot.value = mySlots.value.find(slot => !result.confirmed.includes(slot)) ?? mine.value?.slot ?? '';
    }
  } catch (e) {
    if (stamp === serial) problem.value = e instanceof Error ? e.message : 'Не удалось сохранить выбор';
  } finally {
    if (stamp === serial) {
      sending.value = false;
      schedule();
    }
  }
}
function reset() {
  serial++;
  sending.value = false;
  problem.value = '';
  clearTimeout(poll);
  selectedSlot.value = '';
  apply(null);
}
watch(matchId, () => { reset(); void sync(); }, { immediate: true });
watch([() => show.value?.phase, () => show.value?.paused_at], () => {
  if (mine.value && !sending.value) void sync();
});
onUnmounted(reset);
</script>

<style scoped>
.lineup-desk {
  container-type: inline-size;
  width: 100%;
  margin-inline: auto;
  padding: clamp(14px, 2.2vw, 26px);
  text-align: left;
  color: var(--agp-text);
  overflow-wrap: anywhere;
}
#arena-show .lineup-desk { max-width: 1050px; }
.lineup-desk header, .overline, .ally, .opponent-head, .confirmed, .ready, .advantage {
  display: flex;
  align-items: center;
  gap: .55rem;
}
.lineup-desk header, .opponent-head { justify-content: space-between; }
.overline, .hint, .choices small { font-size: .86rem; color: var(--agp-text-muted); }
.overline { color: var(--agp-primary); font-weight: 650; }
.lineup-desk h2 { font-size: 1.4rem; margin: .25rem 0 0; }
.clock { font-size: clamp(1.5rem, 3.8cqi, 2.5rem); font-variant-numeric: tabular-nums; white-space: nowrap; }
.clock.urgent, .problem { color: var(--agp-danger); }
.remaining { margin-top: .8rem; height: 5px; background: var(--agp-surface-soft); border-radius: 6px; overflow: hidden; }
.remaining i { display: block; height: 100%; background: var(--agp-primary); transform-origin: left; }
.desk-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1.6rem; margin-top: 1.15rem; }
.desk-grid h3 { margin: 0 0 .65rem; font-size: 1.02rem; font-weight: 700; }
.choices { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(88px, 100%), 1fr)); gap: .45rem; }
.lineup-desk .choices button, #arena-show .lineup-desk .choices button {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: .25rem;
  background: var(--agp-surface);
  color: var(--agp-text);
  border: 1px solid var(--agp-border);
  border-radius: .6rem;
  padding: .7rem .2rem;
  line-height: 1.25;
  font-size: 1rem;
  font-weight: 500;
  box-shadow: none;
}
.lineup-desk .choices button:disabled { opacity: .68; }
.lineup-desk .choices button[aria-pressed=true], #arena-show .lineup-desk .choices button[aria-pressed=true] {
  border-color: var(--agp-primary);
  background: var(--agp-primary-soft);
  color: var(--agp-primary);
  box-shadow: inset 0 0 0 1px var(--agp-primary);
  opacity: 1;
}
.choices small { font-size: .78rem; }
.allies { margin: .8rem 0; }
.ally { padding: .4rem 0; font-size: .94rem; }
.ally + .ally, .opponent + .opponent { border-top: 1px solid var(--agp-border); }
.ally b { margin-left: auto; font-weight: 600; }
.ally > span:last-child { min-width: 5rem; justify-content: end; font-size: .85rem; text-align: right; }
.ready { color: var(--agp-success); gap: .24rem; }
.confirmed, .lineup-desk .confirm, #arena-show .lineup-desk .confirm {
  display: flex; justify-content: center; align-items: center; gap: .45rem;
  width: 100%; min-height: 44px; margin-bottom: .55rem; padding: .6rem .8rem;
  border: none; border-radius: .55rem; font-weight: 700;
}
.confirmed { background: color-mix(in srgb, var(--agp-success) 9%, transparent); }
.lineup-desk .confirm, #arena-show .lineup-desk .confirm { background: #3558da; color: #fff; }
.lineup-desk .confirm:disabled { opacity: .57; }
.lineup-desk p.hint, .lineup-desk p.problem { margin: .5rem 0 0; line-height: 1.4; font-size: .86rem; }
.opponent { display: grid; grid-template-columns: 2rem minmax(0, 1fr); gap: .7rem; padding: .5rem 0; }
.opponent :deep(svg) { width: 100%; height: auto; }
.opponent-head { flex-wrap: wrap; gap: .15rem; }
.opponent summary { cursor: pointer; color: var(--agp-primary); font-size: .86rem; margin-top: .2rem; }
.meeting { display: grid; gap: .12rem; margin-top: .45rem; font-size: .84rem; }
.advantage { background: var(--agp-surface-soft); padding: .7rem; margin-top: .4rem; border-radius: .65rem; font-size: .9rem; }
.advantage svg { color: var(--agp-accent); width: 1.45rem; height: 1.45rem; flex: none; }
@container (max-width: 680px) {
  .desk-grid { grid-template-columns: minmax(0, 1fr); gap: 1rem; }
  .lineup-desk header { flex-wrap: wrap; }
  .ally { font-size: .85rem; gap: .3rem; }
  .choices { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .choices small { font-size: .71rem; }
}
</style>
