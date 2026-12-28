<template>
  <div ref="book" class="guide-book" :class="{ compact: panel }" :data-game="gameSlug">
    <div class="book-layout">
      <nav v-if="!panel" class="contents" aria-label="Страницы руководства">
        <strong>Содержание</strong>
        <RouterLink
          v-for="(page, i) in pages"
          :key="page.id"
          v-slot="{ href, navigate }"
          :to="locationFor(page.id)"
          custom
        >
          <a :href="href" :aria-current="page.id === current.id ? 'page' : undefined" @click="navigate">
            <span>{{ i + 1 }}</span>{{ page.title }}
          </a>
        </RouterLink>
      </nav>
      <div class="reading">
        <nav class="chooser" aria-label="Выбор страницы">
          <button
            type="button"
            class="turn"
            :disabled="!previous"
            aria-label="Предыдущая страница"
            @click="go(previous)"
          >
            <AppIcon name="previous" />
          </button>
          <select
            class="form-select form-select-sm"
            aria-label="Страница руководства"
            :value="current.id"
            @change="pick"
          >
            <option v-for="(page, i) in pages" :key="page.id" :value="page.id">
              {{ i + 1 }} · {{ page.title }}
            </option>
          </select>
          <button
            type="button"
            class="turn"
            :disabled="!next"
            aria-label="Следующая страница"
            @click="go(next)"
          >
            <AppIcon name="next" />
          </button>
        </nav>
        <section :key="current.id">
          <header class="page-head">
            <h2 tabindex="-1" ref="heading">{{ current.title }}</h2>
            <button type="button" class="to-hints" v-if="current.hints.length" @click="showHints">
              Подсказки <AppIcon name="next" />
            </button>
            <span>{{ index + 1 }} из {{ pages.length }}</span>
            <CopyLinkButton v-if="!panel" label="Скопировать ссылку на главу"
              :to="{ name: 'public-game-docs', params: { gameSlug }, query: { section: current.id } }" />
            <slot name="actions" :section="current.id" />
          </header>
          <MarkdownContent :source="current.body" :game-slug="gameSlug" />
          <div v-if="current.hints.length" class="hints">
            <h3 ref="hints" tabindex="-1">Подсказки</h3>
            <details v-for="hint in current.hints" :key="hint.title" @toggle="reveal">
              <summary>
                <AppIcon name="next" />
                <span v-if="hint.icon" class="hint-icon" aria-hidden="true">{{ hint.icon }}</span>
                <span>{{ hint.title }}</span>
              </summary>
              <MarkdownContent :source="hint.body" :game-slug="gameSlug" />
            </details>
          </div>
        </section>
        <footer class="paging">
          <button v-if="previous" type="button" @click="go(previous)">
            <AppIcon name="previous" />{{ previous.title }}
          </button>
          <button v-if="next" type="button" class="forward" @click="go(next)">
            {{ next.title }}<AppIcon name="next" />
          </button>
        </footer>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { RouterLink, useRoute, useRouter } from 'vue-router';
import AppIcon from './AppIcon.vue';
import CopyLinkButton from './CopyLinkButton.vue';
import MarkdownContent from './MarkdownContent.vue';
import type { GuidePage } from '../lib/guidePages';

const props = defineProps<{
  pages: GuidePage[];
  gameSlug: string;
  panel?: boolean;
  role?: string | null;
}>();
const route = useRoute();
const router = useRouter();
const book = ref<HTMLElement>();
const heading = ref<HTMLElement>();
const hints = ref<HTMLElement>();
const local = ref(props.role);
const index = computed(() => {
  const selected = props.panel ? local.value : route.query.section;
  return Math.max(
    0,
    props.pages.findIndex((p) => p.id === selected),
  );
});
const current = computed(() => props.pages[index.value]);
const previous = computed(() => props.pages[index.value - 1]);
const next = computed(() => props.pages[index.value + 1]);

function locationFor(section: string) {
  return { path: route.path, query: { ...route.query, section } };
}
function go(page?: GuidePage) {
  if (!page) return;
  if (props.panel) local.value = page.id;
  else void router.push(locationFor(page.id));
}
function pick(event: Event) {
  go(props.pages[(event.target as HTMLSelectElement).selectedIndex]);
}
function showHints() {
  const title = hints.value;
  const container = book.value?.parentElement;
  if (!title || !container) return;
  title.focus({ preventScroll: true });
  if (props.panel) {
    container.scrollTop += title.getBoundingClientRect().top - container.getBoundingClientRect().top - 70;
  } else {
    title.scrollIntoView({ block: 'start' });
  }
}
function reveal(event: Event) {
  const detail = event.currentTarget as HTMLDetailsElement;
  if (!detail.open) return;
  const rect = detail.getBoundingClientRect();
  const panel = props.panel && book.value?.parentElement;
  if (panel) {
    const bounds = panel.getBoundingClientRect();
    const overflow = rect.bottom - Math.min(bounds.bottom, window.innerHeight) + 10;
    if (overflow > 0) panel.scrollTop += Math.max(0, Math.min(overflow, rect.top - bounds.top - 70));
  } else if (rect.bottom > window.innerHeight) {
    detail.scrollIntoView({ block: rect.height + 100 > window.innerHeight ? 'start' : 'nearest' });
  }
}
watch(
  () => props.role,
  (role) => {
    local.value = role;
  },
);
watch(
  () => current.value.id,
  () => {
    const root = book.value;
    if (!root) return;
    if (props.panel) {
      // Only scroll the reference beside the editor. Keep the draft and cursor in place.
      if (root.parentElement) root.parentElement.scrollTop = 0;
    } else {
      root.scrollIntoView({ block: 'start', behavior: 'instant' });
    }
    heading.value?.focus({ preventScroll: true });
  },
  { flush: 'post' },
);
</script>

