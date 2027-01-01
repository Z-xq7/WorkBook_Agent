<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { ApiError } from "@/api/http";
import {
  QUESTION_TYPE_LABELS,
  QUESTION_TYPES,
  type QuestionTypeCode,
} from "@/api/generation";
import type {
  DefaultDifficulty,
  Gender,
  ProfileUpdatePayload,
  QuestionTypeCounts,
  UserPreferences,
  UserSettingsView,
} from "@/api/userSettings";
import { useAuthStore } from "@/stores/auth";
import { usePetStore } from "@/stores/pagePet";
import { useUserSettingsStore } from "@/stores/userSettings";
import { formatBeijingDate } from "@/utils/displayLabels";
import {
  PET_SCOPE_LABELS,
  PET_TEMPERAMENT_LABELS,
  type PetScope,
  type PetTemperament,
} from "@/utils/pagePagePet";

type SectionKey =
  | "profile"
  | "security"
  | "preferences"
  | "companion"
  | "notifications"
  | "privacy";

const SECTION_LIST: Array<{ key: SectionKey; label: string }> = [
  { key: "profile", label: "个人资料" },
  { key: "security", label: "账号与安全" },
  { key: "preferences", label: "学习偏好" },
  { key: "companion", label: "学习伙伴" },
  { key: "notifications", label: "通知提醒" },
  { key: "privacy", label: "数据与隐私" },
];

const GENDER_OPTIONS: Array<{ value: Gender; label: string }> = [
  { value: "unspecified", label: "不透露" },
  { value: "male", label: "男" },
  { value: "female", label: "女" },
  { value: "other", label: "其他" },
];

const DIFFICULTY_OPTIONS: Array<{ value: DefaultDifficulty; label: string }> = [
  { value: "auto", label: "自动" },
  { value: "basic", label: "基础" },
  { value: "intermediate", label: "提高" },
  { value: "advanced", label: "进阶" },
];

const EMPTY_TYPE_COUNTS: QuestionTypeCounts = {
  single_choice: 0,
  multiple_choice: 0,
  judge: 0,
  fill_blank: 0,
  code_fill: 0,
  short_answer: 0,
  coding: 0,
};

function typeCountsDefault(count = 15): QuestionTypeCounts {
  const single = Number.isInteger(count) && count >= 5 && count <= 20 ? count : 15;
  return { ...EMPTY_TYPE_COUNTS, single_choice: single };
}

type TypeCountInputs = Record<QuestionTypeCode, string | number>;

const auth = useAuthStore();
const store = useUserSettingsStore();
const pet = usePetStore();
pet.bindUser(auth.user?.id ?? null);
const router = useRouter();

const PET_SCOPE_OPTIONS: Array<{ value: PetScope; label: string }> = [
  { value: "all", label: PET_SCOPE_LABELS.all },
  { value: "home", label: PET_SCOPE_LABELS.home },
];
const PET_TEMPERAMENT_OPTIONS: Array<{ value: PetTemperament; label: string }> = [
  { value: "quiet", label: PET_TEMPERAMENT_LABELS.quiet },
  { value: "standard", label: PET_TEMPERAMENT_LABELS.standard },
  { value: "lively", label: PET_TEMPERAMENT_LABELS.lively },
];
const petTemperamentHint = computed(() => {
  switch (pet.settings.temperament) {
    case "quiet":
      return "安静：不主动搭话，也不随机做小动作，只回应学习事件与点击。";
    case "lively":
      return "活泼：约每 20–30 秒搭话一次，环境动作更频繁，适合喜欢陪伴感的同学。";
    default:
      return "标准：约每 30–40 秒搭话一次、气泡停留 5 秒；练习作答中不随机弹文字，只保留低频率动作。";
  }
});

function setPetEnabled(event: Event): void {
  const target = event.target as HTMLInputElement | null;
  pet.updateSettings({ enabled: target?.checked ?? true });
}

const loading = ref(true);
const loadError = ref("");
const initialSection = (() => {
  const requested =
    typeof window === "undefined"
      ? ""
      : new URLSearchParams(window.location.search).get("section") ?? "";
  return SECTION_LIST.some((item) => item.key === requested)
    ? (requested as SectionKey)
    : "profile";
})();
const activeSection = ref<SectionKey>(initialSection);

const profileForm = reactive({
  nickname: "",
  gender: "unspecified" as Gender,
  age: "" as string | number,
  studentNo: "",
});
const emailInput = ref("");
const emailTouched = ref(false);
const profileSaving = ref(false);
const profileError = ref("");
const profileStatus = ref("");
const emailSaving = ref(false);
const emailError = ref("");
const emailStatus = ref("");

const passwordForm = reactive({
  current: "",
  next: "",
  confirm: "",
});
const passwordSaving = ref(false);
const passwordError = ref("");

const prefsForm = reactive({
  dailyGoal: "15" as string | number,
  defaultCount: "15" as string | number,
  defaultDifficulty: "auto" as DefaultDifficulty,
  referenceMasteryEnabled: true,
  typeCountsEnabled: false,
  typeCounts: typeCountsDefault() as TypeCountInputs,
});
const prefsSaving = ref(false);
const prefsError = ref("");
const prefsStatus = ref("");
const typeCountsConfigured = ref(false);

