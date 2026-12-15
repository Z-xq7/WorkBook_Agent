import { defineStore } from "pinia";

import * as authApi from "@/api/auth";
import type { LoginCredentials, Role, SessionResponse, User } from "@/api/auth";
import { ApiError, apiClient } from "@/api/http";

const LOGOUT_PENDING_KEY = "workbook.logoutPending";

export const useAuthStore = defineStore("auth", {
  state: () => ({
    accessToken: null as string | null,
    user: null as User | null,
    initialized: false,
    isSubmitting: false,
    notice: "",
  }),
  actions: {
    bindHttp() {
      apiClient.configure({
        getAccessToken: () => this.accessToken,
        refreshAccessToken: async () => {
          try {
            const session = await authApi.refresh();
            this.applySession(session);
            return true;
          } catch {
            return false;
          }
        },
        onSessionExpired: () => this.expireSession(),
      });
    },
    applySession(session: SessionResponse) {
      this.accessToken = session.access_token;
      this.user = session.user;
      this.initialized = true;
      sessionStorage.removeItem(LOGOUT_PENDING_KEY);
    },
    clearLocalSession() {
      this.accessToken = null;
      this.user = null;
    },
    async login(credentials: LoginCredentials): Promise<boolean> {
      this.bindHttp();
      this.isSubmitting = true;
      this.notice = "";
      try {
        const session = await authApi.login(credentials);
        this.applySession(session);
        return true;
      } catch (error) {
        const publicAuthCodes = new Set([
          "AUTH_INVALID_CREDENTIALS",
          "AUTH_RATE_LIMITED",
        ]);
        this.notice =
          error instanceof ApiError && publicAuthCodes.has(error.code)
            ? error.message
            : "登录未成功，请检查账号和密码后重试";
        return false;
      } finally {
        this.isSubmitting = false;
      }
    },
    async restore(): Promise<void> {
      if (this.initialized) {
        return;
      }
      this.bindHttp();
      if (sessionStorage.getItem(LOGOUT_PENDING_KEY) === "1") {
        try {
          await authApi.logout();
          sessionStorage.removeItem(LOGOUT_PENDING_KEY);
          this.notice = "上次退出已在本设备完成";
        } catch {
          this.notice = "仍未能连接服务器，服务器上的登录状态尚待撤销";
        }
        this.clearLocalSession();
        this.initialized = true;
        return;
      }

      const restored = await apiClient.refreshSession();
      if (!restored) {
        this.clearLocalSession();
        this.notice = "";
      }
      this.initialized = true;
    },
    async logout(): Promise<boolean> {
      this.bindHttp();
      let serverCleared = true;
      try {
        await authApi.logout();
      } catch {
        serverCleared = false;
      } finally {
        this.clearLocalSession();
        this.initialized = true;
        if (serverCleared) {
          sessionStorage.removeItem(LOGOUT_PENDING_KEY);
          this.notice = "";
        } else {
          sessionStorage.setItem(LOGOUT_PENDING_KEY, "1");
          this.notice = "已清除本设备的登录信息，但未能通知服务器撤销登录状态";
        }
      }
      return serverCleared;
    },
    expireSession() {
      this.clearLocalSession();
      this.initialized = true;
      this.notice = "登录已过期，请重新登录";
    },
  },
});

export function homeForRole(role: Role): string {
  return role === "admin" ? "/admin" : "/";
}
