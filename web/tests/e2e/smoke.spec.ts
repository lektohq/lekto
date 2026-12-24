// Smoke test of the built UI against a real API: sign in with password and TOTP, navigate,
// reload, sign out, and the return to the page after signing in again.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { expect, type Page } from '@playwright/test';
import { Api, test } from './fixtures.ts';
import { code, step } from './totp.ts';

const USERNAME = `e2e-${Date.now()}`;
const PASSWORD = 'correct horse battery staple';

let secret = '';
let usedStep = 0;
let userId = '';

test.beforeAll(async ({ admin, playwright, baseURL }) => {
	userId = (
		await admin.call('post', '/users', { username: USERNAME, role: 'user', password: PASSWORD })
	).id;
	const request = await playwright.request.newContext({ baseURL });
	const user = await Api.signIn(request, USERNAME, PASSWORD);
	secret = (await user.call('post', '/auth/totp', { password: PASSWORD })).secret;
	usedStep = step();
	await user.call('post', '/auth/totp/confirm', { code: await code(secret, usedStep) });
	await request.dispose();
});

// The user goes again, with an empty personal space.
test.afterAll(async ({ admin }) => {
	if (!userId) return;
	const removal = (await admin.call('get', `/users/${userId}/removal`)) as {
		blocking_spaces: { space_id: string }[];
	};
	await admin.call('delete', `/users/${userId}`, {
		spaces: removal.blocking_spaces.map(({ space_id }) => ({ space_id, remove: true }))
	});
});

/**
 * A code the server has not seen yet. It takes each step once, at most one ahead of its clock;
 * when that step is used up, this waits for the next one.
 */
async function freshCode(): Promise<string> {
	while (usedStep >= step() + 1) await new Promise((resolve) => setTimeout(resolve, 1000));
	usedStep = Math.max(step(), usedStep + 1);
	return code(secret, usedStep);
}

/** Signs in on the page of the sign-in, as a person does: the password, then a code. */
async function signInWithCode(page: Page) {
	await page.getByLabel('Username').fill(USERNAME);
	await page.getByLabel('Password').fill(PASSWORD);
	await page.getByRole('button', { name: 'Sign in' }).click();
	await page.getByLabel('Six-digit code').fill(await freshCode());
	await page.getByRole('button', { name: 'Sign in' }).click();
}

test('sign in with TOTP, navigate, reload, sign out', async ({ page }) => {
	await page.goto('/ui/documents');
	await expect(page).toHaveURL(/\/ui\/login\?next=%2Fui%2Fdocuments$/);

	await signInWithCode(page);

	await expect(page).toHaveURL(/\/ui\/documents$/);
	const nav = page.getByRole('navigation', { name: 'Main navigation' });
	await expect(nav.getByRole('link', { name: 'Documents' })).toHaveAttribute(
		'aria-current',
		'page'
	);
	await expect(nav.getByRole('link', { name: 'Users' })).toHaveCount(0);

	await nav.getByRole('link', { name: 'Inbox' }).click();
	await expect(page).toHaveURL(/\/ui\/inbox$/);

	await page.reload();
	await expect(page).toHaveURL(/\/ui\/inbox$/);
	await expect(page.getByRole('heading', { name: 'Inbox' })).toBeVisible();

	await page.getByRole('button', { name: `Account ${USERNAME}` }).click();
	await page.getByRole('menuitem', { name: 'Sign out' }).click();
	await expect(page).toHaveURL(/\/ui\/login$/);

	// Signed out: a page leads to the sign-in and back to it afterwards.
	await page.goto('/ui/rules');
	await expect(page).toHaveURL(/\/ui\/login\?next=%2Fui%2Frules$/);
});

test('an ended session leads to the sign-in with the way back', async ({ page, context }) => {
	await page.goto('/ui/login?next=%2Fui%2Fwebhooks');
	await signInWithCode(page);
	await expect(page).toHaveURL(/\/ui\/webhooks$/);
	// The page itself, not a page "not found" at that address.
	await expect(page.getByRole('heading', { level: 1, name: 'Webhooks' })).toBeVisible();

	// The session ends behind the app's back (another tab, expiry): the next start of the app
	// finds no session and returns to this page after signing in.
	await context.clearCookies();
	await page.reload();
	await expect(page).toHaveURL(/\/ui\/login\?next=%2Fui%2Fwebhooks$/);
});
