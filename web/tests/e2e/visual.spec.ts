// The building blocks as they look: each section of the living style guide (`/dev/components`,
// web/DESIGN.md "Enforcement") as an image, light and dark, on a desktop and a phone, compared
// with the reference images beside this file. A change that shows fails until its images are
// renewed. The references come from CI only (Chromium on Linux x64, job `e2e` with
// `LEKTO_E2E_VISUAL=1` and a UI built with `VITE_LEKTO_STYLEGUIDE=1`); elsewhere the spec skips,
// as another machine draws text a pixel apart. How to renew them: README.md, "Visual spec".
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { expect, test } from '@playwright/test';

const ADMIN = process.env.LEKTO_ADMIN_USERNAME ?? 'admin';
const ADMIN_PASSWORD = process.env.LEKTO_ADMIN_PASSWORD ?? '';

const SIZES = [
	{ name: 'desktop', width: 1440, height: 900, phone: false },
	{ name: 'phone', width: 390, height: 844, phone: true }
] as const;
const THEMES = ['light', 'dark'] as const;

// What stands fixed over the page, apart from the section: the header, "Back to top", a toast.
const STILL = `header, button[aria-label^="Back to top"], [data-sonner-toaster] {
	visibility: hidden !important;
}`;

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
				// The stylesheet that hides what stands fixed (`STILL`) is one the CSP would block; it is
				// added to the page, as `toHaveScreenshot` leaves its option `style` out.
				bypassCSP: true
			});
			const page = await context.newPage();
			// One day for every run: the samples say "today" and "90 days ago".
			await page.clock.setFixedTime(new Date('2026-10-15T10:00:00+02:00'));
			const login = await context.request.post('/api/v1/auth/login', {
				data: { username: ADMIN, password: ADMIN_PASSWORD }
			});
			expect(login.status(), await login.text()).toBe(200);

			await page.goto('/ui/dev/components');
			await page.waitForLoadState('networkidle');
			await page.addStyleTag({ content: STILL });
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
					maxDiffPixelRatio: 0.001
				});
			}
			await context.close();
		});
	}
}
