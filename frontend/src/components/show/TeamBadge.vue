<template>
  <TeamCrest v-if="crestById(symbol) || shieldNumber(symbol)" :symbol="symbol" class="show-emblem" aria-hidden="true" />
  <svg v-else class="show-emblem" viewBox="0 0 100 100" aria-hidden="true">
    <g v-if="index === 0">
      <circle cx="50" cy="50" r="41" fill="#326fc1" />
      <circle cx="50" cy="50" r="35" fill="#1e4989" />
      <path
        d="M50 6L58 34L80 20L66 42L94 50L66 58L80 80L58 66L50 95L42 66L20 80L34 58L6 50L34 42L20 20L42 34Z"
        fill="#ffe895"
      />
      <path d="M50 6L53 45L94 50L53 53L50 95L46 53L6 50L46 46Z" fill="#ffb940" />
      <circle cx="50" cy="50" r="9" fill="#fffbeb" />
      <path d="M13 18v12M7 24h12M82 12v7M78 15h8" stroke="#fff" stroke-width="3" stroke-linecap="round" />
    </g>
    <g v-else-if="index === 1">
      <circle cx="50" cy="50" r="41" fill="#5c3ba1" />
      <path d="M16 59L67 5L55 37L97 4L69 51L93 39L48 86Z" fill="#a58af8" />
      <path d="M30 50L83 17L51 72Z" fill="#f3b4ff" />
      <circle cx="38" cy="63" r="25" fill="#f0bd5c" />
      <circle cx="38" cy="63" r="20" fill="#ffe5a0" />
      <path d="M38 44L43 57L57 63L43 68L38 82L33 68L19 63L33 57Z" fill="#fff" />
      <path
        d="M23 18V32M16 25H30M77 67V78M71 72H83"
        stroke="#ffedfa"
        stroke-width="3.5"
        stroke-linecap="round"
      />
    </g>
    <g v-else-if="index === 2">
      <path d="M50 3 91 23 84 73 50 97 16 73 9 23Z" fill="#fd9f42" />
      <path d="M50 11 83 27 77 69 50 87 23 69 17 27Z" fill="#cd4f13" />
      <path d="M56 19 25 58H46L40 81 76 41H55L65 19Z" fill="#ffe38b" />
      <path d="M56 19 25 58 55 41 65 19Z" fill="#fff6c8" />
    </g>
    <g v-else-if="index === 3">
      <circle cx="50" cy="50" r="44" fill="#15b8a4" />
      <circle cx="50" cy="50" r="37" fill="#095869" />
      <path d="M14 43 33 23H67L86 43 50 81Z" fill="#9ffff1" />
      <path d="M14 43H86L50 81Z" fill="#11c7aa" />
      <path d="M50 81 33 43 50 23 67 43Z" fill="#fcfffd" />
      <path d="M33 43H67L50 81Z" fill="#6ce8ee" />
    </g>
    <g v-else-if="index === 4">
      <circle cx="50" cy="50" r="44" fill="#fd6384" />
      <circle cx="50" cy="50" r="37" fill="#b12868" />
      <path d="M22 33 39 48 50 23 61 48 78 33 72 65H28Z" fill="#fff2b8" />
      <path d="M50 23 61 48 78 33 72 65H50Z" fill="#ffb98e" />
      <path d="M32 71H68" stroke="#ffe68a" stroke-width="6" stroke-linecap="round" />
      <path d="M50 40 56 50 50 59 44 50Z" fill="#ef5179" />
    </g>
    <g v-else-if="index === 5">
      <circle cx="50" cy="50" r="37" fill="#4260df" />
      <path d="M18 45A32 32 0 0 1 77 33Z" fill="#84d2ff" />
      <path
        d="M19 48C-8 71 12 82 56 62S108 17 80 27"
        stroke="#ffd681"
        stroke-width="7"
        stroke-linecap="round"
        fill="none"
      />
      <circle cx="14" cy="16" r="7" fill="#ffcf7e" />
    </g>
    <g v-else>
      <path :fill="badgeColors[index % badgeColors.length]" d="M50 4 92 19V53Q88 80 50 97 12 80 8 53V19Z" />
      <path fill="#102453" opacity=".8" d="M50 13 83 25V53Q80 74 50 87 20 74 17 53V25Z" />
      <text x="50" y="63" font-size="40" font-weight="900" fill="white" text-anchor="middle">
        {{ index + 1 }}
      </text>
    </g>
  </svg>
</template>
<script setup lang="ts">
import { crestById, shieldNumber } from '../../lib/teamCrests';
import TeamCrest from '../TeamCrest.vue';
import { badgeColors } from '../../lib/competitionShow';
defineProps<{ index: number; symbol?: string }>();
</script>
