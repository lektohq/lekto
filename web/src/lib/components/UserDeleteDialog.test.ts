import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, inTurn, problem, sentTo, type Route } from '#lib/testing/api.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { spaceOf } from '#lib/testing/master-data.ts';
import { choose, optionsOf, selectedValue } from '#lib/testing/select.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import type { BlockingSpace } from '#lib/user-removal.ts';
import UserDeleteDialog from './UserDeleteDialog.svelte';

const REMOVAL = 'GET /api/v1/users/john/removal';
const DELETE = 'DELETE /api/v1/users/john';
const personal: BlockingSpace = {
	space_id: 'johns',
	name: 'john',
	personal: true,
	documents: 4,
	choices: ['move_to']
};
const shared: BlockingSpace = {
	space_id: 'club',
	name: 'Verein',
	personal: false,
	documents: 2,
	choices: ['move_to', 'editor']
};
const spaces = [
	spaceOf({ id: 'home', name: 'Haushalt' }),
	spaceOf({ id: 'archive', name: 'Archiv' })
];

/** The dialog for john, who leaves the two spaces behind, his documents to go to "Haushalt" and
 * the shared space moved to "Archiv". `there`: the spaces the API lists. */
async function decided(removal: Route, remove: Route, there: () => object[] = () => spaces) {
	const api = fakeApi({
		'GET /api/v1/users': () => [],
		'GET /api/v1/spaces': there,
		[REMOVAL]: removal,
		[DELETE]: remove
	});
	vi.stubGlobal('fetch', api);
	const user = userEvent.setup();
	render(UserDeleteDialog, { open: true, userId: 'john', username: 'john', ondeleted: vi.fn() });
	const dialog = await screen.findByRole('alertdialog');
	const targets = () => within(dialog).queryAllByLabelText(m.user_delete_choose_space());
	await vi.waitFor(() => expect(targets()).toHaveLength(2));
	await choose(user, targets()[0], 'home');
	await choose(user, targets()[1], 'archive');
	const confirm = within(dialog).getByRole('button', {
		name: m.user_delete_named({ name: 'john' })
	});
	return { api, user, dialog, targets, confirm };
}

describe('deleting a user whose spaces are decided', () => {
	beforeEach(() => signIn('admin', { id: 'erika', username: 'erika' }));
	afterEach(() => session.clear());

	it('offers every space as a place for the documents, whatever the reach of the lists', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/users': () => [{ id: 'jane', username: 'jane', active: true }],
				// Without `all_users` an admin gets the spaces they are a member of, as everyone does.
				'GET /api/v1/spaces': (_, url) =>
					url.searchParams.get('all_users') === 'true'
						? [...spaces, spaceOf({ id: 'janes', name: 'jane', personal_of: 'jane' })]
						: [spaces[0]],
				[REMOVAL]: () => ({ blocking_spaces: [personal] })
			})
		);
		render(UserDeleteDialog, { open: true, userId: 'john', username: 'john', ondeleted: vi.fn() });
		const target = await screen.findByLabelText(m.user_delete_choose_space());
		expect((await optionsOf(target)).map((choice) => choice.label)).toEqual([
			m.user_delete_choose_space(),
			'Archiv',
			'Haushalt',
			'jane'
		]);
	});

	it('keeps every decision when the server cannot delete right now, and sends them again', async () => {
		const both = () => ({ blocking_spaces: [personal, shared] });
		const removal = vi.fn(both);
		const { api, user, targets, confirm } = await decided(removal, () => problem(500));
		await user.click(confirm);
		await settled();
		expect(targets().map(selectedValue)).toEqual(['home', 'archive']);
		expect(removal).toHaveBeenCalledOnce();
		await user.click(confirm);
		expect(await sentTo(api, DELETE)).toEqual({
			spaces: [
				{ space_id: 'johns', remove: false, move_to: 'home' },
				{ space_id: 'club', remove: false, move_to: 'archive' }
			]
		});
	});

	it('reads the spaces anew when it is refused, and keeps the decisions that still hold', async () => {
		let there = spaces;
		const { user, dialog, targets, confirm } = await decided(
			inTurn(
				() => ({ blocking_spaces: [personal, shared] }),
				() => ({ blocking_spaces: [personal, { ...shared, space_id: 'choir', name: 'Chor' }] })
			),
			() => {
				there = [spaces[0]];
				return problem(409);
			},
			() => there
		);
		await user.click(confirm);
		await within(dialog).findByText(/Chor/);
		// The space decided on stays decided; the new one is still to be.
		expect(targets().map(selectedValue)).toEqual(['home', '']);
		expect(within(dialog).queryByText(/Verein/)).toBeNull();
		expect(isOff(confirm)).toBe(true);
	});

	it('asks again for a place that is gone', async () => {
		let there = spaces;
		const { user, targets, confirm } = await decided(
			() => ({ blocking_spaces: [personal, shared] }),
			() => {
				there = [spaces[0]];
				return problem(404);
			},
			() => there
		);
		await user.click(confirm);
		await vi.waitFor(() => expect(selectedValue(targets()[1])).toBe(''));
		expect(selectedValue(targets()[0])).toBe('home');
		const labels = (await optionsOf(targets()[1])).map((choice) => choice.label);
		expect(labels).toEqual([m.user_delete_choose_space(), 'Haushalt']);
	});

	it('stays with its decisions under the problem when the spaces cannot be read anew', async () => {
		const { user, dialog, targets, confirm } = await decided(
			inTurn(
				() => ({ blocking_spaces: [personal, shared] }),
				() => problem(500, { detail: 'boom' })
			),
			() => problem(409)
		);
		await user.click(confirm);
		expect((await within(dialog).findByRole('alert')).textContent).toContain('boom');
		expect(targets().map(selectedValue)).toEqual(['home', 'archive']);
	});
});
