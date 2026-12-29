<template>
  <div ref="root" class="agp-markdown">
    <nav v-if="sections.length" class="sections" :class="navigation" aria-label="Разделы правил">
      <select aria-label="Перейти к разделу" class="form-select form-select-sm" @change="jump">
        <option value="" selected disabled>Перейти к разделу</option>
        <option v-for="(heading, i) in sections" :key="i" :value="i">
          {{ heading.tagName === 'H3' ? '　' : '' }}{{ heading.textContent }}
        </option>
      </select>
    </nav>
    <template v-for="(part, index) in blocks" :key="index">
      <CoordinateExample v-if="'grid' in part" :grid="part.grid" :game-slug="gameSlug" />
      <section v-else-if="'json' in part" class="json-example" aria-label="Пример в JSON">
        <a
          class="btn btn-sm btn-outline-secondary"
          download="example.json"
          :href="'data:application/json;charset=utf-8,' + encodeURIComponent(part.json)"
          >Скачать JSON</a
        >
        <pre tabindex="0"><code>{{ part.json }}</code></pre>
      </section>
      <div v-else @click="enlarge" v-html="part.html"></div>
    </template>
    <dialog
      ref="preview"
      class="image-preview"
      aria-label="Иллюстрация к правилам"
      @click.self="preview?.close()"
      @close="selected = undefined"
    >
      <template v-if="selected">
        <header>
          <span>{{ selected.alt }}</span>
          <button
            type="button"
            class="btn btn-sm btn-outline-secondary"
            aria-label="Закрыть"
            autofocus
            @click="preview?.close()"
          >
            <AppIcon name="close" />
          </button>
        </header>
        <div class="preview-content">
          <img :src="selected.src" :alt="selected.alt" />
        </div>
      </template>
    </dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from 'vue';
import { markdownBlocks } from '../lib/markdown';
import CoordinateExample from './CoordinateExample.vue';
import AppIcon from './AppIcon.vue';

const props = defineProps<{
  source: string;
  gameSlug?: string;
  navigation?: 'page' | 'panel';
}>();

const blocks = computed(() => markdownBlocks(props.source, props.gameSlug));
const root = ref<HTMLElement>();
const sections = shallowRef<HTMLElement[]>([]);
const preview = ref<HTMLDialogElement>();
const selected = shallowRef<HTMLImageElement>();

async function enlarge(event: MouseEvent) {
  if (!(event.target instanceof Element)) return;
  const image = event.target.closest('.md-figure button')?.querySelector('img');
  if (!image) return;
  selected.value = image;
  await nextTick();
  preview.value?.showModal();
}

watch(
  [root, blocks, () => props.navigation],
  () => {
    sections.value =
      props.navigation && root.value ? Array.from(root.value.querySelectorAll<HTMLElement>('h2, h3')) : [];
  },
  { flush: 'post' },
);

function jump(event: Event) {
  const menu = event.target as HTMLSelectElement;
  const heading = sections.value[Number(menu.value)];
  menu.value = '';
  if (!heading) return;
  const panel = root.value?.parentElement;
  if (props.navigation === 'panel' && panel) {
    // Keep the editor beside the guide in place.
    panel.scrollTop +=
      heading.getBoundingClientRect().top - panel.getBoundingClientRect().top - menu.offsetHeight - 24;
  } else {
    heading.scrollIntoView({ block: 'start', behavior: 'instant' });
  }
}
</script>

<style scoped>
.agp-markdown {
  min-width: 0;
  color: var(--agp-text);
  font-size: 14px;
  line-height: 22px;
}

.sections {
  margin-bottom: 0.75rem;
  background: var(--agp-surface);
}
.sections.panel {
  position: sticky;
  top: -1rem;
  padding: 0.5rem 0;
  z-index: 3;
}
.sections.page {
  position: sticky;
  top: var(--docs-sticky-offset, 0px);
  z-index: 3;
  display: flex;
  justify-content: flex-end;
  padding-block: .35rem;
  border-bottom: 1px solid var(--agp-border);
}
.sections.page select { max-width: 22rem; }
.agp-markdown:has(.sections.page) :deep(:is(h2, h3)) {
  scroll-margin-top: calc(var(--docs-sticky-offset, 0px) + 4rem);
}
.agp-markdown:has(.example, .md-figure) {
  container-type: inline-size;
  display: flow-root;
}
@container (min-width: 760px) {
  .agp-markdown .example:not(.expanded) {
    float: left;
    margin: 0 28px 14px 0;
  }
  .agp-markdown :deep(ul) {
    display: flow-root;
  }
  .agp-markdown :deep(pre),
  .agp-markdown :deep(h2) {
    clear: both;
  }
}
.agp-markdown :deep(h1),
.agp-markdown :deep(h2),
.agp-markdown :deep(h3),
.agp-markdown :deep(h4) {
  margin: 1rem 0 0.45rem;
  color: var(--agp-text);
  line-height: 1.2;
  font-weight: 600;
}

.agp-markdown :deep(.md-heading-icon) {
  display: inline-block;
  min-inline-size: 1.25em;
  margin-inline-end: 0.3em;
}

.agp-markdown :deep(h1) {
  font-size: 1.55rem;
}

.agp-markdown :deep(h2) {
  font-size: 1.25rem;
}