<style scoped>
.guide-book {
  container-type: inline-size;
  scroll-margin-top: 5.5rem;
  min-width: 0;
  --page-space: clamp(1rem, 2.2cqw, 1.5rem);
}
.book-layout {
  display: grid;
  grid-template-columns: clamp(13rem, 24cqw, 15.5rem) minmax(0, 1fr);
  gap: clamp(1.25rem, 3.5cqw, 3rem);
  max-width: 70rem;
  margin-inline: auto;
  padding-block: 0.5rem;
}
.contents {
  position: sticky;
  top: 5.5rem;
  align-self: start;
  display: grid;
  gap: 2px;
  max-height: calc(100dvh - 7rem);
  overflow: auto;
  padding-right: clamp(0.75rem, 1.6cqw, 1.25rem);
  border-right: 1px solid var(--agp-border);
}
.contents strong {
  padding: 4px 10px 12px;
  color: var(--agp-text-muted);
  font-size: 0.85rem;
}
.contents a {
  display: flex;
  align-items: baseline;
  gap: 9px;
  border-radius: 8px;
  padding: 8px 10px;
  text-decoration: none;
  color: var(--agp-text);
  font-size: 0.92rem;
  line-height: 1.35;
}
.contents a span {
  width: 1.1rem;
  flex: none;
  text-align: center;
  color: var(--agp-text-muted);
  font-size: 0.82rem;
  font-variant-numeric: tabular-nums;
}
.contents a:hover,
summary:hover,
.paging button:hover,
.turn:enabled:hover {
  background: var(--agp-surface-soft);
}
.contents a[aria-current],
.contents a[aria-current] span {
  background: var(--agp-primary-soft);
  color: var(--agp-primary);
  font-weight: 600;
}
.reading {
  min-width: 0;
  width: 100%;
}
.reading :deep(.agp-markdown) {
  display: flow-root;
  overflow-wrap: anywhere;
}
.reading :deep(.agp-markdown > div:first-child > :first-child) {
  margin-top: 0;
}
.reading :deep(.agp-markdown > div:last-of-type > :last-child) {
  margin-bottom: 0;
}
.reading :deep(.agp-markdown :is(h3, h4)) {
  margin: var(--page-space) 0 0.65rem;
  line-height: 1.35;
}
.reading :deep(.agp-markdown :is(p, ul, ol)) {
  margin-block: 0.75rem;
}
.reading :deep(.agp-markdown li + li) {
  margin-top: 0.45rem;
}
.reading :deep(.agp-markdown :is(.md-table, pre, .md-figure)) {
  margin-block: 1rem;
}
.reading :deep(.agp-markdown .md-figure) {
  float: none;
  width: 100%;
  max-width: 41rem;
  margin-inline: auto;
}
.reading :deep(.agp-markdown :is(pre, .md-table)) {
  overflow-wrap: normal;
}
.chooser {
  display: none;
  gap: 8px;
  margin-bottom: 16px;
}
.chooser select {
  min-width: 0;
}
.turn,
.paging button {
  border: none;
  background: transparent;
  color: var(--agp-primary);
  border-radius: 8px;
  padding: 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  font-size: 0.88rem;
  font-weight: 500;
}
.turn {
  border: 1px solid var(--agp-border);
  min-width: 36px;
}
.turn:disabled {
  opacity: 0.4;
}
.guide-book :deep(.agp-icon) {
  width: 18px;
  height: 18px;
  flex: none;
}
.guide-book :deep(.md-figure button) {
  width: 100%;
}
.guide-book :deep(.md-figure button span) {
  position: static;
  display: inline-block;
  transform: none;
  background: none;
  color: var(--agp-primary);
  padding-top: 0.35rem;
}
.guide-book :deep(.md-figure img) {
  border-radius: 0.75rem;
}
.guide-book :deep(.image-preview img) {
  width: min(1120px, 94vw);
  max-height: 82dvh;
  object-fit: contain;
}
@media (max-width: 700px) {
  .guide-book :deep(.preview-content) {
    max-width: calc(98vw - 1rem);
    max-height: 72dvh;
    overflow: auto;
  }
  .guide-book :deep(.image-preview img) {
    width: 680px;
    max-width: none;
    max-height: none;
  }
}
[data-game='sleigh_chase_v1'] :deep(button[data-symbol='P']:not([aria-pressed='true'])),
[data-game='sleigh_chase_v1'] :deep(button[data-symbol='B' i]:not([aria-pressed='true'])) {
  color: #683308;
  background: #ffe294;
  font-weight: 800;
}
[data-game='sleigh_chase_v1'] :deep(button[data-symbol='T']:not([aria-pressed='true'])) {
  color: #fff;
  background: #27725d;
}
[data-game='sleigh_chase_v1'] :deep(button[data-symbol='~']:not([aria-pressed='true'])) {
  background: #b7e5ff;
  color: #226186;
}
[data-game='sleigh_chase_v1'] :deep(button[data-symbol='@']:not([aria-pressed='true'])) {
  background: #fff1f0;
  color: #ac2917;
  font-weight: 800;
}
.page-head,
.paging {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
}
.page-head {
  margin: 0 0 1rem;
  flex-wrap: wrap;
  row-gap: 0.5rem;
}
.page-head h2 {
  font-size: 1.4rem;
  margin: 0 auto 0 0;
}
.page-head h2:focus,
.hints h3:focus {
  outline: none;
}
.to-hints {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 4px 8px;
  color: var(--agp-primary);
  border: none;
  border-radius: 6px;
  background: var(--agp-primary-soft);
  font-size: 0.84rem;
  font-weight: 500;
}
.to-hints :deep(svg) {
  transform: rotate(90deg);
}
.to-hints:hover {
  text-decoration: underline;
}
.page-head span {
  font-size: 0.82rem;
  color: var(--agp-text-muted);
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.hints {
  clear: both;
  padding-top: var(--page-space);
}
.hints h3 {
  margin: 0 0 0.75rem;
  font-size: 1.04rem;
  scroll-margin-top: 5.5rem;
}
details {
  scroll-margin-block: 5.5rem 1rem;
  border: 1px solid var(--agp-border);
  border-radius: 9px;
}
details + details {
  margin-top: 0.5rem;
}
summary {
  list-style: none;
  cursor: pointer;
  display: flex;
  gap: 7px;
  align-items: center;
  border-radius: 8px;
  padding: 0.75rem 0.875rem;
  color: var(--agp-primary);
  font-size: 0.9rem;
  font-weight: 500;
}
summary::-webkit-details-marker {
  display: none;
}
.hint-icon {
  flex: none;
  min-inline-size: 1.25em;
  line-height: 1;
}
details[open] summary :deep(svg) {
  transform: rotate(90deg);
}
details .agp-markdown {
  padding: 0.25rem 1rem 1rem;
}
.paging {
  clear: both;
  border-top: 1px solid var(--agp-border);
  margin-top: var(--page-space);
  padding-top: 0.75rem;
}
.forward {
  margin-left: auto;
  text-align: right;
}
.paging button:first-child:not(.forward) {
  text-align: left;
}
.compact .book-layout {
  display: block;
  padding-block: 0;
}
.compact .chooser {
  display: flex;
  position: sticky;
  top: -1rem;
  z-index: 3;
  background: var(--agp-surface);
  padding-block: 0.75rem;
  margin: -0.75rem 0 1rem;
  border-bottom: 1px solid var(--agp-border);
}
@container (max-width: 720px) {
  .book-layout {
    display: block;
  }
  .contents {
    display: none;
  }
  .chooser {
    display: flex;
    position: sticky;
    top: var(--docs-sticky-offset, 0px);
    z-index: 3;
    background: var(--agp-surface);
    padding-block: .4rem;
    border-bottom: 1px solid var(--agp-border);
  }
  .guide-book:not(.compact) .hints h3 { scroll-margin-top: calc(var(--docs-sticky-offset, 0px) + 4rem); }
  .page-head h2 {
    font-size: 1.2rem;
  }
  .paging {
    gap: 0;
  }
}
@container (max-width: 440px) {
  .reading :deep(.md-table:not(:has(img)) :is(th, td)) {
    padding: 0.45rem 0.35rem;
  }
  .page-head h2 {
    font-size: 1.125rem;
  }
  .page-head:has(.to-hints) span {
    display: none;
  }
  details .agp-markdown {
    padding-inline: 0.75rem;
  }
}
@container (max-width: 320px) {
  .reading :deep(.md-table:not(:has(img)) :is(th, td)) {
    padding-inline: 0.25rem;
    font-size: 0.78rem;
    hyphens: auto;
  }
  .reading :deep(.md-table code) {
    hyphens: none;
  }
}
</style>
