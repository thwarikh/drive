import { generateDeviceToken, newUuid, nowUnix, sha256Hex } from "./crypto";
import { HttpError, jsonResponse, optionalString, readJsonBody, requireString } from "./http";
import type { AuthContext, Env } from "./types";

async function recordOperation(
  env: Env,
  ctx: AuthContext,
  operationId: string,
  entityType: "file" | "folder" | "device" | "trash",
  entityId: string,
  action: string,
  payload: unknown
): Promise<number> {
  const now = nowUnix();
  const res = await env.DB.prepare(
    `INSERT INTO operations (operation_id, workspace_id, device_id, entity_type, entity_id, action, payload_json, created_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?)`
  )
    .bind(
      operationId,
      ctx.workspaceId,
      ctx.deviceId,
      entityType,
      entityId,
      action,
      JSON.stringify(payload),
      now
    )
    .run();
  return Number(res.meta?.last_row_id ?? 0);
}

async function checkIdempotentOperation(
  env: Env,
  workspaceId: string,
  operationId: string
): Promise<{ seq: number; entity_id: string; payload_json: string } | null> {
  return env.DB.prepare(
    `SELECT seq, entity_id, payload_json FROM operations WHERE workspace_id = ? AND operation_id = ?`
  )
    .bind(workspaceId, operationId)
    .first();
}

// --- Devices ---

