import type { IncomingMessage, ServerResponse } from 'node:http';

export interface Relay {
  handle(req: IncomingMessage, res: ServerResponse, next?: () => void): Promise<void>;
  status(): { enabled: boolean; mock: boolean; pollS: number; date: string; quota: Record<string, { calls: number; limit: number }> };
}

export function createRelayFromEnv(options: { root: string; env?: Record<string, string | undefined>; log?: (msg: string) => void }): Relay;
