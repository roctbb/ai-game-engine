<template>
  <div class="arena-roster">
    <div v-if="teamIds.length <= INLINE_ROSTER_LIMIT" class="arena-roster-list">
      <div
        v-for="id in teamIds"
        :key="id"
        :class="{ 'arena-roster-self': id === myTeamId, 'arena-roster-advanced': advanced?.includes(id) }"
      >
        <span><TeamCrest v-if="crests?.[id]" :symbol="crests[id]" />{{ nameFor(id) }}<small v-if="id === myTeamId"> · вы</small></span
        ><strong
          >{{ scoreLabel(scores?.[id])
          }}<span v-if="advanced?.includes(id)" class="text-success" aria-label="Проходит дальше">
            ✓</span
          ></strong
        >
      </div>
    </div>
    <template v-else
      ><div
        v-if="myTeamId && teamIds.includes(myTeamId)"
        class="arena-roster-personal"
      >
        Ваш результат <strong>{{ scoreLabel(scores?.[myTeamId]) }}</strong>
      </div>
      <details>
        <summary>{{ teamIds.length }} игроков · состав и результаты</summary>
        <ol>
          <li v-for="id in teamIds" :key="id">
            <div class="arena-roster-result" :class="{ 'arena-roster-advanced': advanced?.includes(id) }">
              <span><TeamCrest v-if="crests?.[id]" :symbol="crests[id]" />{{ nameFor(id)
                }}<small v-if="id === myTeamId"> · вы</small></span
              ><strong
                >{{ scoreLabel(scores?.[id])
                }}<span v-if="advanced?.includes(id)" class="text-success" aria-label="Проходит дальше">
                  ✓</span
                ></strong
              >
            </div>
          </li>
        </ol>
      </details></template
    >
  </div>
</template>
<script lang="ts">
export const INLINE_ROSTER_LIMIT = 5;
</script>
<script setup lang="ts">
import TeamCrest from './TeamCrest.vue';

defineProps<{
  crests?: Record<string, string>;
  teamIds: string[];
  nameFor: (id: string) => string;
  scores?: Record<string, number>;
  advanced?: string[];
  myTeamId?: string | null;
}>();
function scoreLabel(value: number | undefined): string {
  return value == null ? '—' : value.toLocaleString('ru-RU', { maximumFractionDigits: 1 });
}
</script>
<style scoped>
.arena-roster { overflow-wrap: anywhere; }
.arena-roster .team-crest { width: 1.3rem; margin-right: .55rem; }
.arena-roster strong { flex: 0 0 auto; }
.arena-roster-list {
  display: grid;
  gap: 4px;
}
.arena-roster-list > div,
.arena-roster-result,
.arena-roster-personal {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 6px 8px;
  border-radius: 6px;
}
.arena-roster-self {
  background: var(--agp-primary-soft);
}
.arena-roster-advanced {
  background: var(--arena-success-soft);
  color: var(--agp-success);
  font-weight: 600;
}
.arena-roster strong {
  font-family: "JetBrains Mono", monospace;
  font-weight: 500;
}
.arena-roster small {
  color: var(--agp-text-muted);
}
.arena-roster-personal {
  padding-left: 0;
  margin-bottom: 4px;
}
</style>
