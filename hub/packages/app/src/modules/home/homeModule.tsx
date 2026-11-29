import { createFrontendModule } from '@backstage/frontend-plugin-api';
import { HomePageWidgetBlueprint } from '@backstage/plugin-home-react/alpha';
import { MarkdownContent } from '@backstage/core-components';

const content = `
## IDP Portal

One place for the Internal Developer Platform: who owns what, how to get an
environment, how reliable the platform is, and how the team works.

| I want to… | Go to |
|---|---|
| Get a test VM in one click | [Request a sandbox VM](/create/templates/default/request-sandbox-vm) |
| Release a VM I no longer need | [Release a sandbox VM](/create/templates/default/release-sandbox-vm) |
| See who owns a service, its API and docs | [Catalog](/catalog) |
| Check SLOs and error budgets | [Reliability](/reliability) |
| Read the engineering playbook | [Engineering Playbook](/docs/default/component/engineering-playbook) |
| Use the IDP dashboard directly | [localhost:5000](http://localhost:5000) |

**Live data:** Sandbox VM users and running VMs sync into the catalog every minute.
Find a VM under *Catalog → Resource → sandbox-vm*, and open its terminal from there.
`;

const welcomeWidget = HomePageWidgetBlueprint.make({
  name: 'getting-started',
  params: {
    name: 'GettingStarted',
    title: 'Welcome',
    description: 'IDP Portal quick links',
    components: async () => ({
      Content: () => <MarkdownContent content={content} />,
    }),
  },
});

export const homeModule = createFrontendModule({
  pluginId: 'home',
  extensions: [welcomeWidget],
});
