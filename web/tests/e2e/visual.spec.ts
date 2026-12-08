// The building blocks as they look: each section of the living style guide (`/dev/components`,
// web/DESIGN.md "Enforcement") as an image, light and dark, on a desktop and a phone, compared
// with the reference images beside this file. A change that shows fails until its images are
// renewed (README.md, "Visual spec"). Runs with `LEKTO_E2E_VISUAL=1` against a UI built with
// `VITE_LEKTO_STYLEGUIDE=1`, in Chromium; CI only.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-visual.md`.
import { expect, test } from '@playwright/test';

const ADMIN = process.env.LEKTO_ADMIN_USERNAME ?? 'admin';
const ADMIN_PASSWORD = process.env.LEKTO_ADMIN_PASSWORD ?? '';

const SIZES = [
	{ name: 'desktop', width: 1440, height: 900, phone: false },
	{ name: 'phone', width: 390, height: 844, phone: true }
] as const;
const THEMES = ['light', 'dark'] as const;

test.skip(process.env.LEKTO_E2E_VISUAL !== '1', 'the reference images come from CI');
test.skip(({ browserName }) => browserName !== 'chromium', 'Chromium only');

for (const size of SIZES) {
	for (const theme of THEMES) {
		test(`the building blocks look as before, ${theme}, ${size.name}`, async ({ browser }) => {
			const context = await browser.newContext({
				viewport: { width: size.width, height: size.height },
				hasTouch: size.phone,
				colorScheme: theme,
				timezoneId: 'Europe/Berlin',
				reducedMotion: 'reduce',
				// For the stylesheet that leaves out what stands fixed (`visual.css`).
				bypassCSP: true
			});
			const page = await context.newPage();
			await page.clock.setFixedTime(new Date('2026-10-15T10:00:00+02:00'));
			const login = await context.request.post('/api/v1/auth/login', {
				data: { username: ADMIN, password: ADMIN_PASSWORD }
			});
			expect(login.status(), await login.text()).toBe(200);

			await page.goto('/ui/dev/components');
			await page.waitForLoadState('networkidle');
			// Every image loaded and drawn before the first section is taken, not when it scrolls
			// into view.
			await page.evaluate(async () => {
				const images = [...document.images];
				for (const image of images) image.loading = 'eager';
				await Promise.all(images.map((image) => image.decode().catch(() => {})));
			});
			// The sections of the page, not those inside another.
			const ids = await page
				.locator('section[aria-labelledby^="dev-"]')
				.evaluateAll((sections) =>
					sections
						.filter((section) => !section.parentElement?.closest('section'))
						.map((section) => section.getAttribute('aria-labelledby')!)
				);
			expect(ids.length).toBeGreaterThan(10);
			for (const id of ids) {
				const section = page.locator(`section[aria-labelledby="${id}"]`);
				await section.scrollIntoViewIfNeeded();
				// No pointer over the section: nothing shows its hover or its tooltip.
				await page.mouse.move(0, 0);
				await expect.soft(section).toHaveScreenshot(`${id}-${theme}-${size.name}.png`, {
					animations: 'disabled',
					caret: 'hide',
					maxDiffPixelRatio: 0.001,
					stylePath: 'tests/e2e/visual.css',
					// A section that differs fails in two seconds, so that all of them fit the test.
					timeout: 2_000
				});
			}
			await context.close();
		});
	}
}
