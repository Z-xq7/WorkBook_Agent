import { readFileSync } from "node:fs";
import { execFileSync, spawnSync } from "node:child_process";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const frontendRoot = resolve(fileURLToPath(new URL("..", import.meta.url)));
const repositoryRoot = resolve(frontendRoot, "..");
const envPath = resolve(repositoryRoot, ".local", "env.local");
const python = resolve(repositoryRoot, ".venv", "Scripts", "python.exe");

function readEnvironment(path: string): Record<string, string> {
  const result: Record<string, string> = {};
  for (const line of readFileSync(path, "utf8").split(/\r?\n/)) {
    const match = /^([A-Z][A-Z0-9_]*)=(.*)$/.exec(line);
    if (match) {
      result[match[1]] = match[2];
    }
  }
  return result;
}

export default function globalSetup(): void {
  const local = readEnvironment(envPath);
  const testDatabaseUrl = local.TEST_DATABASE_URL;
  if (!testDatabaseUrl) {
    throw new Error("TEST_DATABASE_URL is missing from .local/env.local");
  }
  const database = new URL(
    testDatabaseUrl.replace(/^postgresql\+asyncpg:/, "postgresql:"),
  );
  if (!database.pathname.endsWith("_test")) {
    throw new Error("E2E setup refuses to seed a database whose name does not end in _test");
  }
  const environment = { ...process.env, DATABASE_URL: testDatabaseUrl };
  execFileSync(python, ["-m", "alembic", "upgrade", "head"], {
    cwd: resolve(repositoryRoot, "backend"),
    env: environment,
    encoding: "utf8",
  });
  for (const [role, login, password] of [
    ["student", "e2e.student@example.com", "E2E student password 2026"],
    ["admin", "e2e.admin@example.com", "E2E admin password 2026"],
  ] as const) {
    const result = spawnSync(
      python,
      [
        "-m",
        "app.manage",
        "create-account",
        "--role",
        role,
        "--login",
        login,
      ],
      {
        cwd: resolve(repositoryRoot, "backend"),
        env: { ...environment, ACCOUNT_PASSWORD: password },
        encoding: "utf8",
      },
    );
    if (
      result.status !== 0 &&
      !`${result.stdout}${result.stderr}`.includes("AccountAlreadyExists")
    ) {
      throw new Error(`Could not prepare E2E account: ${result.stderr}`);
    }
    if (result.status === 0 && !result.stdout.startsWith("Account created:")) {
      throw new Error(`Unexpected account setup output: ${result.stdout}`);
    }
  }
}
