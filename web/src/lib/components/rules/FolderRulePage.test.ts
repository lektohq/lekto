// The editor of a folder rule as a page: it loads, checks and saves the way of every rule.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import { calls, fakeApi, problem } from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { folderOf } from '#lib/testing/system.ts';
import FolderRulePage from './FolderRulePage.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const RULE = {
	id: 'r1',
	folder_id: 'f1',
	name: 'Post',
	priority: 1,
	conditions: { all: [{ field: 'subfolder', op: 'matches', value: '**/post' }] },
	user_id: 'u1',
	space_id: null,
	enabled: true,
	disabled_reason: null,
	created_at: '2026-11-04T10:00:00Z',
	updated_at: '2026-11-04T10:00:00Z'
};

function serve(patch: () => unknown) {
	const api = fakeApi({
		'GET /api/v1/folder-rules/r1': () => RULE,
		'GET /api/v1/intake-folders': () => [folderOf()],
		'GET /api/v1/users': () => [
			{ id: 'u1', username: 'erika', display_name: 'Erika Mustermann', active: true }
		],
		'GET /api/v1/spaces': () => [],
		'PATCH /api/v1/folder-rules/r1': patch
	});
	vi.stubGlobal('fetch', api);
	return api;
}

afterEach(() => {
	vi.clearAllMocks();
});

describe('the editor of a folder rule, as a page', () => {
	it('shows what the API refuses at the condition it names', async () => {
		goTo('/ui/rules/folder/r1/edit', { id: 'r1' });
		serve(() => problem(422, { detail: 'conditions.all[0]: not a valid pattern' }));
		render(FolderRulePage, { id: 'r1' });
		await userEvent.click(await screen.findByRole('button', { name: m.rule_save() }));

		await waitFor(() => expect(screen.getByText('not a valid pattern')).toBeTruthy());
		expect(screen.getByText(m.rule_form_invalid())).toBeTruthy();
		expect(screen.queryByText(/conditions\.all/)).toBeNull();
		expect(goto).not.toHaveBeenCalled();
	});

	it('saves switched off and goes on to the dry run', async () => {
		goTo('/ui/rules/folder/r1/edit', { id: 'r1' });
		const api = serve(() => RULE);
		render(FolderRulePage, { id: 'r1' });
		expect(await screen.findByDisplayValue('**/post')).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.rule_save() }));
		await waitFor(() => expect(goto).toHaveBeenCalledWith('/ui/rules/folder/r1/apply?saved=1'));
		const sent = api.mock.calls.find(([request]) => request.method === 'PATCH')![0];
		expect((await sent.json()).enabled).toBe(false);
		expect(calls(api)).toContain('PATCH /api/v1/folder-rules/r1');
	});
});
