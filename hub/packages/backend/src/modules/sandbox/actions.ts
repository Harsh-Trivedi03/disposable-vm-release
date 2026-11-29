import { createTemplateAction } from '@backstage/plugin-scaffolder-node';
import { parseEntityRef } from '@backstage/catalog-model';
import { SandboxSettings, sandboxRequest } from './client';

/** "user:default/alice" | "alice" -> "alice" */
function username(ref: string): string {
  try {
    return parseEntityRef(ref, { defaultKind: 'user' }).name;
  } catch {
    return ref;
  }
}

const SIZES: Record<string, { memory_mb: number; vcpus: number; disk_gb: number }> = {
  small: { memory_mb: 512, vcpus: 1, disk_gb: 5 },
  medium: { memory_mb: 1024, vcpus: 1, disk_gb: 10 },
  large: { memory_mb: 1536, vcpus: 2, disk_gb: 10 },
};

export function createSandboxVmAction(settings: SandboxSettings, onChange: () => void) {
  return createTemplateAction({
    id: 'sandbox:vm:create',
    description: 'Creates a sandbox VM on the Internal Developer Platform for a dashboard user.',
    schema: {
      input: {
        owner: z => z.string().describe('Dashboard user (entity ref or username)'),
        size: z => z.enum(['small', 'medium', 'large']).describe('VM size preset'),
        lifetimeMinutes: z => z.number().int().describe('30, 60, 240 or 480'),
        ticket: z => z.string().optional().describe('Jira key, e.g. PROJ-123'),
        requestedBy: z => z.string().optional().describe('Backstage user who ran the template'),
      },
      output: {
        name: z => z.string(),
        expiresAt: z => z.string(),
        terminalUrl: z => z.string(),
        entityRef: z => z.string(),
      },
    },
    async handler(ctx) {
      const { owner, size, lifetimeMinutes, ticket, requestedBy } = ctx.input;
      const spec = SIZES[size];
      const user = username(owner);
      ctx.logger.info(
        `Requesting a ${size} Sandbox VM (${spec.vcpus} vCPU, ${spec.memory_mb} MB, ${spec.disk_gb} GB) ` +
          `for ${user}, lifetime ${lifetimeMinutes} min${ticket ? `, ticket ${ticket}` : ''}`,
      );
      ctx.logger.info('Provisioning usually takes 30-120 seconds...');
      const result = await sandboxRequest<{ name: string; expires_at: string; terminal_path: string }>(
        settings,
        '/vms',
        {
          method: 'POST',
          timeoutMs: 280_000,
          body: {
            owner: user,
            ...spec,
            lifetime_minutes: lifetimeMinutes,
            ticket: ticket || undefined,
            requested_by: requestedBy || undefined,
          },
        },
      );
      ctx.logger.info(`Sandbox VM ${result.name} is running; expires ${result.expires_at}`);
      onChange();
      ctx.output('name', result.name);
      ctx.output('expiresAt', result.expires_at);
      ctx.output('terminalUrl', `${settings.publicUrl}${result.terminal_path}`);
      ctx.output('entityRef', `resource:default/${result.name}`);
    },
  });
}

export function releaseSandboxVmAction(settings: SandboxSettings, onChange: () => void) {
  return createTemplateAction({
    id: 'sandbox:vm:release',
    description: 'Deletes a sandbox VM. The owner must match (the dashboard admin may release any).',
    schema: {
      input: {
        vm: z => z.string().describe('Resource entity ref or VM name'),
        owner: z => z.string().describe('Dashboard user releasing it (entity ref or username)'),
      },
      output: { name: z => z.string() },
    },
    async handler(ctx) {
      const name = username(ctx.input.vm);
      const user = username(ctx.input.owner);
      ctx.logger.info(`Releasing ${name} as ${user}`);
      await sandboxRequest(settings, `/vms/${encodeURIComponent(name)}?owner=${encodeURIComponent(user)}`, {
        method: 'DELETE',
        timeoutMs: 120_000,
      });
      ctx.logger.info(`${name} deleted`);
      onChange();
      ctx.output('name', name);
    },
  });
}
