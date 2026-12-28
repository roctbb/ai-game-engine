<template>
  <div class="check-tools">
    <div class="check-main">
      <button type="button" class="btn btn-outline-primary check-trigger" @click="run()">
        <AppIcon name="play" /> <span>Проверить<span class="check-word"> код</span></span>
      </button>
      <ActionMenu :items="checkActions" label="Варианты проверки" @select="chooseCheck">
        <AppIcon name="next" />
      </ActionMenu>
    </div>
    <div v-if="canAsk" class="auto">
      <label>
        <input type="checkbox" v-model="automatic" />
        Разбор в GeekClass · расходует токены
      </label>
      <details>
        <summary>Что отправится</summary>
        <small>При полной проверке с разбором в GeekClass уйдут весь файл, итоги, карта и до 4 сообщений print. Переписку видит преподаватель.</small>
      </details>
    </div>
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
        <button v-if="results.length" :aria-pressed="view === 'results' && !multi" @click="switchMode(false)">
          <span class="wide-mode">Один ход</span><span class="short-mode">Ход</span>
        </button>
        <button v-if="series.length" :aria-pressed="view === 'results' && multi" @click="switchMode(true)">
          <span class="wide-mode">{{ custom ? 'Повтор' : 'Несколько ходов' }}</span><span class="short-mode">{{ custom ? 'Повтор' : 'Серия' }}</span>
        </button>
        <button v-if="ui.editor" :aria-pressed="view === 'map'" @click="view = 'map'"><span class="wide-mode">Своя карта</span><span class="short-mode">Карта</span></button>
        <button :aria-pressed="view === 'history'" @click="view = 'history'">История</button>
        <div v-if="showReport" class="report-control">
          <button type="button" class="report-badge" :class="{ complete: completed === names.length }"
            :aria-label="'Итоги · ' + completed + ' из ' + names.length"
            :aria-expanded="reportOpen" :aria-controls="reportId" :aria-describedby="reportId + '-hint'"
            @click="reportOpen = !reportOpen">
            <span class="report-word">Итоги</span> <strong>{{ completed }}/{{ names.length }}</strong>
            <AppIcon name="next" />
          </button>
          <span :id="reportId + '-hint'" role="tooltip" class="report-tip">
            <template v-if="series.length < names.length">
              Проверено {{ series.length }} из {{ names.length }}. Пройдено {{ completed }}.
            </template>
            <template v-else>Пройдено {{ completed }} из {{ names.length }} сценариев.</template>
            {{ reportOpen ? 'Свернуть таблицу' : 'Показать результаты и изменения с прошлой проверки' }}
          </span>
        </div>
      </div>
      <p v-if="failure && view === 'results'" class="alert alert-warning" role="alert">{{ failure }}</p>
      <p v-if="storageIssue" class="text-muted">История доступна только до закрытия редактора.</p>
      <p v-if="clearFailed" role="alert">Браузер не смог удалить историю. Попробуйте ещё раз.</p>
      <div v-if="repeat && view === 'map'" class="mb-2">
        <button class="btn btn-outline-primary btn-sm" @click="run(repeat.plan)">
          Повторить «{{ repeat.name }}»
        </button>
      </div>
      <CheckMapEditor
        v-if="ui.editor && view === 'map'"
        :forest="forest"
        :role="character"
        :layout="layout"
        :names="ui.names"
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
        @repeat="run({ title: $event })"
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
        <div v-if="showReport" v-show="reportOpen" :id="reportId" class="report" role="region" aria-label="Итоги сценариев и изменения с прошлой проверки">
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
                  <button v-if="row.i >= 0" class="link" @click="selectReportRow(row.i)">{{ row.title }}</button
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
        </div>
        <template v-if="current">
          <div ref="detail" :class="{ review: current.error?.kind !== 'compile' }">
            <section aria-live="polite">
              <div v-if="cases.length > 1" class="case-picker" role="group" aria-label="Выбор ситуации">
                <button type="button" aria-label="Предыдущая ситуация" :disabled="!index" @click="select(multi, index - 1)">
                  <AppIcon name="previous" />
                </button>
                <label class="case-choice">
                  <strong>{{ current.title }}</strong>
                  <span>{{ index + 1 }}/{{ cases.length }}</span>
                  <AppIcon name="next" />
                  <select :value="index" aria-label="Ситуация" @change="select(multi, Number(($event.target as HTMLSelectElement).value))">
                    <option v-for="(turn, i) of cases" :key="i" :value="i">
                      {{ turn.error ? '! ' : turn.won ? '✓ ' : '' }}{{ turn.title }} · {{ i + 1 }} из {{ cases.length }}
                    </option>
                  </select>
                </label>
                <button type="button" aria-label="Следующая ситуация" :disabled="index >= cases.length - 1" @click="select(multi, index + 1)">
                  <AppIcon name="next" />
                </button>
              </div>
              <strong v-else class="d-block mb-2">{{ current.title }}</strong>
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
              <div class="switch" role="group" aria-label="Карта">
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
                <button type="button" :aria-pressed="zoomed" :aria-label="zoomed ? 'Уменьшить карту' : 'Увеличить карту'" @click="zoomed = !zoomed">
                  <AppIcon :name="zoomed ? 'restore' : 'expand'" />
                </button>
              </div>
              <div class="board-scroll" :class="{ zoomed }">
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
              </div>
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
              <span v-if="item.question"> · {{ item.question }}</span>
              <template v-if="item.reply">
                <div class="agp-markdown" v-html="renderMarkdown(item.reply.answer)" />
                <small v-if="item.reply.edit">{{ editLabel(item.reply.edit) }} · синтаксис проверен</small>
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
    </template>
    <template #footer>
      <footer v-if="!busy">
        <small v-if="view === 'results'">{{
          multi
            ? 'Бот помнит предыдущие ходы только внутри сценария.'
            : 'В каждой ситуации программа запускается заново. Остальные герои ждут.'
        }}</small>
        <button v-if="view !== 'results' || limited || failure" class="btn btn-outline-primary" @click="run()">
          Проверить всё{{ canAsk && automatic ? ' · разбор в GeekClass' : '' }}
        </button>
        <button v-if="view === 'results' && repeat" class="btn btn-outline-primary" @click="run(repeat.plan)">
          {{ limited || failure ? 'Повторить' : 'Повторить задачу' }}
        </button>
        <button class="btn btn-outline-primary" @click="close">К коду</button>
      </footer>
    </template>
  </LobbyDialog>