const noticeForm = reactive({
  feedbackNoticeEnabled: true,
  reminderEnabled: false,
  reminderTime: "",
  reviewDueNoticeEnabled: true,
});
const noticeSaving = ref(false);
const noticeError = ref("");
const noticeStatus = ref("");

const exporting = ref(false);
const exportError = ref("");
const exportStatus = ref("");

const deletionPassword = ref("");
const deletionConfirming = ref(false);
const deletionBusy = ref(false);
const deletionError = ref("");
const deletionStatus = ref("");

const isAdmin = computed(() => auth.user?.role === "admin");
const deletion = computed(() => store.deletion);
const hasEmail = computed(() => Boolean(store.settings?.profile.email));
const displayName = computed(() => {
  const fromStore = store.settings?.profile.display_name;
  if (fromStore) return fromStore;
  const login = auth.user?.login ?? "";
  return login.includes("@") ? login.split("@")[0] || login : login;
});
const avatarText = computed(() => (displayName.value || "?").slice(0, 1).toUpperCase());

function messageOf(reason: unknown, fallback: string): string {
  return reason instanceof ApiError && reason.message ? reason.message : fallback;
}

function syncProfile(view: UserSettingsView): void {
  profileForm.nickname = view.profile.nickname ?? "";
  profileForm.gender = view.profile.gender;
  profileForm.age = view.profile.age === null ? "" : String(view.profile.age);
  profileForm.studentNo = view.profile.student_no ?? "";
}

function syncEmail(view: UserSettingsView): void {
  emailInput.value = view.profile.email ?? "";
  emailTouched.value = false;
}

function syncPreferences(view: UserSettingsView): void {
  prefsForm.dailyGoal = String(view.preferences.daily_goal);
  prefsForm.defaultCount = String(view.preferences.default_question_count);
  prefsForm.defaultDifficulty = view.preferences.default_difficulty;
  prefsForm.referenceMasteryEnabled = view.preferences.reference_mastery_enabled;
  const counts = view.preferences.default_question_type_counts;
  prefsForm.typeCountsEnabled = counts !== null;
  typeCountsConfigured.value = counts !== null;
  prefsForm.typeCounts = counts
    ? { ...counts }
    : typeCountsDefault(view.preferences.default_question_count);
}

function syncNotifications(view: UserSettingsView): void {
  noticeForm.feedbackNoticeEnabled = view.preferences.feedback_notice_enabled;
  noticeForm.reminderEnabled = view.preferences.daily_reminder_enabled;
  noticeForm.reminderTime = view.preferences.daily_reminder_time ?? "";
  noticeForm.reviewDueNoticeEnabled = view.preferences.review_due_notice_enabled;
}

function applyAllFromStore(): void {
  if (!store.settings) return;
  syncProfile(store.settings);
  syncEmail(store.settings);
  syncPreferences(store.settings);
  syncNotifications(store.settings);
}

function parseRange(
  raw: string | number,
  label: string,
  min: number,
  max: number,
): number {
  const trimmed = String(raw).trim();
  if (!/^\d+$/.test(trimmed)) {
    throw new Error(`${label}必须为 ${min} 到 ${max} 之间的整数`);
  }
  const value = Number(trimmed);
  if (value < min || value > max) {
    throw new Error(`${label}必须在 ${min} 到 ${max} 之间`);
  }
  return value;
}

function profilePayload(): ProfileUpdatePayload {
  const saved = store.settings;
  if (!saved) throw new Error("个人设置尚未加载");
  const ageText = String(profileForm.age).trim();
  const age =
    ageText === "" ? null : parseRange(ageText, "年龄", 10, 100);
  return {
    nickname: profileForm.nickname.trim() || null,
    gender: profileForm.gender,
    age,
    email: saved.profile.email,
    student_no: profileForm.studentNo.trim() || null,
  };
}

function storedProfilePayload(email: string | null): ProfileUpdatePayload {
  const saved = store.settings;
  if (!saved) throw new Error("个人设置尚未加载");
  return {
    nickname: saved.profile.nickname,
    gender: saved.profile.gender,
    age: saved.profile.age,
    email,
    student_no: saved.profile.student_no,
  };
}

type LearningPreferencesPart = Pick<
  UserPreferences,
  | "daily_goal"
  | "default_question_count"
  | "default_difficulty"
  | "reference_mastery_enabled"
  | "default_question_type_counts"
>;
type NoticePreferencesPart = Pick<
  UserPreferences,
  | "feedback_notice_enabled"
  | "review_due_notice_enabled"
  | "daily_reminder_enabled"
  | "daily_reminder_time"
>;

function buildPreferences(
  learningPart: LearningPreferencesPart,
  noticePart: NoticePreferencesPart,
): UserPreferences {
  return {
    daily_goal: learningPart.daily_goal,
    default_question_count: learningPart.default_question_count,
    default_difficulty: learningPart.default_difficulty,
    reference_mastery_enabled: learningPart.reference_mastery_enabled,
    default_question_type_counts: learningPart.default_question_type_counts,
    feedback_notice_enabled: noticePart.feedback_notice_enabled,
    review_due_notice_enabled: noticePart.review_due_notice_enabled,
    daily_reminder_enabled: noticePart.daily_reminder_enabled,
    daily_reminder_time: noticePart.daily_reminder_time,
  };
}

