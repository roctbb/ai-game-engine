<template>
  <button ref="trigger" v-if="available" v-show="!open" type="button" class="tutor-trigger"
    :title="tutorName" :aria-label="tutorName" :aria-expanded="open" @click="toggle()">
    <img src="/rostislop.webp" alt="" width="42" height="42" />
    <span v-if="unread || pending" role="status" :class="{waiting: pending}" :aria-label="pending ? waitingLabel : 'Новый ответ'" />
  </button>
  <Teleport to="body">
    <button v-if="available && selectionButton" type="button" class="tutor-selection"
      :style="selectionButton.style" @mousedown.prevent @click="attach" title="Спросить Нейрослава о выделении" aria-label="Спросить Нейрослава о выделении">
      <img src="/rostislop.webp" alt="" width="28" height="28" />
    </button>
    <Transition name="tutor-slide">
    <aside v-if="open" class="tutor" :style="style" :aria-label="tutorName"
      :role="size.mobile ? 'dialog' : 'complementary'" :aria-modal="size.mobile || undefined" @keydown.esc.stop="close">
      <button v-if="!size.mobile" type="button" class="tutor-divider" role="separator" aria-orientation="vertical"
        aria-label="Ширина помощника" :aria-valuemin="size.min" :aria-valuemax="size.max"
        :aria-valuenow="size.width" :aria-valuetext="size.width + ' пикселей'"
        title="Потяните за край или используйте стрелки. Двойной щелчок вернёт исходную ширину."
        @pointerdown="start" @pointermove="move" @lostpointercapture="finish" @dblclick="reset" @keydown="resize" />
      <header>
        <img src="/rostislop.webp" alt="" width="38" height="38" />
        <div class="chat-title">
          <strong>{{ tutorName }}</strong>
          <small v-if="pending" class="waiting-label" role="status">{{ waitingLabel }}</small>
          <small v-else :title="context">{{ context }}</small>
        </div>
        <button type="button" class="header-button" aria-label="О чате" title="О чате"
          :aria-expanded="showInfo" @click="showInfo = !showInfo"><AppIcon name="info" /></button>
        <button type="button" class="header-button" aria-label="Свернуть помощника" @click="close">
          <AppIcon name="close" />
        </button>
        <small v-if="showInfo" class="chat-info">
          {{ modes[mode] }}. {{ automatic ? (standalone
            ? 'Можно спрашивать о правилах и просить примеры Python. Черновик не подключён.'
            : 'На любой вкладке можно спросить о правилах и коде. Для разбора твоей программы Арена приложит к вопросу текущий файл, включая несохранённые правки.')
            : standalone ? 'Без кода и данных хода.' : runId
            ? 'В GeekClass уйдёт код выбранного запуска.'
            : 'С вопросом в GeekClass уйдёт весь открытый файл, включая несохранённые правки.' }}
          <template v-if="attached">
            К разбору кода добавятся итоги последней проверки. По кнопке из проверки отправятся и карта хода, и до четырёх сообщений print.
          </template>
          {{ lobbyId ? 'Преподаватель видит переписку.' : '' }}
          <span v-if="selected">Выделены строки {{ selected.join('–') }}</span>
        </small>
      </header>
      <div ref="feed" class="conversation" aria-live="polite" tabindex="-1">
        <p v-if="!history.length && !pending" class="answer">{{ greeting }}</p>
        <article v-for="item in history" :key="item.request_id || item.created_at">
          <div class="question">
            <small v-if="item.run_id">{{ roleLabel(item.character || item.slot) }} · {{ item.tick != null ? 'Кадр ' + item.tick : 'Код запуска' }}</small>
            <small v-if="item.focus_lines && !item.question.startsWith('Строки ' + item.focus_lines.join('–'))">Строки {{ item.focus_lines.join("–") }}</small>
            <div>{{ item.question }}</div>
          </div>
          <div class="answer">
            <small v-if="item.guided">Общая подсказка</small>
            <div v-html="renderMarkdown(item.answer)" />
            <small v-if="item.edit">{{ editLabel(item.edit) }} в разобранной версии</small>
            <pre v-if="item.example"><code><template v-for="(line, n) in codeLines(item.example)" :key="n">{{ n ? '\n' : '' }}<span
              class="code-line" :style="{ '--indent': line.indent + 'ch' }"><span
                v-for="(part, i) in line.parts" :key="i" :class="part.className">{{ part.text }}</span></span></template></code></pre>
            <template v-for="title in item.sources" :key="title">
              <details v-if="chapters[title]" class="rule" @toggle="revealRule">
                <summary><AppIcon name="book" /><span>{{ title }}</span><AppIcon name="next" /></summary>
                <div v-html="renderMarkdown(chapters[title])" />
              </details>
            </template>
            <div v-if="item.line || (item.tick != null && sameRun(item)) || offerFix(item)" class="choices mt-2">
              <button v-if="item.line && canJump(item)" type="button" class="btn btn-sm btn-outline-primary" @click="jump(item.line)">К строке {{ item.line }}</button>
              <small v-else-if="item.line">Строка {{ item.line }} в разобранной версии</small>
              <button v-if="item.tick != null && sameRun(item)" type="button" class="btn btn-sm btn-outline-primary" @click="seek(item.tick)">К кадру {{ item.tick }}</button>
              <button v-if="offerFix(item)" type="button" class="btn btn-sm btn-outline-primary"
                :disabled="waiting" @click="askFix">Показать исправление</button>
            </div>
            <CheckTrial v-if="canFixCheck && character && canJump(item) && item.edit && item.example && submitted?.context?.trial"
              :game="submitted.context.game" :character="character" :code="code" :reply="item"
              :trial="submitted.context.trial" :title="submitted.context.check.title" />
          </div>
        </article>
        <div v-if="pending" class="question">{{ pending }}</div>
        <div v-if="pending && !error" class="typing" aria-hidden="true">
          <span></span><span></span><span></span>
        </div>
      </div>
      <form @submit.prevent="send()">
        <div v-if="attached" class="check-context">
          <span :title="attached.check.title">Проверка · {{ attached.check.title }}<template v-if="attached.check.turn_number"> · ход {{ attached.check.turn_number }}</template></span>
          <button type="button" aria-label="Убрать результаты проверки" title="Убрать результаты проверки"
            @click="detach"><AppIcon name="close" /></button>
        </div>
        <textarea v-model="question" ref="input" class="form-control" rows="1" maxlength="1200"
          aria-label="Вопрос помощнику" placeholder="Напиши свой вопрос…"
          @keydown.enter="handleEnter"></textarea>
        <button type="submit" class="btn btn-primary" aria-label="Спросить" title="Спросить (Enter). Новая строка — Shift + Enter"
          :disabled="!!pending || !question.trim()"><AppIcon name="plane" /></button>
        <p v-if="error" role="alert" class="text-danger mb-0">
          {{ error }}
          <button v-if="retryAction" type="button" class="btn btn-sm btn-outline-primary" @click="send(retryAction)">
            Отправить снова
          </button>
        </p>
        <small v-else-if="limits?.reason && !pending">{{ limits.reason }}</small>
      </form>
    </aside>
    </Transition>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue';
