import {
  generateDeviceToken,
  hashPassword,
  newUuid,
  nowUnix,
  sha256Hex,
  verifyPassword,
} from "./crypto";
import { HttpError, jsonResponse, optionalString, readJsonBody, requireString } from "./http";
import type { AuthContext, Env } from "./types";

export async function authenticateRequest(req: Request, env: Env): Promise<AuthContext> {
  const authHeader = req.headers.get("Authorization") ?? "";
  if (!authHeader.startsWith("Bearer ")) {
    throw new HttpError(401, "UNAUTHORIZED", "Missing Bearer device token.");
  }
  const rawToken = authHeader.slice(7).trim();
  if (!rawToken) {
    throw new HttpError(401, "UNAUTHORIZED", "Empty Bearer device token.");
  }
  const tokenHash = await sha256Hex(rawToken);
  const device = await env.DB.prepare(
    `SELECT id, workspace_id, device_name, is_revoked FROM devices WHERE token_hash = ?`
  )
    .bind(tokenHash)
    .first<{ id: string; workspace_id: string; device_name: string; is_revoked: number }>();

  if (!device) {
    throw new HttpError(401, "INVALID_TOKEN", "Device token is invalid.");
  }
  if (device.is_revoked !== 0) {
    throw new HttpError(403, "DEVICE_REVOKED", "This device has been revoked.");
  }

  await env.DB.prepare(`UPDATE devices SET last_seen_at = ? WHERE id = ?`)
    .bind(nowUnix(), device.id)
    .run();

  return {
    workspaceId: device.workspace_id,
    deviceId: device.id,
    deviceName: device.device_name,
  };
}

export async function handleRegister(req: Request, env: Env): Promise<Response> {
  const body = await readJsonBody(req);
  const email = requireString(body, "email", 254).toLowerCase();
  const password = requireString(body, "password", 256);
  const workspaceName = optionalString(body, "workspace_name") ?? "Telegram Drive";
  const deviceName = optionalString(body, "device_name") ?? "Windows PC";
  const osVersion = optionalString(body, "os_version") ?? "Windows 11 x64";
  const channelId = optionalString(body, "telegram_channel_id");

  if (password.length < 8) {
    throw new HttpError(400, "WEAK_PASSWORD", "Password must be at least 8 characters.");
  }

  const existing = await env.DB.prepare(`SELECT id FROM workspaces WHERE owner_email = ?`)
    .bind(email)
    .first<{ id: string }>();
  if (existing) {
    throw new HttpError(409, "EMAIL_EXISTS", "An account with this email already exists.");
  }

  const workspaceId = newUuid();
  const deviceId = newUuid();
  const now = nowUnix();
  const { hash, salt } = await hashPassword(password);
  const rawToken = generateDeviceToken();
  const tokenHash = await sha256Hex(rawToken);

  await env.DB.batch([
    env.DB.prepare(
      `INSERT INTO workspaces (id, name, owner_email, password_hash, password_salt, telegram_channel_id, created_at, updated_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?)`
    ).bind(workspaceId, workspaceName, email, hash, salt, channelId, now, now),
    env.DB.prepare(
      `INSERT INTO devices (id, workspace_id, device_name, os_version, token_hash, is_revoked, last_seen_at, created_at)
       VALUES (?, ?, ?, ?, ?, 0, ?, ?)`
    ).bind(deviceId, workspaceId, deviceName, osVersion, tokenHash, now, now),
    env.DB.prepare(
      `INSERT INTO sync_cursors (device_id, workspace_id, last_seq, updated_at) VALUES (?, ?, 0, ?)`
    ).bind(deviceId, workspaceId, now),
  ]);

  return jsonResponse(
    {
      workspace_id: workspaceId,
      device_id: deviceId,
      device_token: rawToken,
      telegram_channel_id: channelId,
    },
    201
  );
}

export async function handleLogin(req: Request, env: Env): Promise<Response> {
  const body = await readJsonBody(req);
  const email = requireString(body, "email", 254).toLowerCase();
  const password = requireString(body, "password", 256);
  const deviceName = optionalString(body, "device_name") ?? "Windows PC";
  const osVersion = optionalString(body, "os_version") ?? "Windows 11 x64";

  const ws = await env.DB.prepare(
    `SELECT id, name, password_hash, password_salt, telegram_channel_id FROM workspaces WHERE owner_email = ?`
  )
    .bind(email)
    .first<{
      id: string;
      name: string;
      password_hash: string;
      password_salt: string;
      telegram_channel_id: string | null;
    }>();

  if (!ws || !(await verifyPassword(password, ws.password_hash, ws.password_salt))) {
    throw new HttpError(401, "INVALID_CREDENTIALS", "Invalid email or password.");
  }

  const now = nowUnix();
  const rawToken = generateDeviceToken();
  const tokenHash = await sha256Hex(rawToken);

  const existing = await env.DB.prepare(
    `SELECT id FROM devices
     WHERE workspace_id = ? AND device_name = ? AND os_version = ? AND is_revoked = 0
     ORDER BY last_seen_at DESC LIMIT 1`
  )
    .bind(ws.id, deviceName, osVersion)
    .first<{ id: string }>();

  let deviceId: string;
  if (existing) {
    deviceId = existing.id;
    await env.DB.batch([
      env.DB.prepare(`UPDATE devices SET token_hash = ?, last_seen_at = ? WHERE id = ?`).bind(
        tokenHash,
        now,
        deviceId
      ),
      env.DB.prepare(
        `UPDATE devices SET is_revoked = 1
         WHERE workspace_id = ? AND device_name = ? AND os_version = ? AND id != ? AND is_revoked = 0`
      ).bind(ws.id, deviceName, osVersion, deviceId),
      env.DB.prepare(
        `INSERT OR IGNORE INTO sync_cursors (device_id, workspace_id, last_seq, updated_at) VALUES (?, ?, 0, ?)`
      ).bind(deviceId, ws.id, now),
    ]);
  } else {
    deviceId = newUuid();
    await env.DB.batch([
      env.DB.prepare(
        `INSERT INTO devices (id, workspace_id, device_name, os_version, token_hash, is_revoked, last_seen_at, created_at)
         VALUES (?, ?, ?, ?, ?, 0, ?, ?)`
      ).bind(deviceId, ws.id, deviceName, osVersion, tokenHash, now, now),
      env.DB.prepare(
        `INSERT INTO sync_cursors (device_id, workspace_id, last_seq, updated_at) VALUES (?, ?, 0, ?)`
      ).bind(deviceId, ws.id, now),
    ]);
  }

  return jsonResponse({
    workspace_id: ws.id,
    workspace_name: ws.name,
    device_id: deviceId,
    device_token: rawToken,
    telegram_channel_id: ws.telegram_channel_id,
  });
}
