import { coreServices, createBackendModule } from '@backstage/backend-plugin-api';
import { catalogProcessingExtensionPoint } from '@backstage/plugin-catalog-node';
import { scaffolderActionsExtensionPoint } from '@backstage/plugin-scaffolder-node';
import { readSandboxSettings } from './client';
import { SandboxEntityProvider } from './provider';
import { createSandboxVmAction, releaseSandboxVmAction } from './actions';

/** Shared so the scaffolder actions can trigger an immediate catalog re-sync. */
let provider: SandboxEntityProvider | undefined;
const resyncSoon = () => {
  setTimeout(() => provider?.refresh().catch(() => undefined), 1_000);
};

export const catalogModuleSandbox = createBackendModule({
  pluginId: 'catalog',
  moduleId: 'sandbox',
  register(env) {
    env.registerInit({
      deps: {
        catalog: catalogProcessingExtensionPoint,
        config: coreServices.rootConfig,
        logger: coreServices.logger,
        scheduler: coreServices.scheduler,
      },
      async init({ catalog, config, logger, scheduler }) {
        if (!config.has('sandbox.token')) {
          logger.warn('sandbox.token not set; IDP catalog sync disabled');
          return;
        }
        provider = new SandboxEntityProvider(readSandboxSettings(config), logger);
        catalog.addEntityProvider(provider);
        await scheduler.scheduleTask({
          id: 'sandbox-catalog-sync',
          frequency: { minutes: 1 },
          timeout: { seconds: 50 },
          initialDelay: { seconds: 10 },
          fn: () => provider!.refresh(),
        });
      },
    });
  },
});

export const scaffolderModuleSandbox = createBackendModule({
  pluginId: 'scaffolder',
  moduleId: 'sandbox',
  register(env) {
    env.registerInit({
      deps: {
        scaffolder: scaffolderActionsExtensionPoint,
        config: coreServices.rootConfig,
      },
      async init({ scaffolder, config }) {
        if (!config.has('sandbox.token')) return;
        const settings = readSandboxSettings(config);
        scaffolder.addActions(
          createSandboxVmAction(settings, resyncSoon),
          releaseSandboxVmAction(settings, resyncSoon),
        );
      },
    });
  },
});
