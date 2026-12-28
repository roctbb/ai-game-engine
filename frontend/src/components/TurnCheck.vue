<template>
  <div class="check-tools">
    <button type="button" class="btn btn-outline-primary check-trigger" @click="run()">
      <AppIcon name="play" /> Проверить код
    </button>
    <button type="button" class="btn btn-outline-primary" @click="showTools">{{ ui.editor ? 'Карта и история' : 'История' }}</button>
    <label v-if="canAsk" class="auto">
      <input type="checkbox" v-model="automatic" /> Разбор Нейрослава
      <small
        >При полной проверке в GeekClass уйдут код, итоги, карта и до 4 сообщений print. Расходуются токены.</small
      >
    </label>
  </div>
  <LobbyDialog v-if="open" title="Проверка кода" wide @close="close">
    <div v-if="busy" class="loading" role="status">
      <span class="spinner-border spinner-border-sm" />
      <span v-if="running"
        >{{ running.title
        }}<template v-if="running.scenario">
          · ход {{ running.scenario.step }} из {{ running.scenario.limit }}</template
        ></span
      >
      <span v-else>Запускаем Python…</span>
      <button class="btn btn-outline-danger btn-sm" @click="controller?.abort()">Остановить</button>
    </div>
    <template v-else>
      <div class="modes" role="group" aria-label="Вид проверки">
        <button v-if="results.length" :aria-pressed="view === 'results' && !multi" @click="select(false, 0)">
          Один ход
        </button>
        <button v-if="series.length" :aria-pressed="view === 'results' && multi" @click="select(true, 0)">
          {{ custom ? 'Повтор' : 'Несколько ходов' }}
        </button>
        <button v-if="ui.editor" :aria-pressed="view === 'map'" @click="view = 'map'">Своя карта</button>
        <button :aria-pressed="view === 'history'" @click="view = 'history'">История</button>
        <button v-if="view !== 'results' || limited || failure" @click="run()">Проверить всё</button>
        <small v-if="view === 'results' && multi && !custom"
          >Целей достигнуто {{ completed }} из {{ series.length }}</small
        >
        <small v-else-if="view === 'results' && results.length">Ситуаций — {{ results.length }}</small>
      </div>
      <p v-if="failure && view === 'results'" class="alert alert-warning" role="alert">{{ failure }}</p>
      <p v-if="storageIssue" class="text-muted">История доступна только до закрытия редактора.</p>
      <p v-if="clearFailed" role="alert">Браузер не смог удалить историю. Попробуйте ещё раз.</p>
      <div v-if="repeat && view !== 'results'" class="mb-2">
        <button class="btn btn-outline-primary btn-sm" @click="run(repeat.plan)">
          Повторить «{{ repeat.name }}»
        </button>
      </div>
      <CheckMapEditor
        v-if="ui.editor && view === 'map'"
        :forest="forest"
        :role="character"
        :layout="layout"
        @edit="layout = $event"
        @play="run({ scenario: -1, layout: $event })"
      />
      <p v-else-if="view === 'history' && !historyReady" role="status">Загружаем историю…</p>
      <CheckHistory
        v-else-if="view === 'history'"
        :attempts="attempts"
        :shape="ui.shape"
        :zoom="!!ui.focus"
        :initial="current?.title"
        @clear="clearHistory"
      />
      <template v-else>
        <button
          v-if="canAsk && messages.length"
          class="link mb-1"
          @click="feedback?.scrollIntoView({ block: 'nearest' })"
        >
          {{
            asking
              ? 'Нейрослав печатает…'
              : messages.at(-1)?.error
                ? 'Разбор недоступен · подробнее'
                : 'К комментарию Нейрослава ↓'
          }}
        </button>
        <details v-if="!custom && names.length && (series.length || failure)" class="report" :open="!!failure">
          <summary>Итоги сценариев и изменения с прошлой проверки</summary>
          <table class="table table-sm">
            <thead>
              <tr>
                <th>Сценарий</th>
                <th>Итог</th>
                <th>Изменения</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in report" :key="row.title">
                <td>
                  <button v-if="row.i >= 0" class="link" @click="select(true, row.i)">{{ row.title }}</button
                  ><span v-else>{{ row.title }}</span>
                </td>
                <td>{{ row.status }}</td>
                <td>
                  <button v-if="row.i < 0" class="link" @click="run({ scenario: row.n })">{{ row.delta }}</button
                  ><span v-else>{{ row.delta }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </details>
        <template v-if="current">
          <div v-if="cases.length > 1 || multi" class="cases" role="group" aria-label="Ситуации">
            <button
              v-for="(turn, i) of cases"
              :key="turn.title"
              :aria-pressed="index === i"
              @click="select(multi, i)"
            >
              <span v-if="turn.error" aria-label="Ошибка">! </span>
              <span v-else-if="turn.won" class="success" aria-label="Цель достигнута">✓ </span>
              {{ turn.title }}
            </button>
          </div>
          <div ref="detail" :class="{ review: current.error?.kind !== 'compile' }">
            <section :key="current.title" aria-live="polite">
              <template v-if="current.scenario">
                <div class="summary" :class="{ success: last.won }">
                  <strong>{{
                    last.error
                      ? 'Ошибка на ходу ' + frames.length
                      : interrupted === current.scenario.index
                        ? 'Проверка остановлена'
                        : custom
                          ? 'Своя карта'
                          : last.won
                            ? 'Цель достигнута'
                            : 'Цель не достигнута'
                  }}</strong>
                  <span
                    >Использовано ходов — {{ frames.length - (last.error ? 1 : 0) }} из
                    {{ current.scenario.limit }}</span
                  >
                  <span v-if="current.scenario.shortest"
                    >Кратчайший путь — {{ current.scenario.shortest }} ходов<template v-if="last.won">
                      · лишних {{ frames.length - current.scenario.shortest }}</template
                    ></span
                  >
                  <span v-if="stats.blocked">Шагов без перемещения — {{ stats.blocked }}</span>
                  <span v-if="last.stop && last.stop !== current.note">{{ last.stop }}</span>
                </div>
                <button v-for="h in hints" :key="h.text" class="loop" @click="seek(h.at)">
                  <u>Ход {{ h.at + 1 }}</u> · {{ h.text }}
                </button>
              </template>
              <p v-if="current.error?.kind !== 'compile'">{{ current.prompt }}</p>
              <div v-if="current.error" class="issue">
                <strong>{{ errorLabels[current.error.kind] }}</strong>
                <pre>{{ current.error.message }}</pre>
                <button
                  v-if="current.error.line"
                  class="btn btn-sm btn-outline-danger"
                  @click="jump(current.error.line)"
                >
                  К строке {{ current.error.line }}
                </button>
              </div>
              <div v-else class="outcome" :class="{ blocked: !current.available }">
                <strong v-if="current.automatic" class="d-block">Автоматический ход</strong>
                <template v-else>
                  <small>Ответ бота</small>
                  <div class="command">
                    <code>{{ current.command }}</code
                    ><b v-if="current.points" :class="{ loss: current.points < 0 }"
                      >{{ current.points > 0 ? '+' : '' }}{{ current.points }}</b
                    >
                  </div>
                </template>
                {{ current.note }}
              </div>
              <dl v-if="current.end">
                <dt>Герой</dt>
                <dd>
                  {{ coords(current.start)
                  }}<template v-if="!same(current.start, current.end)"> → {{ coords(current.end) }}</template>
                </dd>
                <template v-if="current.target && !same(current.target, current.end)">
                  <dt>Цель</dt>
                  <dd>{{ coords(current.target) }}</dd>
                </template>
              </dl>
              <details
                v-if="!current.automatic && current.error?.kind !== 'compile' && commands.length"
                :open="current.error?.kind === 'command' || current.available === false"
              >
                <summary>{{ ui.commandsTitle ?? 'Команды' }}</summary>
                <code>{{ commands.join(', ') }}</code>
              </details>
              <details v-if="!current.automatic">
                <summary>Словарь {{ ui.stateName }} до хода</summary>
                <pre>{{ JSON.stringify(current.input ?? current.state, null, 2) }}</pre>
              </details>
              <details v-if="current.logs?.length" open>
                <summary>Вывод print</summary>
                <pre>{{ current.logs.join('\n') }}</pre>
              </details>
            </section>
            <figure v-if="current.error?.kind !== 'compile'">
              <TurnPlayback
                v-if="multi"
                ref="playback"
                :key="index"
                :step="step"
                :count="frames.length"
                @change="setStep"
              />
              <div v-if="current.after || ui.focus" class="switch" role="group" aria-label="Карта">
                <template v-if="current.after">
                  <button
                    :aria-pressed="before"
                    @click="
                      playback?.pause();
                      before = true;
                    "
                  >
                    До хода
                  </button>
                  <button :aria-pressed="!before" @click="before = false">После хода</button>
                </template>
                <button v-if="ui.focus" @click="full = !full">{{ full ? 'У героя' : 'Вся карта' }}</button>
              </div>
              <svg :viewBox="viewBox" :class="{ forest }" role="img" aria-label="Карта хода с координатами">
                <text v-for="y in rows" :key="'y' + y" :x="columns[0] * 24 - 13" :y="y * 24 + 16">{{ y }}</text>
                <g v-for="x in columns" :key="x" :transform="'translate(' + 24 * x + ',0)'">
                  <text x="12" :y="rows[0] * 24 - 7">{{ x }}</text>
                  <g
                    v-for="y in rows"
                    :key="y"
                    :transform="'translate(0,' + 24 * y + ')'"
                    :data-cell="board[x][y]"
                    @click="selected = [x, y]"
                    :class="{ picked: selected?.[0] === x && selected?.[1] === y }"
                  >
                    <title>field[{{ x }}][{{ y }}] = "{{ board[x][y] }}"</title>
                    <rect width="23" height="23" rx="3" />
                    <text x="11.5" y="17">{{ board[x][y] === ui.empty ? '' : board[x][y] }}</text>
                  </g>
                </g>
                <polyline
                  v-if="trail"
                  :points="trail"
                  stroke="#068672"
                  fill="none"
                  stroke-width="4"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  opacity=".8"
                />
                <rect
                  v-for="mark in marks"
                  :key="mark.kind"
                  :class="mark.kind"
                  :x="mark.at[0] * 24"
                  :y="mark.at[1] * 24"
                  width="23"
                  height="23"
                  rx="4"
                  fill="none"
                  stroke-width="3.5"
                />
                <line
                  v-if="path"
                  v-bind="path"
                  stroke="#db5900"
                  stroke-width="4"
                  stroke-linecap="round"
                  stroke-dasharray="4 7"
                />
              </svg>
              <figcaption>
                <span v-if="trail" class="trail">Маршрут</span>
                <span class="origin">{{ multi ? 'До хода' : 'Старт' }}</span>
                <span v-if="marks.length > 1" class="target">Действие</span>
              </figcaption>
              <small v-if="!cell">Нажмите на клетку, чтобы увидеть её содержимое.</small>
              <div v-else class="inspection" role="status">
                <strong>{{ cell.title }}</strong>
                <pre>{{ cell.lines.join('\n') }}</pre>
              </div>
            </figure>
          </div>
          <div v-if="canAsk && review" ref="feedback" class="feedback">
            <strong><img src="/rostislop.webp" alt="" width="24" height="24" /> Нейрослав</strong>
            <div v-for="(item, n) in messages" :key="n" class="response">
              <button class="link" @click="focusTurn(item.turn)">{{ label(item.turn) }}</button>
              {{ item.question }}
              <template v-if="item.reply">
                <div class="agp-markdown" v-html="renderMarkdown(item.reply.answer)" />
                <small v-if="item.reply.edit">{{ editLabel(item.reply.edit) }} · проверено без запуска</small>
                <pre v-if="item.reply.example"><code>{{ item.reply.example }}</code></pre>
                <div v-if="canFix && item.reply.edit && item.reply.example && item.trial" class="trial">
                  <div class="check-tools">
                    <button v-if="testing === item" class="btn btn-sm btn-outline-danger" @click="stopTrial">
                      Остановить проверку
                    </button>
                    <button v-else class="btn btn-sm btn-primary" :disabled="!!testing" @click="tryFix(item)">
                      Проверить исправление
                    </button>
                    <small>{{ item.trial.baseline ? 'Все проверки' : 'Выбранная проверка' }} на копии в браузере. Черновик не изменится.</small>
                  </div>
                  <div v-if="testing === item" role="status">Проверяем исправление…</div>
                  <div v-else-if="item.trialError" role="alert">{{ item.trialError }}</div>
                  <div v-else-if="item.after" role="status">
                    <div><strong>Было</strong> · {{ item.trial.before }}</div>
                    <div><strong>С правкой</strong> · {{ item.after.selected }}</div>
                    <template v-if="item.after.comparison">
                      <div>
                        <strong>Пройдено сценариев</strong> · {{ item.after.comparison.before }} → {{ item.after.comparison.after }}
                        из {{ item.after.comparison.total }}
                      </div>
                      <div v-if="item.after.comparison.gained.length" class="text-success">
                        Теперь пройдены · {{ item.after.comparison.gained.join(', ') }}
                      </div>
                      <div v-if="item.after.comparison.lost.length" class="text-danger">
                        Перестали проходить · {{ item.after.comparison.lost.join(', ') }}
                      </div>
                    </template>
                    <div v-else-if="item.trial.baseline">Не удалось сравнить все сценарии.</div>
                  </div>
                </div>
              </template>
              <span v-else-if="item.error" role="alert">{{ item.error }}</span>
              <span v-else role="status">Нейрослав печатает…</span>
            </div>
            <small v-if="current.automatic">Для вопроса выберите ход, на котором программа вернула команду.</small>
            <div v-else class="check-tools review-actions">
              <button class="btn btn-sm btn-outline-primary" :disabled="waiting || asking" @click="act('explain')">
                {{ current.error ? 'Объяснить ошибку' : 'Объяснить ход' }}
              </button>
              <button v-if="canFix" class="btn btn-sm btn-outline-primary" :disabled="waiting || asking" @click="act('fix')">
                Показать исправление
              </button>
              <small>{{ label(current) }}</small>
            </div>
            <form v-if="!current.automatic" @submit.prevent="ask">
              <input
                v-model="question"
                class="form-control form-control-sm"
                maxlength="950"
                placeholder="Вопрос по выбранному ходу"
                aria-label="Вопрос Нейрославу"
              />
              <button
                class="btn btn-primary btn-sm"
                :disabled="
                  waiting || asking || (!question.trim() && messages.length > 0 && !messages.at(-1)?.error)
                "
              >
                {{ messages.length && !messages.at(-1)?.error ? 'Уточнить' : 'Спросить Нейрослава' }}
              </button>
            </form>
            <small
              >В GeekClass отправятся код, карта, результат хода и до 4 сообщений print. Учитель видит
              переписку.</small
            >
          </div>
        </template>
      </template>
      <footer>
        <small v-if="view === 'results'">{{
          multi
            ? 'Бот помнит предыдущие ходы только внутри сценария.'
            : 'В каждой ситуации программа запускается заново. Остальные герои ждут.'
        }}</small>
        <button v-if="view === 'results' && repeat" class="btn btn-outline-primary" @click="run(repeat.plan)">
          Повторить задачу
        </button>
        <button class="btn btn-outline-primary" @click="close">К коду</button>
      </footer>
    </template>
  </LobbyDialog>
</template>

<script setup lang="ts">
import { computed, reactive, nextTick, onUnmounted, ref, watch } from 'vue';
import turnCatalog from 'virtual:arena-turn-catalog';
import type { CheckGame, Turn, Point, Plan } from '../lib/turnChecks/runChecks';
import { editLabel } from '../lib/tutor';
import { prepareTrial, testFix, type CheckReply, type Trial, type TrialResult } from '../lib/turnChecks/checkFix';
import { findings, inspect } from '../lib/turnChecks/analysis';
import { initial } from '../lib/turnChecks/layout';
import { change, previous, record, saveHistory, type Attempt } from '../lib/turnChecks/history';
import { renderMarkdown } from '../lib/markdown';
import CheckHistory from './CheckHistory.vue';
import CheckMapEditor from './CheckMapEditor.vue';
import { errorLabels, reviewContext, tutorCheck, type CheckAction, type ScenarioResult } from '../lib/turnChecks/tutorCheck';
import { coords, diagnose, route, same } from '../lib/turnChecks/replay';
import TurnPlayback from './TurnPlayback.vue';
import AppIcon from './AppIcon.vue';
import LobbyDialog from './LobbyDialog.vue';

const props = defineProps<{
  scope: string;
  review?: (turn: Turn, question: string, scenarios?: ScenarioResult[], action?: CheckAction) => Promise<CheckReply>;
  game: CheckGame;
  code: string;
  character: string;
  canAsk?: boolean;
  canFix?: boolean;
  waiting?: boolean;
}>();
const ui = computed(() => turnCatalog.clients[props.game]);
const forest = computed(() => ui.value.editor === 'forest');
const full = ref(false);
const emit = defineEmits<{ line: [number] }>();
const open = ref(false);
const busy = ref(false);
const failure = ref('');
const results = ref<Turn[]>([]);
const series = ref<Turn[][]>([]);
const multi = ref(false);
const step = ref(0);
const playback = ref<InstanceType<typeof TurnPlayback>>();
const index = ref(0);
const before = ref(false);
const endings = computed(() => series.value.map((list) => list[list.length - 1]));
const completed = computed(() => endings.value.filter((t) => t.won).length);
const cases = computed(() => (multi.value ? endings.value : results.value));
const frames = computed(() =>
  multi.value ? (series.value[index.value] ?? []) : results.value.slice(index.value, index.value + 1)
);
const current = computed(() => frames.value[step.value]);
const last = computed(() => frames.value[frames.value.length - 1]);
const stats = computed(() => diagnose(frames.value, ui.value.vectors));
const commands = computed(() => {
  const items = current.value?.state[ui.value.commandsField ?? 'actions'];
  return Array.isArray(items) ? items : [];
});
const trail = computed(() => {
  if (!multi.value) return '';
  const points = route(frames.value.slice(0, step.value + (before.value ? 0 : 1)));
  return points.length > 1 ? points.map(([x, y]) => x * 24 + 12 + ',' + (y * 24 + 12)).join(' ') : '';
});
function setStep(value: number) {
  step.value = value;
  before.value = false;
}
function seek(value: number) {
  playback.value?.pause();
  setStep(value);
}
function select(mode: boolean, i: number) {
  view.value = 'results';
  selected.value = undefined;
  multi.value = mode;
  index.value = i;
  seek(Math.max(0, frames.value.length - 1));
  const t = current.value;
  if (t)
    repeat.value = {
      name: t.title,
      plan: t.scenario
        ? custom.value
          ? { scenario: -1, layout: playedLayout }
          : { scenario: t.scenario.index }
        : { single: t.single! },
    };
}
const board = computed(() => (before.value || !current.value.after ? current.value.before : current.value.after));
function axis(size: number, dimension: 0 | 1) {
  const { start, target = start } = current.value;
  const values = multi.value
    ? frames.value.flatMap((t) => [t.start, t.target ?? t.start, t.end ?? t.start]).map((p) => p[dimension])
    : [start[dimension], target[dimension]];
  if (multi.value && ui.value.focus) values.push(...ui.value.focus);
  const length =
    ui.value.focus && !full.value
      ? Math.min(size, Math.max(13, Math.max(...values) - Math.min(...values) + 3))
      : size;
  const center = (Math.min(...values) + Math.max(...values)) / 2;
  const first = Math.max(0, Math.min(size - length, Math.round(center - (length - 1) / 2)));
  return Array.from({ length }, (_, i) => first + i);
}
const columns = computed(() => axis(board.value.length, 0));
const rows = computed(() => axis(board.value[0].length, 1));
const viewBox = computed(() =>
  [
    columns.value[0] * 24 - 25,
    rows.value[0] * 24 - 25,
    columns.value.length * 24 + 28,
    rows.value.length * 24 + 28,
  ].join(' ')
);
const marks = computed(() => {
  const { start, target } = current.value;
  const cells = [{ kind: 'origin', at: start }];
  if (target && !same(start, target)) cells.push({ kind: 'target', at: target });
  return cells;
});
const path = computed(() => {
  const { start, target } = current.value;
  if (!target) return;
  const dx = target[0] - start[0],
    dy = target[1] - start[1];
  const distance = Math.hypot(dx, dy);
  if (distance < 2) return;
  return {
    x1: start[0] * 24 + 12 + (dx / distance) * 14,
    y1: start[1] * 24 + 12 + (dy / distance) * 14,
    x2: target[0] * 24 + 12 - (dx / distance) * 14,
    y2: target[1] * 24 + 12 - (dy / distance) * 14,
  };
});
let controller: AbortController | undefined;
const view = ref<'results' | 'map' | 'history'>('results');
const layout = ref(initial(forest.value));
let playedLayout = layout.value;
const limited = ref(false);
const custom = ref(false);
const running = ref<Turn>();
const names = ref<string[]>([]);
const repeat = ref<{ name: string; plan: Plan }>();
const selected = ref<Point>();
const cell = computed(() =>
  selected.value && current.value ? inspect(current.value, selected.value, before.value, ui.value) : null
);
const hints = computed(() => findings(frames.value, ui.value));
const attempts = ref<Attempt[]>([]);
const prior = ref<Attempt[]>([]);
const storageIssue = ref(false);
const historyReady = ref(false);
const clearFailed = ref(false);
const loaded = saveHistory(props.scope)
  .then((items) => {
    attempts.value = items;
  })
  .catch(() => {
    storageIssue.value = true;
  }).finally(() => { historyReady.value = true; });
async function clearHistory() {
  clearFailed.value = false;
  try {
    await saveHistory(props.scope, []);
    attempts.value = [];
    prior.value = [];
  } catch {
    clearFailed.value = true;
  }
}
async function persist(items: Attempt[]) {
  attempts.value = items;
  try {
    await saveHistory(props.scope, items);
  } catch {
    storageIssue.value = true;
  }
}
const interrupted = ref<number>();
const report = computed(() =>
  names.value.map((title, n) => {
    const i = endings.value.findIndex((t) => t.scenario?.index === n);
    const old = previous(prior.value, title);
    if (i < 0) return { title, n, i, status: 'Не проверено', delta: 'Запустить' };
    const now = record(series.value[i]);
    if (interrupted.value === n) return { title, n, i, status: 'Прервано', delta: '—' };
    return { title, n, i, status: now.status + ' · ' + now.steps + ' ход.', delta: change(now, old) };
  })
);
const automatic = ref(true);
const preference = 'check-review:' + props.scope;
try {
  automatic.value = sessionStorage.getItem(preference) !== 'off';
} catch {
  /* Optional. */
}
watch(automatic, (on) => {
  try {
    sessionStorage.setItem(preference, on ? 'on' : 'off');
  } catch {
    /* Optional. */
  }
});
type Reply = {
  turn: Turn; question: string; reply?: CheckReply; error?: string;
  trial?: Trial; after?: TrialResult; trialError?: string;
};
const messages = ref<Reply[]>([]);
const testing = ref<Reply>();
let trialController: AbortController | undefined;
function stopTrial() {
  trialController?.abort();
  trialController = undefined;
  testing.value = undefined;
}
async function tryFix(item: Reply) {
  if (!props.canFix || !props.canAsk || testing.value || !item.trial || !item.reply) return;
  const task = trialController = new AbortController();
  const { game, character, code } = props;
  testing.value = item;
  item.trialError = item.after = undefined;
  playback.value?.pause();
  try {
    const { runChecks } = await import('../lib/turnChecks/runChecks');
    const after = await testFix(runChecks, game, character, code, item.reply, item.trial, task.signal);
    if (!task.signal.aborted) item.after = after;
  } catch (error) {
    if (!task.signal.aborted) item.trialError = error instanceof Error ? error.message : 'Проверка недоступна.';
  } finally {
    if (trialController === task) stopTrial();
  }
}
const feedback = ref<HTMLElement>();
const detail = ref<HTMLElement>();
const question = ref('');
const asking = computed(() => messages.value.some((m) => !m.reply && !m.error));
let reviewed: { code: string; reply: Reply } | undefined;
const label = (turn: Turn) => turn.title + (turn.scenario ? ' · ход ' + turn.scenario.step : '');
function focusTurn(turn: Turn) {
  const idx = turn.scenario
    ? endings.value.findIndex((t) => t.title === turn.title)
    : results.value.findIndex((t) => t.title === turn.title);
  if (idx < 0) return;
  select(!!turn.scenario, idx);
  seek(Math.min(frames.value.length - 1, (turn.scenario?.step ?? 1) - 1));
  void nextTick(() => detail.value?.scrollIntoView({block:'nearest'}));
}
function requestReview(turn: Turn, prompt: string, scenarios?: ScenarioResult[], action?: CheckAction) {
  if (!props.review || !props.canAsk || props.waiting || asking.value || turn.automatic) return;
  if (action === 'fix' && !props.canFix) return;
  const item = reactive<Reply>({
    turn, question: scenarios ? 'Разбор проверок' : action ? prompt : question.value,
    trial: prepareTrial(turn, endings.value, custom.value ? playedLayout : undefined,
      !limited.value && !failure.value && names.value.length === endings.value.length),
  });
  if (scenarios) reviewed = { code: props.code, reply: item };
  messages.value.push(item);
  if (!action) question.value = '';
  props
    .review(turn, prompt, scenarios, action)
    .then((reply) => {
      item.reply = reply;
    })
    .catch((e) => {
      if (reviewed?.reply === item) reviewed = undefined;
      item.error = e instanceof Error && !/^API 5\d\d/.test(e.message)
        ? e.message.replace(/^API \d+: /, '')
        : 'Нейрослав недоступен. Повторите вопрос позже.';
    });
}
function act(action: CheckAction) {
  const t = current.value;
  requestReview(t, tutorCheck(t, undefined, action).question, undefined, action);
}
function ask() {
  const t = current.value;
  requestReview(t, question.value.trim() ? label(t) + '. ' + question.value.trim() : tutorCheck(t).question);
}
function showTools() {
  view.value = ui.value.editor ? 'map' : 'history';
  open.value = true;
}
function close() {
  stopTrial();
  playback.value?.pause();
  open.value = false;
  controller?.abort();
  controller = undefined;
  busy.value = false;
}
watch(() => props.canAsk && props.canFix, (enabled) => {
  if (!enabled) stopTrial();
});
watch(
  () => [props.code, props.character, props.scope, props.game],
  () => {
    close();
    results.value = [];
    series.value = [];
    messages.value = [];
    reviewed = undefined;
    repeat.value = undefined;
    question.value = '';
    names.value = [];
  }
);
onUnmounted(close);
async function jump(line: number) {
  close();
  await nextTick();
  emit('line', line);
}
function receive(turn: Turn) {
  if (turn.scenario) {
    if (series.value.at(-1)?.[0].scenario?.index !== turn.scenario.index) series.value.push([]);
    series.value.at(-1)!.push(turn);
  } else results.value.push(turn);
  running.value = undefined;
  if (turn.timedOut) failure.value = 'Лимит времени на ход исчерпан. Уже выполненные ходы доступны для разбора.';
}
async function run(plan?: Plan) {
  if (busy.value) return;
  stopTrial();
  controller = new AbortController();
  const { signal } = controller;
  playback.value?.pause();
  view.value = 'results';
  limited.value = !!plan;
  custom.value = !!(plan && 'layout' in plan);
  if (plan && 'layout' in plan && plan.layout) playedLayout = JSON.parse(JSON.stringify(plan.layout));
  interrupted.value = undefined;
  results.value = [];
  series.value = [];
  messages.value = [];
  question.value = '';
  running.value = undefined;
  failure.value = '';
  before.value = false;
  full.value = custom.value;
  open.value = busy.value = true;
  try {
    const { runChecks } = await import('../lib/turnChecks/runChecks');
    if (signal.aborted) throw signal.reason;
    await runChecks(
      props.game,
      props.code,
      props.character,
      signal,
      receive,
      (t) => {
        running.value = t;
      },
      (list) => {
        names.value = list;
      },
      plan && JSON.parse(JSON.stringify(plan))
    );
  } catch (error) {
    if (controller?.signal !== signal) return;
    failure.value = signal.aborted
      ? 'Проверка остановлена.' +
        (series.value.length || results.value.length ? ' Готовые ходы можно посмотреть.' : '')
      : error instanceof Error
        ? error.message
        : 'Проверка недоступна.';
  }
  await loaded;
  if (controller?.signal !== signal) return;
  if (running.value) interrupted.value = (running.value as Turn).scenario?.index;
  const mode = !!series.value.length && (!results.value.length || multi.value || !!failure.value);
  const list = mode ? endings.value : results.value;
  select(mode, failure.value ? Math.max(0, list.length - 1) : list[index.value] ? index.value : 0);
  busy.value = false;
  prior.value = attempts.value;
  if (!failure.value && !custom.value && series.value.length) {
    const entry = { at: Date.now(), records: series.value.map(record) };
    void persist([entry, ...attempts.value].slice(0, 8));
  }
  if (
    !plan &&
    current.value &&
    !signal.aborted &&
    props.canAsk &&
    automatic.value &&
    (!failure.value || last.value.timedOut)
  ) {
    if (reviewed?.code === props.code) messages.value = [reviewed.reply];
    else {
      const review = reviewContext(results.value, series.value, (t) => findings(t, ui.value), prior.value);
      requestReview(review.turn, review.prompt, review.scenarios);
    }
  }
}
</script>

<style scoped>
.auto {
  display: grid;
  grid-template-columns: auto 1fr;
  align-items: center;
  gap: 0 0.4rem;
  font-size: 0.84rem;
  max-width: 18rem;
}
.auto small {
  grid-column: 2;
  color: var(--agp-text-muted);
}
.check-tools,
.loading,
footer,
.feedback form {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.45rem;
}
.feedback form {
  flex-wrap: nowrap;
  margin: 0.5rem 0;
}
.feedback button {
  white-space: nowrap;
}
.feedback img {
  border-radius: 50%;
}
.feedback {
  padding: 0.75rem;
  background: var(--agp-surface-soft);
  margin-top: 0.7rem;
  border-radius: 0.75rem;
  overflow-wrap: anywhere;
}
.response {
  max-height: 22rem;
  overflow: auto;
  padding: 0.45rem 0;
}
.trial, .review-actions {
  border-top: 1px solid var(--agp-border);
  margin-top: 0.6rem;
  padding-top: 0.6rem;
}
.trial [role] {
  margin-top: 0.5rem;
  font-size: 0.92rem;
}
.response pre {
  white-space: pre;
  overflow: auto;
  margin: 0.5rem 0;
  padding: 0.65rem;
  border: 1px solid var(--agp-border);
  border-radius: 0.5rem;
}
.report {
  margin-bottom: 0.7rem;
  font-size: 0.88rem;
}
.link {
  border: none;
  background: none;
  padding: 0;
  text-align: left;
  color: var(--agp-primary);
  text-decoration: underline;
}
.inspection {
  font-size: 0.88rem;
  padding: 0.5rem;
  background: var(--agp-surface-soft);
  border-radius: 0.5rem;
}
[data-cell] {
  cursor: pointer;
}
[data-cell]:hover rect,
[data-cell].picked rect {
  stroke: #642991;
  stroke-width: 2px;
}
svg > rect,
svg > line,
svg > polyline {
  pointer-events: none;
}
.loop {
  display: block;
  width: 100%;
  overflow-wrap: anywhere;
}
.check-trigger,
.loading,
footer,
.cases,
.switch,
.command,
figcaption,
figcaption span {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}
.check-trigger svg {
  width: 1.15rem;
  height: 1.15rem;
}
.cases,
.switch {
  flex-wrap: wrap;
  gap: 0.25rem;
}
.cases {
  border-bottom: 1px solid var(--agp-border);
  padding-bottom: 0.65rem;
  margin-bottom: 1rem;
}
.modes {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.35rem;
  margin-bottom: 0.65rem;
}
.modes small {
  margin-left: auto;
  color: var(--agp-text-muted);
}
.modes button,
.cases button,
.switch button {
  background: transparent;
  color: var(--agp-text-muted);
  font-weight: 600;
  padding: 0.45rem 0.65rem;
  border: none;
  border-radius: 0.5rem;
}
.cases span {
  color: var(--agp-danger);
}
.cases .success,
.summary.success strong {
  color: var(--agp-success);
}
.summary {
  display: grid;
  margin-bottom: 0.55rem;
  font-size: 0.88rem;
  color: var(--agp-text-muted);
}
.summary strong {
  font-size: 1rem;
  color: var(--agp-text);
}
.loop {
  background: var(--arena-warning-soft);
  color: var(--agp-text);
  text-align: left;
  padding: 0.6rem;
  border: 0;
  border-radius: 0.5rem;
  margin-bottom: 0.7rem;
}
.trail {
  --key: #068672;
}
.modes button[aria-pressed='true'] {
  background: var(--agp-primary);
  color: white;
}
.review > * {
  min-width: 0;
}
button[aria-pressed='false']:hover {
  background: var(--agp-surface-soft);
}
button[aria-pressed='true'] {
  background: var(--agp-primary-soft);
  color: var(--agp-primary);
}
.review {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
  gap: 1.25rem;
}
.outcome,
.issue {
  background: var(--agp-surface-soft);
  border-radius: 0.65rem;
  padding: 0.85rem;
}
.issue {
  color: var(--agp-danger);
  background: var(--arena-error-soft);
}
.blocked {
  background: var(--arena-warning-soft);
}
.command {
  margin: 0.25rem 0 0.6rem;
  font-size: 1.3rem;
  font-weight: 700;
  justify-content: space-between;
}
.command b {
  color: var(--agp-success);
}
.command b.loss {
  color: var(--agp-danger);
}
code {
  color: var(--agp-text);
}
dl {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 0.45rem 0.8rem;
  margin: 1rem 0;
}
dd {
  margin: 0;
  font-variant-numeric: tabular-nums;
}
details {
  margin-top: 0.75rem;
}
summary {
  color: var(--agp-primary);
}
pre {
  margin: 0.5rem 0;
  color: inherit;
  max-height: 9rem;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
figure {
  margin: 0;
}
.switch,
figcaption {
  justify-content: center;
  font-size: 0.82rem;
}
figure svg {
  width: 100%;
  margin-block: 0.4rem;
  display: block;
}
@media (min-width: 701px) {
  figure svg.forest {
    max-height: clamp(18rem, calc(100dvh - 26rem), 29rem);
  }
}
text {
  text-anchor: middle;
  fill: var(--agp-text-muted);
  font: 13px monospace;
}
[data-cell] rect {
  fill: #e8f0fa;
}
[data-cell] text {
  font-weight: bold;
  font-size: 16px;
  fill: #1c498f;
}
[data-cell='~'] rect,
[data-cell='@'] rect {
  fill: #a7dbff;
}
[data-cell='T'] rect {
  fill: #a4d5ba;
}
[data-cell='W'] rect {
  fill: #aed1ee;
}
[data-cell='P' i] rect,
[data-cell='B'] rect {
  fill: #ffda84;
}
.forest [data-cell='#'] rect {
  fill: #a4d5ba;
}
.forest [data-cell='*'] rect {
  fill: #ffda84;
}
.forest :is([data-cell='b'], [data-cell='H']) rect {
  fill: #d7cefb;
}
.forest :is([data-cell='1'], [data-cell='2'], [data-cell='3']) rect {
  fill: #aed1ee;
}
.forest text {
  font-size: 15px;
}
.switch {
  flex-wrap: wrap;
}
:is([data-cell='e'], [data-cell='s'], [data-cell='g']) text {
  fill: #a33345;
}
.origin {
  stroke: #255be7;
  --key: #255be7;
}
.target {
  stroke: #db5900;
  --key: #db5900;
}
figcaption {
  gap: 0.75rem;
  flex-wrap: wrap;
}
figcaption span::before {
  content: '';
  width: 0.8rem;
  height: 0.8rem;
  border: 2px solid var(--key);
  border-radius: 3px;
}
footer {
  justify-content: space-between;
  border-top: 1px solid var(--agp-border);
  padding-top: 0.85rem;
  margin-top: 1rem;
}
footer small {
  color: var(--agp-text-muted);
}
footer button {
  flex-shrink: 0;
}
@media (max-width: 700px) {
  .review {
    grid-template-columns: 100%;
    gap: 0.5rem;
  }
  .cases,
  p,
  dl {
    margin-bottom: 0.5rem;
  }
  .command {
    margin-bottom: 0.25rem;
  }
  dl,
  details {
    margin-top: 0.5rem;
  }
  footer {
    margin-top: 0.6rem;
    padding-top: 0.6rem;
    flex-wrap: wrap;
  }
  footer small {
    flex-basis: 100%;
  }
  footer button {
    flex-grow: 1;
  }
  .modes,
  .cases {
    gap: 0.15rem;
  }
  .modes small {
    flex-basis: 100%;
    margin-top: 0.25rem;
  }
  .modes button,
  .cases button,
  .switch button {
    font-size: 0.82rem;
    padding-inline: 0.4rem;
  }
  figure .switch {
    gap: 0.15rem;
  }
  .review {
    gap: 0.5rem;
  }
}
</style>
