// The page of a document rule.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, held, masterData, noContent, problem, type Routes } from '#lib/testing/api.ts';
import { left } from '#lib/testing/layers.ts';
import { spaceOf } from '#lib/testing/master-data.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { ruleOf, ruleVersionOf } from '#lib/testing/rules.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import Page from './+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const rule = (id: string, name: string, changes: Parameters<typeof ruleOf>[0] = {}) =>
	ruleOf({ id, name, enabled: false, ...changes });

/** The API with the rules r1 (Strom) and r2 (Wasser), and `routes` besides. */
function serve(routes: Routes = {}) {
	const api = fakeApi({
		...masterData(),
		'GET /api/v1/rules/r1': () => rule('r1', 'Strom'),
		'GET /api/v1/rules/r1/versions': () => [],
		'GET /api/v1/rules/r2': () => rule('r2', 'Wasser'),
		'GET /api/v1/rules/r2/versions': () => [],
		...routes
	});
	vi.stubGlobal('fetch', api);
	return api;
}

const theSwitch = (name: string) =>
	screen.findByRole<HTMLButtonElement>('switch', { name: m.rule_switch_on({ name }) });

beforeEach(() => {
	goTo('/ui/rules/r1', { id: 'r1' });
	signIn('admin');
});
afterEach(() => {
	session.clear();
	vi.clearAllMocks();
});

/** Asks to delete the rule Strom and says yes. */
async function remove() {
	await userEvent.click(
		await screen.findByRole('button', { name: m.rule_delete({ name: 'Strom' }) })
	);
	await userEvent.click(await screen.findByRole('button', { name: m.delete_title() }));
}

describe('the page of a rule', () => {
	it('leads to the list once the rule is deleted', async () => {
		serve({ 'DELETE /api/v1/rules/r1': () => noContent() });
		render(Page);
		await remove();
		await waitFor(() => expect(goto).toHaveBeenCalledExactlyOnceWith('/ui/rules'));
	});

	it.each([
		{ role: 'edit', offered: true },
		{ role: 'read', offered: false }
	] as const)(
		'offers a test run to who may $role its space: $offered',
		async ({ role, offered }) => {
			signIn('user');
			serve({
				'GET /api/v1/spaces': () => [spaceOf({ id: 's1', role })],
				'GET /api/v1/rules/r1': () => rule('r1', 'Strom', { scope: 'space', space_id: 's1' })
			});
			render(Page);
			expect(await screen.findByRole('heading', { level: 1, name: 'Strom' })).toBeTruthy();
			await settled();
			const links = screen.queryAllByRole('link', { name: m.rule_dry_run() });
			expect(links).toHaveLength(offered ? 1 : 0);
		}
	);

	it('keeps the rule under the problem where reading it again fails, and drops one that is gone', async () => {
		let answer = () => problem(500, { detail: 'boom' });
		let first = true;
		serve({
			'GET /api/v1/rules/r1': () => (first ? rule('r1', 'Strom') : answer()),
			'GET /api/v1/rules/r1/versions': () => [ruleVersionOf()]
		});
		render(Page);
		await theSwitch('Strom');
		// A dialog of the master data saved: the rule is read again with its names.
		first = false;
		masterDataDialogs.saved();
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		expect(await theSwitch('Strom')).toBeTruthy();
		expect(screen.getByRole('heading', { name: m.rule_versions() })).toBeTruthy();

		answer = () => problem(404, { detail: 'no such rule' });
		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		await screen.findByText(m.rule_not_found());
		expect(document.body.textContent).not.toContain('Strom');
		expect(screen.queryByRole('switch')).toBeNull();
		expect(screen.queryByRole('heading', { name: m.rule_versions() })).toBeNull();
	});
});

describe('the page of a rule, once the address names another', () => {
	it('shows nothing of the one before while it loads', async () => {
		serve({ 'GET /api/v1/rules/r2': held().route });
		render(Page);
		await theSwitch('Strom');
		goTo('/ui/rules/r2', { id: 'r2' });
		await waitFor(() => expect(screen.queryByRole('switch')).toBeNull());
		expect(document.body.textContent).not.toContain('Strom');
	});

	it('keeps that one when the switch of the one before answers', async () => {
		const late = held();
		serve({ 'PATCH /api/v1/rules/r1': late.route });
		render(Page);
		await userEvent.click(await theSwitch('Strom'));
		await waitFor(() => expect(late.asked).toBe(1));

		goTo('/ui/rules/r2', { id: 'r2' });
		expect((await theSwitch('Wasser')).disabled).toBe(false);
		late.answer(rule('r1', 'Strom', { enabled: true }));
		await settled();
		expect(await theSwitch('Wasser')).toBeTruthy();
		expect(screen.getByRole('heading', { level: 1 }).textContent).toContain('Wasser');
	});

	it('asks no more about deleting the one before', async () => {
		serve();
		render(Page);
		await userEvent.click(
			await screen.findByRole('button', { name: m.rule_delete({ name: 'Strom' }) })
		);
		await screen.findByRole('alertdialog');
		goTo('/ui/rules/r2', { id: 'r2' });
		await left('alertdialog');
	});

	it('stays there once the one before is deleted, and says so', async () => {
		const said = vi.spyOn(toast, 'success').mockImplementation(() => '');
		const late = held();
		const api = serve({ 'DELETE /api/v1/rules/r1': late.route });
		render(Page);
		await remove();
		await waitFor(() => expect(late.asked).toBe(1));
		goTo('/ui/rules/r2', { id: 'r2' });
		late.answer(noContent());
		await settled(api);
		expect(goto).not.toHaveBeenCalled();
		expect(said).toHaveBeenCalledExactlyOnceWith(m.rule_deleted());
	});
});
