/**
 * 桌宠本地存储：所有键按用户 ID 隔离，避免同一浏览器切换账号共享收藏、位置与计时。
 * 键格式：workbook.pagePagePet.<userId>.<name>；未登录/无用户时使用 local 作用域。
 */

export const PET_STORAGE_SCOPE_LOCAL = "local";

export type PetStorageKey =
  | "settings"
  | "position"
  | "chatPaused"
  | "stickers"
  | "pomodoro"
  | "reviewReminderDate"
  | "studyDays"
  | "bookmarkWear";

/** 旧版（未按用户隔离）的全局键，用于首次绑定时迁移。 */
export const PET_LEGACY_STORAGE_KEYS: Record<PetStorageKey, string> = {
  settings: "workbook.pagePagePet.settings",
  position: "workbook.pagePagePet.position",
  chatPaused: "workbook.pagePagePet.chatPaused",
  stickers: "workbook.pagePagePet.stickers",
  pomodoro: "workbook.pagePagePet.pomodoro",
  reviewReminderDate: "workbook.pagePagePet.reviewReminderDate",
  /** 旧版“连续打开页面”的 visit 记录（不继承为真实学习记录，避免误发学习书签）。 */
  studyDays: "workbook.pagePagePet.visit",
  bookmarkWear: "workbook.pagePagePet.bookmarkWear",
};

export const PET_LEGACY_ENABLED_KEY = "workbook.pagePagePet.enabled";
export const PET_LEGACY_SEASONAL_KEY = "workbook.pagePagePet.seasonal";

export type PetScope = "all" | "home";
export type PetTemperament = "quiet" | "standard" | "lively";

export interface PetCompanionSettings {
  /** 是否显示页页桌宠。 */
  readonly enabled: boolean;
  /** 显示范围：全站跟随 / 仅首页显示。 */
  readonly scope: PetScope;
  /** 主动程度：安静 / 标准 / 活泼。 */
  readonly temperament: PetTemperament;
  /** 季节挂件开关。 */
  readonly seasonal: boolean;
}

export const DEFAULT_PET_SETTINGS: PetCompanionSettings = {
  enabled: true,
  scope: "all",
  temperament: "standard",
  seasonal: true,
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** 宽松解析本地设置，字段非法时回退默认值。 */
export function normalizePetSettings(raw: unknown): PetCompanionSettings {
  if (!isRecord(raw)) return { ...DEFAULT_PET_SETTINGS };
  const enabled = typeof raw.enabled === "boolean" ? raw.enabled : DEFAULT_PET_SETTINGS.enabled;
  const scope: PetScope = raw.scope === "home" ? "home" : "all";
  const temperament: PetTemperament =
    raw.temperament === "quiet" || raw.temperament === "lively"
      ? raw.temperament
      : "standard";
  const seasonal =
    typeof raw.seasonal === "boolean" ? raw.seasonal : DEFAULT_PET_SETTINGS.seasonal;
  return { enabled, scope, temperament, seasonal };
}

export function petStorageScope(userId: string | null | undefined): string {
  const value = typeof userId === "string" ? userId.trim() : "";
  return value || PET_STORAGE_SCOPE_LOCAL;
}

export function petStorageKey(
  userId: string | null | undefined,
  key: PetStorageKey,
): string {
  return `workbook.pagePagePet.${petStorageScope(userId)}.${key}`;
}

function storageGetRaw(key: string): string | null {
  try {
    if (typeof localStorage === "undefined") return null;
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function storageSetRaw(key: string, value: string): void {
  try {
    if (typeof localStorage !== "undefined") localStorage.setItem(key, value);
  } catch {
    // 本地存储不可用时放弃持久化，不影响桌宠运行。
  }
}

function storageRemoveRaw(key: string): void {
  try {
    if (typeof localStorage !== "undefined") localStorage.removeItem(key);
  } catch {
    // 忽略本地存储不可用。
  }
}

export function readPetStorage(
  userId: string | null | undefined,
  key: PetStorageKey,
): string | null {
  return storageGetRaw(petStorageKey(userId, key));
}

export function writePetStorage(
  userId: string | null | undefined,
  key: PetStorageKey,
  value: string,
): void {
  storageSetRaw(petStorageKey(userId, key), value);
}

export function removePetStorage(
  userId: string | null | undefined,
  key: PetStorageKey,
): void {
  storageRemoveRaw(petStorageKey(userId, key));
}

export function readPetSettings(userId: string | null | undefined): PetCompanionSettings {
  const raw = storageGetRaw(petStorageKey(userId, "settings"));
  if (!raw) return { ...DEFAULT_PET_SETTINGS };
  try {
    return normalizePetSettings(JSON.parse(raw));
  } catch {
    return { ...DEFAULT_PET_SETTINGS };
  }
}

export function writePetSettings(
  userId: string | null | undefined,
  settings: PetCompanionSettings,
): void {
  storageSetRaw(petStorageKey(userId, "settings"), JSON.stringify(settings));
}

/**
 * 把旧版全局键迁移到当前用户的命名空间；只迁移一次并从全局键移除，避免下一个账号继承。
 * 保留 local 作用域不迁移（单元测试与未登录场景）。
 */
export function migrateLegacyPetStorage(userId: string | null | undefined): void {
  const scope = petStorageScope(userId);
  if (scope === PET_STORAGE_SCOPE_LOCAL) return;

  // 先读取旧设置，再做逐键迁移（chatPaused 会被挪走，需要提前取值）。
  const legacyEnabled = storageGetRaw(PET_LEGACY_ENABLED_KEY);
  const legacySeasonal = storageGetRaw(PET_LEGACY_SEASONAL_KEY);
  const legacyPaused = storageGetRaw(PET_LEGACY_STORAGE_KEYS.chatPaused);

  for (const key of Object.keys(PET_LEGACY_STORAGE_KEYS) as PetStorageKey[]) {
    // 旧访问记录只清理不继承：打开页面不等于完成真实学习任务。
    if (key === "studyDays") {
      storageRemoveRaw(PET_LEGACY_STORAGE_KEYS.studyDays);
      continue;
    }
    const target = petStorageKey(userId, key);
    if (storageGetRaw(target) !== null) continue;
    const legacy = storageGetRaw(PET_LEGACY_STORAGE_KEYS[key]);
    if (legacy === null) continue;
    storageSetRaw(target, legacy);
    storageRemoveRaw(PET_LEGACY_STORAGE_KEYS[key]);
  }

  const settingsKey = petStorageKey(userId, "settings");
  if (storageGetRaw(settingsKey) === null) {
    if (legacyEnabled !== null || legacySeasonal !== null || legacyPaused !== null) {
      const migrated: PetCompanionSettings = {
        enabled: legacyEnabled === null ? true : legacyEnabled !== "0",
        scope: "all",
        temperament: legacyPaused === "1" ? "quiet" : "standard",
        seasonal: legacySeasonal === null ? true : legacySeasonal !== "0",
      };
      storageSetRaw(settingsKey, JSON.stringify(migrated));
      storageRemoveRaw(PET_LEGACY_ENABLED_KEY);
      storageRemoveRaw(PET_LEGACY_SEASONAL_KEY);
    }
  }
}
