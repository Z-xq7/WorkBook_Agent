<script setup lang="ts">
import { computed, onMounted, ref } from "vue";

import { getAdminUsage } from "@/api/adminUsage";
import type { AdminUsage, UsageDays } from "@/api/adminUsage";
import { ApiError } from "@/api/http";

const usage = ref<AdminUsage | null>(null);
const days = ref<UsageDays>(30);
const loading = ref(true);
const error = ref("");
let serial = 0;

const windowLabel = computed(() =>
  usage.value
    ? `${usage.value.window.start_date} 至 ${usage.value.window.end_date}`
    : "",
);
const successRateText = computed(() => {
  const rate = usage.value?.generation.success_rate;
  return rate === null || rate === undefined ? "—" : `${Math.round(rate * 100)}%`;
});
const hasUsageRows = computed(
  () => (usage.value?.by_feature.length ?? 0) > 0,
);

function money(value: number): string {
  return `¥${value.toFixed(2)}`;
}

function tokenText(value: number): string {
  return value.toLocaleString("zh-CN");
}

function calibrationDeviation(value: number | null): string {
  return value === null ? "—" : value.toFixed(2);
}

async function load(): Promise<void> {
  const current = ++serial;
  const targetDays = days.value;
  loading.value = true;
  error.value = "";
  try {
    const next = await getAdminUsage(targetDays);
    if (current !== serial || targetDays !== days.value) return;
    usage.value = next;
  } catch (reason) {
    if (current !== serial || targetDays !== days.value) return;
    usage.value = null;
    error.value =
      reason instanceof ApiError ? reason.message : "用量数据加载失败，请稍后重试";
  } finally {
    if (current === serial) {
      loading.value = false;
    }
  }
}

function changeWindow(next: UsageDays): void {
  if (next === days.value) return;
  days.value = next;
  void load();
}

onMounted(() => {
  void load();
});
</script>

