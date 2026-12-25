// Why it is built so: `.knowledge/architecture/lekto-reasons-web-build.md`.
import { paraglideVitePlugin } from '@inlang/paraglide-js';
import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import tailwindcss from '@tailwindcss/vite';
import { svelteTesting } from '@testing-library/svelte/vite';
import { defineConfig } from 'vitest/config';
import { BASE } from './src/lib/base.ts';
import { codeSplitting } from './vite-chunks.js';
import { fontLicences } from './vite-fonts.js';
import { pdfjsAssets } from './vite-pdfjs.js';
import { swaggerAssets } from './vite-swagger.js';

export default defineConfig({
	plugins: [
		tailwindcss(),
		pdfjsAssets(),
		swaggerAssets(),
		fontLicences(),
		paraglideVitePlugin({
			project: './project.inlang',
			outdir: './src/lib/paraglide',
			// The choice stored in this browser, else the browser's language, else English. The script
			// "paraglide" in package.json (for svelte-check) passes the same.
			strategy: ['localStorage', 'preferredLanguage', 'baseLocale'],
			emitGitIgnore: false
		}),
		sveltekit({
			// A single-page app: every page path falls back to index.html, served by the API.
			adapter: adapter({ fallback: 'index.html' }),
			paths: { base: BASE },
			// `lib/app-update.ts` registers the service worker, not during `pnpm dev`.
			serviceWorker: { register: false },
			csp: {
				mode: 'hash',
				directives: {
					'default-src': ['self'],
					'script-src': ['self'],
					// Style attributes, no inline <style> elements.
					'style-src': ['self'],
					'style-src-attr': ['unsafe-inline'],
					// PDF.js runs in a worker from this site.
					'worker-src': ['self'],
					'img-src': ['self'],
					'font-src': ['self'],
					'connect-src': ['self'],
					'object-src': ['none'],
					'base-uri': ['self'],
					'form-action': ['self']
				}
			}
		}),
		// Only under Vitest: browser builds of Svelte, cleanup after every test.
		svelteTesting()
	],
	// The icons the app imports in one chunk (`vite-chunks.js`); the client only, the server build
	// of SvelteKit keeps its own splitting.
	environments: {
		client: { build: { rolldownOptions: { output: { codeSplitting: codeSplitting() } } } }
	},
	server: {
		port: 5173,
		strictPort: true,
		// The API beside Vite in the devcontainer, on the same origin through the proxy.
		proxy: { '/api': 'http://localhost:8000' }
	},
	test: {
		environment: 'jsdom',
		include: ['src/**/*.test.ts', 'tests/**/*.test.ts'],
		setupFiles: ['./tests/setup.ts'],
		// One zone on every machine. A test that needs another one stubs it (`vi.stubEnv('TZ', …)`),
		// and gets this one back.
		env: { TZ: 'Europe/Berlin' },
		unstubEnvs: true,
		// What a test puts in the place of a global (`fetch`, `EventSource`) is gone before the next,
		// and so is each spy.
		unstubGlobals: true,
		restoreMocks: true,
		// The colour tests read the palette's tokens from it (`?raw`).
		css: { include: [/app\.css/] },
		// Room for several waits of `asyncUtilTimeout` (tests/setup.ts) in one test, and in a hook,
		// which may load a page with all it needs.
		testTimeout: 30_000,
		hookTimeout: 30_000
	}
});
