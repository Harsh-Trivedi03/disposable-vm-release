import {
  createFrontendPlugin,
  createRouteRef,
  PageBlueprint,
} from '@backstage/frontend-plugin-api';
import SpeedIcon from '@material-ui/icons/Speed';

// A routeRef makes the page show up as a sidebar item.
const rootRouteRef = createRouteRef();

const reliabilityPage = PageBlueprint.make({
  params: {
    path: '/reliability',
    routeRef: rootRouteRef,
    title: 'Reliability',
    icon: <SpeedIcon />,
    noHeader: true,
    loader: () => import('./ReliabilityPage').then(m => <m.ReliabilityPage />),
  },
});

export const reliabilityPlugin = createFrontendPlugin({
  pluginId: 'reliability',
  title: 'Reliability',
  icon: <SpeedIcon />,
  routes: { root: rootRouteRef },
  extensions: [reliabilityPage],
});