<template>
  <section class="workspace-view admin-usage" aria-labelledby="admin-usage-title">
    <div class="workspace-title-row">
      <div>
        <p class="section-label">系统</p>
        <h1 id="admin-usage-title">用量与运行参数</h1>
      </div>
      <div class="usage-window-switch" role="group" aria-label="统计窗口">
        <button
          type="button"
          :class="{ active: days === 30 }"
          :aria-pressed="days === 30"
          :disabled="loading"
          @click="changeWindow(30)"
        >
          近 30 天
        </button>
        <button
          type="button"
          :class="{ active: days === 90 }"
          :aria-pressed="days === 90"
          :disabled="loading"
          @click="changeWindow(90)"
        >
          近 90 天
        </button>
      </div>
    </div>

    <p v-if="loading" class="loading-line" role="status">正在加载用量数据…</p>
    <div v-else-if="error" class="form-notice" role="alert">
      {{ error }}
      <button class="text-button" type="button" @click="load">重试</button>
    </div>

    <template v-else-if="usage">
      <div class="usage-summary">
        <article class="kb-card usage-stat usage-stat--cost">
          <span class="usage-stat__label">本月平台成本（{{ usage.month.label }}）</span>
          <strong class="usage-stat__value">{{ money(usage.month.cost_yuan) }}</strong>
          <span class="usage-stat__meta">全部模型调用成本合计</span>
        </article>
        <article class="kb-card usage-stat">
          <span class="usage-stat__label">本月 token</span>
          <strong class="usage-stat__value">
            {{ tokenText(usage.month.tokens_in) }} / {{ tokenText(usage.month.tokens_out) }}
          </strong>
          <span class="usage-stat__meta">输入 / 输出</span>
        </article>
        <article class="kb-card usage-stat">
          <span class="usage-stat__label">生成成功率</span>
          <strong class="usage-stat__value">{{ successRateText }}</strong>
          <span class="usage-stat__meta">
            成功 {{ usage.generation.succeeded }} · 失败
            {{ usage.generation.failed }} · 取消 {{ usage.generation.cancelled }}
          </span>
        </article>
        <article class="kb-card usage-stat">
          <span class="usage-stat__label">统计窗口</span>
          <strong class="usage-stat__value usage-stat__value--sm">{{ windowLabel }}</strong>
          <span class="usage-stat__meta">共 {{ usage.window.days }} 天 · 生成任务 {{ usage.generation.total }} 次</span>
        </article>
      </div>

      <article class="kb-card usage-table-card" aria-labelledby="usage-feature-title">
        <header class="usage-card__head">
          <h2 id="usage-feature-title">按功能用量</h2>
          <span class="helper-copy">窗口内模型调用按功能汇总</span>
        </header>
        <p v-if="!hasUsageRows" class="helper-copy">窗口内暂无模型调用记录</p>
        <div v-else class="usage-table-wrap">
          <table class="usage-table">
            <thead>
              <tr>
                <th scope="col">功能</th>
                <th scope="col">调用</th>
                <th scope="col">失败</th>
                <th scope="col">输入 token</th>
                <th scope="col">输出 token</th>
                <th scope="col">成本</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in usage.by_feature" :key="row.feature">
                <th scope="row">{{ row.label }}</th>
                <td>{{ row.calls }}</td>
                <td>{{ row.failed }}</td>
                <td>{{ tokenText(row.tokens_in) }}</td>
                <td>{{ tokenText(row.tokens_out) }}</td>
                <td>{{ money(row.cost_yuan) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>

      <article class="kb-card usage-table-card" aria-labelledby="usage-model-title">
        <header class="usage-card__head">
          <h2 id="usage-model-title">按模型用量</h2>
          <span class="helper-copy">含平台默认模型与用户自定义模型</span>
        </header>
        <p v-if="usage.by_model.length === 0" class="helper-copy">窗口内暂无模型调用记录</p>
        <div v-else class="usage-table-wrap">
          <table class="usage-table">
            <thead>
              <tr>
                <th scope="col">模型</th>
                <th scope="col">来源</th>
                <th scope="col">调用</th>
                <th scope="col">输入 token</th>
                <th scope="col">输出 token</th>
                <th scope="col">成本</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in usage.by_model" :key="`${row.model}:${row.model_source}`">
                <th scope="row">{{ row.model }}</th>
                <td>{{ row.model_source === "official" ? "平台默认" : "自定义" }}</td>
                <td>{{ row.calls }}</td>
                <td>{{ tokenText(row.tokens_in) }}</td>
                <td>{{ tokenText(row.tokens_out) }}</td>
                <td>{{ money(row.cost_yuan) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>

      <article class="kb-card usage-config" aria-labelledby="usage-config-title">
        <header class="usage-card__head">
          <h2 id="usage-config-title">运行参数（只读）</h2>
          <span class="helper-copy">修改需调整服务端环境变量并重启服务</span>
        </header>
        <dl class="usage-config__list">
          <div v-for="item in usage.config" :key="item.key" class="usage-config__item">
            <dt>
              <strong>{{ item.label }}</strong>
              <small>{{ item.description }}</small>
            </dt>
            <dd>{{ item.value }}</dd>
          </div>
        </dl>
      </article>

      <article class="kb-card usage-calibration" aria-labelledby="usage-calibration-title">
        <header class="usage-card__head">
          <h2 id="usage-calibration-title">难度标定观测</h2>
          <span class="helper-copy">
            窗口内样本 {{ usage.calibration.sample_count }} 题 ·
            平均绝对偏差 {{ calibrationDeviation(usage.calibration.mean_abs_deviation) }}
          </span>
        </header>
        <ul class="usage-calibration__tiers">
          <li v-for="tier in usage.calibration.tiers" :key="tier.difficulty">
            <strong>{{ tier.label }}</strong>
            <span>目标 {{ Math.round(tier.target_rate * 100) }}%</span>
            <span>
              实测
              {{ tier.actual_rate === null ? "暂无" : `${Math.round(tier.actual_rate * 100)}%` }}
            </span>
            <span>偏差 {{ tier.deviation === null ? "—" : tier.deviation.toFixed(2) }}</span>
            <span>作答 {{ tier.answered }} 题</span>
          </li>
        </ul>
      </article>
    </template>
  </section>
</template>
