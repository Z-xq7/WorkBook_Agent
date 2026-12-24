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

export interface PostStreamOptions extends StreamOptions {
  body?: unknown;
  headers?: Record<string, string>;
}

export type FetchLike = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>;

export interface DownloadResult {
  blob: Blob;
  filename: string;
  contentType: string;
}

function parseContentDisposition(value: string | null): string {
  if (!value) return "";
  const extended = /filename\*=UTF-8''([^;]+)/i.exec(value);
  if (extended?.[1]) {
    try {
      return decodeURIComponent(extended[1].trim());
    } catch {
      return "";
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(value);
  return plain?.[1]?.trim() ?? "";
}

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
    return this.stream("GET", path, {
      signal: options.signal,
    });
  }

  async postEventStream(
    path: string,
    options: PostStreamOptions = {},
  ): Promise<Response> {
    return this.stream("POST", path, options);
  }

  private async stream(
    method: "GET" | "POST",
    path: string,
    options: PostStreamOptions = {},
  ): Promise<Response> {
    let retried = false;
    while (true) {
      const headers = new Headers({ Accept: "text/event-stream" });
      for (const [name, value] of Object.entries(options.headers ?? {})) {
        headers.set(name, value);
      }
      if (options.body !== undefined) {
        headers.set("Content-Type", "application/json");
      }
      const accessToken = this.bridge.getAccessToken?.();
      if (accessToken) {
        headers.set("Authorization", `Bearer ${accessToken}`);
      }
      const response = await this.fetchImpl(`/api/v1${path}`, {
        method,
        headers,
        credentials: "include",
        signal: options.signal,
        body:
          options.body === undefined ? undefined : JSON.stringify(options.body),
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

  async download(path: string, signal?: AbortSignal): Promise<DownloadResult> {
    let retried = false;
    while (true) {
      const headers = new Headers({ Accept: "*/*" });
      const accessToken = this.bridge.getAccessToken?.();
      if (accessToken) {
        headers.set("Authorization", `Bearer ${accessToken}`);
      }
      const response = await this.fetchImpl(`/api/v1${path}`, {
        method: "GET",
        headers,
        credentials: "include",
        signal,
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
      const headerName = parseContentDisposition(
        response.headers.get("Content-Disposition"),
      );
      const filename =
        headerName ||
        `workbook-export.${response.headers.get("Content-Type") === "application/pdf" ? "pdf" : "docx"}`;
      const contentType =
        response.headers.get("Content-Type") ?? "application/octet-stream";
      const blob = await response.blob();
      return { blob, filename, contentType };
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
