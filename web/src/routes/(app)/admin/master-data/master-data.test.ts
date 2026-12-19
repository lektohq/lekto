import { render, screen, within } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, masterData } from '#lib/testing/api.ts';
import { proposalOf } from '#lib/testing/master-data.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import Page from './+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

function serve() {
	vi.stubGlobal(
		'fetch',
		fakeApi({
			...masterData(),
			'GET /api/v1/proposals': () => [proposalOf(), proposalOf({ id: 'p2', name: 'Beispiel' })]
		})
	);
}

afterEach(() => session.clear());

describe('the master data page', () => {
	it('has the tab of the proposals, with how many are open, for who may create a kind', async () => {
		goTo('/ui/admin/master-data?tab=proposals');
		signIn('user', { roles: ['manage:contacts_create'] });
		serve();
		render(Page);
		const tabs = screen.getByRole('navigation', { name: m.nav_master_data() });
		const tab = within(tabs).getByRole('link', { name: new RegExp(m.master_proposals()) });
		expect(tab.getAttribute('aria-current')).toBe('page');
		expect(await within(tab).findByText('2')).toBeTruthy();
		expect(screen.getByRole('searchbox').getAttribute('placeholder')).toBe(
			m.master_search_proposals()
		);
		// Proposals are created from their row: no button to add one in the head.
		expect(screen.queryByRole('button', { name: m.master_add_contact() })).toBeNull();
		expect(await screen.findByText('Beispiel')).toBeTruthy();
	});

	it('leaves it out for who may create only fields', () => {
		goTo('/ui/admin/master-data?tab=proposals');
		signIn('user', { roles: ['manage:fields_create'] });
		serve();
		render(Page);
		const tabs = screen.getByRole('navigation', { name: m.nav_master_data() });
		expect(within(tabs).queryByRole('link', { name: new RegExp(m.master_proposals()) })).toBeNull();
	});
});
