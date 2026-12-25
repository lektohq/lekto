import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, problem } from '#lib/testing/api.ts';
import { documentOf, OWNER, trashOf } from '#lib/testing/documents.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { signIn } from '#lib/testing/session.ts';
import type { Trash } from '#lib/trash.ts';
import TrashBanner from './TrashBanner.svelte';

const banner = (changes: Partial<Trash> = {}, access: 'read' | 'edit' = 'edit') => {
	const trash = trashOf(changes);
	return {
		document: documentOf({ title: 'Mietvertrag', access, trash }),
		trash,
		users: [],
		onrestored: vi.fn(),
		onpurged: vi.fn()
	};
};

const RESTORE = 'POST /api/v1/documents/doc-1/restore';

beforeEach(() => signIn('user', { id: OWNER }));
afterEach(() => session.clear());

describe('a document in the trash', () => {
	it('is restored by its editors', async () => {
		const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
		vi.stubGlobal('fetch', fakeApi({ [RESTORE]: () => documentOf() }));
		const given = banner();
		render(TrashBanner, given);
		await userEvent.click(screen.getByRole('button', { name: m.trash_restore() }));
		await waitFor(() => expect(given.onrestored).toHaveBeenCalledOnce());
		expect(success).toHaveBeenCalledExactlyOnceWith(
			m.trash_restored_one({ title: quoted('Mietvertrag') })
		);
	});

	it('stays there with the reason when that failed', async () => {
		const failure = vi.spyOn(toast, 'error').mockImplementation(() => '');
		vi.stubGlobal(
			'fetch',
			fakeApi({ [RESTORE]: () => problem(409, { detail: 'Its space is gone.' }) })
		);
		const given = banner();
		render(TrashBanner, given);
		const restore = screen.getByRole('button', { name: m.trash_restore() });
		await userEvent.click(restore);
		await waitFor(() => expect(failure).toHaveBeenCalledExactlyOnceWith('Its space is gone.'));
		await waitFor(() => expect(isOff(restore)).toBe(false));
		expect(given.onrestored).not.toHaveBeenCalled();
	});

	it('offers a reader nothing', () => {
		render(TrashBanner, banner({}, 'read'));
		expect(screen.getByRole('status')).toBeTruthy();
		expect(screen.queryByRole('button')).toBeNull();
	});

	it('says what happens to it with the documents it became', () => {
		const said = (changes: Partial<Trash>) => {
			const view = render(TrashBanner, banner(changes));
			const texts = [m.trash_banner_split(), m.trash_banner_merged_unseen()].filter((text) =>
				screen.getByRole('status').textContent?.includes(text)
			);
			view.unmount();
			return texts;
		};
		expect(said({ reason: 'split' })).toEqual([m.trash_banner_split()]);
		expect(said({ reason: 'merged' })).toEqual([m.trash_banner_merged_unseen()]);
		expect(said({ reason: 'deleted' })).toEqual([]);
	});
});
