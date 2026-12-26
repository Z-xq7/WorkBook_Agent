<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";

import { ApiError } from "@/api/http";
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

const BLOOM_LABELS: Record<string, string> = {
  remember: "记忆",
  understand: "理解",
  apply: "应用",
  analyze: "分析",
};

const QUESTION_MIX_COPY = "含单选 4、多选 2、判断 2、填空 1、代码填空 1";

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
    return "近 14 天无作答";
  }
  return `近 14 天正确率 ${percent(item.recent_accuracy)}（${item.recent_sample_count} 次作答）`;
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
        <p class="workspace-lead">
          根据近 14 天答题表现，为你找到最值得优先强化的 3 个考点。
        </p>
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
      <p class="helper-copy">
        当前各考点的分层掌握度与近 14 天正确率均达标，暂时没有需要优先强化的考点。可在智能出题中自选考点继续练习。
      </p>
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
      >
        <header class="recommendation-card__head">
          <span class="recommendation-rank" aria-label="推荐排名">
            #{{ index + 1 }}
          </span>
          <div class="recommendation-card__title">
            <p class="section-label">{{ item.kp_code }}</p>
            <h2>{{ item.kp_name }}</h2>
            <p class="helper-copy">
              {{ item.subject_name }} · {{ item.chapter_name }}
            </p>
          </div>
          <span class="tag indigo">
            推荐 {{ PATH_LABELS[item.recommended_path] }}
          </span>
        </header>

        <dl class="recommendation-metrics">
          <div>
            <dt>目标层次</dt>
            <dd>{{ BLOOM_LABELS[item.bloom_level] ?? item.bloom_level }}</dd>
          </div>
          <div>
            <dt>层次掌握度</dt>
            <dd>{{ percent(item.mastery) }}</dd>
          </div>
          <div>
            <dt>汇总掌握度</dt>
            <dd>{{ percent(item.overall) }}</dd>
          </div>
          <div>
            <dt>近期表现</dt>
            <dd>{{ recentPerformance(item) }}</dd>
          </div>
        </dl>

        <div class="recommendation-mastery" aria-hidden="true">
          <div class="recommendation-mastery__item">
            <span class="recommendation-mastery__bar">
              <i :style="{ height: `${Math.min(100, Math.round(item.mastery * 100))}%` }"></i>
            </span>
            <strong>{{ percent(item.mastery) }}</strong>
            <small>层次掌握度</small>
          </div>
          <div class="recommendation-mastery__item">
            <span class="recommendation-mastery__bar recommendation-mastery__bar--alt">
              <i :style="{ height: `${Math.min(100, Math.round(item.overall * 100))}%` }"></i>
            </span>
            <strong>{{ percent(item.overall) }}</strong>
            <small>综合掌握度</small>
          </div>
        </div>

        <p class="recommendation-reason">{{ item.reason }}</p>

        <p
          v-if="actionError?.kpId === item.kp_id"
          class="form-notice recommendation-card__error"
          role="alert"
        >
          {{ actionError.message }}
        </p>

        <div class="recommendation-paths">
          <section
            v-for="option in item.paths"
            :key="option.path"
            class="recommendation-path"
            :class="{
              'recommendation-path--recommended': option.recommended,
              'recommendation-path--unavailable': !option.applicable,
            }"
            :aria-label="`${PATH_LABELS[option.path]}路径`"
          >
            <div class="recommendation-path__head">
              <h3>{{ PATH_LABELS[option.path] }}</h3>
              <span v-if="option.recommended" class="tag indigo">
                推荐路径
              </span>
              <span v-else-if="option.applicable" class="tag green">
                可用
              </span>
              <span v-else class="tag">不适用</span>
            </div>
            <p class="recommendation-path__reason">{{ option.reason }}</p>
            <div class="recommendation-path__actions">
              <button
                class="primary-action"
                type="button"
                :disabled="!option.applicable || submitting !== null"
                @click="generate(item, option)"
              >
                {{
                  isSubmitting(item.kp_id, option.path)
                    ? "正在创建…"
                    : `生成 10 道专项练习（${PATH_LABELS[option.path]}）`
                }}
              </button>
              <p v-if="option.applicable" class="helper-copy">
                {{ QUESTION_MIX_COPY }}
              </p>
            </div>
          </section>
        </div>
      </article>
    </div>
  </section>
</template>