.agp-markdown :deep(h3) {
  font-size: 1.05rem;
}

.agp-markdown :deep(p),
.agp-markdown :deep(ul),
.agp-markdown :deep(ol),
.agp-markdown :deep(pre) {
  margin: 0.6rem 0;
}

.agp-markdown :deep(ul),
.agp-markdown :deep(ol) {
  padding-left: 1.25rem;
}

.agp-markdown :deep(li) {
  margin: 0.28rem 0;
}

.agp-markdown :deep(a) {
  color: var(--agp-primary);
  font-weight: 500;
  text-underline-offset: 0.18em;
}

.agp-markdown :deep(code) {
  border-radius: 0.3rem;
  background: var(--agp-primary-soft);
  padding: 0.05rem 0.25rem;
  color: var(--agp-primary);
  font-family: 'JetBrains Mono', monospace;
  font-size: 0.88em;
}

.agp-markdown :deep(pre) {
  overflow-x: auto;
  border: 1px solid var(--agp-border);
  border-radius: 8px;
  background: var(--agp-surface-soft);
  color: var(--agp-text);
  padding: 12px;
  font:
    13px/22px 'JetBrains Mono',
    monospace;
}

.json-example {
  clear: both;
  margin: 0.8rem 0;
}
.json-example pre {
  max-height: min(60vh, 32rem);
  margin-top: 0.6rem;
  overflow: auto;
}
.agp-markdown :deep(pre code) {
  background: transparent;
  padding: 0;
  color: inherit;
  font: inherit;
}

.agp-markdown :deep(.md-figure) {
  max-width: 32rem;
  margin: 1rem auto;
}
.agp-markdown :deep(.md-figure button) {
  display: block;
  background: none;
  padding: 0;
  border: none;
  border-radius: 0.75rem;
  overflow: hidden;
  position: relative;
  cursor: zoom-in;
}
.agp-markdown :deep(.md-figure img) {
  display: block;
  width: 100%;
}
.agp-markdown :deep(.md-figure button span) {
  position: absolute;
  bottom: 0;
  left: 53%;
  transform: translateX(-50%);
  color: white;
  background: #102e4c;
  border-radius: 0.5rem 0.5rem 0 0;
  padding: 0.15rem 0.65rem;
  font-size: 0.76rem;
  font-weight: 600;
}
.agp-markdown :deep(.md-figure figcaption) {
  margin-top: 0.35rem;
  text-align: center;
  font-size: 0.8rem;
  color: var(--agp-text-muted);
  line-height: 1.4;
}
.agp-markdown :deep(.md-icon-label) {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  text-wrap: pretty;
}
.agp-markdown :deep(.md-icon-label img) {
  width: 2.8rem;
  height: 2.8rem;
  object-fit: contain;
  flex: none;
}
.agp-markdown :deep(.md-center .md-icon-label) {
  justify-content: center;
}
.agp-markdown :deep(.md-table:has(img) td) {
  vertical-align: middle;
}
@container (min-width: 850px) {
  .agp-markdown :deep(.md-figure) {
    float: left;
    width: min(41cqw, 31rem);
    margin: 0.5rem 1.5rem 1rem 0;
  }
}
@container (max-width: 510px) {
  .agp-markdown :deep(.md-figure button span) {
    font-size: 0.6875rem;
    padding: 0 0.4rem;
    line-height: 1.45;
  }
  .agp-markdown :deep(.md-icon-label) {
    flex-direction: column;
    gap: 0.2rem;
    text-align: center;
  }
  .agp-markdown :deep(.md-table:has(img) :is(td, th)) {
    padding: 0.35rem;
    font-size: 0.79rem;
  }
}
@container (max-width: 290px) {
  .agp-markdown :deep(.md-table:has(img) :is(td, th)) {
    padding: 0.275rem 0.18rem;
    font-size: 0.75rem;
  }
}
.image-preview {
  background: var(--agp-surface);
  color: var(--agp-text);
  border: none;
  border-radius: 12px;
  max-width: 98vw;
  max-height: 98dvh;
  padding: 0.5rem;
}
.image-preview::backdrop {
  background: #081728cf;
}
.image-preview header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 0 0.5rem 0.5rem;
  gap: 1rem;
}
.image-preview img {
  display: block;
  width: min(990px, 94vw, 85dvh);
  height: auto;
  border-radius: 8px;
  margin: auto;
}
.agp-markdown :deep(.md-table) {
  overflow-x: auto;
  margin: 0.9rem 0;
  border: 1px solid var(--agp-border);
  border-radius: 8px;
}
.agp-markdown :deep(.md-table table) {
  width: 100%;
  border-collapse: collapse;
  color: var(--agp-text);
  font-size: 0.95em;
  line-height: 1.45;
}
.agp-markdown :deep(.md-table th),
.agp-markdown :deep(.md-table td) {
  padding: 8px 10px;
  vertical-align: top;
}
.agp-markdown :deep(.md-table th) {
  background: var(--agp-surface-soft);
  font-weight: 600;
}
.agp-markdown :deep(.md-table td) {
  border-top: 1px solid var(--agp-border);
}
.agp-markdown :deep(.md-center) {
  text-align: center;
}
.agp-markdown :deep(.md-right) {
  text-align: right;
}
</style>
