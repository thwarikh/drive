import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import worker from "./index";

const require = createRequire(import.meta.url);
const { DatabaseSync } = require("node:sqlite") as typeof import("node:sqlite");
const __dirname = dirname(fileURLToPath(import.meta.url));

/** Minimal D1Database adapter backed by Node 24's built-in node:sqlite DatabaseSync. */
function createSqliteD1(db: DatabaseSync): D1Database {
  const makePrepared = (sql: string, bound: unknown[] = []) => ({
    bind(...values: unknown[]) {
      return makePrepared(sql, values.map((v) => (v === undefined ? null : v)));
    },
    async first<T = Record<string, unknown>>() {
      const stmt = db.prepare(sql);
      const row = stmt.get(...(bound as never[])) as T | undefined;
      return row ?? null;
    },
    async all<T = Record<string, unknown>>() {
      const stmt = db.prepare(sql);
      const results = stmt.all(...(bound as never[])) as T[];
      return { results, success: true, meta: {} };
    },
    async run() {
      const stmt = db.prepare(sql);
      const info = stmt.run(...(bound as never[]));
      return {
        success: true,
        meta: {
          changes: Number(info.changes),
          last_row_id: Number(info.lastInsertRowid),
        },
      };
    },
  });

  return {
    prepare(sql: string) {
      return makePrepared(sql);
    },
    async batch(statements: Array<{ run: () => Promise<unknown> }>) {
      db.exec("BEGIN");
      try {
        const out = [];
        for (const s of statements) {
          out.push(await s.run());
        }
        db.exec("COMMIT");
        return out as never;
      } catch (err) {
        db.exec("ROLLBACK");
        throw err;
      }
    },
  } as unknown as D1Database;
}

function createTestEnv() {
  const db = new DatabaseSync(":memory:");
  const migrationSql = readFileSync(
    resolve(__dirname, "../migrations/0001_initial_schema.sql"),
    "utf-8"
  );
  db.exec(migrationSql);
  return { DB: createSqliteD1(db) };
}

async function callApi(
  env: { DB: D1Database },
  method: string,
  path: string,
  body?: unknown,
  token?: string
) {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const req = new Request(`https://api.telegramdrive.test${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const res = await worker.fetch(req, env);
  const json = await res.json();
  return { status: res.status, json: json as Record<string, any> };
}

describe("Cloudflare Workers + D1 Metadata Backend", () => {
  it("handles auth, 3-device sync, optimistic concurrency, and trash restore/purge", async () => {
    const env = createTestEnv();

    // 1. Register workspace + PC 1
    const reg = await callApi(env, "POST", "/api/auth/register", {
      email: "admin@example.com",
      password: "StrongPassword123!",
      device_name: "PC-1",
      telegram_channel_id: "-100999888",
    });
    expect(reg.status).toBe(201);
    const pc1Token = reg.json.device_token;
    expect(pc1Token).toMatch(/^tgd_/);

    // 2. Login PC 2 & PC 3
    const login2 = await callApi(env, "POST", "/api/auth/login", {
      email: "admin@example.com",
      password: "StrongPassword123!",
      device_name: "PC-2",
    });
    expect(login2.status).toBe(200);
    const pc2Token = login2.json.device_token;

    const login3 = await callApi(env, "POST", "/api/auth/login", {
      email: "admin@example.com",
      password: "StrongPassword123!",
      device_name: "PC-3",
    });
    expect(login3.status).toBe(200);
    const pc3Token = login3.json.device_token;

    // Unauthorized request rejected
    const unauth = await callApi(env, "GET", "/api/files");
    expect(unauth.status).toBe(401);

    // 3. PC 1 creates folder "Projects"
    const folderRes = await callApi(
      env,
      "POST",
      "/api/folders",
      { name: "Projects", operation_id: "op-folder-1" },
      pc1Token
    );
    expect(folderRes.status).toBe(201);
    const folderId = folderRes.json.folder.id;

    // Idempotent retry returns same folder without error
    const folderRetry = await callApi(
      env,
      "POST",
      "/api/folders",
      { name: "Projects", operation_id: "op-folder-1" },
      pc1Token
    );
    expect(folderRetry.status).toBe(200);
    expect(folderRetry.json.idempotent).toBe(true);

    // 4. PC 2 syncs and uploads Project.pdf
    const sync2 = await callApi(env, "GET", "/api/sync?cursor=0", undefined, pc2Token);
    expect(sync2.status).toBe(200);
    expect(sync2.json.operations.length).toBe(1);
    expect(sync2.json.operations[0].entity_id).toBe(folderId);

    const fileRes = await callApi(
      env,
      "POST",
      "/api/files",
      {
        folder_id: folderId,
        name: "Project.pdf",
        size_bytes: 2048,
        sha256: "b".repeat(64),
        telegram_channel_id: "-100999888",
        telegram_message_id: 101,
        telegram_file_id: "tg_file_101",
        telegram_file_unique_id: "tg_uniq_101",
      },
      pc2Token
    );
    expect(fileRes.status).toBe(201);
    const fileId = fileRes.json.file.id;

    // 5. PC 3 syncs, sees folder + file, renames file
    const sync3 = await callApi(env, "GET", "/api/sync?cursor=0", undefined, pc3Token);
    expect(sync3.json.operations.length).toBe(2);

    const renameRes = await callApi(
      env,
      "PATCH",
      `/api/files/${fileId}`,
      { name: "Project_v2.pdf", expected_version: 1 },
      pc3Token
    );
    expect(renameRes.status).toBe(200);
    expect(renameRes.json.file.version).toBe(2);

    // Optimistic concurrency conflict check (stale expected_version = 1)
    const conflictRes = await callApi(
      env,
      "PATCH",
      `/api/files/${fileId}`,
      { name: "Stale_Overwrite.pdf", expected_version: 1 },
      pc1Token
    );
    expect(conflictRes.status).toBe(409);
    expect(conflictRes.json.code).toBe("VERSION_CONFLICT");

    // 6. Soft delete -> Recycle Bin -> Restore -> Purge
    const delRes = await callApi(env, "DELETE", `/api/files/${fileId}`, undefined, pc1Token);
    expect(delRes.status).toBe(200);
    const trashId = delRes.json.trash_id;

    const trashList = await callApi(env, "GET", "/api/trash", undefined, pc2Token);
    expect(trashList.json.trash.length).toBe(1);

    const restoreRes = await callApi(env, "POST", `/api/trash/${trashId}/restore`, {}, pc2Token);
    expect(restoreRes.status).toBe(200);
    expect(restoreRes.json.restored).toBe(true);

    // Delete again and permanently purge
    const delRes2 = await callApi(env, "DELETE", `/api/files/${fileId}`, undefined, pc1Token);
    const purgeRes = await callApi(
      env,
      "DELETE",
      `/api/trash/${delRes2.json.trash_id}`,
      undefined,
      pc1Token
    );
    expect(purgeRes.status).toBe(200);
    expect(purgeRes.json.telegram_message_id).toBe(101);

    // 7. Device revocation
    const revokeRes = await callApi(
      env,
      "DELETE",
      `/api/devices/${login3.json.device_id}`,
      undefined,
      pc1Token
    );
    expect(revokeRes.status).toBe(200);

    const revokedAccess = await callApi(env, "GET", "/api/files", undefined, pc3Token);
    expect(revokedAccess.status).toBe(403);
    expect(revokedAccess.json.code).toBe("DEVICE_REVOKED");
  });
});
