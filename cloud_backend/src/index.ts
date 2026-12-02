import { authenticateRequest, handleLogin, handleRegister } from "./auth";
import { HttpError, jsonResponse } from "./http";
import {
  createDevice,
  createFile,
  createFolder,
  deleteFile,
  deleteFolder,
  getFile,
  listDevices,
  listFiles,
  listFolders,
  listTrash,
  purgeTrash,
  restoreTrash,
  revokeDevice,
  syncAck,
  syncPull,
  updateFile,
  updateFolder,
} from "./routes";
import type { Env } from "./types";

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    try {
      const url = new URL(request.url);
      const path = url.pathname;
      const method = request.method.toUpperCase();

      if (method === "GET" && path === "/api/health") {
        return jsonResponse({ ok: true, service: "telegram-drive-metadata" });
      }

      // Public authentication routes
      if (method === "POST" && path === "/api/auth/register") {
        return await handleRegister(request, env);
      }
      if (method === "POST" && path === "/api/auth/login") {
        return await handleLogin(request, env);
      }

      // Authenticated routes
      const ctx = await authenticateRequest(request, env);

      // Devices
      if (path === "/api/devices" && method === "GET") return await listDevices(env, ctx);
      if (path === "/api/devices" && method === "POST") return await createDevice(request, env, ctx);
      const deviceMatch = path.match(/^\/api\/devices\/([^/]+)$/);
      if (deviceMatch && method === "DELETE") {
        return await revokeDevice(env, ctx, deviceMatch[1]);
      }

      // Folders
      if (path === "/api/folders" && method === "GET") return await listFolders(request, env, ctx);
      if (path === "/api/folders" && method === "POST") return await createFolder(request, env, ctx);
      const folderMatch = path.match(/^\/api\/folders\/([^/]+)$/);
      if (folderMatch) {
        if (method === "PATCH") return await updateFolder(request, env, ctx, folderMatch[1]);
        if (method === "DELETE") return await deleteFolder(request, env, ctx, folderMatch[1]);
      }

      // Files
      if (path === "/api/files" && method === "GET") return await listFiles(request, env, ctx);
      if (path === "/api/files" && method === "POST") return await createFile(request, env, ctx);
      const fileMatch = path.match(/^\/api\/files\/([^/]+)$/);
      if (fileMatch) {
        if (method === "GET") return await getFile(env, ctx, fileMatch[1]);
        if (method === "PATCH") return await updateFile(request, env, ctx, fileMatch[1]);
        if (method === "DELETE") return await deleteFile(request, env, ctx, fileMatch[1]);
      }

      // Synchronization
      if (path === "/api/sync" && method === "GET") return await syncPull(request, env, ctx);
      if (path === "/api/sync/ack" && method === "POST") return await syncAck(request, env, ctx);

      // Recycle Bin
      if (path === "/api/trash" && method === "GET") return await listTrash(env, ctx);
      const restoreMatch = path.match(/^\/api\/trash\/([^/]+)\/restore$/);
      if (restoreMatch && method === "POST") {
        return await restoreTrash(env, ctx, restoreMatch[1]);
      }
      const trashMatch = path.match(/^\/api\/trash\/([^/]+)$/);
      if (trashMatch && method === "DELETE") {
        return await purgeTrash(env, ctx, trashMatch[1]);
      }

      return jsonResponse({ error: "Route not found", code: "NOT_FOUND" }, 404);
    } catch (err) {
      if (err instanceof HttpError) {
        return jsonResponse(
          { error: err.message, code: err.code, details: err.details },
          err.status
        );
      }
      console.error("Unhandled Worker error:", err);
      return jsonResponse({ error: "Internal server error", code: "INTERNAL_ERROR" }, 500);
    }
  },
};
