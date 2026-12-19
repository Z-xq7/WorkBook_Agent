export interface ApiErrorPayload {
  code: string;
  message: string;
  trace_id: string;
  details?: unknown;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly traceId: string;
  readonly details: Record<string, unknown> | null;

  constructor(
    status: number,
    code: string,
    message: string,
    traceId = "",
    details: Record<string, unknown> | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.traceId = traceId;
    this.details = details;
  }
}

export interface AuthBridge {
  getAccessToken?: () => string | null;
  refreshAccessToken?: () => Promise<boolean>;
  onSessionExpired?: () => void;
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  rawBody?: BodyInit;
  headers?: Record<string, string>;
  skipRefresh?: boolean;
}

export interface StreamOptions {
  signal?: AbortSignal;
}

export type FetchLike = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>;

export class HttpClient {
  private bridge: AuthBridge = {};
  private refreshInFlight: Promise<boolean> | null = null;

  constructor(
    private readonly fetchImpl: FetchLike = (input, init) =>
      globalThis.fetch(input, init),
  ) {}

  configure(bridge: AuthBridge): void {
    this.bridge = bridge;
  }

  async refreshSession(): Promise<boolean> {
    if (this.refreshInFlight === null) {
      const refresh = this.bridge.refreshAccessToken ?? (() => Promise.resolve(false));
      this.refreshInFlight = refresh()
        .catch(() => false)
        .then((refreshed) => {
          if (!refreshed) {
            this.bridge.onSessionExpired?.();
          }
          return refreshed;
        })
        .finally(() => {
          this.refreshInFlight = null;
        });
    }
    return this.refreshInFlight;
  }

  async request<T>(path: string, options: RequestOptions = {}): Promise<T> {
    let retried = false;
    while (true) {
      const headers = new Headers({ Accept: "application/json" });
      for (const [name, value] of Object.entries(options.headers ?? {})) {
        headers.set(name, value);
      }
      if (options.body !== undefined && options.rawBody === undefined) {
        headers.set("Content-Type", "application/json");
      }
      const accessToken = this.bridge.getAccessToken?.();
      if (accessToken) {
        headers.set("Authorization", `Bearer ${accessToken}`);
      }

      const response = await this.fetchImpl(`/api/v1${path}`, {
        method: options.method ?? "GET",
        headers,
        credentials: "include",
        body:
          options.rawBody !== undefined
            ? options.rawBody
            : options.body === undefined
              ? undefined
              : JSON.stringify(options.body),
      });

      if (response.status === 401 && !options.skipRefresh && !retried) {
        if (await this.refreshSession()) {
          retried = true;
          continue;
        }
      }
      if (response.status === 401 && retried) {
        this.bridge.onSessionExpired?.();
      }
      if (!response.ok) {
        throw await this.apiError(response);
      }
      if (response.status === 204) {
        return undefined as T;
      }
      return (await response.json()) as T;
    }
  }

  async openStream(
    path: string,
    options: StreamOptions = {},
  ): Promise<Response> {
    let retried = false;
    while (true) {
      const headers = new Headers({ Accept: "text/event-stream" });
      const accessToken = this.bridge.getAccessToken?.();
      if (accessToken) {
        headers.set("Authorization", `Bearer ${accessToken}`);
      }
      const response = await this.fetchImpl(`/api/v1${path}`, {
        method: "GET",
        headers,
        credentials: "include",
        signal: options.signal,
      });
      if (response.status === 401 && !retried) {
        if (await this.refreshSession()) {
          retried = true;
          continue;
        }
      }
      if (response.status === 401 && retried) {
        this.bridge.onSessionExpired?.();
      }
      if (!response.ok) {
        throw await this.apiError(response);
      }
      return response;
    }
  }

  private async apiError(response: Response): Promise<ApiError> {
    try {
      const body = (await response.json()) as Partial<ApiErrorPayload>;
      const details =
        body.details !== null &&
        typeof body.details === "object" &&
        !Array.isArray(body.details)
          ? (body.details as Record<string, unknown>)
          : null;
      return new ApiError(
        response.status,
        typeof body.code === "string" ? body.code : "REQUEST_FAILED",
        typeof body.message === "string" ? body.message : "请求未能完成",
        typeof body.trace_id === "string" ? body.trace_id : "",
        details,
      );
    } catch {
      return new ApiError(response.status, "REQUEST_FAILED", "请求未能完成");
    }
  }
}

export function createHttpClient(
  fetchImpl: FetchLike = (input, init) => globalThis.fetch(input, init),
): HttpClient {
  return new HttpClient(fetchImpl);
}

export const apiClient = createHttpClient();