export async function listDevices(env: Env, ctx: AuthContext): Promise<Response> {
  const { results } = await env.DB.prepare(
    `SELECT id, device_name, os_version, is_revoked, last_seen_at, created_at
     FROM devices
     WHERE workspace_id = ? AND is_revoked = 0
     ORDER BY last_seen_at DESC, created_at DESC`
  )
    .bind(ctx.workspaceId)
    .all<{
      id: string;
      device_name: string;
      os_version: string;
      is_revoked: number;
      last_seen_at: number;
      created_at: number;
    }>();

  const seen = new Set<string>();
  const uniqueDevices = results.filter((dev) => {
    const key = `${dev.device_name}::${dev.os_version}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });

  return jsonResponse({ devices: uniqueDevices });
}

export async function createDevice(req: Request, env: Env, ctx: AuthContext): Promise<Response> {
  const body = await readJsonBody(req);
  const deviceName = requireString(body, "device_name", 128);
  const osVersion = optionalString(body, "os_version") ?? "Windows 11 x64";
  const deviceId = newUuid();
  const now = nowUnix();
  const rawToken = generateDeviceToken();
  const tokenHash = await sha256Hex(rawToken);

  await env.DB.batch([
    env.DB.prepare(
      `INSERT INTO devices (id, workspace_id, device_name, os_version, token_hash, is_revoked, last_seen_at, created_at)
       VALUES (?, ?, ?, ?, ?, 0, ?, ?)`
    ).bind(deviceId, ctx.workspaceId, deviceName, osVersion, tokenHash, now, now),
    env.DB.prepare(
      `INSERT INTO sync_cursors (device_id, workspace_id, last_seq, updated_at) VALUES (?, ?, 0, ?)`
    ).bind(deviceId, ctx.workspaceId, now),
  ]);

  return jsonResponse({ id: deviceId, device_name: deviceName, device_token: rawToken }, 201);
}

export async function revokeDevice(env: Env, ctx: AuthContext, targetId: string): Promise<Response> {
  const res = await env.DB.prepare(
    `UPDATE devices SET is_revoked = 1 WHERE id = ? AND workspace_id = ?`
  )
    .bind(targetId, ctx.workspaceId)
    .run();
  if ((res.meta?.changes ?? 0) === 0) {
    throw new HttpError(404, "NOT_FOUND", "Device not found.");
  }
  await recordOperation(env, ctx, newUuid(), "device", targetId, "revoke", { device_id: targetId });
  return jsonResponse({ revoked: true, id: targetId });
}

// --- Folders ---

export async function listFolders(req: Request, env: Env, ctx: AuthContext): Promise<Response> {
  const url = new URL(req.url);
  const parentId = url.searchParams.get("parent_id");
  const { results } = parentId
    ? await env.DB.prepare(
        `SELECT * FROM folders WHERE workspace_id = ? AND parent_id = ? AND is_deleted = 0 ORDER BY LOWER(name)`
      )
        .bind(ctx.workspaceId, parentId)
        .all()
    : await env.DB.prepare(
        `SELECT * FROM folders WHERE workspace_id = ? AND parent_id IS NULL AND is_deleted = 0 ORDER BY LOWER(name)`
      )
        .bind(ctx.workspaceId)
        .all();
  return jsonResponse({ folders: results });
}

export async function createFolder(req: Request, env: Env, ctx: AuthContext): Promise<Response> {
  const body = await readJsonBody(req);
  const operationId = optionalString(body, "operation_id") ?? newUuid();
  const existingOp = await checkIdempotentOperation(env, ctx.workspaceId, operationId);
  if (existingOp) {
    const folder = await env.DB.prepare(`SELECT * FROM folders WHERE id = ?`)
      .bind(existingOp.entity_id)
      .first();
    return jsonResponse({ folder, seq: existingOp.seq, idempotent: true });
  }

  const folderId = optionalString(body, "id") ?? newUuid();
  const parentId = optionalString(body, "parent_id");
  const name = requireString(body, "name", 255);
  const now = nowUnix();

  const dup = parentId
    ? await env.DB.prepare(
        `SELECT id FROM folders WHERE workspace_id = ? AND parent_id = ? AND LOWER(name) = LOWER(?) AND is_deleted = 0`
      )
        .bind(ctx.workspaceId, parentId, name)
        .first()
    : await env.DB.prepare(
        `SELECT id FROM folders WHERE workspace_id = ? AND parent_id IS NULL AND LOWER(name) = LOWER(?) AND is_deleted = 0`
      )
        .bind(ctx.workspaceId, name)
        .first();
  if (dup) {
    throw new HttpError(409, "CONFLICT", "A folder with this name already exists.");
  }

  await env.DB.prepare(
    `INSERT INTO folders (id, workspace_id, parent_id, name, version, is_deleted, created_by_device, created_at, updated_at)
     VALUES (?, ?, ?, ?, 1, 0, ?, ?, ?)`
  )
    .bind(folderId, ctx.workspaceId, parentId, name, ctx.deviceId, now, now)
    .run();

  const folder = await env.DB.prepare(`SELECT * FROM folders WHERE id = ?`).bind(folderId).first();
  const seq = await recordOperation(env, ctx, operationId, "folder", folderId, "create", folder);
  return jsonResponse({ folder, seq }, 201);
}

export async function updateFolder(
  req: Request,
  env: Env,
  ctx: AuthContext,
  folderId: string
): Promise<Response> {
  const body = await readJsonBody(req);
  const operationId = optionalString(body, "operation_id") ?? newUuid();
  const existingOp = await checkIdempotentOperation(env, ctx.workspaceId, operationId);
  if (existingOp) {
    const folder = await env.DB.prepare(`SELECT * FROM folders WHERE id = ?`).bind(folderId).first();
    return jsonResponse({ folder, seq: existingOp.seq, idempotent: true });
  }

  const current = await env.DB.prepare(
    `SELECT * FROM folders WHERE id = ? AND workspace_id = ?`
  )
    .bind(folderId, ctx.workspaceId)
    .first<Record<string, unknown>>();
  if (!current) throw new HttpError(404, "NOT_FOUND", "Folder not found.");

  const expectedVersion = body.expected_version;
  if (typeof expectedVersion === "number" && expectedVersion !== current.version) {
    throw new HttpError(409, "VERSION_CONFLICT", "Folder modified by another device.", {
      server_record: current,
    });
  }

  const newName = optionalString(body, "name") ?? String(current.name);
  const newParent =
    body.parent_id !== undefined ? optionalString(body, "parent_id") : (current.parent_id as string | null);
  const action = newParent !== current.parent_id ? "move" : "rename";
  const nextVersion = Number(current.version) + 1;
  const now = nowUnix();

  await env.DB.prepare(
    `UPDATE folders SET name = ?, parent_id = ?, version = ?, updated_at = ? WHERE id = ? AND workspace_id = ?`
  )
    .bind(newName, newParent, nextVersion, now, folderId, ctx.workspaceId)
    .run();

  const updated = await env.DB.prepare(`SELECT * FROM folders WHERE id = ?`).bind(folderId).first();
  const seq = await recordOperation(env, ctx, operationId, "folder", folderId, action, updated);
  return jsonResponse({ folder: updated, seq });
}

export async function deleteFolder(
  req: Request,
  env: Env,
  ctx: AuthContext,
  folderId: string
): Promise<Response> {
  const url = new URL(req.url);
  const operationId = url.searchParams.get("operation_id") ?? newUuid();
  const current = await env.DB.prepare(
    `SELECT * FROM folders WHERE id = ? AND workspace_id = ? AND is_deleted = 0`
  )
    .bind(folderId, ctx.workspaceId)
    .first<Record<string, unknown>>();
  if (!current) throw new HttpError(404, "NOT_FOUND", "Folder not found.");

  const now = nowUnix();
  const nextVersion = Number(current.version) + 1;
  const trashId = newUuid();

  await env.DB.batch([
    env.DB.prepare(
      `UPDATE folders SET is_deleted = 1, deleted_at = ?, version = ?, updated_at = ? WHERE id = ?`
    ).bind(now, nextVersion, now, folderId),
    env.DB.prepare(
      `INSERT INTO trash (id, workspace_id, entity_type, entity_id, original_parent_id, original_name, size_bytes, deleted_by_device, deleted_at)
       VALUES (?, ?, 'folder', ?, ?, ?, 0, ?, ?)`
    ).bind(trashId, ctx.workspaceId, folderId, current.parent_id ?? null, current.name, ctx.deviceId, now),
  ]);

  const updated = await env.DB.prepare(`SELECT * FROM folders WHERE id = ?`).bind(folderId).first();
  const seq = await recordOperation(env, ctx, operationId, "folder", folderId, "delete", {
    folder: updated,
    trash_id: trashId,
  });
  return jsonResponse({ deleted: true, trash_id: trashId, seq });
}

// --- Files ---

export async function listFiles(req: Request, env: Env, ctx: AuthContext): Promise<Response> {
  const url = new URL(req.url);
  const folderId = url.searchParams.get("folder_id");
  const { results } = folderId
    ? await env.DB.prepare(
        `SELECT * FROM files WHERE workspace_id = ? AND folder_id = ? AND is_deleted = 0 ORDER BY LOWER(name)`
      )
        .bind(ctx.workspaceId, folderId)
        .all()
    : await env.DB.prepare(
        `SELECT * FROM files WHERE workspace_id = ? AND folder_id IS NULL AND is_deleted = 0 ORDER BY LOWER(name)`
      )
        .bind(ctx.workspaceId)
        .all();
  return jsonResponse({ files: results });
}

export async function getFile(env: Env, ctx: AuthContext, fileId: string): Promise<Response> {
  const file = await env.DB.prepare(
    `SELECT * FROM files WHERE id = ? AND workspace_id = ?`
  )
    .bind(fileId, ctx.workspaceId)
    .first();
  if (!file) throw new HttpError(404, "NOT_FOUND", "File not found.");
  return jsonResponse({ file });
}

export async function createFile(req: Request, env: Env, ctx: AuthContext): Promise<Response> {
  const body = await readJsonBody(req);
  const operationId = optionalString(body, "operation_id") ?? newUuid();
  const existingOp = await checkIdempotentOperation(env, ctx.workspaceId, operationId);
  if (existingOp) {
    const file = await env.DB.prepare(`SELECT * FROM files WHERE id = ?`)
      .bind(existingOp.entity_id)
      .first();
    return jsonResponse({ file, seq: existingOp.seq, idempotent: true });
  }

  const fileId = optionalString(body, "id") ?? newUuid();
  const folderId = optionalString(body, "folder_id");
  const name = requireString(body, "name", 255);
  const sha256 = requireString(body, "sha256", 128);
  const sizeBytes = Number(body.size_bytes ?? 0);
  const mimeType = optionalString(body, "mime_type") ?? "application/octet-stream";
  const channelId = requireString(body, "telegram_channel_id", 128);
  const messageId = Number(body.telegram_message_id);
  const tgFileId = requireString(body, "telegram_file_id", 512);
  const tgUniqueId = requireString(body, "telegram_file_unique_id", 256);

  if (!Number.isFinite(messageId) || messageId <= 0) {
    throw new HttpError(400, "VALIDATION_ERROR", "telegram_message_id must be a positive integer.");
  }

  const dup = folderId
    ? await env.DB.prepare(
        `SELECT id FROM files WHERE workspace_id = ? AND folder_id = ? AND LOWER(name) = LOWER(?) AND is_deleted = 0`
      )
        .bind(ctx.workspaceId, folderId, name)
        .first()
    : await env.DB.prepare(
        `SELECT id FROM files WHERE workspace_id = ? AND folder_id IS NULL AND LOWER(name) = LOWER(?) AND is_deleted = 0`
      )
        .bind(ctx.workspaceId, name)
        .first();
  if (dup) {
    throw new HttpError(409, "CONFLICT", "A file with this name already exists in this folder.");
  }

  const now = nowUnix();
  await env.DB.batch([
    env.DB.prepare(
      `INSERT INTO files (
        id, workspace_id, folder_id, name, size_bytes, sha256, mime_type,
        telegram_channel_id, telegram_message_id, telegram_file_id, telegram_file_unique_id,
        version, is_deleted, created_by_device, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?)`
    ).bind(
      fileId,
      ctx.workspaceId,
      folderId,
      name,
      sizeBytes,
      sha256,
      mimeType,
      channelId,
      messageId,
      tgFileId,
      tgUniqueId,
      ctx.deviceId,
      now,
      now
    ),
    env.DB.prepare(
      `INSERT INTO file_versions (
        id, workspace_id, file_id, version, size_bytes, sha256,
        telegram_channel_id, telegram_message_id, telegram_file_id, telegram_file_unique_id,
        created_by_device, created_at
      ) VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?)`
    ).bind(
      newUuid(),
      ctx.workspaceId,
      fileId,
      sizeBytes,
      sha256,
      channelId,
      messageId,
      tgFileId,
      tgUniqueId,
      ctx.deviceId,
      now
    ),
  ]);

  const file = await env.DB.prepare(`SELECT * FROM files WHERE id = ?`).bind(fileId).first();
  const seq = await recordOperation(env, ctx, operationId, "file", fileId, "create", file);
  return jsonResponse({ file, seq }, 201);
}

export async function updateFile(
  req: Request,
  env: Env,
  ctx: AuthContext,
  fileId: string
): Promise<Response> {
  const body = await readJsonBody(req);
  const operationId = optionalString(body, "operation_id") ?? newUuid();
  const existingOp = await checkIdempotentOperation(env, ctx.workspaceId, operationId);
  if (existingOp) {
    const file = await env.DB.prepare(`SELECT * FROM files WHERE id = ?`).bind(fileId).first();
    return jsonResponse({ file, seq: existingOp.seq, idempotent: true });
  }

  const current = await env.DB.prepare(
    `SELECT * FROM files WHERE id = ? AND workspace_id = ?`
  )
    .bind(fileId, ctx.workspaceId)
    .first<Record<string, unknown>>();
  if (!current) throw new HttpError(404, "NOT_FOUND", "File not found.");

  const expectedVersion = body.expected_version;
  if (typeof expectedVersion === "number" && expectedVersion !== current.version) {
    throw new HttpError(409, "VERSION_CONFLICT", "File modified by another device.", {
      server_record: current,
    });
  }

  const newName = optionalString(body, "name") ?? String(current.name);
  const newFolderId =
    body.folder_id !== undefined ? optionalString(body, "folder_id") : (current.folder_id as string | null);
  const nextVersion = Number(current.version) + 1;
  const now = nowUnix();
  const action = newFolderId !== current.folder_id ? "move" : "rename";

  await env.DB.prepare(
    `UPDATE files SET name = ?, folder_id = ?, version = ?, updated_at = ? WHERE id = ? AND workspace_id = ?`
  )
    .bind(newName, newFolderId, nextVersion, now, fileId, ctx.workspaceId)
    .run();

  const updated = await env.DB.prepare(`SELECT * FROM files WHERE id = ?`).bind(fileId).first();
  const seq = await recordOperation(env, ctx, operationId, "file", fileId, action, updated);
  return jsonResponse({ file: updated, seq });
}

export async function deleteFile(
  req: Request,
  env: Env,
  ctx: AuthContext,
  fileId: string
): Promise<Response> {
  const url = new URL(req.url);
  const operationId = url.searchParams.get("operation_id") ?? newUuid();
  const current = await env.DB.prepare(
    `SELECT * FROM files WHERE id = ? AND workspace_id = ? AND is_deleted = 0`
  )
    .bind(fileId, ctx.workspaceId)
    .first<Record<string, unknown>>();
  if (!current) throw new HttpError(404, "NOT_FOUND", "File not found.");

  const now = nowUnix();
  const nextVersion = Number(current.version) + 1;
  const trashId = newUuid();

  await env.DB.batch([
    env.DB.prepare(
      `UPDATE files SET is_deleted = 1, deleted_at = ?, version = ?, updated_at = ? WHERE id = ?`
    ).bind(now, nextVersion, now, fileId),
    env.DB.prepare(
      `INSERT INTO trash (
        id, workspace_id, entity_type, entity_id, original_parent_id, original_name,
        size_bytes, telegram_channel_id, telegram_message_id, deleted_by_device, deleted_at
      ) VALUES (?, ?, 'file', ?, ?, ?, ?, ?, ?, ?, ?)`
    ).bind(
      trashId,
      ctx.workspaceId,
      fileId,
      current.folder_id ?? null,
      current.name,
      current.size_bytes ?? 0,
      current.telegram_channel_id ?? null,
      current.telegram_message_id ?? null,
      ctx.deviceId,
      now
    ),
  ]);

  const updated = await env.DB.prepare(`SELECT * FROM files WHERE id = ?`).bind(fileId).first();
  const seq = await recordOperation(env, ctx, operationId, "file", fileId, "delete", {
    file: updated,
    trash_id: trashId,
  });
  return jsonResponse({ deleted: true, trash_id: trashId, seq });
}

// --- Synchronization ---

export async function syncPull(req: Request, env: Env, ctx: AuthContext): Promise<Response> {
  const url = new URL(req.url);
  const cursorParam = Number(url.searchParams.get("cursor") ?? 0);
  const limitParam = Math.min(Math.max(Number(url.searchParams.get("limit") ?? 200), 1), 500);

  const { results } = await env.DB.prepare(
    `SELECT seq, operation_id, device_id, entity_type, entity_id, action, payload_json, created_at
     FROM operations
     WHERE workspace_id = ? AND seq > ?
     ORDER BY seq ASC
     LIMIT ?`
  )
    .bind(ctx.workspaceId, cursorParam, limitParam)
    .all<Record<string, unknown>>();

  const nextCursor =
    results.length > 0 ? Number(results[results.length - 1].seq) : cursorParam;

  return jsonResponse({
    cursor: cursorParam,
    next_cursor: nextCursor,
    has_more: results.length === limitParam,
    operations: results,
  });
}

export async function syncAck(req: Request, env: Env, ctx: AuthContext): Promise<Response> {
  const body = await readJsonBody(req);
  const lastSeq = Number(body.last_seq ?? 0);
  await env.DB.prepare(
    `INSERT INTO sync_cursors (device_id, workspace_id, last_seq, updated_at)
     VALUES (?, ?, ?, ?)
     ON CONFLICT(device_id) DO UPDATE SET last_seq = excluded.last_seq, updated_at = excluded.updated_at`
  )
    .bind(ctx.deviceId, ctx.workspaceId, lastSeq, nowUnix())
    .run();
  return jsonResponse({ acked: true, last_seq: lastSeq });
}

// --- Recycle Bin ---

export async function listTrash(env: Env, ctx: AuthContext): Promise<Response> {
  const { results } = await env.DB.prepare(
    `SELECT * FROM trash WHERE workspace_id = ? ORDER BY deleted_at DESC`
  )
    .bind(ctx.workspaceId)
    .all();
  return jsonResponse({ trash: results });
}

export async function restoreTrash(env: Env, ctx: AuthContext, trashId: string): Promise<Response> {
  const item = await env.DB.prepare(
    `SELECT * FROM trash WHERE id = ? AND workspace_id = ?`
  )
    .bind(trashId, ctx.workspaceId)
    .first<Record<string, unknown>>();
  if (!item) throw new HttpError(404, "NOT_FOUND", "Trash item not found.");

  const now = nowUnix();
  const entityType = String(item.entity_type) as "file" | "folder";
  const entityId = String(item.entity_id);
  const table = entityType === "file" ? "files" : "folders";

  await env.DB.batch([
    env.DB.prepare(
      `UPDATE ${table} SET is_deleted = 0, deleted_at = NULL, version = version + 1, updated_at = ? WHERE id = ?`
    ).bind(now, entityId),
    env.DB.prepare(`DELETE FROM trash WHERE id = ?`).bind(trashId),
  ]);

  const restored = await env.DB.prepare(`SELECT * FROM ${table} WHERE id = ?`).bind(entityId).first();
  const seq = await recordOperation(env, ctx, newUuid(), entityType, entityId, "restore", restored);
  return jsonResponse({ restored: true, entity_type: entityType, record: restored, seq });
}

export async function purgeTrash(env: Env, ctx: AuthContext, trashId: string): Promise<Response> {
  const item = await env.DB.prepare(
    `SELECT * FROM trash WHERE id = ? AND workspace_id = ?`
  )
    .bind(trashId, ctx.workspaceId)
    .first<Record<string, unknown>>();
  if (!item) throw new HttpError(404, "NOT_FOUND", "Trash item not found.");

  const entityType = String(item.entity_type) as "file" | "folder";
  const entityId = String(item.entity_id);
  const table = entityType === "file" ? "files" : "folders";

  await env.DB.batch([
    env.DB.prepare(`DELETE FROM ${table} WHERE id = ? AND workspace_id = ?`).bind(entityId, ctx.workspaceId),
    env.DB.prepare(`DELETE FROM trash WHERE id = ?`).bind(trashId),
  ]);

  const seq = await recordOperation(env, ctx, newUuid(), entityType, entityId, "purge", {
    entity_type: entityType,
    entity_id: entityId,
    telegram_channel_id: item.telegram_channel_id ?? null,
    telegram_message_id: item.telegram_message_id ?? null,
  });

  return jsonResponse({
    purged: true,
    entity_type: entityType,
    entity_id: entityId,
    telegram_channel_id: item.telegram_channel_id ?? null,
    telegram_message_id: item.telegram_message_id ?? null,
    seq,
  });
}
