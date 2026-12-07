import { defineConfig, devices } from '@playwright/test';

// The specs run against a running API that serves the built UI (`pnpm build`, then the API with
// LEKTO_UI_DIR=web/build and LEKTO_SESSION_COOKIE_SECURE=false); see README.md. Locally, and all of them
// in CI (`.github/workflows/ci.yml`, job `e2e`).
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-build.md`.
// The specs sign in as the admin: without the password the run stops at once and says why.
if (!process.env.LEKTO_ADMIN_PASSWORD) {
	throw new Error(
		'LEKTO_ADMIN_PASSWORD is not set: the specs sign in as the admin of the instance (README.md)'
	);
}

export default defineConfig({
	testDir: './tests/e2e',
	timeout: 90_000,
	retries: 0,
	workers: 1,
	reporter: 'list',
	use: {
		baseURL: process.env.LEKTO_E2E_URL ?? 'http://127.0.0.1:8000',
		// The UI in English, whatever the machine's language.
		locale: 'en-US',
		trace: 'retain-on-failure'
	},
	// Each spec in Chromium and in Firefox, on a desktop (CI: one job each); `layout.spec.ts` sets
	// the widths of a phone itself. No WebKit; Safari stays a check by hand
	// (.knowledge/architecture/pwa-and-push.md).
	projects: [
		{
			name: 'chromium',
			use: {
				...devices['Desktop Chrome'],
				// A Chromium of another Playwright version, if `playwright install` is not wanted.
				launchOptions: { executablePath: process.env.LEKTO_E2E_CHROMIUM }
			}
		},
		{
			name: 'firefox',
			use: {
				...devices['Desktop Firefox'],
				// Without the service worker (.knowledge/ops/browser-checks.md); Chromium runs the
				// specs with it.
				serviceWorkers: 'block'
			}
		}
	]
});
