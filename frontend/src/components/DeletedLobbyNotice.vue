<template>
  <section class="agp-card p-4 d-grid gap-3" aria-live="polite">
    <h1 class="h4 mb-0 text-break">Лобби «{{ title }}» удалено</h1>
    <div v-if="code" class="d-grid gap-2">
      <label for="deleted-lobby-code">Перед выходом вы можете скопировать код из редактора.</label>
      <textarea
        id="deleted-lobby-code"
        class="form-control font-monospace"
        rows="10"
        readonly
        :value="code"
        @focus="selectCode"
      />
    </div>
    <div><RouterLink class="btn btn-primary" to="/lobbies">Все лобби</RouterLink></div>
  </section>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router';

defineProps<{ title: string; code?: string }>();

function selectCode(event: FocusEvent) {
  (event.target as HTMLTextAreaElement).select();
}
</script>
