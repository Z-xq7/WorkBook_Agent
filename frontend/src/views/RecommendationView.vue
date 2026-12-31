<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";

import { ApiError } from "@/api/http";
import { bloomLabel } from "@/utils/displayLabels";
import { masteryToneClass } from "@/utils/masteryTone";
import {
  getRecommendations,
  startRecommendation,
  type RecommendationItem,
  type RecommendationOverview,
  type RecommendationPath,
  type RecommendationPathOption,
} from "@/api/recommendations";

const PATH_LABELS: Record<RecommendationPath, string> = {
  prerequisite: "补前驱",
  current: "攻当前",
  consolidate: "巩固",
};

const router = useRouter();
const overview = ref<RecommendationOverview | null>(null);
const loading = ref(false);
const error = ref("");
const submitting = ref<{ kpId: string; path: RecommendationPath } | null>(null);
const actionError = ref<{ kpId: string; message: string } | null>(null);
const idempotencyKeys = new Map<string, string>();

function freshIdempotencyKey(): string {
  const uuid = globalThis.crypto?.randomUUID?.();
  if (uuid) {
    return uuid.replaceAll("-", "");
  }
  const suffix = Math.random().toString(36).slice(2).padEnd(16, "0");
  return `${Date.now().toString(36)}-${suffix}`;
}

function keyFor(kpId: string, path: RecommendationPath): string {
  const combination = `${kpId}:${path}`;
  const existing = idempotencyKeys.get(combination);
  if (existing) {
    return existing;
  }
  const created = freshIdempotencyKey();
  idempotencyKeys.set(combination, created);
  return created;
}

function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

function recentPerformance(item: RecommendationItem): string {
  if (item.recent_accuracy === null || item.recent_sample_count === 0) {
    return "暂无近期作答";
  }
  return `近 14 天正确率 ${percent(item.recent_accuracy)}`;
}

function recommendationReason(item: RecommendationItem): string {
  if (item.recommended_path === "prerequisite") {
    const prerequisite = item.paths.find((option) => option.path === "prerequisite");
    const scopeName = prerequisite?.scope_kp_name;
    return scopeName
      ? `先补齐前置考点「${scopeName}」，再练「${item.kp_name}」。`
      : `前置考点掌握还不够稳，先补齐基础再练「${item.kp_name}」。`;
  }
  if (item.recommended_path === "consolidate") {
    if (item.recent_accuracy !== null && item.recent_sample_count > 0) {
      return `近 14 天正确率 ${percent(item.recent_accuracy)}，再练一组巩固当前层次。`;
    }
    return "当前层次接近稳定，再练一组巩固。";
  }
  if (item.recent_sample_count === 0 || item.recent_accuracy === null) {
    return `当前层次掌握度 ${percent(item.mastery)}，近期还没有作答记录，建议先练一组确认。`;
  }
  return `当前层次掌握度 ${percent(item.mastery)}，近 14 天正确率 ${percent(item.recent_accuracy)}，建议集中重练。`;
}

function preferredOption(item: RecommendationItem): RecommendationPathOption | null {
  return (
    item.paths.find(
      (option) => option.applicable && option.path === item.recommended_path,
    ) ??
    item.paths.find((option) => option.applicable && option.recommended) ??
    item.paths.find((option) => option.applicable) ??
    null
  );
}

function isSubmitting(kpId: string, path: RecommendationPath): boolean {
  return submitting.value?.kpId === kpId && submitting.value.path === path;
}

async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  try {
    overview.value = await getRecommendations();
  } catch (reason) {
    error.value =
      reason instanceof ApiError
        ? reason.message
        : "薄弱点推荐加载失败，请稍后重试";
  } finally {
    loading.value = false;
  }
}

async function generate(
  item: RecommendationItem,
  option: RecommendationPathOption,
): Promise<void> {
  if (!option.applicable || submitting.value !== null) {
    return;
  }
  const kpId = item.kp_id;
  const path = option.path;
  submitting.value = { kpId, path };
  actionError.value = null;
  try {
    const created = await startRecommendation(kpId, path, keyFor(kpId, path));
    await router.push({ path: "/generate", query: { task: created.task_id } });
  } catch (reason) {
    actionError.value = {
      kpId,
      message:
        reason instanceof ApiError
          ? reason.message
          : "创建专项练习失败，请稍后重试",
    };
  } finally {
    submitting.value = null;
  }
}

onMounted(() => {
  void load();
});
</script>