function savedPreferencesPart(view: UserSettingsView): LearningPreferencesPart {
  const { preferences } = view;
  return {
    daily_goal: preferences.daily_goal,
    default_question_count: preferences.default_question_count,
    default_difficulty: preferences.default_difficulty,
    reference_mastery_enabled: preferences.reference_mastery_enabled,
    default_question_type_counts: preferences.default_question_type_counts
      ? { ...preferences.default_question_type_counts }
      : null,
  };
}

function savedNoticePart(view: UserSettingsView): NoticePreferencesPart {
  const { preferences } = view;
  return {
    feedback_notice_enabled: preferences.feedback_notice_enabled,
    review_due_notice_enabled: preferences.review_due_notice_enabled,
    daily_reminder_enabled: preferences.daily_reminder_enabled,
    daily_reminder_time: preferences.daily_reminder_time,
  };
}

function parseTypeCount(raw: string | number): number | null {
  const text = String(raw).trim();
  if (!/^\d+$/.test(text)) return null;
  const value = Number(text);
  return value >= 0 && value <= 20 ? value : null;
}

const typeCountsValid = computed(() =>
  QUESTION_TYPES.every((type) => parseTypeCount(prefsForm.typeCounts[type]) !== null),
);

const typeCountsTotal = computed(() =>
  QUESTION_TYPES.reduce(
    (total, type) => total + (parseTypeCount(prefsForm.typeCounts[type]) ?? 0),
    0,
  ),
);

const typeCountsRangeValid = computed(
  () => typeCountsTotal.value >= 5 && typeCountsTotal.value <= 20,
);

function parsedTypeCounts(): QuestionTypeCounts | null {
  if (!prefsForm.typeCountsEnabled) return null;
  const counts = {} as QuestionTypeCounts;
  let total = 0;
  for (const type of QUESTION_TYPES) {
    const value = parseTypeCount(prefsForm.typeCounts[type]);
    if (value === null) {
      throw new Error(`${QUESTION_TYPE_LABELS[type]}数量必须为 0 到 20 的整数`);
    }
    counts[type] = value;
    total += value;
  }
  if (total < 5 || total > 20) {
    throw new Error("默认题型配比合计必须在 5 到 20 题之间");
  }
  return counts;
}

function toggleTypeCounts(): void {
  if (!prefsForm.typeCountsEnabled) return;
  if (
    typeCountsConfigured.value &&
    typeCountsValid.value &&
    typeCountsRangeValid.value
  ) {
    return;
  }
  let count = 15;
  try {
    count = parseRange(prefsForm.defaultCount, "默认出题题量", 5, 20);
  } catch {
    count = 15;
  }
  prefsForm.typeCounts = typeCountsDefault(count);
}

async function loadSettings(): Promise<void> {
  loading.value = true;
  loadError.value = "";
  try {
    const ok = await store.load(true);
    if (!ok) {
      loadError.value = store.error || "个人设置加载失败，请稍后重试";
    } else {
      applyAllFromStore();
      profileError.value = "";
      emailError.value = "";
      passwordError.value = "";
      prefsError.value = "";
      noticeError.value = "";
      exportError.value = "";
      deletionError.value = "";
    }
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  void loadSettings();
});

function selectSection(key: SectionKey): void {
  activeSection.value = key;
  if (typeof window !== "undefined") {
    const url = new URL(window.location.href);
    url.searchParams.set("section", key);
    window.history.replaceState(window.history.state, "", url);
  }
}

async function saveProfile(): Promise<void> {
  if (profileSaving.value) return;
  profileError.value = "";
  profileStatus.value = "";
  profileSaving.value = true;
  try {
    const view = await store.saveProfile(profilePayload());
    syncProfile(view);
    if (!emailTouched.value) syncEmail(view);
    profileStatus.value = "资料已保存";
  } catch (reason) {
    profileError.value =
      reason instanceof Error && !(reason instanceof ApiError)
        ? reason.message
        : messageOf(reason, "保存资料失败，请稍后重试");
  } finally {
    profileSaving.value = false;
  }
}

async function saveEmail(clear = false): Promise<void> {
  if (emailSaving.value) return;
  emailError.value = "";
  emailStatus.value = "";
  emailSaving.value = true;
  try {
    const email = clear ? null : emailInput.value.trim() || null;
    const view = await store.saveProfile(storedProfilePayload(email));
    syncEmail(view);
    emailStatus.value = clear || email === null ? "邮箱已解除绑定" : "邮箱已保存";
  } catch (reason) {
    emailError.value =
      reason instanceof Error && !(reason instanceof ApiError)
        ? reason.message
        : messageOf(reason, "保存邮箱失败，请稍后重试");
  } finally {
    emailSaving.value = false;
  }
}

async function submitPassword(): Promise<void> {
  if (passwordSaving.value) return;
  passwordError.value = "";
  if (!passwordForm.current) {
    passwordError.value = "请输入当前密码";
    return;
  }
  if (passwordForm.next.length < 12 || passwordForm.next.length > 256) {
    passwordError.value = "新密码长度必须在 12 到 256 个字符之间";
    return;
  }
  if (passwordForm.next !== passwordForm.confirm) {
    passwordError.value = "两次输入的新密码不一致";
    return;
  }
  if (passwordForm.next === passwordForm.current) {
    passwordError.value = "新密码不能与当前密码相同";
    return;
  }
  passwordSaving.value = true;
  try {
    await store.changePassword({
      current_password: passwordForm.current,
      new_password: passwordForm.next,
    });
    const notice = "密码已修改，请使用新密码重新登录";
    await auth.logout();
    auth.notice = notice;
    await router.replace("/login");
  } catch (reason) {
    passwordError.value = messageOf(reason, "修改密码失败，请稍后重试");
  } finally {
    passwordSaving.value = false;
  }
}

