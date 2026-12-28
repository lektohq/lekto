// The page of a saved version of a rule.
import { render, screen } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, held, masterData, problem, type Routes } from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { ruleVersionOf } from '#lib/testing/rules.ts';
import { signIn } from '#lib/testing/session.ts';
import Page from './+page.svelte';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const VERSION = 'GET /api/v1/rules/r1/versions/2';

function show(routes: Routes) {
	vi.stubGlobal('fetch', fakeApi({ ...masterData(), ...routes }));
	render(Page);
}
/** What the tab names besides the app, and the heading of the page. */
const tab = () => document.title.replace(` · ${m.app_name()}`, '');
const heading = () => screen.getByRole('heading', { level: 1 }).textContent.trim();

beforeEach(() => {
	goTo('/ui/rules/r1/versions/2', { id: 'r1', number: '2' });
	signIn('admin');
});
afterEach(() => session.clear());

describe('the page of a version of a rule', () => {
	it('names in the tab what its heading names: the version, then its rule too', async () => {
		const late = held();
		show({ [VERSION]: late.route });
		expect(heading()).toBe(m.rule_version_n({ number: 2 }));
		expect(tab()).toBe(heading());
		late.answer(ruleVersionOf({ name: 'Strom', version: 2 }));
		const title = m.rule_version_title({ name: 'Strom', number: 2 });
		await screen.findByRole('heading', { level: 1, name: title });
		expect(tab()).toBe(title);
	});

	it('says that there is no such version', async () => {
		show({ [VERSION]: () => problem(404) });
		expect(await screen.findByText(m.rule_version_not_found())).toBeTruthy();
		expect(tab()).toBe(m.rule_version_n({ number: 2 }));
	});
});