<template>
  <section
    class="recommendation-workspace"
    aria-labelledby="recommendation-title"
  >
    <div class="workspace-title-row">
      <div>
        <h1 id="recommendation-title">薄弱点推荐</h1>
      </div>
    </div>

    <p v-if="loading" class="loading-line" role="status">
      正在计算薄弱点推荐…
    </p>

    <div v-if="error" class="recommendation-error">
      <p class="form-notice" role="alert">{{ error }}</p>
      <button class="secondary-action" type="button" @click="load">
        重新加载
      </button>
    </div>

    <section
      v-if="overview && overview.items.length === 0 && !error"
      class="recommendation-empty"
    >
      <strong>暂无推荐薄弱考点</strong>
      <RouterLink class="primary-link" to="/generate">
        前往智能出题
      </RouterLink>
    </section>

    <div
      v-if="overview && overview.items.length > 0"
      class="recommendation-list"
    >
      <article
        v-for="(item, index) in overview.items"
        :key="item.kp_id"
        class="recommendation-card"
        :class="{
          'recommendation-card--feature': index === 0,
          'recommendation-card--compact': index > 0,
        }"
      >
        <header class="recommendation-card__head">
          <span v-if="index === 0" class="tag indigo">优先推荐</span>
          <span class="recommendation-rank" aria-label="推荐排名">#{{ index + 1 }}</span>
        </header>

        <template v-if="index === 0">
          <div class="recommendation-feature">
            <div
              class="recommendation-mastery-ring"
              :class="masteryToneClass(item.mastery)"
              role="img"
              :aria-label="`当前掌握度 ${percent(item.mastery)}`"
            >
              <svg viewBox="0 0 120 120" aria-hidden="true">
                <circle class="recommendation-mastery-ring__track" cx="60" cy="60" r="48" />
                <circle
                  class="recommendation-mastery-ring__value"
                  cx="60"
                  cy="60"
                  r="48"
                  pathLength="100"
                  :stroke-dasharray="`${Math.round(item.mastery * 100)} 100`"
                />
              </svg>
              <strong>{{ percent(item.mastery) }}</strong>
              <span>当前掌握度</span>
            </div>

            <div class="recommendation-feature__copy">
              <div class="recommendation-card__title">
                <h2>{{ item.kp_name }}</h2>
                <p>
                  {{ item.subject_name }} · {{ item.chapter_name }} ·
                  {{ bloomLabel(item.bloom_level) }}层
                </p>
              </div>
              <dl class="recommendation-metrics">
                <div>
                  <dt>汇总掌握度</dt>
                  <dd>{{ percent(item.overall) }}</dd>
                </div>
                <div>
                  <dt>近期表现</dt>
                  <dd>{{ recentPerformance(item) }}</dd>
                </div>
              </dl>
              <p class="recommendation-reason">
                {{ recommendationReason(item) }}
              </p>
            </div>
          </div>

          <p
            v-if="actionError?.kpId === item.kp_id"
            class="form-notice recommendation-card__error"
            role="alert"
          >
            {{ actionError.message }}
          </p>

          <div class="recommendation-paths">
            <template
              v-for="option in item.paths.filter((path) => path.applicable)"
              :key="option.path"
            >
              <button
                v-if="option.path === preferredOption(item)?.path"
                class="primary-action"
                type="button"
                :disabled="submitting !== null"
                @click="generate(item, option)"
              >
                {{
                  isSubmitting(item.kp_id, option.path)
                    ? "正在创建…"
                    : "生成专项练习"
                }}
              </button>
              <button
                v-else
                class="recommendation-alternative"
                type="button"
                :disabled="submitting !== null"
                @click="generate(item, option)"
              >
                {{
                  isSubmitting(item.kp_id, option.path)
                    ? "正在创建…"
                    : `也可${PATH_LABELS[option.path]}`
                }}
              </button>
            </template>
          </div>
        </template>

        <template v-else>
          <div class="recommendation-compact__body">
            <div class="recommendation-card__title">
              <h2>{{ item.kp_name }}</h2>
              <p>
                {{ item.subject_name }} · {{ item.chapter_name }} ·
                {{ bloomLabel(item.bloom_level) }}层
              </p>
            </div>
            <div
              class="recommendation-compact__mastery"
              :class="masteryToneClass(item.mastery)"
            >
              <i aria-hidden="true">
                <b :style="{ width: `${Math.round(item.mastery * 100)}%` }"></b>
              </i>
              <strong>{{ percent(item.mastery) }}</strong>
            </div>
            <p class="recommendation-reason">
              {{ recommendationReason(item) }}
            </p>
          </div>

          <p
            v-if="actionError?.kpId === item.kp_id"
            class="form-notice recommendation-card__error"
            role="alert"
          >
            {{ actionError.message }}
          </p>

          <button
            v-if="preferredOption(item)"
            class="secondary-action recommendation-compact__action"
            type="button"
            :disabled="submitting !== null"
            @click="generate(item, preferredOption(item)!)"
          >
            {{
              isSubmitting(item.kp_id, preferredOption(item)!.path)
                ? "正在创建…"
                : "生成专项练习"
            }}
          </button>
        </template>
      </article>
    </div>
  </section>
</template>