function stepPref(
  field: "dailyGoal" | "defaultCount",
  delta: number,
  min: number,
  max: number,
): void {
  const current = Number(prefsForm[field]);
  const base = Number.isFinite(current) && prefsForm[field] !== "" ? current : min;
  const next = Math.min(max, Math.max(min, Math.round(base + delta)));
  prefsForm[field] = String(next);
}

async function savePreferences(): Promise<void> {
  if (prefsSaving.value || noticeSaving.value) return;
  prefsError.value = "";
  prefsStatus.value = "";
  prefsSaving.value = true;
  try {
    const saved = store.settings;
    if (!saved) throw new Error("个人设置尚未加载");
    const payload = buildPreferences(
      {
        daily_goal: parseRange(prefsForm.dailyGoal, "每日目标题量", 5, 50),
        default_question_count: parseRange(
          prefsForm.defaultCount,
          "默认出题题量",
          5,
          20,
        ),
        default_difficulty: prefsForm.defaultDifficulty,
        reference_mastery_enabled: prefsForm.referenceMasteryEnabled,
        default_question_type_counts: parsedTypeCounts(),
      },
      savedNoticePart(saved),
    );
    const view = await store.savePreferences(payload);
    syncPreferences(view);
    prefsStatus.value = "学习偏好已保存";
  } catch (reason) {
    prefsError.value =
      reason instanceof Error && !(reason instanceof ApiError)
        ? reason.message
        : messageOf(reason, "保存学习偏好失败，请稍后重试");
  } finally {
    prefsSaving.value = false;
  }
}

async function saveNotifications(): Promise<void> {
  if (noticeSaving.value || prefsSaving.value) return;
  noticeError.value = "";
  noticeStatus.value = "";
  noticeSaving.value = true;
  try {
    const saved = store.settings;
    if (!saved) throw new Error("个人设置尚未加载");
    const reminderTime = noticeForm.reminderTime.trim() || null;
    if (noticeForm.reminderEnabled && !reminderTime) {
      throw new Error("开启每日提醒时必须设置提醒时间");
    }
    const payload = buildPreferences(savedPreferencesPart(saved), {
      feedback_notice_enabled: noticeForm.feedbackNoticeEnabled,
      review_due_notice_enabled: noticeForm.reviewDueNoticeEnabled,
      daily_reminder_enabled: noticeForm.reminderEnabled,
      daily_reminder_time: reminderTime,
    });
    const view = await store.savePreferences(payload);
    syncNotifications(view);
    noticeStatus.value = "通知设置已保存";
  } catch (reason) {
    noticeError.value =
      reason instanceof Error && !(reason instanceof ApiError)
        ? reason.message
        : messageOf(reason, "保存通知设置失败，请稍后重试");
  } finally {
    noticeSaving.value = false;
  }
}

async function exportData(): Promise<void> {
  if (exporting.value) return;
  exporting.value = true;
  exportError.value = "";
  exportStatus.value = "";
  try {
    await store.exportData();
    exportStatus.value = "已开始下载学习数据";
  } catch (reason) {
    exportError.value = messageOf(reason, "导出学习数据失败，请稍后重试");
  } finally {
    exporting.value = false;
  }
}

async function confirmDeletion(): Promise<void> {
  if (deletionBusy.value) return;
  deletionError.value = "";
  deletionStatus.value = "";
  if (!deletionPassword.value) {
    deletionError.value = "请输入当前密码";
    return;
  }
  deletionBusy.value = true;
  try {
    await store.requestDeletion(deletionPassword.value);
    const notice = "注销申请已提交，30 天内重新登录可撤销";
    await auth.logout();
    auth.notice = notice;
    await router.replace("/login");
  } catch (reason) {
    deletionError.value = messageOf(reason, "注销申请提交失败，请稍后重试");
  } finally {
    deletionBusy.value = false;
  }
}

async function undoDeletion(): Promise<void> {
  if (deletionBusy.value) return;
  deletionBusy.value = true;
  deletionError.value = "";
  deletionStatus.value = "";
  try {
    await store.cancelDeletion();
    deletionStatus.value = "已撤销注销申请";
  } catch (reason) {
    deletionError.value = messageOf(reason, "撤销注销申请失败，请稍后重试");
  } finally {
    deletionBusy.value = false;
  }
}
</script>

