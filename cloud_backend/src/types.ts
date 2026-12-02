export interface Env {
  DB: D1Database;
}

export interface AuthContext {
  workspaceId: string;
  deviceId: string;
  deviceName: string;
}

export interface JsonErrorBody {
  error: string;
  code: string;
  details?: unknown;
}
