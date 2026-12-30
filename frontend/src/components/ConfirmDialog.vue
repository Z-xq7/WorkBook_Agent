<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from "vue";

const props = withDefaults(
  defineProps<{
    open: boolean;
    title: string;
    confirmText?: string;
    cancelText?: string;
    danger?: boolean;
    busy?: boolean;
  }>(),
  {
    confirmText: "确定",
    cancelText: "取消",
    danger: false,
    busy: false,
  },
);

const emit = defineEmits<{
  (event: "confirm"): void;
  (event: "cancel"): void;
}>();

const panel = ref<HTMLElement | null>(null);
const cancelButton = ref<HTMLButtonElement | null>(null);
const confirmButton = ref<HTMLButtonElement | null>(null);
let previousFocus: HTMLElement | null = null;
let listening = false;

function restoreFocus(): void {
  const target = previousFocus;
  previousFocus = null;
  if (target && target.isConnected) {
    target.focus();
  }
}

function requestCancel(): void {
  if (props.busy) return;
  emit("cancel");
}

function requestConfirm(): void {
  if (props.busy) return;
  emit("confirm");
}

function onKeydown(event: KeyboardEvent): void {
  if (!props.open) return;
  if (event.key === "Escape") {
    event.preventDefault();
    requestCancel();
    return;
  }
  if (event.key !== "Tab") return;
  const buttons = [cancelButton.value, confirmButton.value].filter(
    (item): item is HTMLButtonElement => item !== null && !item.disabled,
  );
  if (buttons.length === 0) return;
  const active = document.activeElement;
  const index = buttons.findIndex((button) => button === active);
  event.preventDefault();
  if (event.shiftKey) {
    const next = index <= 0 ? buttons[buttons.length - 1]! : buttons[index - 1]!;
    next.focus();
  } else {
    const next = index === -1 || index === buttons.length - 1 ? buttons[0]! : buttons[index + 1]!;
    next.focus();
  }
}

function startListening(): void {
  if (listening) return;
  listening = true;
  document.addEventListener("keydown", onKeydown);
}

function stopListening(): void {
  if (!listening) return;
  listening = false;
  document.removeEventListener("keydown", onKeydown);
}

watch(
  () => props.open,
  async (open) => {
    if (open) {
      previousFocus =
        document.activeElement instanceof HTMLElement
          ? document.activeElement
          : null;
      startListening();
      await nextTick();
      (cancelButton.value ?? confirmButton.value)?.focus();
    } else {
      stopListening();
      restoreFocus();
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  stopListening();
  restoreFocus();
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="confirm-dialog__backdrop"
      @click.self="requestCancel"
    >
      <section
        ref="panel"
        class="confirm-dialog"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-dialog-title"
      >
        <h2 id="confirm-dialog-title" class="confirm-dialog__title">{{ title }}</h2>
        <div class="confirm-dialog__body">
          <slot />
        </div>
        <div class="confirm-dialog__actions">
          <button
            ref="cancelButton"
            class="secondary-action"
            type="button"
            :disabled="busy"
            @click="requestCancel"
          >
            {{ cancelText }}
          </button>
          <button
            ref="confirmButton"
            class="confirm-dialog__confirm"
            :class="danger ? 'confirm-dialog__confirm--danger' : 'primary-action'"
            type="button"
            :disabled="busy"
            @click="requestConfirm"
          >
            {{ confirmText }}
          </button>
        </div>
      </section>
    </div>
  </Teleport>
</template>
