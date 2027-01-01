<script setup lang="ts">
import { computed } from "vue";

import { PET_BOOKMARK_SHAPES, type PetStickerDef } from "@/utils/petCatalog";

const props = defineProps<{
  sticker: PetStickerDef;
  width?: number;
  height?: number;
}>();

const shapePath = computed(() => PET_BOOKMARK_SHAPES[props.sticker.shape]);
const svgWidth = computed(() => props.width ?? 52);
const svgHeight = computed(() => props.height ?? Math.round((props.width ?? 52) * 1.5));
</script>

<template>
  <svg
    class="pet-bookmark"
    :width="svgWidth"
    :height="svgHeight"
    viewBox="0 0 48 72"
    aria-hidden="true"
    focusable="false"
  >
    <path
      class="pet-bookmark__shape"
      :d="shapePath"
      :fill="sticker.tone"
    />
    <circle
      class="pet-bookmark__hole"
      cx="24"
      cy="16"
      r="2.4"
      fill="#fffdf8"
      opacity="0.86"
    />
    <g
      class="pet-bookmark__icon"
      transform="translate(12 26)"
      fill="none"
      stroke="#fffdf8"
      stroke-width="1.9"
      stroke-linecap="round"
      stroke-linejoin="round"
    >
      <path v-for="(d, index) in sticker.iconPaths" :key="index" :d="d" />
    </g>
  </svg>
</template>
