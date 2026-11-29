import { Config } from '@backstage/config';

/** Settings for talking to the sandbox VM service (IDP dashboard). */
export interface SandboxSettings {
  /** Base URL of the integration API as seen from the hub backend. */
  apiUrl: string;
  /** Bearer token (HUB_API_TOKEN in /opt/disposable-vm/.env). */
  token: string;
  /** Dashboard URL as seen from engineers' browsers. */
  publicUrl: string;
}

export function readSandboxSettings(config: Config): SandboxSettings {
  return {
    apiUrl: config.getString('sandbox.apiUrl').replace(/\/+$/, ''),
    token: config.getString('sandbox.token'),
    publicUrl: config.getString('sandbox.publicUrl').replace(/\/+$/, ''),
  };
}

export class SandboxApiError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message);
  }
}

/** Calls the Sandbox integration API and returns parsed JSON. */
export async function sandboxRequest<T>(
  settings: SandboxSettings,
  path: string,
  init: { method?: string; body?: unknown; timeoutMs?: number } = {},
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), init.timeoutMs ?? 20_000);
  try {
    const response = await fetch(`${settings.apiUrl}${path}`, {
      method: init.method ?? 'GET',
      headers: {
        Authorization: `Bearer ${settings.token}`,
        ...(init.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      },
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
      signal: controller.signal,
    });
    const text = await response.text();
    let data: any = undefined;
    try {
      data = text ? JSON.parse(text) : undefined;
    } catch {
      /* non-JSON answer */
    }
    if (!response.ok) {
      const reason = data?.error ?? (text.slice(0, 200) || response.statusText);
      throw new SandboxApiError(`IDP API ${response.status}: ${reason}`, response.status);
    }
    return data as T;
  } catch (error: any) {
    if (error?.name === 'AbortError') {
      throw new SandboxApiError(`IDP API timed out: ${path}`);
    }
    if (error instanceof SandboxApiError) throw error;
    throw new SandboxApiError(`IDP dashboard unreachable: ${error?.cause?.code ?? error?.message ?? error}`);
  } finally {
    clearTimeout(timer);
  }
}
