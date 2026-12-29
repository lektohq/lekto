import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { toast } from 'svelte-sonner';
import { goto } from '$app/navigation';
import type { components } from '#lib/api/schema.ts';
import { POLL } from '#lib/bulk.svelte.ts';
import { bulkDocuments } from '#lib/bulk.ts';
import { LIST_PAUSE_MS } from '#lib/coalesce.ts';
import { desktop } from '#lib/desktop.svelte.ts';
import { events } from '#lib/events.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { reasonText } from '#lib/reasons.ts';
import { scope } from '#lib/scope.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, held, inTurn, masterData, problem } from '#lib/testing/api.ts';
import { documentOf, operationOf, OWNER, trashOf } from '#lib/testing/documents.ts';
import { FakeEventSource, streamEvents } from '#lib/testing/events.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { left, takeFromMenu } from '#lib/testing/layers.ts';
import { userOf } from '#lib/testing/master-data.ts';
import { followsReach } from '#lib/testing/reach.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { signIn } from '#lib/testing/session.ts';
import { elapse, fakeTime, settled } from '#lib/testing/time.ts';
import { formatMoment, quoted } from '#lib/i18n.ts';
import BulkSkipped from '#lib/components/BulkSkipped.svelte';
import { usageLabel } from '#lib/components/UsageCount.svelte';
import { DOUBLE_MS } from '#lib/view-or-open.ts';
import Page from './+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

type Document = components['schemas']['DocumentDetails'];

const trashed = (id: string, title: string, more: Partial<Document> = {}): Document =>
	documentOf({
		id,
		title,
		trash: trashOf(),
		...more
	});

const USERS = [userOf({ id: OWNER, username: 'erika', display_name: 'Erika Mustermann' })];

function start(items: Document[], routes: Parameters<typeof fakeApi>[0] = {}) {
	const api = fakeApi({
		...masterData({ users: USERS }),
		'GET /api/v1/documents/trash': () => ({ items, next_cursor: null }),
		'GET /api/v1/documents/trash/count': () => ({ total: items.length }),
		...routes
	});
	vi.stubGlobal('fetch', api);
	render(Page);
	return api;
}

/** A screen that wide: a desktop has the table, a tablet and a phone the rows. */
const SCREENS = ['desktop', 'tablet', 'phone'] as const;
function onScreen(kind: (typeof SCREENS)[number]) {
	desktop.override(kind === 'desktop');
	phone.override(kind === 'phone');
}

beforeEach(() => onScreen('desktop'));

afterEach(() => {
	session.clear();
	desktop.override(null);
	phone.override(null);
});

