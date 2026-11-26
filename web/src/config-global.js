import { paths } from 'src/routes/paths';

import packageJson from '../package.json';

// ----------------------------------------------------------------------

export const CONFIG = {
  site: {
    name: 'SportsManage',
    serverUrl: import.meta.env.VITE_SERVER_URL ?? '',
    assetURL: import.meta.env.VITE_ASSET_URL ?? '',
    basePath: import.meta.env.VITE_BASE_PATH ?? '',
    version: packageJson.version,
    magicBellApiKey: import.meta.env.VITE_MAGICBELL_API_KEY ?? '',
  },
  /**
   * Auth
   * @method jwt | amplify | firebase | supabase | auth0
   */
  auth: {
    method: 'amplify',
    skip: false,
    redirectPath: paths.dashboard.root,
  },
  /**
   * Amplify
   */
  amplify: {
    userPoolId: import.meta.env.VITE_AWS_AMPLIFY_USER_POOL_ID ?? '',
    userPoolWebClientId: import.meta.env.VITE_AWS_AMPLIFY_USER_POOL_WEB_CLIENT_ID ?? '',
    region: import.meta.env.VITE_AWS_AMPLIFY_REGION ?? '',
  },
  onesignalAppId: import.meta.env.VITE_ONESIGNAL_APP_ID ?? '',
  onesignalSafariWebId: import.meta.env.VITE_ONESIGNAL_SAFARI_WEB_ID ?? '',
  /**
   * Club sidebar grouped by areas ('on' | 'off', default 'off'). A browser can override it with
   * localStorage.navPillars = 'on' | 'off' (see layouts/nav-areas.js::isAreaNavEnabled).
   */
  navAreas: import.meta.env.VITE_NAV_PILLARS ?? 'off',
};
