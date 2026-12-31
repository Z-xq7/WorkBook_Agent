<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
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
const featureItem = computed(() => overview.value?.items[0] ?? null);
const alternateItems = computed(() => overview.value?.items.slice(1) ?? []);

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

/**
 * 推荐理由只解释“为什么是它/为什么排前面”，数据值留在上方指标行里；
 * 没有任何可用依据（如尚无作答题）时返回空串，只保留数据行。
 */
function recommendationReason(item: RecommendationItem): string {
  const level = `${bloomLabel(item.bloom_level)}层`;
  const samples = item.recent_sample_count;
  const accuracy = item.recent_accuracy;
  const record =
    samples > 0 && accuracy !== null
      ? `近 14 天 ${Math.round(accuracy * samples)} / ${samples} 正确`
      : "";
  if (item.recommended_path === "prerequisite") {
    const prerequisite = item.paths.find((option) => option.path === "prerequisite");
    const scopeName = prerequisite?.scope_kp_name;
    if (scopeName) {
      return record
        ? `本层次（${level}）掌握偏低，且前置考点「${scopeName}」更薄弱；${record}，因此先补前驱再攻本考点。`
        : `本层次（${level}）掌握偏低，且前置考点「${scopeName}」更薄弱，因此先补前驱再攻本考点。`;
    }
    return record
      ? `本层次（${level}）掌握偏低且没有更具体的前置证据；${record}，因此先补基础再攻本考点。`
      : "";
  }
  if (!record) return "";
  if (item.recommended_path === "consolidate") {
    return `本层次（${level}）已基本达标，但${record}，稳定性不足，因此优先巩固。`;
  }
  return `本层次（${level}）是当前最薄弱层次，${record}，因此优先安排专项练习。`;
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
        v-if="featureItem"
        :key="featureItem.kp_id"
        class="recommendation-card recommendation-card--feature"
      >
        <header class="recommendation-card__head">
          <span class="tag indigo">优先推荐</span>
          <span class="recommendation-rank" aria-label="推荐排名">#1</span>
        </header>

        <div class="recommendation-feature">
          <div
            class="recommendation-mastery-ring"
            :class="masteryToneClass(featureItem.mastery)"
            role="img"
            :aria-label="`本层次掌握度 ${percent(featureItem.mastery)}`"
          >
            <svg viewBox="0 0 120 120" aria-hidden="true">
              <circle class="recommendation-mastery-ring__track" cx="60" cy="60" r="48" />
              <circle
                class="recommendation-mastery-ring__value"
                cx="60"
                cy="60"
                r="48"
                pathLength="100"
                :stroke-dasharray="`${Math.round(featureItem.mastery * 100)} 100`"
              />
            </svg>
            <strong>{{ percent(featureItem.mastery) }}</strong>
            <span>本层次</span>
          </div>

          <div class="recommendation-feature__copy">
            <div class="recommendation-card__title">
              <h2>{{ featureItem.kp_name }}</h2>
              <p>
                {{ featureItem.subject_name }} · {{ featureItem.chapter_name }} ·
                {{ bloomLabel(featureItem.bloom_level) }}层
              </p>
            </div>
            <dl class="recommendation-metrics">
              <div>
                <dt>全层次汇总</dt>
                <dd>{{ percent(featureItem.overall) }}</dd>
              </div>
              <div>
                <dt>近期表现</dt>
                <dd>{{ recentPerformance(featureItem) }}</dd>
              </div>
            </dl>
            <p
              v-if="recommendationReason(featureItem)"
              class="recommendation-reason"
            >
              {{ recommendationReason(featureItem) }}
            </p>
          </div>
        </div>

        <p
          v-if="actionError?.kpId === featureItem.kp_id"
          class="form-notice recommendation-card__error"
          role="alert"
        >
          {{ actionError.message }}
        </p>

        <div class="recommendation-paths">
          <template
            v-for="option in featureItem.paths.filter((path) => path.applicable)"
            :key="option.path"
          >
            <button
              v-if="option.path === preferredOption(featureItem)?.path"
              class="primary-action"
              type="button"
              :disabled="submitting !== null"
              @click="generate(featureItem, option)"
            >
              {{
                isSubmitting(featureItem.kp_id, option.path)
                  ? "正在创建…"
                  : "生成专项练习"
              }}
            </button>
            <button
              v-else
              class="recommendation-alternative"
              type="button"
              :disabled="submitting !== null"
              @click="generate(featureItem, option)"
            >
              {{
                isSubmitting(featureItem.kp_id, option.path)
                  ? "正在创建…"
                  : `也可${PATH_LABELS[option.path]}`
              }}
            </button>
          </template>
        </div>
      </article>

      <div
        v-if="alternateItems.length > 0"
        class="recommendation-alternates"
      >
        <article
          v-for="(item, index) in alternateItems"
          :key="item.kp_id"
          class="recommendation-card recommendation-card--compact"
        >
          <header class="recommendation-card__head">
            <span class="recommendation-rank" aria-label="推荐排名">#{{ index + 2 }}</span>
          </header>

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
              <span class="recommendation-compact__label">本层次</span>
              <i aria-hidden="true">
                <b :style="{ width: `${Math.round(item.mastery * 100)}%` }"></b>
              </i>
              <strong>{{ percent(item.mastery) }}</strong>
            </div>
            <p
              v-if="recommendationReason(item)"
              class="recommendation-reason"
            >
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
        </article>
      </div>
    </div>
  </section>
</template>