describe('the trash', () => {
	it('lists what lies there: why, since when, until when, and how long it keeps a document', async () => {
		signIn('user', { id: OWNER });
		start([trashed('d1', 'Werbung')]);
		const table = await screen.findByRole('table', { name: m.trash_title() });
		const row = within(table).getByText('Werbung').closest('tr') as HTMLElement;
		await waitFor(() =>
			expect(row.textContent).toContain(m.trash_reason_deleted({ name: 'Erika Mustermann' }))
		);
		// The document with "no contact" below; why it lies there with the time below, in one
		// column: Dokument, Space, Gelöscht, Endgültig weg and the button.
		const cells = within(row).getAllByRole('cell');
		expect(cells).toHaveLength(5);
		expect(cells[0].textContent).toContain(m.doc_no_contact());
		expect(cells[2].textContent).toContain(m.trash_reason_deleted({ name: 'Erika Mustermann' }));
		expect(cells[2].textContent).toContain(formatMoment('2026-12-09T10:00:00Z', 'short'));
		expect(
			screen.getByText(
				m.trash_subline({ documents: usageLabel(1), kept: m.trash_kept_days({ count: '30' }) }),
				{ exact: false }
			)
		).toBeTruthy();
	});

	it('shows a document in the Beam from its title, a link to it for a double click', async () => {
		signIn('user', { id: OWNER });
		start([trashed('d1', 'Werbung'), trashed('d2', 'Strom')]);
		const table = await screen.findByRole('table', { name: m.trash_title() });
		// As in the lists: no eye, the title itself; Enter or a click shows it, a double click
		// or a long press follows the link.
		const link = within(table).getByRole('link', { name: 'Strom' });
		expect(link.getAttribute('href')).toBe('/ui/documents/d2');
		expect(link.getAttribute('aria-haspopup')).toBe('dialog');
		link.focus();
		await userEvent.keyboard('{Enter}');
		expect(goto).toHaveBeenLastCalledWith(
			expect.any(String),
			expect.objectContaining({
				shallow: true,
				state: expect.objectContaining({
					beam: expect.objectContaining({ ids: ['d1', 'd2'], index: 1 })
				})
			})
		);
	});

	it.each(SCREENS)(
		'takes a finger on the title and the lines below it, named by the title, described by the lines (%s)',
		async (kind) => {
			onScreen(kind);
			signIn('user', { id: OWNER });
			start([trashed('d1', 'Werbung')]);
			// As a row or a card of the documents: the link is the title with what stands below it,
			// not the line of the title alone; on a desktop as tall as a target there.
			const link = await screen.findByRole('link', { name: 'Werbung' });
			expect(link.textContent).toContain(m.doc_no_contact());
			// A screen reader hears the lines after the name.
			const described = document.getElementById(link.getAttribute('aria-describedby')!)!;
			expect(described.textContent).toContain(m.doc_no_contact());
			if (kind !== 'desktop') {
				const reason = m.trash_reason_deleted({ name: 'Erika Mustermann' });
				expect(link.textContent).toContain(reason);
				expect(described.textContent).toContain(reason);
			} else {
				expect(link.className).toContain('min-h-10');
			}
			// The restore button stands beside it, not inside.
			const restore = screen.getByRole('button', {
				name: m.trash_restore_named({ title: 'Werbung' })
			});
			expect(link.contains(restore)).toBe(false);
		}
	);

	it.each(SCREENS)(
		'chooses a document in the selection mode with a tap on its title or the lines below it (%s)',
		async (kind) => {
			onScreen(kind);
			signIn('user', { id: OWNER });
			start([trashed('d1', 'Werbung')]);
			const user = userEvent.setup();
			await user.click(await screen.findByRole('button', { name: m.bulk_mode() }));
			vi.mocked(goto).mockClear();
			// The wait for a double click passes at once.
			fakeTime();
			const tapper = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
			const box = screen.getByRole('checkbox', {
				name: m.bulk_select_document({ title: 'Werbung' })
			}) as HTMLInputElement;
			// Past the wait for a double click, so a click that would show it had done so.
			const tap = async (target: HTMLElement) => {
				await tapper.click(target);
				await elapse(DOUBLE_MS);
			};
			const beam = () =>
				vi
					.mocked(goto)
					.mock.calls.some(([, options]) =>
						Boolean((options as { state?: { beam?: unknown } } | undefined)?.state?.beam)
					);
			// The line below the title: in a row the reason, in the table "Kein Kontakt".
			await tap(
				kind === 'desktop'
					? screen.getByText(m.doc_no_contact())
					: screen.getByText(new RegExp(m.trash_reason_deleted({ name: 'Erika Mustermann' })))
			);
			expect({ beam: beam(), chosen: box.checked }).toEqual({ beam: false, chosen: true });
			expect(
				screen.getByRole('region', { name: m.selection_selected({ count: '1' }) })
			).toBeTruthy();
			// The title chooses it too: a second tap lets it go.
			await tap(screen.getByText('Werbung'));
			expect({ beam: beam(), chosen: box.checked }).toEqual({ beam: false, chosen: false });
			expect(goto).not.toHaveBeenCalled();
			// No link in the mode: the title and the lines below it are the label of the box.
			expect(screen.queryByRole('link', { name: 'Werbung' })).toBeNull();
			expect(box.closest('label')?.textContent).toContain('Werbung');
		}
	);

	it('chooses a document in the selection mode with a click anywhere in its row of the table, once', async () => {
		signIn('user', { id: OWNER });
		start([trashed('d1', 'Werbung')]);
		const user = userEvent.setup();
		await user.click(await screen.findByRole('button', { name: m.bulk_mode() }));
		vi.mocked(goto).mockClear();
		// The wait for a double click passes at once.
		fakeTime();
		const tapper = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		const box = screen.getByRole('checkbox', {
			name: m.bulk_select_document({ title: 'Werbung' })
		}) as HTMLInputElement;
		const row = box.closest('tr') as HTMLElement;
		expect(row.className).toContain('cursor-pointer');
		const count = () =>
			screen.getByRole('region', { name: /ausgewählt|selected/ }).getAttribute('aria-label');
		// Past the wait for a double click, so a click that would show it had done so.
		const click = async (target: HTMLElement) => {
			await tapper.click(target);
			await elapse(DOUBLE_MS);
		};
		// Space, Gelöscht and Endgültig weg: a click chooses it, a second lets it go.
		const cells = within(row).getAllByRole('cell');
		expect(cells).toHaveLength(4);
		for (const cell of cells.slice(1)) {
			await click(cell);
			expect({ chosen: box.checked, count: count() }).toEqual({
				chosen: true,
				count: m.selection_selected({ count: '1' })
			});
			await click(cell);
			expect({ chosen: box.checked, count: count() }).toEqual({
				chosen: false,
				count: m.selection_selected({ count: '0' })
			});
		}
		// The title, the line below it and the box each turn it once, not twice.
		for (const target of [screen.getByText('Werbung'), screen.getByText(m.doc_no_contact()), box]) {
			await click(target);
			expect(box.checked).toBe(true);
			await click(target);
			expect(box.checked).toBe(false);
		}
		expect(goto).not.toHaveBeenCalled();
	});

	it('chooses a document in the selection mode with a tap anywhere in its row on a phone, once', async () => {
		onScreen('phone');
		signIn('user', { id: OWNER });
		start([trashed('d1', 'Werbung')]);
		const user = userEvent.setup();
		await user.click(await screen.findByRole('button', { name: m.bulk_mode() }));
		vi.mocked(goto).mockClear();
		// The wait for a double click passes at once.
		fakeTime();
		const tapper = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		const box = screen.getByRole('checkbox', {
			name: m.bulk_select_document({ title: 'Werbung' })
		}) as HTMLInputElement;
		const row = box.closest('li') as HTMLElement;
		const count = () =>
			screen.getByRole('region', { name: /ausgewählt|selected/ }).getAttribute('aria-label');
		const click = async (target: HTMLElement) => {
			await tapper.click(target);
			await elapse(DOUBLE_MS);
		};
		// The row itself, beside the label: a tap chooses it, a second lets it go.
		await click(row);
		expect({ chosen: box.checked, count: count() }).toEqual({
			chosen: true,
			count: m.selection_selected({ count: '1' })
		});
		expect(row.className).toContain('bg-panel');
		await click(row);
		expect({ chosen: box.checked, count: count() }).toEqual({
			chosen: false,
			count: m.selection_selected({ count: '0' })
		});
		// The title and the box each turn it once, not twice.
		for (const target of [screen.getByText('Werbung'), box]) {
			await click(target);
			expect(box.checked).toBe(true);
			await click(target);
			expect(box.checked).toBe(false);
		}
		expect(goto).not.toHaveBeenCalled();
	});

	it('leaves the cells of a row to themselves outside the selection mode', async () => {
		signIn('user', { id: OWNER });
		start([trashed('d1', 'Werbung')]);
		const link = await screen.findByRole('link', { name: 'Werbung' });
		const row = link.closest('tr') as HTMLElement;
		expect(row.className).not.toContain('cursor-pointer');
		await userEvent.click(within(row).getAllByRole('cell')[2]);
		expect(screen.queryByRole('checkbox')).toBeNull();
		expect(screen.queryByRole('region', { name: /ausgewählt|selected/ })).toBeNull();
		// Nor has it chosen the document for the mode one turns on afterwards.
		await userEvent.click(screen.getByRole('button', { name: m.bulk_mode() }));
		expect(screen.getByRole('region', { name: m.selection_selected({ count: '0' }) })).toBeTruthy();
	});

	it('says when it is empty, without the selection', async () => {
		signIn('user', { id: OWNER });
		start([]);
		expect(await screen.findByText(m.trash_empty())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.bulk_mode() })).toBeNull();
	});

	it('restores a document from its row', async () => {
		signIn('user', { id: OWNER });
		const said = vi.spyOn(toast, 'success').mockReturnValue('');
		const api = start([trashed('d1', 'Werbung')], {
			'POST /api/v1/documents/d1/restore': () => documentOf({ id: 'd1' })
		});
		const restore = await screen.findByRole('button', {
			name: m.trash_restore_named({ title: 'Werbung' })
		});
		// Small; on a phone its word is for a screen reader and the icon alone is a finger wide.
		expect(restore.className).toContain('h-8');
		expect(restore.className).toContain('max-sm:w-11');
		expect(within(restore).getByText(m.trash_restore()).className).toContain('max-sm:sr-only');
		await userEvent.click(restore);
		await waitFor(() => expect(calls(api)).toContain('POST /api/v1/documents/d1/restore'));
		await waitFor(() =>
			expect(said).toHaveBeenCalledExactlyOnceWith(
				m.trash_restored_one({ title: quoted('Werbung') })
			)
		);
	});

	it.each([
		['with its event', true],
		['without', false]
	])(
		'reads the list once after a restore, whose button waits until then (%s)',
		async (_, heard) => {
			signIn('user', { id: OWNER });
			const send = streamEvents();
			onTestFinished(() => events.stop());
			FakeEventSource.last.onopen?.();
			let items = [trashed('d1', 'Werbung'), trashed('d2', 'Strom')];
			const api = start(items, {
				'GET /api/v1/documents/trash': () => ({ items, next_cursor: null }),
				'POST /api/v1/documents/d1/restore': () => {
					items = items.slice(1);
					return documentOf({ id: 'd1' });
				}
			});
			const restore = (title: string) =>
				screen.getByRole('button', { name: m.trash_restore_named({ title }) });
			await screen.findByText('Werbung');
			await settled(api);
			const before = calls(api).length;
			const asked = () =>
				calls(api)
					.slice(before)
					.map((call) => call.split('?')[0]);
			fakeTime(); // the wait for a burst passes at once
			await fireEvent.click(restore('Werbung'));
			await elapse(100);
			// Restored, and still there: a double click asks for nothing, the others may go meanwhile.
			await fireEvent.click(restore('Werbung'));
			expect(asked()).toEqual(['POST /api/v1/documents/d1/restore']);
			expect(restore('Werbung').getAttribute('aria-disabled')).toBe('true');
			expect(restore('Strom').hasAttribute('disabled')).toBe(false);
			if (heard) send('document.restored', { document_id: 'd1' });
			await elapse(1000);
			expect(asked().slice(1)).toEqual([
				'GET /api/v1/documents/trash',
				'GET /api/v1/documents/trash/count'
			]);
			expect(screen.queryByText('Werbung')).toBeNull();
		}
	);

	it('offers a restore again that the API refused', async () => {
		signIn('user', { id: OWNER });
		const refused = vi.spyOn(toast, 'error').mockReturnValue('');
		const api = start([trashed('d1', 'Werbung')], {
			'POST /api/v1/documents/d1/restore': () => problem(500, { detail: 'boom' })
		});
		const restore = await screen.findByRole('button', {
			name: m.trash_restore_named({ title: 'Werbung' })
		});
		await userEvent.click(restore);
		await waitFor(() => expect(refused).toHaveBeenCalledTimes(1));
		await userEvent.click(restore);
		await waitFor(() => expect(refused).toHaveBeenCalledTimes(2));
		expect(calls(api).filter((call) => call.startsWith('POST'))).toHaveLength(2);
	});

	it('gives the button of a restored document back where the list cannot be read anew', async () => {
		signIn('user', { id: OWNER });
		const api = start([trashed('d1', 'Werbung')], {
			'GET /api/v1/documents/trash': inTurn(
				() => ({ items: [trashed('d1', 'Werbung')], next_cursor: null }),
				() => problem(500)
			),
			'POST /api/v1/documents/d1/restore': () => documentOf({ id: 'd1' })
		});
		const restore = await screen.findByRole('button', {
			name: m.trash_restore_named({ title: 'Werbung' })
		});
		await settled(api);
		fakeTime(); // the wait for a burst passes at once
		await fireEvent.click(restore);
		await elapse(100);
		expect(restore.getAttribute('aria-disabled')).toBe('true');
		await elapse(1000);
		expect(calls(api).filter((call) => /^GET \S+\/trash(\?|$)/.test(call))).toHaveLength(2);
		expect(restore.getAttribute('aria-disabled')).not.toBe('true');
	});

	it('keeps the button waiting where a newer read of the list overtakes one', async () => {
		signIn('user', { id: OWNER });
		const send = streamEvents();
		onTestFinished(() => events.stop());
		FakeEventSource.last.onopen?.();
		const there = { items: [trashed('d1', 'Werbung')], next_cursor: null };
		const again = held();
		const api = start(there.items, {
			'GET /api/v1/documents/trash': inTurn(() => there, again.route),
			'POST /api/v1/documents/d1/restore': () => documentOf({ id: 'd1' })
		});
		const name = m.trash_restore_named({ title: 'Werbung' });
		const restore = await screen.findByRole('button', { name });
		await settled(api);
		fakeTime(); // the wait for a burst passes at once
		await fireEvent.click(restore);
		await elapse(LIST_PAUSE_MS);
		send('document.trashed', { document_id: 'd9' });
		await elapse(LIST_PAUSE_MS);
		expect(again.asked).toBe(2);
		again.answer(there, 0);
		await elapse(0);
		expect(restore.getAttribute('aria-disabled')).toBe('true');
		again.answer({ items: [], next_cursor: null }, 1);
		await elapse(0);
		expect(screen.queryByText('Werbung')).toBeNull();
	});

	it('frees the button of a restored document where the list, read with the next page, fails', async () => {
		signIn('user', { id: OWNER });
		const there = { items: [trashed('d1', 'Werbung')], next_cursor: 'c1' };
		const again = held();
		const api = start(there.items, {
			'GET /api/v1/documents/trash': inTurn(() => there, again.route),
			'POST /api/v1/documents/d1/restore': () => documentOf({ id: 'd1' })
		});
		const name = m.trash_restore_named({ title: 'Werbung' });
		const restore = await screen.findByRole('button', { name });
		await settled(api);
		fakeTime(); // the wait for a burst passes at once
		await fireEvent.click(restore);
		await elapse(LIST_PAUSE_MS);
		await fireEvent.click(screen.getByRole('button', { name: m.load_more() }));
		again.answer(there, 0);
		await elapse(0);
		expect(restore.getAttribute('aria-disabled')).toBe('true');
		again.answer(problem(500, { detail: 'boom' }), 1);
		await elapse(0);
		expect(screen.getByRole('alert').textContent).toContain('boom');
		expect(restore.getAttribute('aria-disabled')).not.toBe('true');
	});

	it.each<[string, (send: ReturnType<typeof streamEvents>) => unknown]>([
		['the next page', () => fireEvent.click(screen.getByRole('button', { name: m.load_more() }))],
		['a new read of the list', (send) => send('document.trashed', { document_id: 'd9' })]
	])('keeps the button waiting for the restore where %s fails meanwhile', async (_, ask) => {
		signIn('user', { id: OWNER });
		const send = streamEvents();
		onTestFinished(() => events.stop());
		FakeEventSource.last.onopen?.();
		const there = { items: [trashed('d1', 'Werbung')], next_cursor: 'c1' };
		const restored = held();
		const api = start(there.items, {
			'GET /api/v1/documents/trash': inTurn(
				() => there,
				() => problem(500),
				() => ({ items: [], next_cursor: null })
			),
			'POST /api/v1/documents/d1/restore': restored.route
		});
		const lists = () => calls(api).filter((call) => /^GET \S+\/trash(\?|$)/.test(call)).length;
		const name = m.trash_restore_named({ title: 'Werbung' });
		const restore = await screen.findByRole('button', { name });
		await settled(api);
		fakeTime(); // the wait for a burst passes at once
		await fireEvent.click(restore);
		await ask(send);
		await elapse(LIST_PAUSE_MS);
		expect(lists()).toBe(2);
		expect(restore.getAttribute('aria-disabled')).toBe('true');
		restored.answer(documentOf({ id: 'd1' }));
		await elapse(LIST_PAUSE_MS);
		expect(screen.queryByText('Werbung')).toBeNull();
	});

	it('takes a restored document off the list with the next page asked for meanwhile', async () => {
		signIn('user', { id: OWNER });
		const there = { items: [trashed('d1', 'Werbung')], next_cursor: 'c1' };
		const again = held();
		const api = start(there.items, {
			'GET /api/v1/documents/trash': inTurn(() => there, again.route),
			'POST /api/v1/documents/d1/restore': () => documentOf({ id: 'd1' })
		});
		const name = m.trash_restore_named({ title: 'Werbung' });
		const restore = await screen.findByRole('button', { name });
		await settled(api);
		fakeTime(); // the wait for a burst passes at once
		await fireEvent.click(restore);
		await elapse(LIST_PAUSE_MS);
		expect(again.asked).toBe(1);
		await fireEvent.click(screen.getByRole('button', { name: m.load_more() }));
		again.answer(there, 0);
		await elapse(0);
		expect(restore.getAttribute('aria-disabled')).toBe('true');
		again.answer({ items: [trashed('d2', 'Strom')], next_cursor: null }, 1);
		await elapse(0);
		expect(screen.getByText('Strom')).toBeTruthy();
		expect(screen.queryByText('Werbung')).toBeNull();
	});

	it('offers to restore again what came back to the trash before the list was read anew', async () => {
		signIn('user', { id: OWNER });
		const there = { items: [trashed('d1', 'Werbung')], next_cursor: null };
		const again = held();
		const api = start(there.items, {
			'GET /api/v1/documents/trash': inTurn(() => there, again.route),
			'POST /api/v1/documents/d1/restore': () => documentOf({ id: 'd1' })
		});
		const name = m.trash_restore_named({ title: 'Werbung' });
		const restore = await screen.findByRole('button', { name });
		await settled(api);
		fakeTime(); // the wait for a burst passes at once
		await fireEvent.click(restore);
		await elapse(LIST_PAUSE_MS);
		expect(restore.getAttribute('aria-disabled')).toBe('true');
		again.answer(there);
		await elapse(0);
		expect(restore.getAttribute('aria-disabled')).not.toBe('true');
	});

	it('lets go of a chosen one that left, also where one asks again for a page that failed meanwhile', async () => {
		signIn('admin', { id: 'admin-1' });
		const send = streamEvents();
		onTestFinished(() => events.stop());
		FakeEventSource.last.onopen?.();
		const [first, second] = [trashed('d1', 'Werbung'), trashed('d2', 'Prospekt')];
		const again = held();
		const api = start([first, second], {
			'GET /api/v1/documents/trash': inTurn(
				() => ({ items: [first, second], next_cursor: 'c1' }),
				() => problem(500),
				again.route
			)
		});
		await userEvent.click(await screen.findByRole('button', { name: m.bulk_mode() }));
		for (const title of ['Werbung', 'Prospekt'])
			await userEvent.click(
				screen.getByRole('checkbox', { name: m.bulk_select_document({ title }) })
			);
		const count = (number: string) =>
			screen.queryByRole('region', { name: m.selection_selected({ count: number }) });
		expect(count('2')).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.load_more() }));
		const retry = within(await screen.findByRole('alert')).getByRole('button', { name: m.retry() });
		await settled(api);
		fakeTime(); // the wait for a burst passes at once
		send('document.restored', { document_id: 'd1' });
		await elapse(LIST_PAUSE_MS);
		expect(again.asked).toBe(1);
		await fireEvent.click(retry);
		again.answer({ items: [second, trashed('d3', 'Strom')], next_cursor: 'c2' }, 0);
		await elapse(0);
		again.answer({ items: [trashed('d4', 'Gas')], next_cursor: null }, 1);
		await elapse(0);
		expect(screen.getByText('Gas')).toBeTruthy();
		expect(count('1')).toBeTruthy();
	});

	it('offers to restore again what comes back to the trash', async () => {
		signIn('user', { id: OWNER });
		const send = streamEvents();
		onTestFinished(() => events.stop());
		FakeEventSource.last.onopen?.();
		const there = [trashed('d1', 'Werbung')];
		let items = there;
		start(items, {
			'GET /api/v1/documents/trash': () => ({ items, next_cursor: null }),
			'POST /api/v1/documents/d1/restore': () => {
				items = [];
				return documentOf({ id: 'd1' });
			}
		});
		const name = m.trash_restore_named({ title: 'Werbung' });
		const restore = await screen.findByRole('button', { name });
		fakeTime(); // the wait for a burst passes at once
		await fireEvent.click(restore);
		await elapse(1000);
		expect(screen.queryByText('Werbung')).toBeNull();
		items = there;
		send('document.trashed', { document_id: 'd1' });
		await elapse(1000);
		expect(screen.getByRole('button', { name }).getAttribute('aria-disabled')).not.toBe('true');
	});

	it('restores the chosen ones; only admins delete them for good, after asking', async () => {
		signIn('admin', { id: 'admin-1' });
		const sent: unknown[] = [];
		start([trashed('d1', 'Werbung'), trashed('d2', 'Prospekt')], {
			'POST /api/v1/documents/bulk': async (request) => {
				sent.push(await request.json());
				return operationOf({ kind: 'purge' });
			}
		});
		const user = userEvent.setup();
		await user.click(await screen.findByRole('button', { name: m.bulk_mode() }));
		const bar = screen.getByRole('region', { name: m.selection_selected({ count: '0' }) });
		expect(within(bar).getByText(m.bulk_tap_hint())).toBeTruthy();
		await user.click(
			screen.getByRole('checkbox', { name: m.bulk_select_document({ title: 'Prospekt' }) })
		);
		const chosen = screen.getByRole('region', { name: m.selection_selected({ count: '1' }) });
		await user.click(within(chosen).getByRole('button', { name: m.trash_purge() }));
		const dialog = await screen.findByRole('alertdialog', { name: m.trash_purge_title() });
		expect(dialog.textContent).toContain(m.trash_purge_one({ title: quoted('Prospekt') }));
		expect(sent).toEqual([]);
		await user.click(within(dialog).getByRole('button', { name: m.trash_purge() }));
		await waitFor(() =>
			expect(sent).toEqual([{ document_ids: ['d2'], action: { kind: 'purge' } }])
		);
	});

	it('asks with their number before it deletes more than one for good', async () => {
		signIn('admin', { id: 'admin-1' });
		start([trashed('d1', 'Werbung'), trashed('d2', 'Prospekt')]);
		const user = userEvent.setup();
		await user.click(await screen.findByRole('button', { name: m.bulk_mode() }));
		for (const title of ['Werbung', 'Prospekt'])
			await user.click(screen.getByRole('checkbox', { name: m.bulk_select_document({ title }) }));
		await user.click(screen.getByRole('button', { name: m.trash_purge() }));
		const dialog = await screen.findByRole('alertdialog', { name: m.trash_purge_title() });
		expect(dialog.textContent).toContain(m.trash_purge_many({ documents: bulkDocuments(2) }));
	});

	it('lets go of the chosen ones once the action ends, and leaves the mode with the last of them', async () => {
		signIn('user', { id: OWNER });
		let items = [trashed('d1', 'Werbung'), trashed('d2', 'Prospekt')];
		start(items, {
			'GET /api/v1/documents/trash': () => ({ items, next_cursor: null }),
			'GET /api/v1/documents/trash/count': () => ({ total: items.length }),
			'POST /api/v1/documents/bulk': () => operationOf({ kind: 'restore', total: 2 }),
			'GET /api/v1/documents/bulk/op-1': () =>
				operationOf({ kind: 'restore', status: 'done', total: 2 })
		});
		await userEvent.click(await screen.findByRole('button', { name: m.bulk_mode() }));
		const box = (title: string) =>
			screen.getByRole('checkbox', { name: m.bulk_select_document({ title }) }) as HTMLInputElement;
		fakeTime(); // the next look at the action and the wait for a burst pass at once
		const restoreBoth = async () => {
			for (const title of ['Werbung', 'Prospekt'])
				if (screen.queryByText(title)) await fireEvent.click(box(title));
			await fireEvent.click(screen.getByRole('button', { name: m.trash_restore() }));
			await elapse(POLL + LIST_PAUSE_MS);
			await elapse(LIST_PAUSE_MS);
		};
		// "Werbung" stays: it is chosen no more.
		items = items.slice(0, 1);
		await restoreBoth();
		expect(screen.queryByText('Prospekt')).toBeNull();
		expect(box('Werbung').checked).toBe(false);
		items = [];
		await restoreBoth();
		expect(screen.getByText(m.trash_empty())).toBeTruthy();
		expect(screen.queryByRole('region', { name: /ausgewählt|selected/ })).toBeNull();
	});

	it('reads the list once after an action, its last events and its end together', async () => {
		signIn('user', { id: OWNER });
		const send = streamEvents();
		onTestFinished(() => events.stop());
		FakeEventSource.last.onopen?.();
		const api = start([trashed('d1', 'Werbung'), trashed('d2', 'Prospekt')], {
			'POST /api/v1/documents/bulk': () => operationOf({ kind: 'restore', total: 1 }),
			'GET /api/v1/documents/bulk/op-1': () =>
				operationOf({ kind: 'restore', status: 'done', total: 1 })
		});
		await userEvent.click(await screen.findByRole('button', { name: m.bulk_mode() }));
		await settled(api);
		fakeTime(); // the next look at the action and the wait for a burst pass at once
		await fireEvent.click(
			screen.getByRole('checkbox', { name: m.bulk_select_document({ title: 'Werbung' }) })
		);
		const lists = () =>
			calls(api).filter((call) => call.split('?')[0] === 'GET /api/v1/documents/trash').length;
		const before = lists();
		await fireEvent.click(screen.getByRole('button', { name: m.trash_restore() }));
		await elapse(100);
		send('document.restored', { document_id: 'd1' });
		await elapse(POLL);
		expect(lists()).toBe(before);
		await elapse(10_000);
		expect(lists()).toBe(before + 1);
	});

	it('chooses the page or none from the menu of the bar, as the documents list does', async () => {
		signIn('user', { id: OWNER });
		start([trashed('d1', 'Werbung'), trashed('d2', 'Prospekt')]);
		const user = userEvent.setup();
		await user.click(await screen.findByRole('button', { name: m.bulk_mode() }));
		const choose = async (item: string) => {
			const bar = screen.getByRole('region', { name: /ausgewählt|selected/ });
			const chooser = within(bar).getByRole('button', { name: m.bulk_mode() });
			await takeFromMenu(chooser, item);
		};
		const boxes = ['Werbung', 'Prospekt'].map(
			(title) =>
				screen.getByRole('checkbox', {
					name: m.bulk_select_document({ title })
				}) as HTMLInputElement
		);
		await choose(m.bulk_select_page());
		expect(screen.getByRole('region', { name: m.selection_selected({ count: '2' }) })).toBeTruthy();
		expect(boxes.map((box) => box.checked)).toEqual([true, true]);
		await choose(m.bulk_select_none());
		expect(screen.getByRole('region', { name: m.selection_selected({ count: '0' }) })).toBeTruthy();
		expect(boxes.map((box) => box.checked)).toEqual([false, false]);
		await choose(m.bulk_mode_end());
		expect(screen.queryByRole('region', { name: /ausgewählt|selected/ })).toBeNull();
	});

	it('offers a user no deleting for good', async () => {
		signIn('user', { id: OWNER });
		start([trashed('d1', 'Werbung')]);
		await userEvent.click(await screen.findByRole('button', { name: m.bulk_mode() }));
		const bar = screen.getByRole('region', { name: m.selection_selected({ count: '0' }) });
		expect(within(bar).queryByRole('button', { name: m.trash_purge() })).toBeNull();
		expect(within(bar).getByRole('button', { name: m.trash_restore() })).toBeTruthy();
	});

	it('offers a reader no selection: there is nothing they may do with it', async () => {
		signIn('user', { id: 'reader-1' });
		start([trashed('d1', 'Werbung', { access: 'read' })]);
		const table = await screen.findByRole('table', { name: m.trash_title() });
		// Neither the row nor the page offers a restore.
		expect(
			within(table).queryByRole('button', { name: m.trash_restore_named({ title: 'Werbung' }) })
		).toBeNull();
		expect(screen.queryByRole('button', { name: m.bulk_mode() })).toBeNull();
		expect(screen.queryByRole('button', { name: m.trash_restore() })).toBeNull();
	});

	it('restores the chosen ones only where one of them may be restored; the API skips the rest', async () => {
		signIn('user', { id: 'mixed-1' });
		const sent: unknown[] = [];
		start([trashed('d1', 'Werbung', { access: 'read' }), trashed('d2', 'Prospekt')], {
			'POST /api/v1/documents/bulk': async (request) => {
				sent.push(await request.json());
				return operationOf({ kind: 'restore', total: 2 });
			}
		});
		const user = userEvent.setup();
		await user.click(await screen.findByRole('button', { name: m.bulk_mode() }));
		const restore = () =>
			screen.getByRole('button', { name: m.trash_restore() }) as HTMLButtonElement;
		await user.click(
			screen.getByRole('checkbox', { name: m.bulk_select_document({ title: 'Werbung' }) })
		);
		// Only what they may not restore: nothing to do.
		expect(restore().disabled).toBe(true);
		await user.click(
			screen.getByRole('checkbox', { name: m.bulk_select_document({ title: 'Prospekt' }) })
		);
		expect(restore().disabled).toBe(false);
		await user.click(restore());
		await waitFor(() =>
			expect(sent).toEqual([{ document_ids: ['d1', 'd2'], action: { kind: 'restore' } }])
		);
	});

	it('keeps its list where the next page did not load, and asks for that page again', async () => {
		signIn('user', { id: OWNER });
		let down = true;
		const api = start([], {
			'GET /api/v1/documents/trash': (_, url) =>
				!url.searchParams.get('cursor')
					? { items: [trashed('d1', 'Werbung')], next_cursor: 'c1' }
					: down
						? problem(500, { detail: 'boom' })
						: { items: [trashed('d2', 'Strom')], next_cursor: null }
		});
		await userEvent.click(await screen.findByRole('button', { name: m.load_more() }));
		const alert = await screen.findByRole('alert');
		expect(alert.textContent).toContain('boom');
		expect(screen.getByText('Werbung')).toBeTruthy();
		down = false;
		await userEvent.click(within(alert).getByRole('button', { name: m.retry() }));
		expect(await screen.findByText('Strom')).toBeTruthy();
		expect(screen.getByText('Werbung')).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
		const lists = calls(api).filter((call) => /^GET \/api\/v1\/documents\/trash(\?|$)/.test(call));
		expect(lists.map((call) => call.includes('cursor=c1'))).toEqual([false, true, true]);
	});

	it('asks for the trash of all users while an admin includes them, and only then', async () => {
		signIn('admin', { id: 'admin-1' });
		await followsReach(start([trashed('d1', 'Werbung')]));
	});

	it('counts for the reach of now, also where the count of the one before comes last', async () => {
		signIn('admin', { id: 'admin-1' });
		onTestFinished(() => scope.set(false));
		const count = held();
		start([trashed('d1', 'Werbung')], { 'GET /api/v1/documents/trash/count': count.route });
		await screen.findByText('Werbung');
		scope.set(true);
		await waitFor(() => expect(count.asked).toBe(2));
		count.answer({ total: 77 }, 1);
		await screen.findByText(usageLabel(77), { exact: false });
		count.answer({ total: 5 });
		await settled();
		expect(screen.getByText(usageLabel(77), { exact: false })).toBeTruthy();
	});

	it('reads anew after a reconnect of the event stream, and keeps the choice', async () => {
		signIn('user', { id: OWNER });
		streamEvents();
		onTestFinished(() => events.stop());
		FakeEventSource.last.onopen?.();
		let items = [trashed('d1', 'Werbung'), trashed('d2', 'Prospekt')];
		start(items, {
			'GET /api/v1/documents/trash': () => ({ items, next_cursor: null }),
			'GET /api/v1/documents/trash/count': () => ({ total: items.length })
		});
		await userEvent.click(await screen.findByRole('button', { name: m.bulk_mode() }));
		const box = (title: string) =>
			screen.getByRole('checkbox', {
				name: m.bulk_select_document({ title })
			}) as HTMLInputElement;
		await userEvent.click(box('Werbung'));
		await userEvent.click(box('Prospekt'));
		const kept = box('Werbung');
		// Meanwhile one went for good, and another came.
		items = [trashed('d3', 'Strom'), items[0]];
		FakeEventSource.last.onopen?.();
		await screen.findByText('Strom');
		expect(screen.queryByText('Prospekt')).toBeNull();
		expect(kept.isConnected).toBe(true);
		expect(kept.checked).toBe(true);
		expect(screen.getByRole('region', { name: m.selection_selected({ count: '1' }) })).toBeTruthy();
	});

	it('names what an action left as it was, by the titles of the list, from the toast and from the bar', async () => {
		signIn('user', { id: OWNER });
		const warned = vi.spyOn(toast, 'warning').mockImplementation(() => '');
		let items = ['Werbung', 'Prospekt', 'Strom'].map((title, at) => trashed(`d${at + 1}`, title));
		const back = reasonOf('not_in_trash', { id: 'd1' });
		start(items, {
			'GET /api/v1/documents/trash': () => ({ items, next_cursor: null }),
			'POST /api/v1/documents/bulk': () => operationOf({ kind: 'restore', total: 2 }),
			'GET /api/v1/documents/bulk/op-1': () => {
				// Someone else took the first one back meanwhile.
				items = items.slice(2);
				return operationOf({
					kind: 'restore',
					status: 'done',
					total: 2,
					skipped: [{ document_id: 'd1', reason: back }]
				});
			}
		});
		const mode = await screen.findByRole('button', { name: m.bulk_mode() });
		fakeTime();
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		await user.click(mode);
		for (const title of ['Werbung', 'Prospekt'])
			await user.click(screen.getByRole('checkbox', { name: m.bulk_select_document({ title }) }));
		await user.click(screen.getByRole('button', { name: m.trash_restore() }));
		await elapse(POLL + LIST_PAUSE_MS); // the action ends, then the list is read anew
		vi.useRealTimers();
		const [text, { description, action }] = warned.mock.calls[0] as unknown as [
			string,
			{ description: string; action: { onClick: () => void } }
		];
		expect(text).toBe(m.bulk_restored({ changed: '1' }));
		expect(description).toBe(m.bulk_skipped({ count: '1' }));
		await waitFor(() => expect(screen.queryByText('Werbung')).toBeNull());

		const named = async () => {
			const dialog = await screen.findByRole('dialog', { name: m.bulk_details_title() });
			expect(dialog.textContent).toContain('Werbung');
			expect(dialog.textContent).toContain(reasonText(back));
			await userEvent.keyboard('{Escape}');
			await left(dialog);
		};
		// The app's layout shows it, over whatever page stands.
		render(BulkSkipped);
		action.onClick();
		await named();
		// The bar keeps it until the next action.
		const bar = screen.getByRole('region', { name: m.selection_selected({ count: '0' }) });
		expect(bar.textContent).toContain(m.bulk_restored({ changed: '1' }));
		await userEvent.click(within(bar).getByRole('button', { name: m.bulk_details() }));
		await named();
	});

	it('keeps what is chosen while an action runs, and its bar where nothing is left to restore', async () => {
		signIn('user', { id: OWNER });
		vi.spyOn(toast, 'warning').mockImplementation(() => '');
		const only = reasonOf('no_write_access_to_document', { id: 'd1' });
		const started = held();
		// One of them may be restored no longer.
		let items = [
			trashed('d1', 'Werbung', { access: 'read' }),
			trashed('d2', 'Prospekt'),
			trashed('d3', 'Katalog')
		];
		start(items, {
			'GET /api/v1/documents/trash': () => ({ items, next_cursor: null }),
			'POST /api/v1/documents/bulk': started.route,
			'GET /api/v1/documents/bulk/op-1': () => {
				items = items.filter((item) => item.id !== 'd2');
				const skipped = [{ document_id: 'd1', reason: only }];
				return operationOf({ kind: 'restore', status: 'done', total: 2, skipped });
			}
		});
		const mode = await screen.findByRole('button', { name: m.bulk_mode() });
		fakeTime();
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		const box = (title: string) =>
			screen.getByRole<HTMLInputElement>('checkbox', { name: m.bulk_select_document({ title }) });
		const bar = (count: string) =>
			screen.getByRole('region', { name: m.selection_selected({ count }) });
		await user.click(mode);
		await user.click(box('Werbung'));
		await user.click(box('Prospekt'));
		// Held from the click on; the bar shows how far it has come in place of its actions once
		// the API took it.
		await user.click(screen.getByRole('button', { name: m.trash_restore() }));
		await elapse(0);
		expect(isOff(screen.getByRole('button', { name: m.trash_restore() }))).toBe(true);
		started.answer(operationOf({ kind: 'restore', total: 2 }));
		await elapse(0);
		within(bar('2')).getByRole('progressbar');
		expect(screen.queryByRole('button', { name: m.trash_restore() })).toBeNull();
		await user.click(box('Katalog'));
		await elapse(POLL + LIST_PAUSE_MS); // the action ends, then the list is read anew
		expect(screen.queryByText('Prospekt')).toBeNull();
		expect(within(bar('1')).queryByRole('progressbar')).toBeNull();
		expect([box('Werbung').checked, box('Katalog').checked]).toEqual([false, true]);

		// Another person restored the last one: the bar keeps the way to what was skipped.
		items = items.filter((item) => item.id !== 'd3');
		events.generation += 1;
		await elapse(LIST_PAUSE_MS);
		expect(screen.queryByText('Katalog')).toBeNull();
		expect(bar('0').textContent).toContain(m.bulk_skipped({ count: '1' }));
		within(bar('0')).getByRole('button', { name: m.bulk_details() });
		await user.click(within(bar('0')).getByRole('button', { name: m.bulk_mode_end() }));
		expect(screen.queryByRole('region', { name: /ausgewählt|selected/ })).toBeNull();
		expect(screen.queryByRole('button', { name: m.bulk_mode() })).toBeNull();
	});
});
