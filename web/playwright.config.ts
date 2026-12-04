import { defineConfig, devices } from '@playwright/test';

// The specs run against a running API that serves the built UI (`pnpm build`, then the API with
// LEKTO_UI_DIR=web/build and LEKTO_COOKIE_SECURE=false); see README.md. Locally, and all of them
// in CI (`.github/workflows/ci.yml`, job `e2e`).
// The specs sign in as the admin: without the password every one would fail at the sign-in or
// skip, a green run that tested nothing. It stops at once and says why (WT2-K11).
if (!process.env.LEKTO_ADMIN_PASSWORD) {
	throw new Error(
		'LEKTO_ADMIN_PASSWORD is not set: the specs sign in as the admin of the instance (README.md)'
	);
}

export default defineConfig({
	testDir: './tests/e2e',
	// Long enough to wait for a fresh TOTP step.
	timeout: 90_000,
	retries: 0,
	workers: 1,
	reporter: 'list',
	use: {
		baseURL: process.env.LEKTO_E2E_URL ?? 'http://127.0.0.1:8000',
		// The specs find the UI by its English words, whatever the machine's language.
		locale: 'en-US',
		trace: 'retain-on-failure'
	},
	// Each spec in Chromium and in Firefox, on a desktop (CI: one job each); `layout.spec.ts` sets
	// the widths of a phone itself. Not WebKit: Playwright's build of it for Linux stops the page
	// once the sign-in leads into the app, as a desktop (`isMobile: false`), which Safari on a Mac
	// does not (Tobi, 04.12.2026); Safari stays a check by hand
	// (.knowledge/open/pwa-device-check.md).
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
				// Without the service worker: in CI, Firefox now and then fails a script of the
				// app the worker took up ("A ServiceWorker intercepted the request and
				// encountered an unexpected error"), in changing specs, never locally (Tobi,
				// 04.12.2026). Chromium runs the specs with the worker.
				serviceWorkers: 'block'
			}
		}
	]
});