</template>

<script setup lang="ts">
import { computed, reactive, nextTick, onUnmounted, ref, useId, watch } from 'vue';
import turnCatalog from 'virtual:arena-turn-catalog';
import type { CheckGame, Turn, Point, Plan, CheckPlan } from '../lib/turnChecks/runChecks';
import { editLabel } from '../lib/tutor';
import { prepareTrial, testFix, type CheckReply, type Trial, type TrialResult } from '../lib/turnChecks/checkFix';
import { findings, inspect } from '../lib/turnChecks/analysis';
import { initial } from '../lib/turnChecks/layout';
import { change, previous, record, saveHistory, type Attempt } from '../lib/turnChecks/history';
import { renderMarkdown } from '../lib/markdown';
import ActionMenu from './ActionMenu.vue';
import CheckHistory from './CheckHistory.vue';
import CheckMapEditor from './CheckMapEditor.vue';
import { errorLabels, reviewContext, tutorCheck, type CheckAction, type ScenarioResult } from '../lib/turnChecks/tutorCheck';
import { casePosition, coords, diagnose, route, same } from '../lib/turnChecks/replay';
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
  practiceBusy?: boolean;
}>();
const ui = computed(() => turnCatalog.clients[props.game]);
const forest = computed(() => ui.value.editor === 'forest');
const full = ref(false);
const zoomed = ref(false);
const emit = defineEmits<{ line: [number]; practice: [] }>();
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
const remembered = { single: 0, multi: 0 };
function savedPosition(mode: boolean) {
  return mode
    ? casePosition(endings.value, remembered.multi)
    : casePosition(results.value, remembered.single);
}
function switchMode(mode: boolean) {
  reportOpen.value = false;
  if (mode === multi.value && view.value === 'results') return;
  select(mode, savedPosition(mode));
}
async function selectReportRow(i: number) {
  select(true, i);
  reportOpen.value = false;
  await nextTick();
  detail.value?.querySelector<HTMLSelectElement>('.case-choice select')?.focus();
}
function select(mode: boolean, i: number) {
  view.value = 'results';
  selected.value = undefined;
  multi.value = mode;
  index.value = i;
  seek(Math.max(0, frames.value.length - 1));
  const t = current.value;
  if (t?.scenario && !custom.value) remembered.multi = t.scenario.index;
  else if (t?.single != null) remembered.single = t.single;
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
const reportId = useId();
const reportOpen = ref(false);
const showReport = computed(() => view.value === 'results' && !custom.value && names.value.length > 0 &&
  (series.value.length > 0 || !!failure.value));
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
  const actionLabel = action === 'fix' ? 'Показать исправление' : turn.error ? 'Объяснить ошибку' : 'Объяснить ход';
  const item = reactive<Reply>({
    turn, question: scenarios ? 'Разбор проверок' : action ? actionLabel : question.value,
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
const checkActions = computed(() => [
  { id: 'all', label: 'Проверить все ситуации' },
  ...(ui.value.editor ? [{ id: 'map', label: 'Своя карта' }] : []),
  { id: 'history', label: 'История проверок' },
  { id: 'practice', label: 'Проверить с ботами', disabled: props.practiceBusy },
]);
function chooseCheck(id: string) {
  if (id === 'all') return void run();
  if (id === 'practice') return emit('practice');
  view.value = id === 'map' ? 'map' : 'history';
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
watch(() => props.scope, () => {
  remembered.single = remembered.multi = 0;
  multi.value = false;
});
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
async function run(plan?: CheckPlan) {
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
  zoomed.value = false;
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
  select(mode, failure.value ? Math.max(0, list.length - 1) : savedPosition(mode));
  reportOpen.value = Boolean(failure.value);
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
.check-main { display: inline-flex; align-items: stretch; background: var(--agp-surface); border-radius: .5rem; }
.check-main .check-trigger { border-radius: .5rem 0 0 .5rem; gap: .3rem; }
.check-main :deep(.arena-menu-trigger) {
  color: var(--agp-primary); border-radius: 0 .5rem .5rem 0; border-left: none;
  border-color: var(--agp-border); min-width: 2rem; height: auto;
}
.check-main :deep(.arena-menu-trigger:is(:hover, :focus-visible, [aria-expanded="true"])) {
  color: var(--agp-primary); background: var(--agp-primary-soft);
}
.check-main :deep(.arena-menu-trigger svg) { width: 1rem; height: 1rem; transform: rotate(90deg); }
.check-main :deep(.arena-menu-trigger[aria-expanded="true"] svg) { transform: rotate(-90deg); }
.auto { font-size: .79rem; display: flex; flex-wrap: wrap; column-gap: .6rem; align-items: baseline; }
.auto label { display: flex; gap: .4rem; align-items: center; cursor: pointer; }
.auto details { margin: 0; }
.auto details[open] { flex-basis: 100%; }
.auto small { color: var(--agp-text-muted); }
@media (max-width: 700px) {
  .check-word { display: none; }
  .check-main .check-trigger { flex: 1 1 auto; }
  .check-main :deep(.arena-menu-trigger) { flex: 0 0 2.4rem; }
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
  padding: 0.45rem 0;
}
.response + .response {
  border-top: 1px solid var(--agp-border);
}
.response .agp-markdown {
  margin: 0.35rem 0;
}
.response .agp-markdown :deep(p:last-child) {
  margin-bottom: 0;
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
  max-height: 20rem;
  white-space: pre;
  overflow: auto;
  margin: 0.5rem 0;
  padding: 0.65rem;
  border: 1px solid var(--agp-border);
  border-radius: 0.5rem;
}
@media (max-width: 480px) {
  .feedback form {
    flex-wrap: wrap;
  }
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
.switch {
  flex-wrap: wrap;
  gap: 0.25rem;
}
.modes {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.35rem;
  margin-bottom: 0.65rem;
}
.report-control {
  position: relative;
  margin-left: auto;
}
.modes .report-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: .35rem;
  min-height: 32px;
  padding: .3rem .6rem;
  font-size: .82rem;
  font-weight: 500;
  color: var(--agp-primary);
  background: var(--agp-primary-soft);
  border-radius: 2rem;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.modes .report-badge.complete { background: var(--arena-success-soft); color: var(--agp-success); }
.report-badge svg { width: .9rem; height: .9rem; transform: rotate(90deg); }
.report-badge[aria-expanded="true"] svg { transform: rotate(-90deg); }
.report-badge:is(:focus-visible, :hover, [aria-expanded="true"]) { box-shadow: inset 0 0 0 1px currentColor; }
.report-tip {
  position: absolute;
  z-index: 4;
  right: 0;
  top: calc(100% + .35rem);
  width: min(16rem, 72vw);
  background: var(--agp-text);
  color: var(--agp-surface);
  font-size: .8rem;
  line-height: 1.4;
  padding: .55rem .7rem;
  border-radius: .55rem;
  visibility: hidden;
  pointer-events: none;
}
.report-badge[aria-expanded="false"]:focus-visible + .report-tip { visibility: visible; }
@media (hover: hover) {
  .report-badge[aria-expanded="false"]:hover + .report-tip { visibility: visible; transition: visibility 0s .25s; }
}
.modes button,
.switch button {
  background: transparent;
  color: var(--agp-text-muted);
  font-weight: 600;
  padding: 0.45rem 0.65rem;
  border: none;
  border-radius: 0.5rem;
}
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
  color: var(--arena-on-primary);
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
.short-mode { display: none; }
.switch button :deep(svg) { width: 1.1rem; height: 1.1rem; margin: 0; }
.board-scroll { max-width: 100%; overflow: auto; }
.board-scroll.zoomed { max-height: 60dvh; }
.board-scroll.zoomed svg { width: max(160%, 36rem); max-height: none; }
@media (min-width: 701px) {
  .board-scroll:not(.zoomed) svg {
    max-height: clamp(15rem, calc(100dvh - 29.5rem), 29rem);
  }
}
@media (max-width: 700px) {
  .short-mode { display: inline; }
  .wide-mode { display: none; }
  .modes button { flex: 1 1 auto; min-height: 40px; }
  .review section { display: contents; }
  .review section > :is(dl, details) { order: 2; }
  .review .outcome + dl { margin: 0; }
  .board-scroll:not(.zoomed) svg { max-height: clamp(13rem, calc(100dvh - 35rem), 22rem); }
  .switch button { min-height: 40px; }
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
  justify-content: flex-end;
  border-top: 1px solid var(--agp-border);
  padding-top: 0.65rem;
  margin-top: 0.5rem;
  flex-wrap: wrap;
}
footer small {
  color: var(--agp-text-muted);
  flex: 1;
  font-size: .79rem;
  line-height: 1.35;
}
.case-picker {
  display: grid;
  grid-template-columns: 2.15rem minmax(0, 1fr) 2.15rem;
  align-items: stretch;
  gap: .25rem;
  margin-bottom: .8rem;
}
.case-picker button, .case-choice {
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--agp-border);
  background: var(--agp-surface);
  color: var(--agp-text);
  border-radius: .5rem;
  min-height: 36px;
  padding: .3rem;
}
.case-picker button:disabled { background: var(--agp-surface-soft); color: var(--agp-text-muted); opacity: .6; }
.case-picker button:not(:disabled):hover, .case-choice:hover { background: var(--agp-primary-soft); }
.case-choice { position: relative; gap: .4rem; padding-inline: .5rem; font-size: .86rem; line-height: 1.25; }
.case-choice strong { flex: 1; overflow-wrap: anywhere; }
.case-choice span { font-variant-numeric: tabular-nums; color: var(--agp-text-muted); }
.case-choice svg { transform: rotate(90deg); width: .9rem; }
.case-choice select { position: absolute; inset: 0; width: 100%; height: 100%; cursor: pointer; opacity: 0; }
.case-choice:focus-within { outline: 2px solid var(--agp-primary); outline-offset: 1px; }
@media (max-width: 380px) {
  .report-word { display: none; }
  .modes .report-badge { min-width: 3.2rem; }
}
@media (min-width: 701px) and (max-height: 800px) {
  .modes, .report { margin-block: 0 .4rem; }
  .modes button { font-size: .88rem; padding: .38rem .5rem; }
  .review { font-size: .9rem; }
  .review p, .review dl { margin-block: .4rem; }
  .outcome, .issue { padding: .6rem; }
}
footer button {
  max-width: 100%;
}
@media (max-width: 700px) {
  .review {
    grid-template-columns: 100%;
    gap: 0.5rem;
  }
  .case-picker { margin-bottom: 0; grid-template-columns: 2.6rem minmax(0, 1fr) 2.6rem; }
  .case-picker button, .case-choice { min-height: 42px; }
  .review section { font-size: .86rem; }
  .outcome, .issue { padding: .55rem; }
  .report { font-size: .8rem; margin-block: 0 .5rem; }
  .modes { margin-bottom: .45rem; }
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
    min-height: 40px;
    font-size: .86rem;
    padding-inline: .5rem;
  }
  .modes {
    gap: 0.15rem;
  }
  .modes .report-badge { gap: .2rem; min-height: 38px; font-size: .78rem; padding-inline: .5rem; }
  .modes .report-badge svg { width: .7rem; }
  .modes > button { padding-inline: .26rem !important; }
  .report table { font-size: .76rem; overflow-wrap: anywhere; }
  .modes button,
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