import { ApiError, request, type TutorMode } from '../lib/api';
import { useSessionStore } from '../stores/session';
import { useTutorDrawer } from '../lib/useTutorDrawer';
import { codeLines, editLabel, tutorScope, type Turn } from '../lib/tutor';
import { chatCheck, type CheckContext } from '../lib/turnChecks/checkContext';
import CheckTrial from './CheckTrial.vue';
import { renderMarkdown } from '../lib/markdown';
import AppIcon from './AppIcon.vue';

const props = defineProps<{
  gameId: string; lobbyId?: string; slot: string; character?: string; code: string;
  runId?: string; tick?: number; policy?: string | null; selection?: () => [number, number] | undefined;
  rulesOnly?: boolean; outsideEditor?: boolean; prompt?: { question: string };
}>();
const emit = defineEmits<{ line: [number]; pause: []; seek: [number]; prepared: []; mode: [TutorMode] }>();
const tutorName = 'Нейрослав';
const session = useSessionStore();
const modes = { off: '', learn: 'Учебный режим', debug: 'Только отладка', reference: 'Только справка' };
const mode = ref<TutorMode>('off');
const path = computed(() => (props.lobbyId ? '/lobbies/' + props.lobbyId : '/single-tasks/' + props.gameId) + '/tutor');
const roleTitles = ref<Record<string, string>>({});
function roleLabel(key: string) {
  return roleTitles.value[key] || key;
}
const open = ref(false), question = ref(''), pending = ref(''), error = ref('');
const waitingLabel = computed(() => error.value ? 'Проверяю связь…' : 'печатает…');
const trigger = ref<HTMLButtonElement>();
const showInfo = ref(false);
const { size, style, start, move, finish, resize, reset } = useTutorDrawer(open, trigger);
const input = ref<HTMLTextAreaElement>(), feed = ref<HTMLElement>();
const history = ref<Turn[]>([]), unread = ref(false);
const recent = shallowRef<CheckContext>();
const submitted = shallowRef<{ id: string; code: string; context?: CheckContext; action?: 'ask' | 'fix' }>();
const chapters = ref<Record<string,string>>({});
const limits = ref<{reason?: string | null}>();
const scope = computed(() => tutorScope(mode.value, props));
const automatic = computed(() => scope.value.automatic);
const noEditor = computed(() => scope.value.noEditor);
const available = computed(() => mode.value !== 'off' && !(noEditor.value && mode.value === 'debug'));
const standalone = computed(() => scope.value.standalone);
const context = computed(() => {
  if (automatic.value) {
    const role = props.character && roleLabel(props.character);
    return role ? 'Правила и код · ' + role : 'Правила и Python';
  }
  if (standalone.value) return props.rulesOnly ? 'Правила · без кода' : 'Справка · без кода';
  const role = roleLabel(props.character || props.slot);
  if (props.runId) return 'Код запуска · ' + role + (props.tick != null ? ' · кадр ' + props.tick : '');
  return (props.code.trim() ? 'Текущий код' : 'Пустой файл') + ' · ' + role;
});
const selected = computed(() => !standalone.value && !props.outsideEditor ? props.selection?.() : undefined);
const greeting = computed(() => {
  if (mode.value === 'debug') return 'Что должно было произойти и что получилось? Давай найдём, где проверить код.';
  if (automatic.value && standalone.value) return 'Спроси о правилах игры или опиши, какую функцию на Python хочешь написать.';
  if (standalone.value) return 'Спрашивай о правилах своими словами. Могу разобрать ситуацию по шагам и объяснить на примере.';
  return 'Привет! Спроси о правилах или опиши, что должен делать бот. Я помогу написать функцию, исправить условие и проверить результат.';
});
function sameRun(item: Turn) { return item.run_id === props.runId && item.slot === props.slot; }
function canJump(item: Turn) {
  if (standalone.value) return false;
  if (item.run_id) return sameRun(item);
  return !props.runId && item.slot === props.slot && (item.character ?? undefined) === props.character
    && submitted.value?.id === item.request_id && submitted.value.code === props.code;
}
let revision = 0, limitsRequest = 0;
async function refreshLimits() {
  const token = ++limitsRequest;
  try {
    const data = await request<typeof limits.value>(path.value + '/limits');
    if (token === limitsRequest) limits.value = data;
  } catch { if (token === limitsRequest) limits.value = undefined; }
}
async function scroll() {
  await nextTick();
  const el = feed.value;
  if (!el) return;
  const last = el.querySelector<HTMLElement>('article:last-of-type .answer');
  el.scrollTop = el.scrollHeight;
  if (last && !pending.value) {
    const top = last.getBoundingClientRect().top - el.getBoundingClientRect().top;
    if (top < 10) el.scrollTop += top - 10;
  }
}
function revealRule(event: Event) {
  const rule = event.currentTarget as HTMLDetailsElement;
  const panel = feed.value;
  if (!rule.open || !panel) return;
  const rect = rule.getBoundingClientRect();
  const bounds = panel.getBoundingClientRect();
  const overflow = rect.bottom - bounds.bottom + 12;
  if (overflow > 0) panel.scrollTop += Math.max(0, Math.min(overflow, rect.top - bounds.top - 12));
}
function close() {
  if (!open.value) return;
  open.value = false;
  showInfo.value = false;
  void nextTick(() => trigger.value?.focus({ preventScroll: true }));
}
async function jump(line: number) {
  if (size.value.mobile) { close(); await nextTick(); }
  emit('line', line);
}
function seek(tick: number) {
  if (size.value.mobile) close();
  emit('seek', tick);
}
async function toggle(focusInput = true) {
  if (open.value) return close();
  emit('pause');
  open.value = true;
  unread.value = false;
  if (focusInput) void refreshLimits();
  await scroll();
  (focusInput ? input : feed).value?.focus({ preventScroll: true });
}
const storageKey = computed(() => 'arena.tutor.' + session.externalUserId + path.value);
let timer: number | undefined;
let activeKey = '';
let waitingId = '';
let sending = false;
function remember() {
  if (!activeKey || activeKey !== storageKey.value) return;
  try {
    sessionStorage.setItem(activeKey, JSON.stringify({
      open: open.value, question: question.value, unread: unread.value, waitingId,
    }));
  } catch { /* Optional storage. */ }
}
watch([open, question, unread], remember, { flush: 'sync' });
function poll(token: number, delay = 1400) {
  window.clearTimeout(timer);
  timer = window.setTimeout(() => refresh(token), delay);
}
interface Thread {
  mode: TutorMode; history: Turn[]; chapters?: Record<string, string>; role_titles?: Record<string, string>;
  job?: { request_id: string; question: string; error?: string };
}
async function refresh(token: number, initial = false) {
  try {
    const data = await request<Thread>(path.value + (!initial && waitingId ? '?waiting_for=' + waitingId : ''));
    if (token !== revision) return;
    mode.value = data.mode;
    emit('mode', data.mode);
    if (!available.value) { activeKey = ''; close(); return; }
    if (pending.value) error.value = '';
    if (!initial && data.job && !data.job.error && data.job.request_id === waitingId) {
      poll(token);
      return;
    }
    history.value = data.history;
    chapters.value = data.chapters ?? {};
    roleTitles.value = data.role_titles ?? {};
    if (initial) {
      try {
        const saved = JSON.parse(sessionStorage.getItem(storageKey.value) || '{}');
        question.value = saved.question || '';
        waitingId = saved.waitingId || '';
        unread.value = !!saved.unread && !saved.open;
        if (saved.open) { emit('pause'); open.value = true; }
      } catch { /* Optional storage. */ }
      activeKey = storageKey.value;
    }
    const job = data.job;
    if (job && !job.error) {
      waitingId = job.request_id;
      pending.value = job.question;
      poll(token);
    } else {
      const completed = waitingId && data.history.find(item => item.request_id === waitingId);
      if (completed) {
        unread.value = !open.value;
      } else if (job?.error && waitingId === job.request_id) {
        error.value = job.error;
        if (job.request_id !== submitted.value?.id || !submitted.value.action) {
          if (!question.value) question.value = job.question;
          else error.value += ' Вопрос — ' + job.question;
        }
        unread.value = !open.value;
      }
      pending.value = waitingId = '';
      if (open.value) void refreshLimits();
    }
    remember();
    if (initial || !pending.value) await scroll();
  } catch {
    if (token === revision && pending.value) {
      error.value = 'Проверяю связь. Повторно отправлять вопрос не нужно.';
      poll(token, 3500);
    }
  }
}
watch([path, () => props.policy, () => session.sessionId, availableContext], () => {
  const token = ++revision;
  ++limitsRequest;
  window.clearTimeout(timer);
  activeKey = waitingId = '';
  sending = false;
  close();
  pending.value = question.value = error.value = '';
  mode.value = 'off';
  history.value = [];
  submitted.value = recent.value = limits.value = undefined;
  unread.value = false;
  if (availableContext() && session.role === 'student' && session.provider === 'geekclass') void refresh(token, true);
}, { immediate: true });
function availableContext() { return !!props.slot && !(noEditor.value && props.policy === 'debug'); }
watch(noEditor, () => {
  if (mode.value === 'debug') void refresh(++revision, true);
});
watch([available, () => props.prompt], async ([ready, prompt]) => {
  if (!ready || !prompt) return;
  emit('prepared');
  if (!open.value) await toggle();
  if (!question.value) {
    question.value = prompt.question;
    input.value?.focus();
  }
}, { flush: 'post' });
function handleEnter(event: KeyboardEvent) {
  if (event.shiftKey || event.isComposing) return;
  event.preventDefault();
  void send();
}
const selectionButton = ref<{ style: Record<string, string>; quote: string }>();
function clearSelection() { selectionButton.value = undefined; }
function updateSelection() {
  clearSelection();
  const sel = window.getSelection();
  if (!available.value || (open.value && size.value.mobile) || !sel?.rangeCount || sel.isCollapsed) return;
  const range = sel.getRangeAt(0);
  const el = range.commonAncestorContainer;
  const parent = el instanceof Element ? el : el.parentElement;
  const code = !!parent?.closest('.cm-content') && selected.value;
  if (!code && !parent?.closest('.agp-markdown')) return;
  const rect = Array.from(range.getClientRects()).find(r => r.width && r.top >= 0)
    ?? range.getBoundingClientRect();
  const right = open.value && !size.value.mobile ? window.innerWidth - size.value.width : window.innerWidth;
  if (!rect.width) return;
  selectionButton.value = { style: {
    left: Math.max(4, Math.min(rect.right, right - 50)) + 'px',
    top: (rect.top < 48 ? rect.bottom + 5 : rect.top - 41) + 'px',
  }, quote: code ? 'Строки ' + selected.value!.join('–') : '«' + sel.toString().trim().slice(0, 600) + '»' };
}
async function attach() {
  if (!selectionButton.value) return;
  const quote = selectionButton.value.quote;
  clearSelection();
  if (!open.value) await toggle();
  question.value = (question.value + (question.value ? '\n' : '') + quote + '\n').slice(0, 1200);
  input.value?.focus();
}
onMounted(() => {
  document.addEventListener('selectionchange', updateSelection);
  document.addEventListener('scroll', clearSelection, true);
});
onBeforeUnmount(() => {
  ++revision;
  window.clearTimeout(timer);
  document.removeEventListener('selectionchange', updateSelection);
  document.removeEventListener('scroll', clearSelection, true);
});
const canAskCheck = computed(() => available.value && !!props.lobbyId && !standalone.value && !props.runId);
const attached = computed(() => canAskCheck.value && !selected.value ? recent.value : undefined);
function detach() {
  recent.value = undefined;
  input.value?.focus({ preventScroll: true });
}
const canFixCheck = computed(() => canAskCheck.value && mode.value === 'learn');
const waiting = computed(() => !!pending.value);
const retryAction = computed(() => {
  const sent = submitted.value;
  if (waiting.value || !canAskCheck.value || !sent?.action || sent.context !== recent.value) return;
  if (sent.action === 'fix' && !canFixCheck.value) return;
  return sent.action;
});
watch([() => props.code, () => props.slot, () => props.character, () => props.gameId, () => props.runId, mode], () => {
  recent.value = submitted.value = undefined;
});
function rememberCheck(context?: CheckContext) {
  recent.value = canAskCheck.value ? context : undefined;
}
function askCheck(context: CheckContext) {
  if (!canAskCheck.value || waiting.value || sending) return;
  rememberCheck(context);
  showInfo.value = false;
  if (!open.value) void toggle(false);
  else void nextTick(() => feed.value?.focus({ preventScroll: true }));
  void send('ask');
}
function offerFix(item: Turn) {
  return canFixCheck.value && canJump(item) && submitted.value?.action === 'ask'
    && !!submitted.value.context && !item.edit && !item.guided;
}
function askFix() {
  if (canFixCheck.value && submitted.value?.action === 'ask' && submitted.value.context) void send('fix');
}
defineExpose({ canAskCheck, waiting, rememberCheck, askCheck });

