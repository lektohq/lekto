import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { createRawSnippet } from 'svelte';
import { expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { Pager } from '#lib/paging.svelte.ts';
import { refusal } from '#lib/testing/api.ts';
import LogCard from './LogCard.svelte';

it('says that another page did not load, and asks for that page again', async () => {
	const api = { down: false };
	const pager = new Pager<{ id: string }>(async (offset) => {
		if (api.down) throw refusal(500, { detail: 'boom' });
		return { items: [{ id: `Eintrag ${offset + 1}` }], total: 40 };
	}, 20);
	await pager.reload();
	const user = userEvent.setup();
	render(LogCard<{ id: string }>, {
		id: 'log',
		title: 'Protokoll',
		pager,
		filtered: false,
		none: '',
		noneChosen: '',
		table: 'mails',
		tableClass: '',
		head: createRawSnippet(() => ({ render: () => '<th>Eintrag</th>' })),
		row: createRawSnippet<[{ id: string }]>((item) => ({
			render: () => `<tr><td>${item().id}</td></tr>`
		}))
	});
	expect(screen.getByRole('cell', { name: 'Eintrag 1' })).toBeTruthy();
	api.down = true;
	await user.click(screen.getByRole('button', { name: m.pagination_page({ page: '2' }) }));
	// Above the entries of the page before.
	const alert = await screen.findByRole('alert');
	expect(alert.textContent).toContain('boom');
	expect(alert.compareDocumentPosition(screen.getByRole('cell', { name: 'Eintrag 1' }))).toBe(
		Node.DOCUMENT_POSITION_FOLLOWING
	);
	api.down = false;
	await user.click(within(alert).getByRole('button', { name: m.retry() }));
	expect(await screen.findByRole('cell', { name: 'Eintrag 21' })).toBeTruthy();
	expect(pager.page).toBe(2);
	expect(screen.queryByRole('alert')).toBeNull();
});
