<script setup lang="ts">
withDefaults(
  defineProps<{
    title: string;
    description: string;
    icon?: "document" | "check";
  }>(),
  { icon: "document" },
);
</script>

<template>
  <div class="empty-state" :class="{ 'empty-state--success': icon === 'check' }">
    <span class="empty-state__icon" aria-hidden="true">
      <svg v-if="icon === 'check'" viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
        <path d="m5.5 12.5 4.2 4.2L18.5 7.8" />
      </svg>
      <svg v-else viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <path d="M7 3.5h10a1.5 1.5 0 0 1 1.5 1.5v14a1.5 1.5 0 0 1-1.5 1.5H7A1.5 1.5 0 0 1 5.5 19V5A1.5 1.5 0 0 1 7 3.5Z" />
        <path d="M8.5 8.5h7M8.5 12h7M8.5 15.5h4" />
      </svg>
    </span>
    <strong class="empty-state__title">{{ title }}</strong>
    <p class="empty-state__desc">{{ description }}</p>
    <div v-if="$slots.default" class="empty-state__actions">
      <slot />
    </div>
  </div>
</template>