async function send(action?: 'ask' | 'fix') {
  if (sending || pending.value) return;
  const focus = action ? undefined : selected.value;
  let context = !action ? attached.value : canAskCheck.value
    ? (action === 'fix' ? submitted.value?.context : recent.value) : undefined;
  const prompt = action === 'fix' ? context?.fixQuestion : action ? context?.question : question.value.trim();
  if (!prompt) return;
  const { slot, character } = props;
  const { intent, hasDraft, preview } = scope.value.plan(prompt, !!action || !!focus);
  let source = hasDraft ? props.code : undefined;
  emit('pause');
  const token = revision;
  sending = true;
  waitingId = '';
  pending.value = prompt;
  error.value = '';
  void scroll();
  try {
    if (preview) {
      // Only a question about the current program needs its contents. This
      // request runs locally in Arena and never creates a paid tutor job.
      const plan = await request<{ draft: boolean }>(path.value + '/context', {
        method: 'POST', body: JSON.stringify(preview),
      });
      if (token !== revision) return;
      if (slot !== props.slot || character !== props.character || !automatic.value ||
        (plan.draft && source !== props.code)) {
        pending.value = '';
        error.value = 'Контекст изменился. Проверь вопрос и отправь его снова.';
        return;
      }
      if (!plan.draft) {
        source = undefined;
        context = undefined;
      } else if (context !== recent.value) context = undefined;
    }
    if (source && source.length > 16000 && Array.from(source).length > 16000) {
      pending.value = '';
      error.value = 'Для разбора доступно до 16 000 символов кода.';
      return;
    }
    waitingId = crypto.randomUUID();
    submitted.value = source !== undefined ? { id: waitingId, code: source, context, action } : undefined;
    if (!action && question.value.trim() === prompt) question.value = '';
    remember();
    await request(path.value + '/jobs', { method: 'POST', body: JSON.stringify({
      request_id: waitingId, question: prompt, intent,
      focus_lines: focus, slot, character,
      check: context ? chatCheck(context, action ?? 'context') : undefined,
      run_id: standalone.value ? undefined : props.runId, tick: !standalone.value && props.runId ? props.tick : undefined,
      code: source,
    }) });
    if (token === revision) poll(token, 450);
  } catch (e) {
    if (token !== revision) return;
    error.value = e instanceof ApiError && e.status < 500 && e.details && !e.details.includes('[object Object]')
      ? e.details : 'Нейрослав временно недоступен. Попробуй позже.';
    if (!action && question.value.trim() !== prompt) {
      if (!question.value) question.value = pending.value;
      else error.value += ' Вопрос — ' + pending.value;
    }
    pending.value = waitingId = '';
    unread.value = !open.value;
    remember();
  } finally { if (token === revision) sending = false; }
}
</script>
<style scoped>
.tutor-trigger { white-space: nowrap; flex: none; }
.tutor {
  --wallpaper: radial-gradient(ellipse at 0% 95%, #d2e8dd, transparent 75%),
    linear-gradient(140deg, #dae7ef, #cddfe3 52%, #d4e4e6);
  --outgoing: #d7f6d2;
  --incoming: var(--agp-surface);
  --chat-accent: #1c739f;
  --chat-paper: #edf5f9;
  --pattern-opacity: .16;
  position: fixed; top: 0; right: 0; height: 100dvh; z-index: 1060;
  display: grid; grid-template-rows: auto minmax(0, 1fr) auto; grid-template-columns: minmax(0, 1fr);
  color: var(--agp-text); background: var(--agp-surface); border-left: 1px solid var(--agp-border);
  box-shadow: -4px 0 18px #1423370d;
}
.tutor-divider {
  position: absolute; z-index: 1; left: -6px; top: 0; width: 12px; height: 100%;
  border: 0; padding: 0; background: transparent; cursor: col-resize; touch-action: none; user-select: none;
}
.tutor-divider::before {
  content: ''; position: absolute; top: 50%; left: 3px; width: 5px; height: 50px;
  transform: translateY(-50%); background: var(--agp-text-muted); border-radius: 6px;
}
.tutor-divider:is(:hover, :focus-visible, :active)::before { background: var(--agp-primary); }
.tutor-slide-enter-active, .tutor-slide-leave-active { transition: transform 200ms ease; }
.tutor-slide-enter-from, .tutor-slide-leave-to { transform: translateX(100%); }
@media (prefers-reduced-motion: reduce) {
  .tutor-slide-enter-active, .tutor-slide-leave-active { transition: none; }
}
@media (max-width: 959px) {
  .tutor { border-left: 0; padding-bottom: env(safe-area-inset-bottom); }
  :global(body:has(.tutor)) { overflow: hidden; }
}
.tutor header, .choices { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.tutor header { padding: 8px 10px 8px 14px; gap: 8px; border-bottom: 1px solid var(--agp-border); }
.tutor header strong { font-size: 15px; }
.tutor small { display: block; color: var(--agp-text-muted); font-size: 12px; }
.tutor header small { line-height: 17px; }
.chat-title { flex: 1; min-width: 0; }
.chat-title small { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.chat-title .waiting-label { color: var(--chat-accent); font-weight: 500; }
.tutor::before, .tutor::after {
  content: '';
  position: absolute;
  inset: 0;
  pointer-events: none;
  z-index: -1;
}
.tutor::before { background: var(--wallpaper); }
.tutor::after { background: url('../assets/tutor-pattern.svg') repeat; opacity: var(--pattern-opacity); }
.tutor header { background: var(--agp-surface); }
.conversation {
  overflow: auto;
  overscroll-behavior: contain;
  padding: 16px;
  overflow-wrap: anywhere;
  font-size: 14px;
  line-height: 1.48;
}
.conversation article + article, .conversation article + .question { margin-top: 14px; }
.question, .answer, .typing {
  position: relative;
  width: fit-content;
  max-width: min(93%, 62ch);
  margin: 0;
  padding: 9px 13px;
  border-radius: 16px 16px 16px 4px;
  box-shadow: 0 1px 2px #173a4b20;
  background: var(--incoming);
}
.question {
  max-width: min(86%, 58ch);
  white-space: pre-wrap;
  margin: 0 0 8px auto;
  border-radius: 16px 16px 4px;
  background: var(--outgoing);
}
.question::after, .answer::before {
  content: '';
  position: absolute;
  bottom: 0;
  width: 9px;
  height: 12px;
}
.question::after {
  right: -5px;
  background: var(--outgoing);
  clip-path: polygon(0 0, 40% 0, 49% 45%, 70% 76%, 100% 100%, 0 100%);
}
.answer::before {
  left: -5px;
  background: var(--incoming);
  clip-path: polygon(100% 0, 60% 0, 51% 45%, 30% 76%, 0 100%, 100% 100%);
}
.answer :deep(pre) {
  white-space: pre;
  tab-size: 4;
  overflow: auto;
  margin: 8px 0 0;
  padding: 10px;
  font-size: 13px;
  background: var(--agp-surface-soft);
  border-radius: 8px;
}
.code-line {
  display: inline-block;
  vertical-align: top;
  width: 100%;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  padding-left: min(var(--indent), 42%);
  text-indent: calc(-1 * min(var(--indent), 42%));
}
.answer :deep(:not(pre) > code) {
  padding: 1px 3px;
  border-radius: 4px;
  color: var(--chat-accent);
  background: var(--chat-paper);
}
.tutor form {
  padding: 6px 12px 12px; display: grid; align-items: end; gap: 8px;
  grid-template-columns: minmax(0, 1fr) 44px;
  max-height: 55dvh; overflow: auto;
}
.tutor form > :is(p, small) {
  grid-column: 1 / -1;
  background: var(--incoming);
  padding: 6px 12px;
  border-radius: 12px;
}
.check-context {
  grid-column: 1 / -1; display: flex; align-items: center; gap: .2rem;
  justify-self: start; max-width: 100%; min-width: 0; border-radius: 1rem;
  padding-left: .65rem; background: var(--agp-primary-soft); color: var(--agp-primary); font-size: .78rem;
}
.check-context span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.check-context button { flex-shrink: 0; border: 0; border-radius: 50%; width: 32px; height: 32px;
  color: inherit; background: transparent; display: grid; place-items: center; }
.check-context button:hover { background: var(--incoming); }
.tutor textarea {
  field-sizing: content; min-height: 44px; max-height: min(132px, 30dvh); resize: none; padding: 10px 16px;
  background: var(--incoming); color: var(--agp-text); border: 1px solid transparent;
  border-radius: 22px; box-shadow: 0 1px 3px #173a4b20;
}
.tutor textarea:focus { outline: none; border-color: #69afd3; }
.tutor form [role=alert] { display: flex; align-items: center; flex-wrap: wrap; gap: .4rem; }
.tutor form > button, .header-button { display: grid; place-items: center; padding: 0; border-radius: 50%; }
.tutor form > button { width: 44px; height: 44px; border: 0; background: #248bca; color: white; }
.tutor form > button:enabled:hover { background: #1978b3; }
.tutor form > button:disabled { background: var(--incoming); color: var(--agp-text-muted); }
.tutor form > button :deep(svg) { margin-left: -2px; }
.tutor button :deep(.agp-icon) { width: 20px; height: 20px; }
.header-button { width: 36px; height: 36px; color: var(--agp-text-muted); background: transparent; border: 0; }
.header-button:hover, .header-button[aria-expanded=true] { background: var(--agp-primary-soft); color: var(--agp-primary); }
.chat-info { flex-basis: 100%; padding-bottom: 4px; }
.chat-info span { display: block; }

.tutor-trigger, .tutor-selection {
  display: grid; place-items: center; position: fixed; z-index: 1031; padding: 3px;
  background: var(--agp-surface); border: 1px solid var(--agp-border); border-radius: 50%;
  box-shadow: 0 3px 14px #14233729;
}
.tutor-trigger { right: 16px; bottom: calc(64px + env(safe-area-inset-bottom)); }
.tutor-selection { z-index: 1059; }
.tutor-trigger:hover, .tutor-selection:hover { border-color: var(--agp-primary); }
.tutor-trigger [role=status] { position: absolute; top: 0; right: 0; background: var(--agp-primary);
  border: 2px solid var(--agp-surface); width: 14px; height: 14px; border-radius: 50%; }
.tutor-trigger .waiting { background: var(--agp-text-muted); }
.tutor img, .tutor-trigger img, .tutor-selection img { object-fit: contain; border-radius: 50%; }
.typing { display: flex; gap: 4px; padding: 14px; }
.typing span { width: 6px; height: 6px; border-radius: 50%; background: var(--chat-accent); }
@media (prefers-reduced-motion: no-preference) {
  .typing span { animation: typing 1.2s ease-in-out infinite; }
  .typing span:nth-child(2) { animation-delay: .15s; }
  .typing span:nth-child(3) { animation-delay: .3s; }
}
@keyframes typing {
  0%, 60%, 100% { opacity: .45; }
  30% { opacity: 1; transform: translateY(-4px); }
}
.rule { margin-top: 8px; font-size: 13px; }
.rule summary {
  display: flex;
  gap: 6px;
  align-items: center;
  color: var(--chat-accent);
  font-weight: 500;
  list-style: none;
  background: var(--chat-paper);
  padding: 7px 8px;
  border-radius: 8px;
}
.rule summary::-webkit-details-marker { display: none; }
.rule summary :deep(svg) { flex: none; width: 16px; height: 16px; }
.rule summary :deep(svg:last-child) { margin-left: auto; }
.rule[open] summary :deep(svg:last-child) { transform: rotate(90deg); }
.rule summary:hover span { text-decoration: underline; }
.rule[open] summary { margin-bottom: 8px; }
.answer :deep(:is(p, ol, ul)) { margin: 0 0 8px; }
.answer :deep(:is(ol, ul)) { padding-left: 1.35rem; }
.answer :deep(:last-child) { margin-bottom: 0; }
.answer :deep(:is(h1,h2,h3,h4)) { font-size: 16px; }
.tutor :deep(:is(td, th)) { padding: 4px 8px; border: 1px solid var(--agp-border); }
.tutor :deep(.md-table) { overflow-x: auto; margin: 8px 0; }
.tutor :deep(th) { background: var(--agp-surface-soft); }
.tutor .tok-keyword { color: #8132a8; }
.tutor .tok-string { color: #117444; }
.tutor .tok-number, .tutor .tok-variableName { color: var(--agp-primary); }
@media (prefers-color-scheme: dark) {
  .tutor {
    --wallpaper: linear-gradient(155deg, #142230, #142e31);
    --incoming: #253444;
    --outgoing: #214e46;
    --chat-accent: #95d5fa;
    --chat-paper: #193044;
    --pattern-opacity: .32;
  }
  .tutor .tok-keyword { color: #dc9cf6; }
  .tutor .tok-string { color: #a7e6bd; }
}
</style>
