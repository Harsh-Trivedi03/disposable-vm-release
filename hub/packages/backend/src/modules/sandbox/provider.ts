import {
  ANNOTATION_LOCATION,
  ANNOTATION_ORIGIN_LOCATION,
  Entity,
} from '@backstage/catalog-model';
import {
  EntityProvider,
  EntityProviderConnection,
} from '@backstage/plugin-catalog-node';
import { LoggerService } from '@backstage/backend-plugin-api';
import { SandboxSettings, sandboxRequest } from './client';

interface CatalogPayload {
  users: { username: string; role: string; active: boolean }[];
  vms: {
    name: string;
    owner: string | null;
    status: string;
    memory_mb: number;
    vcpus: number;
    disk_gb: number;
    created_at: string;
    expires_at: string;
  }[];
}

const PROVIDER = 'sandbox-provider';
const LOCATION = `url:sandbox-dashboard`;
const ENTITY_NAME = /^[a-zA-Z0-9]([-_.a-zA-Z0-9]{0,61}[a-zA-Z0-9])?$/;

function istTime(iso: string): string {
  try {
    return new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

/**
 * Mirrors the IDP dashboard into the catalog every minute:
 *   dashboard accounts -> User entities in group sandbox-users
 *   active VMs         -> Resource entities (type sandbox-vm) owned by their user
 */
export class SandboxEntityProvider implements EntityProvider {
  private connection?: EntityProviderConnection;

  constructor(
    private readonly settings: SandboxSettings,
    private readonly logger: LoggerService,
  ) {}

  getProviderName(): string {
    return PROVIDER;
  }

  async connect(connection: EntityProviderConnection): Promise<void> {
    this.connection = connection;
  }

  private annotate(entity: Entity): Entity {
    entity.metadata.annotations = {
      ...entity.metadata.annotations,
      [ANNOTATION_LOCATION]: LOCATION,
      [ANNOTATION_ORIGIN_LOCATION]: LOCATION,
    };
    return entity;
  }

  async refresh(): Promise<void> {
    if (!this.connection) return;
    let payload: CatalogPayload;
    try {
      payload = await sandboxRequest<CatalogPayload>(this.settings, '/catalog');
    } catch (error: any) {
      // Keep the last good snapshot; never wipe the catalog on an outage.
      this.logger.warn(`IDP sync skipped: ${error.message}`);
      return;
    }

    const { publicUrl } = this.settings;
    const users: Entity[] = payload.users
      .filter(u => ENTITY_NAME.test(u.username))
      .map(u =>
        this.annotate({
          apiVersion: 'backstage.io/v1alpha1',
          kind: 'User',
          metadata: {
            name: u.username,
            description: `IDP ${u.role}${u.active ? '' : ' (disabled)'}`,
            tags: [u.role, u.active ? 'active' : 'disabled'],
          },
          spec: {
            profile: { displayName: u.username },
            memberOf: ['sandbox-users'],
          },
        }),
      );
    const known = new Set(users.map(u => u.metadata.name.toLowerCase()));

    const vms: Entity[] = payload.vms
      .filter(vm => ENTITY_NAME.test(vm.name))
      .map(vm => {
        const owner =
          vm.owner && known.has(vm.owner.toLowerCase())
            ? `user:default/${vm.owner}`
            : 'group:default/platform-engineering';
        const size = `${vm.vcpus} vCPU · ${vm.memory_mb} MB RAM · ${vm.disk_gb} GB disk`;
        return this.annotate({
          apiVersion: 'backstage.io/v1alpha1',
          kind: 'Resource',
          metadata: {
            name: vm.name,
            title: `Sandbox VM ${vm.name.replace('disposable-', '')}`,
            description: `${size}. Owner ${vm.owner ?? 'unknown'}. Expires ${istTime(vm.expires_at)} IST.`,
            tags: ['sandbox-vm', 'ephemeral', vm.status],
            labels: {
              'idp.local/vcpus': String(vm.vcpus),
              'idp.local/memory-mb': String(vm.memory_mb),
            },
            annotations: {
              'idp.local/created-at': vm.created_at,
              'idp.local/expires-at': vm.expires_at,
              'idp.local/sandbox-owner': vm.owner ?? '',
            },
            links: [
              { url: `${publicUrl}/terminal/${vm.name}`, title: 'Open browser terminal', icon: 'dashboard' },
              { url: publicUrl, title: 'IDP dashboard', icon: 'dashboard' },
            ],
          },
          spec: {
            type: 'sandbox-vm',
            owner,
            system: 'sandbox',
            dependsOn: ['resource:default/kvm-host'],
          },
        });
      });

    await this.connection.applyMutation({
      type: 'full',
      entities: [...users, ...vms].map(entity => ({ entity, locationKey: PROVIDER })),
    });
    this.logger.info(`IDP sync: ${users.length} users, ${vms.length} active VMs`);
  }
}
