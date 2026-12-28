import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, held, inTurn, noContent, problem, sentTo, type Route } from '#lib/testing/api.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { left } from '#lib/testing/layers.ts';
import { spaceOf, userOf } from '#lib/testing/master-data.ts';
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
	await waitFor(() => expect(targets()).toHaveLength(2));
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

	it('does with each space what was chosen for it: moves, gives an editor or deletes', async () => {
		const club: BlockingSpace = { ...shared, choices: ['remove', 'move_to', 'editor'] };
		const empty: BlockingSpace = {
			...shared,
			space_id: 'attic',
			documents: 0,
			choices: ['remove']
		};
		const api = fakeApi({
			'GET /api/v1/users': () => [
				userOf({ id: 'jane', username: 'jane' }),
				userOf({ id: 'max', username: 'max' })
			],
			'GET /api/v1/spaces': () => spaces,
			[REMOVAL]: () => ({ blocking_spaces: [personal, club, empty] }),
			[DELETE]: () => noContent()
		});
		vi.stubGlobal('fetch', api);
		const user = userEvent.setup();
		render(UserDeleteDialog, { open: true, userId: 'john', username: 'john', ondeleted: vi.fn() });
		const dialog = await screen.findByRole('alertdialog');
		const confirm = within(dialog).getByRole('button', {
			name: m.user_delete_named({ name: 'john' })
		});
		const groups = () => within(dialog).getAllByRole('group');
		await waitFor(() => expect(groups()).toHaveLength(3));
		const [mine, theirs, attic] = groups();
		// Nothing to choose where an empty space can only go along.
		expect(within(attic).getByText(m.user_delete_remove())).toBeTruthy();
		await choose(user, within(mine).getByLabelText(m.user_delete_choose_space()), 'home');
		const how = () => within(theirs).getByRole('combobox', { name: /Verein/ });
		await choose(user, how(), m.user_delete_move());
		await choose(user, within(theirs).getByLabelText(m.user_delete_choose_space()), 'archive');
		expect(isOff(confirm)).toBe(false);

		// Another way to settle it asks anew for whom or where.
		await choose(user, how(), m.user_delete_editor());
		const editor = within(theirs).getByLabelText(m.user_delete_choose_user());
		expect(selectedValue(editor)).toBe('');
		expect(isOff(confirm)).toBe(true);
		await choose(user, editor, 'max');
		await user.click(confirm);
		expect(await sentTo(api, DELETE)).toEqual({
			spaces: [
				{ space_id: 'johns', remove: false, move_to: 'home' },
				{ space_id: 'club', remove: false, editor: 'max' },
				{ space_id: 'attic', remove: true }
			]
		});
	});

	it('closes by nothing while the user is deleted', async () => {
		const deletion = held();
		const removal = () => ({ blocking_spaces: [personal, shared] });
		const { user, dialog, confirm } = await decided(removal, deletion.route);
		await user.click(confirm);
		await waitFor(() => expect(deletion.asked).toBe(1));
		await user.keyboard('{Escape}');
		await tick();
		expect(dialog.dataset.state).toBe('open');
		deletion.answer(noContent());
		await left(dialog);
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
		await waitFor(() => expect(selectedValue(targets()[1])).toBe(''));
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
