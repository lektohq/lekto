// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, held, masterData, problem, ruleDates, type Routes } from '#lib/testing/api.ts';
import { leave } from '#lib/testing/leaving.ts';
import { spaceOf, userOf } from '#lib/testing/master-data.ts';
import { testPage } from '#lib/testing/page-state.svelte.ts';
import { ruleOf } from '#lib/testing/rules.ts';
import { choose } from '#lib/testing/select.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import Page from './+page.svelte';
import { previewRoutes } from '#lib/testing/templates.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

/** The API of the page, `routes` besides. */
function serve(routes: Routes = {}) {
	const api = fakeApi({
		...masterData({
			spaces: [
				spaceOf({ id: 'own', name: 'Mein Bereich', personal_of: 'u1' }),
				spaceOf({ id: 'home', name: 'Haushalt' }),
				spaceOf({ id: 'read', name: 'Lesen', role: 'read' })
			],
			users: [userOf({ id: 'u1', username: 'john' })]
		}),
		...ruleDates(),
		'POST /api/v1/rules/dates/sample': () => null,
		...previewRoutes(),
		...routes
	});
	vi.stubGlobal('fetch', api);
	return api;
}

beforeEach(() => {
	signIn('user', { id: 'u1', username: 'john' });
	serve();
});

afterEach(() => {
	session.clear();
	testPage.url = new URL('http://lekto/ui/inbox');
	vi.clearAllMocks();
});

describe('a new rule', () => {
	it('starts empty, without the note of a filled-in one', async () => {
		testPage.url = new URL('http://lekto/ui/rules/new');
		render(Page);
		expect(await screen.findByLabelText(m.field_name())).toHaveProperty('value', '');
		expect(screen.queryByText(m.rule_prefilled_resubmission())).toBeNull();
	});

	it('is filled in for the resubmission, in the document’s space, with nothing saved', async () => {
		testPage.url = new URL('http://lekto/ui/rules/new?for=resubmission&space=home');
		render(Page);
		expect(await screen.findByLabelText(m.field_name())).toHaveProperty(
			'value',
			m.rule_field_resubmission()
		);
		expect(screen.getByText(m.rule_prefilled_resubmission())).toBeTruthy();
		expect(screen.getByLabelText(m.rule_scope()).textContent).toContain('Haushalt');
	});

	it.each([['read'], ['nowhere'], ['constructor'], ['__proto__']])(
		'starts in the personal space when the document’s space is %s, where no rule is made',
		async (wanted) => {
			testPage.url = new URL(`http://lekto/ui/rules/new?for=resubmission&space=${wanted}`);
			render(Page);
			await screen.findByLabelText(m.field_name());
			await vi.waitFor(() =>
				expect(screen.getByLabelText(m.rule_scope()).textContent).toContain(m.space_personal())
			);
		}
	);

	it('asks nothing on leaving what was only filled in', async () => {
		testPage.url = new URL('http://lekto/ui/rules/new?for=resubmission&space=home');
		render(Page);
		await vi.waitFor(() =>
			expect(screen.getByLabelText(m.rule_scope()).textContent).toContain('Haushalt')
		);
		expect(leave(new URL('http://lekto/ui/rules'), { from: { url: testPage.url } })).toBe(false);
	});

	describe('saved', () => {
		/** The page of a rule filled in, sent, its answer still out. */
		async function sending() {
			const late = held();
			const api = serve({ 'POST /api/v1/rules': late.route });
			testPage.url = new URL('http://lekto/ui/rules/new?for=resubmission&space=home');
			const view = render(Page);
			// Its condition is still to be said.
			await choose(userEvent, await screen.findByLabelText(m.rule_condition_operator()), 'present');
			await userEvent.click(screen.getByRole('button', { name: m.rule_save() }));
			await waitFor(() => expect(late.asked).toBe(1));
			return { api, view, late };
		}

		it('goes on to its dry run without a question', async () => {
			const { late } = await sending();
			let asked: boolean | undefined;
			vi.mocked(goto).mockImplementationOnce(async (to) => {
				asked = leave(new URL(String(to), testPage.url), { type: 'goto' });
			});
			late.answer(ruleOf({ id: 'r9' }));
			await waitFor(() =>
				expect(goto).toHaveBeenCalledExactlyOnceWith('/ui/rules/r9/apply?saved=1')
			);
			expect(asked).toBe(false);
		});

		it.each([
			['saved', () => ruleOf({ id: 'r9' }), 'success', () => m.rule_saved()],
			['refused', () => problem(409, { detail: 'taken' }), 'error', () => 'taken']
		] as [string, () => unknown, 'success' | 'error', () => string][])(
			'takes nobody back who left, and says that it was %s',
			async (_, answer, kind, text) => {
				const said = vi.spyOn(toast, kind).mockImplementation(() => '');
				const { api, view, late } = await sending();
				view.unmount();
				late.answer(answer());
				await settled(api);
				expect(goto).not.toHaveBeenCalled();
				expect(said).toHaveBeenCalledExactlyOnceWith(text());
			}
		);
	});
});
