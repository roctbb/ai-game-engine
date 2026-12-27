<template>
  <svg
    v-if="crest"
    class="team-crest"
    viewBox="0 0 64 72"
    role="img"
    :aria-label="'Герб «' + crest.label + '»'"
    :fill="crest.metal"
  >
    <title>{{ crest.label }}</title>
    <path d="M2 5 32 1 62 5V33Q62 55 32 71 2 55 2 33Z" :fill="crest.field" />
    <path d="M32 2V70Q61 54 61 33V6Z" fill="#061739" opacity=".18" />
    <path
      d="M6 9 32 5 58 9V33Q58 52 32 66 6 52 6 33Z"
      fill="none" :stroke="crest.metal" stroke-width="2.25"
    />
    <text v-if="number" x="32" y="41" font-size="21" font-weight="800" text-anchor="middle">{{ number }}</text>
    <g v-else-if="crest.id === 'star'">
      <path d="M32 9 36 26 47 17 39 29 54 33 39 37 47 49 36 40 32 58 28 40 17 49 25 37 10 33 25 29 17 17 28 26Z" />
      <path d="M32 9V33H10L25 29ZM54 33H32V58L36 40Z" fill="#fff" opacity=".6" />
      <path d="m32 27 5 6-5 6-5-6Z" :fill="crest.field" />
    </g>
    <path v-else-if="crest.id === 'tower'" fill-rule="evenodd"
      d="M15 15H23V21H28V15H36V21H41V15H49V26L45 30V45H48V50H16V45H19V30L15 26ZM22 26V29H42V26ZM27 50V40A5 5 0 0 1 37 40V50Z" />
    <g v-else-if="crest.id === 'stag'">
      <path d="M26 30Q11 25 13 14M16 23 22 22 22 14M38 30Q53 25 51 14M48 23 42 22 42 14"
        fill="none" :stroke="crest.metal" stroke-linecap="round" stroke-width="3.6" />
      <path d="M18 29 25 32 29 29H35L39 32 49 28 45 37 40 38 36 52 32 55 28 52 24 38 19 37 15 28Z" />
      <path d="M25 35 30 37 29 40ZM39 35 34 37 35 40ZM29 49H35L32 52Z" :fill="crest.field" />
    </g>
    <g v-else-if="crest.id === 'ship'">
      <path d="M31 12H34V38H31ZM29 16V35H14ZM36 20Q48 26 49 35H36ZM35 12 46 15 35 18Z" />
      <path d="M10 36Q32 43 54 36L46 46H18ZM18 48Q26 43 33 48T47 47Q41 55 32 51T18 52Z" />
    </g>
    <g v-else-if="crest.id === 'fox'">
      <path d="M12 14 27 23H37L52 14 48 32 51 37 39 43 32 55 25 43 13 37 16 32Z" />
      <path d="M16 21 24 26 19 30ZM48 21 40 26 45 30ZM18 35 27 36 30 44ZM46 35 37 36 34 44ZM29 48H35L32 53Z" :fill="crest.field" />
    </g>
    <g v-else-if="crest.id === 'oak'">
      <path d="M24 39C9 44 7 28 17 25 14 20 19 15 24 17 26 8 38 8 40 17 46 15 50 20 47 25 58 28 54 44 40 39Z" />
      <path d="M32 21V42M20 27 32 37 44 27" :stroke="crest.field" stroke-width="3" fill="none" />
      <path d="M27 37H37L35 40V47L42 52H22L29 47V40Z" />
    </g>
    <g v-else-if="crest.id === 'bear'">
      <circle cx="19" cy="21" r="7" /><circle cx="45" cy="21" r="7" />
      <path d="M14 34 20 21 32 16 44 21 50 34 46 45 32 53 18 45Z" />
      <path d="m19 28 8 3-2 4ZM45 28 37 31 39 35ZM32 35Q42 35 41 44L32 48 23 44Q22 35 32 35Z" :fill="crest.field" />
      <path d="M28 38H36L32 43Z" />
    </g>
    <g v-else-if="crest.id === 'sun'">
      <path v-for="i in 12" :key="i" :transform="`rotate(${i * 30} 32 32)`" d="M29 19 32 10 35 19Z" />
      <circle cx="32" cy="32" r="10.8" />
    </g>
    <path v-else-if="crest.id === 'falcon'"
      d="M10 13Q24 17 30 28L32 20Q38 16 42 23L37 24 36 29Q43 18 54 15L50 26 40 30 49 29 45 35 37 36 34 40 40 51 32 48 24 51 30 40 26 36 17 34 14 28 25 30 14 24Z" />
    <g v-else-if="crest.id === 'snowflake'" :stroke="crest.metal" fill="none" stroke-width="3.6" stroke-linecap="round">
      <path v-for="i in 6" :key="i" :transform="`rotate(${i * 60} 32 33)`" d="M32 33V12M26 17 32 23 38 17" />
    </g>
    <g v-else-if="crest.id === 'bee'">
      <path d="M25 29C15 9 2 32 22 35L24 35ZM39 29C49 9 62 32 42 35L40 35Z" fill="#ffffec" />
      <path d="M23 32Q32 17 41 32ZM23 35H41L40 40H24ZM25 43H39L32 52Z" />
      <circle cx="32" cy="21" r="5" />
      <path d="M24 13 32 21 40 13" :stroke="crest.metal" stroke-width="2.8" fill="none" />
    </g>
    <g v-else-if="crest.id === 'anchor'">
      <circle cx="32" cy="18" r="5" fill="none" :stroke="crest.metal" stroke-width="4" />
      <path d="M29 24H35V27H44V31H35V46Q42 45 45 39L40 38 51 31 52 43 48 41Q44 49 32 55 20 49 16 41L12 43 13 31 24 38 19 39Q22 45 29 46V31H20V27H29Z" />
    </g>
    <g v-else-if="crest.id === 'comet'">
      <path d="M52 11 36 37 34 31 29 28ZM33 12 26 27H22ZM53 30 39 40 38 36Z" />
      <circle cx="26" cy="39" r="10.5" />
      <path d="M26 31 28 37 34 39 28 41 26 47 24 41 18 39 24 37Z" :fill="crest.field" />
    </g>
    <path v-else-if="crest.id === 'pine'"
      d="M32 10 44 26 38 25 48 37 40 35 51 46H35V54H29V46H13L24 35 16 37 26 25 20 26Z" />
    <g v-else-if="crest.id === 'sword'">
      <path d="M32 10 38 20 36 38H28L26 20ZM16 36 32 40 48 36 46 43 35 44V51H29V44L18 43Z" />
      <path d="M32 17 34 35 32 37 30 35Z" :fill="crest.field" />
      <circle cx="32" cy="53" r="3.5" />
    </g>
    <path v-else-if="crest.id === 'horse'" fill-rule="evenodd"
      d="M15 47 29 30 16 36 11 31 24 20 24 11 31 16 36 12 36 17Q51 20 52 34L46 31 48 41 42 38 42 47ZM26 23A2 2 0 1 0 30 23 2 2 0 1 0 26 23ZM20 50H42L38 54H23Z" />
    <g v-else-if="crest.id === 'orange'">
      <path d="M32 21Q32 10 49 13 47 23 32 21ZM31 21Q23 21 19 12 31 11 31 21Z" fill="#ecfcb5" />
      <path d="M32 25C8 16 7 52 32 52S56 16 32 25Z" />
      <path d="M21 36Q21 31 26 30" stroke="#fffbea" stroke-width="3.5" stroke-linecap="round" fill="none" />
    </g>
    <g v-else-if="crest.id === 'owl'">
      <path d="M13 13 24 19Q32 16 40 19L51 13 48 29Q49 45 32 55 15 45 16 29Z" />
      <path d="M17 23Q31 24 30 34 17 38 17 23ZM47 23Q33 24 34 34 47 38 47 23ZM28 37H36L32 44Z" :fill="crest.field" />
      <circle cx="24" cy="29" r="2" /><circle cx="40" cy="29" r="2" />
    </g>
    <g v-else-if="crest.id === 'mountains'">
      <path d="M10 41 23 20 28 29 36 12 54 41ZM18 45H46L41 49H23ZM26 52H38L32 56Z" />
      <path d="M27 37 33 26 36 30 39 26 45 37Z" :fill="crest.field" />
      <circle cx="18" cy="16" r="4" />
    </g>
    <g v-else-if="crest.id === 'squirrel'">
      <path d="M21 51H39Q47 47 44 40C43 35 34 27 41 23Q47 21 50 30C57 11 32 7 32 23Q31 30 34 35L29 32Q33 25 25 17L21 23 12 29 22 33 25 38 16 35 20 41 26 42 29 47Z" />
      <circle cx="22" cy="28" r="1.8" :fill="crest.field" />
      <path d="M36 49Q41 44 34 39" fill="none" :stroke="crest.field" stroke-width="2" />
    </g>
  </svg>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { crestById, shieldNumber } from '../lib/teamCrests';

const props = defineProps<{ symbol?: string | null }>();
const number = computed(() => shieldNumber(props.symbol));
const crest = computed(() => number.value
  ? { id: 'shield', label: 'Щит №' + number.value, field: '#304677', metal: '#fff2c6' }
  : crestById(props.symbol));
</script>

<style scoped>
.team-crest { flex: 0 0 auto; width: 2rem; height: auto; vertical-align: middle; }
</style>
