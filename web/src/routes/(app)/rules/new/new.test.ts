// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, masterData } from '#lib/testing/api.ts';
import { testPage } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import Page from './+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const space = (id: string, name: string, personal_of: string | null = null) => ({
	id,
	name,
	personal_of,
	description: null,
	role: 'edit',
	members: [],
	created_at: '2026-10-13T12:00:00Z',
	version: 1
});

beforeEach(() => {
	signIn('user', { id: 'u1', username: 'john' });
	vi.stubGlobal(
		'fetch',
		fakeApi({
			...masterData({
				spaces: [space('own', 'Mein Bereich', 'u1'), space('home', 'Haushalt')],
				users: [{ id: 'u1', username: 'john', active: true }]
			}),
			'GET /api/v1/rules/dates': () => ({ time: '06:00', time_zone: 'Europe/Berlin' }),
			'POST /api/v1/rules/dates/sample': () => null,
			'POST /api/v1/templates/preview': () => ({
				used: [],
				rendered: null,
				missing: null,
				error: null,
				values: null
			})
		})
	);
});

afterEach(() => {
	session.clear();
	testPage.url = new URL('http://lekto/ui/inbox');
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
});
