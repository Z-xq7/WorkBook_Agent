import { apiClient } from "./http";

export type Role = "student" | "admin";

export interface User {
  id: string;
  login: string;
  role: Role;
}

export interface LoginCredentials {
  login: string;
  password: string;
}

export interface SessionResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: User;
}

export function login(credentials: LoginCredentials): Promise<SessionResponse> {
  return apiClient.request<SessionResponse>("/auth/login", {
    method: "POST",
    body: credentials,
    skipRefresh: true,
  });
}

export function refresh(): Promise<SessionResponse> {
  return apiClient.request<SessionResponse>("/auth/refresh", {
    method: "POST",
    skipRefresh: true,
  });
}

export function logout(): Promise<void> {
  return apiClient.request<void>("/auth/logout", {
    method: "POST",
    skipRefresh: true,
  });
}

export function getMe(): Promise<User> {
  return apiClient.request<User>("/me");
}