<template>
  <section class="settings-view" aria-labelledby="settings-title">
    <div class="workspace-title-row">
      <div>
        <p class="section-label">个人设置</p>
        <h1 id="settings-title">个人设置</h1>
      </div>
    </div>

    <p v-if="loading" class="loading-line" aria-live="polite">正在加载个人设置…</p>
    <div v-else-if="loadError" class="settings-error" role="alert">
      <p>{{ loadError }}</p>
      <button class="secondary-action" type="button" @click="loadSettings">
        重试
      </button>
    </div>

    <div v-else-if="store.settings" class="settings-layout">
      <nav class="settings-nav" aria-label="设置分区" role="tablist">
        <button
          v-for="item in SECTION_LIST"
          :key="item.key"
          class="settings-nav__item"
          :class="{ 'settings-nav__item--active': activeSection === item.key }"
          type="button"
          role="tab"
          :aria-selected="activeSection === item.key"
          :aria-controls="`settings-${item.key}`"
          @click="selectSection(item.key)"
        >
          {{ item.label }}
        </button>
        <RouterLink class="settings-nav__link" to="/settings/model">
          模型设置 →
        </RouterLink>
      </nav>

      <div class="settings-sections">
        <article
          v-show="activeSection === 'profile'"
          id="settings-profile"
          class="settings-card"
          role="tabpanel"
        >
          <header class="settings-card__header">
            <h2>个人资料</h2>
          </header>
          <div class="settings-profile-preview">
            <span class="avatar settings-avatar" aria-hidden="true">{{ avatarText }}</span>
            <div>
              <strong>{{ displayName }}</strong>
              <p>头像按显示名首字自动生成，登录账号不可在此修改。</p>
            </div>
          </div>
          <form class="settings-form" novalidate @submit.prevent="saveProfile">
            <div class="settings-field-grid">
              <label class="settings-field" for="settings-nickname">
                <span>昵称</span>
                <input
                  id="settings-nickname"
                  v-model="profileForm.nickname"
                  type="text"
                  maxlength="20"
                  autocomplete="nickname"
                  placeholder="默认使用登录名"
                  :disabled="profileSaving"
                />
              </label>
              <div class="settings-field">
                <span>性别</span>
                <div class="settings-segmented" role="group" aria-label="性别">
                  <button
                    v-for="option in GENDER_OPTIONS"
                    :key="option.value"
                    type="button"
                    :class="{ active: profileForm.gender === option.value }"
                    :aria-pressed="profileForm.gender === option.value"
                    :disabled="profileSaving"
                    @click="profileForm.gender = option.value"
                  >
                    {{ option.label }}
                  </button>
                </div>
                <select
                  id="settings-gender"
                  v-model="profileForm.gender"
                  class="visually-hidden settings-hidden-select"
                  tabindex="-1"
                  aria-hidden="true"
                  :disabled="profileSaving"
                >
                  <option
                    v-for="option in GENDER_OPTIONS"
                    :key="option.value"
                    :value="option.value"
                  >
                    {{ option.label }}
                  </option>
                </select>
              </div>
              <label class="settings-field" for="settings-age">
                <span>年龄</span>
                <input
                  id="settings-age"
                  v-model="profileForm.age"
                  type="number"
                  min="10"
                  max="100"
                  step="1"
                  inputmode="numeric"
                  placeholder="可选，10–100"
                  :disabled="profileSaving"
                />
              </label>
              <label class="settings-field" for="settings-student-no">
                <span>学号</span>
                <input
                  id="settings-student-no"
                  v-model="profileForm.studentNo"
                  type="text"
                  maxlength="32"
                  autocomplete="off"
                  placeholder="可选，字母、数字、下划线和连字符"
                  :disabled="profileSaving"
                />
              </label>
            </div>
            <p v-if="profileError" class="form-notice" role="alert">{{ profileError }}</p>
            <p v-if="profileStatus" class="settings-status" role="status">{{ profileStatus }}</p>
            <div class="settings-actions">
              <button class="primary-action" type="submit" :disabled="profileSaving">
                {{ profileSaving ? "正在保存…" : "保存资料" }}
              </button>
            </div>
          </form>
        </article>

        <article
          v-show="activeSection === 'security'"
          id="settings-security"
          class="settings-card"
          role="tabpanel"
        >
          <header class="settings-card__header">
            <h2>账号与安全</h2>
          </header>
          <dl class="settings-account-info">
            <div>
              <dt>登录账号</dt>
              <dd>{{ store.settings.account.login }}</dd>
            </div>
            <div>
              <dt>账号角色</dt>
              <dd>{{ isAdmin ? "管理员" : "学生" }}</dd>
            </div>
          </dl>

          <div class="settings-subsection">
            <h3>绑定邮箱</h3>
            <p class="settings-hint">
              仅作联系邮箱，不作为登录凭据，无需验证码；全站唯一，不区分大小写。
            </p>
            <div class="settings-inline-form">
              <label class="settings-field" for="settings-email">
                <span>邮箱地址</span>
                <input
                  id="settings-email"
                  v-model="emailInput"
                  type="email"
                  maxlength="254"
                  autocomplete="email"
                  placeholder="name@example.com"
                  :disabled="emailSaving"
                  @input="emailTouched = true"
                />
              </label>
              <button
                class="secondary-action"
                type="button"
                :disabled="emailSaving"
                @click="saveEmail(false)"
              >
                {{ emailSaving ? "正在保存…" : "保存邮箱" }}
              </button>
              <button
                v-if="hasEmail"
                class="text-button settings-danger-text"
                type="button"
                :disabled="emailSaving"
                @click="saveEmail(true)"
              >
                解除绑定
              </button>
            </div>
            <p v-if="emailError" class="form-notice" role="alert">{{ emailError }}</p>
            <p v-if="emailStatus" class="settings-status" role="status">{{ emailStatus }}</p>
          </div>

          <div class="settings-subsection">
            <h3>修改密码</h3>
            <p class="settings-hint">
              新密码长度为 12 到 256 个字符；修改成功后全部设备需使用新密码重新登录。
            </p>
            <form class="settings-form" novalidate @submit.prevent="submitPassword">
              <div class="settings-field-grid settings-field-grid--three">
                <label class="settings-field" for="settings-current-password">
                  <span>当前密码</span>
                  <input
                    id="settings-current-password"
                    v-model="passwordForm.current"
                    type="password"
                    autocomplete="current-password"
                    :disabled="passwordSaving"
                  />
                </label>
                <label class="settings-field" for="settings-new-password">
                  <span>新密码</span>
                  <input
                    id="settings-new-password"
                    v-model="passwordForm.next"
                    type="password"
                    autocomplete="new-password"
                    placeholder="12–256 个字符"
                    :disabled="passwordSaving"
                  />
                </label>
                <label class="settings-field" for="settings-confirm-password">
                  <span>确认新密码</span>
                  <input
                    id="settings-confirm-password"
                    v-model="passwordForm.confirm"
                    type="password"
                    autocomplete="new-password"
                    :disabled="passwordSaving"
                  />
                </label>
              </div>
              <p v-if="passwordError" class="form-notice" role="alert">{{ passwordError }}</p>
              <div class="settings-actions">
                <button class="secondary-action" type="submit" :disabled="passwordSaving">
                  {{ passwordSaving ? "正在修改…" : "修改密码" }}
                </button>
              </div>
            </form>
          </div>
        </article>

        <article
          v-show="activeSection === 'preferences'"
          id="settings-preferences"
          class="settings-card"
          role="tabpanel"
        >
          <header class="settings-card__header">
            <h2>学习偏好</h2>
          </header>
          <form class="settings-form" novalidate @submit.prevent="savePreferences">
            <div class="settings-field-grid">
              <div class="settings-field">
                <label for="settings-daily-goal">每日目标题量</label>
                <div class="settings-number-stepper">
                  <button
                    type="button"
                    aria-label="减少每日目标题量"
                    :disabled="prefsSaving || Number(prefsForm.dailyGoal) <= 5"
                    @click="stepPref('dailyGoal', -1, 5, 50)"
                  >−</button>
                  <input
                    id="settings-daily-goal"
                    v-model="prefsForm.dailyGoal"
                    type="number"
                    min="5"
                    max="50"
                    step="1"
                    inputmode="numeric"
                    :disabled="prefsSaving"
                  />
                  <button
                    type="button"
                    aria-label="增加每日目标题量"
                    :disabled="prefsSaving || Number(prefsForm.dailyGoal) >= 50"
                    @click="stepPref('dailyGoal', 1, 5, 50)"
                  >+</button>
                </div>
                <small>5–50 题，用于首页每日目标提示。</small>
              </div>
              <div class="settings-field">
                <label for="settings-default-count">默认出题题量</label>
                <div class="settings-number-stepper">
                  <button
                    type="button"
                    aria-label="减少默认出题题量"
                    :disabled="prefsSaving || Number(prefsForm.defaultCount) <= 5"
                    @click="stepPref('defaultCount', -1, 5, 20)"
                  >−</button>
                  <input
                    id="settings-default-count"
                    v-model="prefsForm.defaultCount"
                    type="number"
                    min="5"
                    max="20"
                    step="1"
                    inputmode="numeric"
                    :disabled="prefsSaving"
                  />
                  <button
                    type="button"
                    aria-label="增加默认出题题量"
                    :disabled="prefsSaving || Number(prefsForm.defaultCount) >= 20"
                    @click="stepPref('defaultCount', 1, 5, 20)"
                  >+</button>
                </div>
                <small>5–20 题，预填智能出题与自动组卷的初始总题量。</small>
              </div>
              <div class="settings-field">
                <span>默认难度</span>
                <div
                  class="settings-segmented"
                  role="group"
                  aria-label="默认难度"
                >
                  <button
                    v-for="option in DIFFICULTY_OPTIONS"
                    :key="option.value"
                    type="button"
                    :class="{ active: prefsForm.defaultDifficulty === option.value }"
                    :aria-pressed="prefsForm.defaultDifficulty === option.value"
                    :disabled="prefsSaving"
                    @click="prefsForm.defaultDifficulty = option.value"
                  >
                    {{ option.label }}
                  </button>
                </div>
                <select
                  id="settings-default-difficulty"
                  v-model="prefsForm.defaultDifficulty"
                  class="visually-hidden settings-hidden-select"
                  tabindex="-1"
                  aria-hidden="true"
                  :disabled="prefsSaving"
                >
                  <option
                    v-for="option in DIFFICULTY_OPTIONS"
                    :key="option.value"
                    :value="option.value"
                  >
                    {{ option.label }}
                  </option>
                </select>
              </div>
            </div>
            <fieldset class="settings-fieldset">
              <legend>参考评分题掌握度</legend>
              <label class="settings-check settings-check--block" for="settings-reference-mastery">
                <input
                  id="settings-reference-mastery"
                  v-model="prefsForm.referenceMasteryEnabled"
                  type="checkbox"
                  :disabled="prefsSaving"
                />
                <span>
                  <strong>参考评分题计入掌握度</strong>
                  <small>开启后，简答题与代码编写题的 AI 参考评分会按平台配置的折算权重（默认 50%）计入知识点掌握度；关闭后仍进入错题本、复习计划与学情报告，仅不更新掌握度。切换只影响之后的评分，不回溯历史记录。</small>
                </span>
              </label>
            </fieldset>
            <fieldset class="settings-fieldset">
              <legend>智能出题默认题型配比</legend>
              <label class="settings-check" for="settings-type-counts-enabled">
                <input
                  id="settings-type-counts-enabled"
                  v-model="prefsForm.typeCountsEnabled"
                  type="checkbox"
                  :disabled="prefsSaving"
                  @change="toggleTypeCounts"
                />
                <span>启用默认题型配比</span>
              </label>
              <div
                v-if="prefsForm.typeCountsEnabled"
                class="settings-field-grid settings-type-count-grid"
              >
                <label
                  v-for="type in QUESTION_TYPES"
                  :key="type"
                  class="settings-field"
                  :for="`settings-type-count-${type}`"
                >
                  <span>{{ QUESTION_TYPE_LABELS[type] }}</span>
                  <input
                    :id="`settings-type-count-${type}`"
                    v-model="prefsForm.typeCounts[type]"
                    type="number"
                    min="0"
                    max="20"
                    step="1"
                    inputmode="numeric"
                    aria-describedby="settings-type-counts-total-hint"
                    :aria-invalid="
                      prefsForm.typeCountsEnabled &&
                      parseTypeCount(prefsForm.typeCounts[type]) === null
                    "
                    :disabled="prefsSaving || !prefsForm.typeCountsEnabled"
                  />
                </label>
              </div>
              <p
                v-if="prefsForm.typeCountsEnabled"
                id="settings-type-counts-total-hint"
                class="settings-hint"
                :class="{ 'settings-hint--invalid': prefsForm.typeCountsEnabled && (!typeCountsValid || !typeCountsRangeValid) }"
                data-testid="settings-type-counts-total"
              >
                合计 {{ typeCountsTotal }} 题（需 5–20 题，每种题型 0–20 题）
              </p>
            </fieldset>
            <p v-if="prefsError" class="form-notice" role="alert">{{ prefsError }}</p>
            <p v-if="prefsStatus" class="settings-status" role="status">{{ prefsStatus }}</p>
            <div class="settings-actions">
              <button
                class="primary-action"
                type="submit"
                :disabled="prefsSaving || noticeSaving"
              >
                {{ prefsSaving ? "正在保存…" : "保存学习偏好" }}
              </button>
            </div>
          </form>
        </article>

        <article
          v-show="activeSection === 'companion'"
          id="settings-companion"
          class="settings-card"
          role="tabpanel"
        >
          <header class="settings-card__header">
            <h2>学习伙伴</h2>
          </header>
          <div class="settings-subsection">
            <p class="settings-hint">
              页页的设置保存在本机，只对当前账号生效，不会同步到其他设备。
            </p>
            <label class="settings-check settings-check--block" for="settings-pet-enabled">
              <input
                id="settings-pet-enabled"
                type="checkbox"
                :checked="pet.settings.enabled"
                @change="setPetEnabled"
              />
              <span>
                <strong>显示页页桌宠</strong>
                <small>关闭后桌宠收成右下角“页页”胶囊，可随时唤回；正在进行的专注计时会继续。</small>
              </span>
            </label>
            <div class="settings-field">
              <span>显示范围</span>
              <div class="settings-segmented" role="group" aria-label="桌宠显示范围">
                <button
                  v-for="option in PET_SCOPE_OPTIONS"
                  :key="option.value"
                  type="button"
                  :class="{ active: pet.settings.scope === option.value }"
                  :aria-pressed="pet.settings.scope === option.value"
                  @click="pet.updateSettings({ scope: option.value })"
                >
                  {{ option.label }}
                </button>
              </div>
              <small>“仅首页显示”时页页只出现在学习首页；全站跟随时在内容页优先吸附左侧导航栏空白处，少遮挡正文。</small>
            </div>
            <div class="settings-field">
              <span>主动程度</span>
              <div class="settings-segmented" role="group" aria-label="桌宠主动程度">
                <button
                  v-for="option in PET_TEMPERAMENT_OPTIONS"
                  :key="option.value"
                  type="button"
                  :class="{ active: pet.settings.temperament === option.value }"
                  :aria-pressed="pet.settings.temperament === option.value"
                  @click="pet.updateSettings({ temperament: option.value })"
                >
                  {{ option.label }}
                </button>
              </div>
              <small>{{ petTemperamentHint }}</small>
            </div>
          </div>
        </article>

        <article
          v-show="activeSection === 'notifications'"
          id="settings-notifications"
          class="settings-card"
          role="tabpanel"
        >
          <header class="settings-card__header">
            <h2>通知提醒</h2>
          </header>
          <form class="settings-form" novalidate @submit.prevent="saveNotifications">
            <label class="settings-check settings-check--block" for="settings-feedback-notice">
              <input
                id="settings-feedback-notice"
                v-model="noticeForm.feedbackNoticeEnabled"
                type="checkbox"
                :disabled="noticeSaving"
              />
              <span>
                <strong>在首页展示反馈处理结果通知</strong>
                <small>关闭后首页不显示通知卡，我的反馈页与未读记录仍完整保留。</small>
              </span>
            </label>
            <label class="settings-check settings-check--block" for="settings-review-due-notice">
              <input
                id="settings-review-due-notice"
                v-model="noticeForm.reviewDueNoticeEnabled"
                type="checkbox"
                :disabled="noticeSaving"
              />
              <span>
                <strong>今日有错题到期时在首页提醒</strong>
                <small>开启后，今日有到期待复习的错题时，打开首页会在顶部横幅提示；到达每日提醒时间时也优先提示复习错题。</small>
              </span>
            </label>
            <label class="settings-check settings-check--block" for="settings-reminder-enabled">
              <input
                id="settings-reminder-enabled"
                v-model="noticeForm.reminderEnabled"
                type="checkbox"
                :disabled="noticeSaving"
              />
              <span>
                <strong>开启每日练习提醒</strong>
                <small>到达设定时间后，打开首页时在页面顶部显示站内提醒；不发送浏览器推送、短信或邮件。</small>
              </span>
            </label>
            <label class="settings-field settings-field--narrow" for="settings-reminder-time">
              <span>每日提醒时间</span>
              <input
                id="settings-reminder-time"
                v-model="noticeForm.reminderTime"
                type="time"
                :disabled="noticeSaving || !noticeForm.reminderEnabled"
              />
              <small>使用北京时间（24 小时制）。</small>
            </label>
            <p v-if="noticeError" class="form-notice" role="alert">{{ noticeError }}</p>
            <p v-if="noticeStatus" class="settings-status" role="status">{{ noticeStatus }}</p>
            <div class="settings-actions">
              <button
                class="primary-action"
                type="submit"
                :disabled="noticeSaving || prefsSaving"
              >
                {{ noticeSaving ? "正在保存…" : "保存通知设置" }}
              </button>
            </div>
          </form>
        </article>

        <article
          v-show="activeSection === 'privacy'"
          id="settings-privacy"
          class="settings-card"
          role="tabpanel"
        >
          <header class="settings-card__header">
            <h2>数据与隐私</h2>
          </header>

          <div class="settings-subsection">
            <h3>导出我的数据</h3>
            <p class="settings-hint">
              导出 JSON 包含个人资料、学习偏好、练习与作答记录、错题与复习、掌握度、反馈、AI 对话和导出记录；不包含密码、密钥和登录会话。
            </p>
            <div class="settings-actions">
              <button
                class="secondary-action"
                type="button"
                :disabled="exporting"
                @click="exportData"
              >
                {{ exporting ? "正在准备导出…" : "导出我的数据（JSON）" }}
              </button>
            </div>
            <p v-if="exportError" class="form-notice" role="alert">{{ exportError }}</p>
            <p v-if="exportStatus" class="settings-status" role="status">{{ exportStatus }}</p>
          </div>

          <div class="settings-subsection settings-danger-zone">
            <h3>注销账号</h3>
            <p v-if="isAdmin" class="settings-hint">管理员账号不支持自助注销。</p>
            <template v-else-if="deletion">
              <p class="settings-hint">
                已提交注销申请，账号将于
                <strong>{{ formatBeijingDate(deletion.scheduled_at) }}</strong>
                清理；30 天内重新登录可撤销，撤销后学习数据继续保留。
              </p>
              <div class="settings-actions">
                <button
                  class="secondary-action settings-danger-outline"
                  type="button"
                  :disabled="deletionBusy"
                  @click="undoDeletion"
                >
                  {{ deletionBusy ? "正在撤销…" : "撤销注销申请" }}
                </button>
              </div>
            </template>
            <template v-else>
              <p class="settings-hint">
                提交注销申请后立即退出登录；30 天保留期内重新登录可撤销。保留期结束后，系统将清理个人学习数据并停用账号，已进入共享题库的题目保留为匿名内容。
              </p>
              <label class="settings-field settings-field--narrow" for="settings-deletion-password">
                <span>当前密码</span>
                <input
                  id="settings-deletion-password"
                  v-model="deletionPassword"
                  type="password"
                  autocomplete="current-password"
                  placeholder="输入当前密码以确认"
                  :disabled="deletionBusy"
                />
              </label>
              <div v-if="!deletionConfirming" class="settings-actions">
                <button
                  class="settings-danger-button"
                  type="button"
                  :disabled="deletionBusy"
                  @click="deletionConfirming = true"
                >
                  申请注销账号
                </button>
              </div>
              <div v-else class="settings-confirm-box" role="group" aria-label="确认注销账号">
                <p>
                  确认提交注销申请？提交后立即退出登录，30 天内重新登录可撤销。
                </p>
                <div class="settings-actions">
                  <button
                    class="settings-danger-button"
                    type="button"
                    :disabled="deletionBusy"
                    @click="confirmDeletion"
                  >
                    {{ deletionBusy ? "正在提交…" : "确认注销" }}
                  </button>
                  <button
                    class="secondary-action"
                    type="button"
                    :disabled="deletionBusy"
                    @click="deletionConfirming = false"
                  >
                    暂不注销
                  </button>
                </div>
              </div>
            </template>
            <p v-if="deletionError" class="form-notice" role="alert">{{ deletionError }}</p>
            <p v-if="deletionStatus" class="settings-status" role="status">{{ deletionStatus }}</p>
          </div>
        </article>
      </div>
    </div>
  </section>
</template>
