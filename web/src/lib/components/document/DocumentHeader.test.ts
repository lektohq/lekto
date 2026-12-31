import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
	calls,
	fakeApi,
	held,
	json,
	noContent,
	problem,
	ruleDates,
	sentTo
} from '#lib/testing/api.ts';
import {
	documentOf,
	filesOf,
	listedOf,
	OWNER,
	processingOf,
	resubmissionOf,
	trashOf
} from '#lib/testing/documents.ts';
import { left, openMenu, takeFromMenu } from '#lib/testing/layers.ts';
import { graphOf, nodeState } from '#lib/testing/pipeline.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import type { components } from '#lib/api/schema.ts';
import { formatDate, quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import type { Lookup } from '#lib/masterdata.svelte.ts';
import { choose, optionsOf } from '#lib/testing/select.ts';
import type { Reading } from '#lib/vision.ts';
import { toast } from 'svelte-sonner';
import { goto } from '$app/navigation';
import UnsavedGuard from '#lib/components/UnsavedGuard.svelte';
import DocumentHeader from './DocumentHeader.svelte';
import { householdOf, spaceOf, ERIKAS, ERIKA, memberOf, JOHNS } from '#lib/testing/master-data.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

type Document = components['schemas']['DocumentDetails'];

const VISION = { model: 'claude-sonnet', endpoint: 'chat.example', read: 'request' as const };
let fetchMock: ReturnType<typeof fakeApi>;

const graph = graphOf({
	receive: [],
	ocr: ['receive'],
	pages: ['receive'],
	parse: ['ocr'],
	file: ['parse', 'pages']
});

function document(outcome: 'ok' | 'failed' = 'ok'): Document {
	return documentOf({
		title: 'Scan',
		uploaded_by: OWNER,
		lane: outcome === 'failed' ? 'red' : 'yellow',
		created_at: '2026-10-15T08:00:00Z',
		processing: processingOf({
			status: outcome === 'failed' ? 'failed' : 'review',
			nodes: graph.map(({ node }) =>
				node === 'file'
					? nodeState(node, null, 'waiting')
					: nodeState(node, node === 'parse' ? outcome : 'ok')
			)
		})
	});
}

const NO_TEXT: Reading = {
	vision: false,
	asked: false,
	pages: [{ page: 1, words: 0, unsure: 0, content: 0, content_unsure: 0, poor: false }],
	advice: 'no_text'
};

function props(overrides: Record<string, unknown> = {}) {
	return {
		document: document('failed'),
		lookup: null,
		graph,
		archive: true,
		inbox: null,
		vision: VISION,
		reading: NO_TEXT,
		onchanged: vi.fn(),
		...overrides
	};
}

beforeEach(() => {
	signIn('user', { id: OWNER });
	// Reading again, processing again and running a step again answer 202 with the document;
	// moving 204.
	fetchMock = fakeApi({
		'POST /api/v1/documents/doc-1/vision': () => json(document(), 202),
		'POST /api/v1/documents/doc-1/retry': () => json(document(), 202),
		'POST /api/v1/documents/doc-1/reprocess': () => json(document(), 202),
		'POST /api/v1/documents/doc-1/move': () => noContent()
	});
	vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
	session.clear();
});

/** Answers the question before unsaved changes are lost with the button `name`. */
const answerUnsaved = async (name: string) =>
	userEvent.click(
		within(await screen.findByRole('alertdialog', { name: m.unsaved_title() })).getByRole(
			'button',
			{ name }
		)
	);

/** What opens the menu of further actions. */
const more = () => screen.getByRole('button', { name: m.doc_more() });

describe('DocumentHeader', () => {
	it('offers reading with the model, marked when advised', async () => {
		render(DocumentHeader, props());
		await openMenu(more());
		const item = await screen.findByRole('menuitem', { name: new RegExp(m.vision_read()) });
		expect(within(item).getByText(m.vision_recommended())).toBeTruthy();
	});

	it('asks before the pages go out, naming where, and then sends the request', async () => {
		const onchanged = vi.fn();
		render(DocumentHeader, props({ onchanged }));
		const user = userEvent.setup();
		await takeFromMenu(more(), new RegExp(m.vision_read()));
		const dialog = await screen.findByRole('alertdialog');
		expect(dialog.textContent).toContain(m.vision_advice_no_text());
		expect(dialog.textContent).toContain(
			m.vision_hint({ endpoint: 'chat.example', model: 'claude-sonnet' })
		);
		expect(fetchMock).not.toHaveBeenCalled();
		await user.click(within(dialog).getByRole('button', { name: m.vision_read() }));
		await waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(calls(fetchMock)).toContain('POST /api/v1/documents/doc-1/vision');
	});

	it('runs the failed step again from the menu', async () => {
		const onchanged = vi.fn();
		render(DocumentHeader, props({ onchanged }));
		await takeFromMenu(more(), m.retry_node());
		await waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(calls(fetchMock)).toContain('POST /api/v1/documents/doc-1/retry');
	});

	it('offers no failed step again where the file already lies in the trash', async () => {
		const processing = processingOf({ status: 'failed', nodes: [nodeState('receive', 'failed')] });
		render(DocumentHeader, props({ document: { ...document('failed'), processing } }));
		const menu = within(await openMenu(more()));
		expect(menu.getByRole('menuitem', { name: m.trash_move() })).toBeTruthy();
		expect(menu.queryByRole('menuitem', { name: m.retry_node() })).toBeNull();
	});

	it('downloads the archive only where there is one', async () => {
		const offered = async (archive: boolean) => {
			const view = render(DocumentHeader, props({ archive }));
			const menu = await openMenu(screen.getByRole('button', { name: m.doc_download() }));
			const names = within(menu)
				.getAllByRole('menuitem')
				.map((item) => item.textContent?.trim());
			view.unmount();
			return names;
		};
		expect(await offered(true)).toEqual([m.download_original(), m.download_archive()]);
		expect(await offered(false)).toEqual([m.download_original()]);
	});

	it('names who uploaded the document where that is someone else', () => {
		const by = (uploaded_by: string) => ({ ...document(), uploaded_by });
		const lookup = householdOf();
		const said = (name: string) => screen.queryByText(new RegExp(m.uploaded_by({ name })));
		const view = render(DocumentHeader, props({ lookup, document: by(ERIKA) }));
		expect(said('Jane Doe')).toBeTruthy();
		view.unmount();
		render(DocumentHeader, props({ lookup, document: by(OWNER) }));
		expect(said('john')).toBeNull();
	});

	it('offers nothing without a model', async () => {
		render(DocumentHeader, props({ vision: null }));
		await openMenu(more());
		await screen.findByRole('menuitem', { name: m.trash_move() });
		expect(screen.queryByRole('menuitem', { name: new RegExp(m.vision_read()) })).toBeNull();
	});

	it('asks from the advice on the page too, but no reader', async () => {
		const reader = { ...document('failed'), access: 'read' };
		const { component, unmount } = render(DocumentHeader, props({ document: reader }));
		component.startVision();
		await settled();
		expect(screen.queryByRole('alertdialog')).toBeNull();
		unmount();

		render(DocumentHeader, props()).component.startVision();
		expect(await screen.findByRole('alertdialog', { name: m.vision_title() })).toBeTruthy();
	});

	it('is not marked without advice', async () => {
		render(DocumentHeader, props({ document: document(), reading: { ...NO_TEXT, advice: null } }));
		await openMenu(more());
		const item = await screen.findByRole('menuitem', { name: m.vision_read() });
		expect(within(item).queryByText(m.vision_recommended())).toBeNull();
	});

	describe('reprocessing from OCR a document the model read', () => {
		// A person had asked the model for the reading.
		const read = { ...NO_TEXT, vision: true, asked: true, advice: null };
		// The model read by itself, as set.
		const unasked = { ...read, asked: false };

		async function openReprocess(overrides: Record<string, unknown> = {}) {
			render(DocumentHeader, props({ document: document(), reading: read, ...overrides }));
			const user = userEvent.setup();
			await takeFromMenu(more(), m.reprocess_title());
			return { user, dialog: await screen.findByRole('dialog') };
		}

		it('reads with the model again when the person keeps that, naming where', async () => {
			const { user, dialog } = await openReprocess();
			const again = within(dialog).getByRole('checkbox', { name: m.reprocess_vision_again() });
			expect((again as HTMLInputElement).checked).toBe(true);
			expect(dialog.textContent).toContain(
				m.vision_hint({ endpoint: 'chat.example', model: 'claude-sonnet' })
			);
			await user.click(within(dialog).getByRole('button', { name: m.reprocess_with_vision() }));
			await waitFor(() => expect(fetchMock).toHaveBeenCalled());
			expect(calls(fetchMock)).toContain('POST /api/v1/documents/doc-1/vision');
		});

		it('reads with Tesseract when the person says no, and warns', async () => {
			const onchanged = vi.fn();
			const { user, dialog } = await openReprocess({ onchanged });
			await user.click(within(dialog).getByRole('checkbox', { name: m.reprocess_vision_again() }));
			expect(within(dialog).getByText(m.reprocess_vision_lost())).toBeTruthy();
			await user.click(within(dialog).getByRole('button', { name: m.reprocess_title() }));
			await waitFor(() => expect(fetchMock).toHaveBeenCalled());
			expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/reprocess')).toEqual({
				from_node: 'ocr'
			});
			await waitFor(() => expect(onchanged).toHaveBeenCalledOnce());
		});

		it('proposes the model again as the dialog is opened anew', async () => {
			const { user, dialog } = await openReprocess();
			const again = () =>
				screen.getByRole<HTMLInputElement>('checkbox', { name: m.reprocess_vision_again() });
			await user.click(again());
			await user.click(within(dialog).getByRole('button', { name: m.cancel() }));
			await left('dialog');
			await takeFromMenu(more(), m.reprocess_title());
			await screen.findByRole('dialog');
			expect(again().checked).toBe(true);
		});

		it('only warns without a model', async () => {
			const { dialog } = await openReprocess({ vision: null });
			expect(within(dialog).queryByRole('checkbox')).toBeNull();
			expect(within(dialog).getByText(m.reprocess_vision_lost())).toBeTruthy();
		});

		it('says what the model reads by itself as set, where the person says no', async () => {
			const primary = { ...VISION, read: 'primary' as const };
			const { user, dialog } = await openReprocess({ vision: primary });
			await user.click(within(dialog).getByRole('checkbox', { name: m.reprocess_vision_again() }));
			const setting = m.reprocess_vision_primary({
				endpoint: 'chat.example',
				model: 'claude-sonnet'
			});
			expect(within(dialog).getByText(setting)).toBeTruthy();
			expect(within(dialog).queryByText(m.reprocess_vision_lost())).toBeNull();
		});

		it('follows the setting where the model read by itself, and says so', async () => {
			const primary = { ...VISION, read: 'primary' as const };
			const { user, dialog } = await openReprocess({ vision: primary, reading: unasked });
			// Nobody asked for every page last time: nothing to ask again.
			expect(within(dialog).queryByRole('checkbox')).toBeNull();
			const setting = m.reprocess_vision_primary({
				endpoint: 'chat.example',
				model: 'claude-sonnet'
			});
			expect(within(dialog).getByText(setting)).toBeTruthy();
			await user.click(within(dialog).getByRole('button', { name: m.reprocess_title() }));
			await waitFor(() => expect(fetchMock).toHaveBeenCalled());
			expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/reprocess')).toEqual({
				from_node: 'ocr'
			});
		});

		it('asks where the model read by itself and no longer does', async () => {
			// Set back to reading on request: only the person keeps the model's reading.
			const { dialog } = await openReprocess({ reading: unasked });
			const again = within(dialog).getByRole('checkbox', { name: m.reprocess_vision_again() });
			expect((again as HTMLInputElement).checked).toBe(true);
		});

		it('says so for a document the model did not read too', async () => {
			const fallback = { ...VISION, read: 'fallback' as const };
			const { dialog } = await openReprocess({ vision: fallback, reading: NO_TEXT });
			const setting = m.reprocess_vision_fallback({
				endpoint: 'chat.example',
				model: 'claude-sonnet'
			});
			expect(within(dialog).getByText(setting)).toBeTruthy();
		});
	});

	describe('space', () => {
		// Erika lets John read her personal space.
		const lookup = householdOf();
		lookup.spaces.push(
			spaceOf({
				id: ERIKAS,
				name: 'Personal',
				personal_of: ERIKA,
				role: 'read',
				members: [
					memberOf(ERIKA, { username: 'erika', display_name: 'Jane Doe' }),
					memberOf(OWNER, { username: 'john', role: 'read' })
				]
			})
		);

		it('names the space and who else sees the document: readers once it is green', () => {
			const green = { ...document(), lane: 'green' } as Document;
			const { unmount } = render(DocumentHeader, props({ lookup, document: green }));
			expect(screen.getByText(new RegExp(m.visible_to({ names: 'Jane Doe' })))).toBeTruthy();
			unmount();
			render(DocumentHeader, props({ lookup }));
			expect(screen.getByText(new RegExp(m.visible_to_you()))).toBeTruthy();
			expect(
				screen.getByText(new RegExp(m.visible_to_readers_later({ names: 'Jane Doe' })))
			).toBeTruthy();
		});

		it('moves into an edited space or hands over into another personal one', async () => {
			const onchanged = vi.fn();
			render(DocumentHeader, props({ lookup, onchanged }));
			const user = userEvent.setup();
			// On a phone it is its icon alone: a square a finger hits.
			expect(screen.getByRole('button', { name: m.move_title() }).className.split(' ')).toEqual(
				expect.arrayContaining(['max-sm:h-11', 'max-sm:w-11'])
			);
			await user.click(screen.getByRole('button', { name: m.move_title() }));
			const dialog = await screen.findByRole('dialog');
			const field = within(dialog).getByLabelText(m.field_space());
			expect(await optionsOf(field)).toEqual([
				{ value: JOHNS, label: m.space_personal() },
				{ value: ERIKAS, label: m.move_hand_over({ name: 'Jane Doe (erika)' }) }
			]);
			await user.click(within(dialog).getByRole('button', { name: m.move_title() }));
			await waitFor(() => expect(onchanged).toHaveBeenCalled());
			expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/move')).toEqual({
				space_id: JOHNS
			});
		});

		/** Hands the document over into Erika's personal space; the view goes back to the list. */
		async function handOver(seen: Lookup) {
			const onchanged = vi.fn();
			render(DocumentHeader, props({ lookup: seen, onchanged }));
			const user = userEvent.setup();
			await user.click(screen.getByRole('button', { name: m.move_title() }));
			const dialog = await screen.findByRole('dialog');
			await choose(user, within(dialog).getByLabelText(m.field_space()), ERIKAS);
			await user.click(within(dialog).getByRole('button', { name: m.move_title() }));
			await waitFor(() =>
				expect(goto).toHaveBeenCalledWith('/ui/documents', {
					state: { words: '', by: OWNER },
					persistState: true
				})
			);
			expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/move')).toEqual({
				space_id: ERIKAS
			});
			expect(onchanged).not.toHaveBeenCalled();
		}

		it('leads nobody back who left while it was handed over', async () => {
			const slow = held();
			fetchMock = fakeApi({ 'POST /api/v1/documents/doc-1/move': slow.route });
			vi.stubGlobal('fetch', fetchMock);
			const view = render(DocumentHeader, props({ lookup }));
			const user = userEvent.setup();
			await user.click(screen.getByRole('button', { name: m.move_title() }));
			const dialog = await screen.findByRole('dialog');
			await choose(user, within(dialog).getByLabelText(m.field_space()), ERIKAS);
			await user.click(within(dialog).getByRole('button', { name: m.move_title() }));
			await waitFor(() => expect(slow.asked).toBe(1));
			view.unmount();
			slow.answer(noContent());
			await settled(fetchMock);
			expect(goto).not.toHaveBeenCalled();
		});

		it('goes back to the documents after handing the document over', async () => {
			await handOver(lookup);
		});

		it('hands over to a user whose personal space the caller is no member of', async () => {
			await handOver({
				...lookup,
				spaces: lookup.spaces.filter((space) => space.id !== ERIKAS)
			});
		});

		it('asks before it hands over what is typed in the form, and nothing else', async () => {
			render(UnsavedGuard, { dirty: true });
			const onchanged = vi.fn();
			render(DocumentHeader, props({ lookup, onchanged }));
			const user = userEvent.setup();
			const move = async (space: string) => {
				await user.click(screen.getByRole('button', { name: m.move_title() }));
				const dialog = await screen.findByRole('dialog');
				await choose(user, within(dialog).getByLabelText(m.field_space()), space);
				await user.click(within(dialog).getByRole('button', { name: m.move_title() }));
			};
			// Within the person's own spaces the form stays.
			await move(JOHNS);
			await waitFor(() => expect(onchanged).toHaveBeenCalledTimes(1));
			await left('dialog');

			await move(ERIKAS);
			await answerUnsaved(m.cancel());
			// Back in the form.
			await left('dialog');
			expect(calls(fetchMock)).toEqual(['POST /api/v1/documents/doc-1/move']);

			await move(ERIKAS);
			await answerUnsaved(m.unsaved_discard());
			await waitFor(() => expect(goto).toHaveBeenCalledWith('/ui/documents', expect.anything()));
			expect(calls(fetchMock)).toHaveLength(2);
		});

		it('offers a reader no move', () => {
			render(
				DocumentHeader,
				props({ lookup, document: { ...document(), access: 'read' } as Document })
			);
			expect(screen.queryByRole('button', { name: m.move_title() })).toBeNull();
			expect(screen.queryByRole('button', { name: m.doc_more() })).toBeNull();
		});
	});
});

describe('the keys of the document (`lib/shortcuts.ts`)', () => {
	beforeEach(() => {
		// The pages' editor shows the pages as it opens.
		fetchMock = fakeApi({
			'POST /api/v1/documents/doc-1/edit/pages': () => ({ pages: ['data:image/webp;base64,AA=='] }),
			'GET /api/v1/documents/doc-1/files': () => filesOf()
		});
		vi.stubGlobal('fetch', fetchMock);
	});

	/** The download's menu is open; jsdom cannot place it, so its items stay hidden. */
	const downloadOpen = () =>
		waitFor(() =>
			expect(
				screen.getByRole('button', { name: m.doc_download() }).getAttribute('aria-expanded')
			).toBe('true')
		);

	it.each([
		['d', downloadOpen],
		['r', () => screen.findByRole('dialog', { name: m.reprocess_title() })],
		['p', () => screen.findByRole('dialog', { name: m.page_edit_title({ title: 'Scan' }) })]
	])('opens with %s what the buttons and the menu offer', async (key, opened) => {
		render(DocumentHeader, props());
		await userEvent.setup().keyboard(key);
		await opened();
	});

	it('puts the document in the trash with #, without asking, and goes back', async () => {
		fetchMock = fakeApi({ 'DELETE /api/v1/documents/doc-1': () => noContent() });
		vi.stubGlobal('fetch', fetchMock);
		const onleave = vi.fn();
		render(DocumentHeader, props({ onleave }));
		await userEvent.setup().keyboard('#');
		await waitFor(() => expect(onleave).toHaveBeenCalled());
		expect(screen.queryByRole('alertdialog')).toBeNull();
		expect(fetchMock).toHaveBeenCalledTimes(1);
		expect(goto).toHaveBeenCalledWith('/ui/documents', expect.anything());
	});

	it('leads nobody back who left while it went into the trash', async () => {
		const slow = held();
		fetchMock = fakeApi({ 'DELETE /api/v1/documents/doc-1': slow.route });
		vi.stubGlobal('fetch', fetchMock);
		const view = render(DocumentHeader, props());
		await userEvent.setup().keyboard('#');
		await waitFor(() => expect(slow.asked).toBe(1));
		view.unmount();
		slow.answer(noContent());
		await settled(fetchMock);
		expect(goto).not.toHaveBeenCalled();
	});

	it('asks before the trash over what is typed in the form', async () => {
		fetchMock = fakeApi({ 'DELETE /api/v1/documents/doc-1': () => noContent() });
		vi.stubGlobal('fetch', fetchMock);
		render(UnsavedGuard, { dirty: true });
		render(DocumentHeader, props());
		const user = userEvent.setup();
		await user.keyboard('#');
		await answerUnsaved(m.cancel());
		await left('alertdialog');
		expect(fetchMock).not.toHaveBeenCalled();

		await takeFromMenu(more(), new RegExp(m.trash_move()));
		await answerUnsaved(m.unsaved_discard());
		await waitFor(() => expect(goto).toHaveBeenCalledWith('/ui/documents', expect.anything()));
		expect(calls(fetchMock)).toEqual(['DELETE /api/v1/documents/doc-1']);
	});

	it('asks over what is typed in the form before an edit of the pages takes the document away', async () => {
		let edits = 0;
		fetchMock = fakeApi({
			'GET /api/v1/documents/doc-1/files': () => filesOf(),
			'POST /api/v1/documents/doc-1/edit': () => {
				edits += 1;
				return { documents: [], deleted: true, merged: [] };
			}
		});
		vi.stubGlobal('fetch', fetchMock);
		render(UnsavedGuard, { dirty: true });
		render(DocumentHeader, props({ document: { ...document(), page_count: 2 } as Document }));
		const user = userEvent.setup();
		await user.keyboard('p');
		await user.click(await screen.findByRole('button', { name: m.page_cut_after({ page: '1' }) }));
		await user.click(screen.getByRole('button', { name: m.page_edit_next_parts({ count: '2' }) }));
		// No part becomes its next version: the document goes.
		await user.click(screen.getAllByRole('button', { name: m.page_edit_new() })[0]);
		const apply = async () => {
			await user.click(screen.getByRole('button', { name: m.page_edit_apply() }));
			const summary = await screen.findByRole('dialog', { name: m.dryrun_title() });
			await user.click(within(summary).getByRole('button', { name: m.page_edit_apply() }));
		};
		await apply();
		await answerUnsaved(m.cancel());
		await left('dialog', m.dryrun_title());
		expect(edits).toBe(0);

		await apply();
		await answerUnsaved(m.unsaved_discard());
		await waitFor(() => expect(goto).toHaveBeenCalledWith('/ui/documents', expect.anything()));
		expect(edits).toBe(1);
	});

	it('stays with the document, and says why, when the trash does not take it', async () => {
		fetchMock = fakeApi({
			'DELETE /api/v1/documents/doc-1': () => problem(409, { detail: 'is being processed' })
		});
		vi.stubGlobal('fetch', fetchMock);
		const failure = vi.spyOn(toast, 'error');
		const onleave = vi.fn();
		render(DocumentHeader, props({ onleave }));
		await userEvent.setup().keyboard('#');
		await waitFor(() => expect(failure).toHaveBeenCalledExactlyOnceWith('is being processed'));
		await settled(fetchMock);
		expect(onleave).not.toHaveBeenCalled();
		expect(goto).not.toHaveBeenCalled();
	});

	it('goes to the document this one was merged into', async () => {
		const target = { id: 'doc-2', title: 'Vertrag', original_filename: 'vertrag.pdf' };
		fetchMock = fakeApi({
			'GET /api/v1/documents/doc-1/files': () => filesOf(),
			'GET /api/v1/documents/doc-2/files': () => filesOf(),
			'GET /api/v1/documents': () => ({ items: [listedOf(target)], next_cursor: null }),
			'POST /api/v1/documents/doc-1/edit': () => ({
				documents: [],
				deleted: true,
				merged: ['doc-1']
			})
		});
		vi.stubGlobal('fetch', fetchMock);
		const onmerged = vi.fn();
		const onchanged = vi.fn();
		render(DocumentHeader, props({ onmerged, onchanged }));
		const user = userEvent.setup();
		await user.keyboard('p');
		await takeFromMenu(
			await screen.findByRole('button', { name: m.page_edit_add() }),
			m.page_edit_add_document()
		);
		await user.click(await screen.findByRole('radio', { name: /Vertrag/ }));
		await user.click(screen.getByRole('button', { name: m.pick_document_add() }));
		await left('dialog', m.pick_document_title());
		await user.click(screen.getByRole('button', { name: m.page_edit_next() }));
		await choose(user, screen.getByRole('combobox', { name: m.merge_target() }), 'doc-2');
		await user.click(screen.getByRole('button', { name: m.page_edit_apply() }));
		const summary = await screen.findByRole('dialog', { name: m.dryrun_title() });
		await user.click(within(summary).getByRole('button', { name: m.page_edit_apply() }));
		await waitFor(() => expect(onmerged).toHaveBeenCalledExactlyOnceWith('doc-2'));
		expect(onchanged).not.toHaveBeenCalled();
	});

	it('opens no pages of a mail, which has none to edit', async () => {
		render(DocumentHeader, props({ document: { ...document(), media_type: 'message/rfc822' } }));
		await userEvent.setup().keyboard('p');
		expect(screen.queryByRole('dialog')).toBeNull();
	});

	it('let a reader download, nothing else', async () => {
		render(DocumentHeader, props({ document: { ...document(), access: 'read' } as Document }));
		const user = userEvent.setup();
		await user.keyboard('rp#');
		expect(screen.queryByRole('dialog')).toBeNull();
		expect(screen.queryByRole('alertdialog')).toBeNull();
		await user.keyboard('d');
		await downloadOpen();
	});
});

describe('resubmission and hidden', () => {
	const hidden = { since: '2026-01-08T09:00:00Z', by: null, rule_id: null, rule_version: null };

	beforeEach(() => {
		fetchMock = fakeApi({
			'GET /api/v1/documents/doc-1/resubmission': () => ({
				resubmission: null,
				rules: [{ id: 'resubmit', name: 'Wiedervorlage' }]
			}),
			...ruleDates(),
			'PUT /api/v1/documents/doc-1/hidden': () => noContent(),
			'DELETE /api/v1/documents/doc-1/hidden': () => noContent()
		});
		vi.stubGlobal('fetch', fetchMock);
	});

	const sent = () => calls(fetchMock).filter((call) => !call.startsWith('GET '));

	it('offers its editors "Wiedervorlegen" in the head, naming the rules that react to it', async () => {
		render(DocumentHeader, props({ document: document('ok') }));
		await userEvent.click(screen.getByRole('button', { name: m.document_resubmit() }));
		expect(
			await screen.findByText(m.resubmit_rules({ rules: quoted('Wiedervorlage') }))
		).toBeTruthy();
		expect(screen.queryByText(m.resubmit_no_rule(), { exact: false })).toBeNull();
	});

	it('asks anew with the note it has, and reads the document anew once it is set', async () => {
		const set = resubmissionOf({ day: '2099-01-15', note: 'Zahlung prüfen' });
		fetchMock = fakeApi({
			'GET /api/v1/documents/doc-1/resubmission': () => ({ resubmission: set, rules: [] }),
			...ruleDates(),
			'PUT /api/v1/documents/doc-1/resubmission': () => ({ resubmission: set, rules: [] })
		});
		vi.stubGlobal('fetch', fetchMock);
		const onchanged = vi.fn();
		const shown = { ...document('ok'), resubmission: set };
		render(DocumentHeader, props({ document: shown, onchanged }));
		await userEvent.click(screen.getByRole('button', { name: m.document_resubmit() }));
		const dialog = await screen.findByRole('dialog');
		const note = within(dialog).getByLabelText<HTMLInputElement>(m.resubmit_note());
		expect(note.value).toBe('Zahlung prüfen');
		await userEvent.click(within(dialog).getByRole('button', { name: m.document_resubmit() }));
		await waitFor(() => expect(onchanged).toHaveBeenCalledOnce());
		expect(await sentTo(fetchMock, 'PUT /api/v1/documents/doc-1/resubmission')).toEqual({
			day: '2099-01-15',
			note: 'Zahlung prüfen'
		});
	});

	it('hides a shown document from its menu', async () => {
		const onchanged = vi.fn();
		render(DocumentHeader, props({ document: document('ok'), onchanged }));
		await takeFromMenu(more(), m.document_hide());
		await waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(sent()).toEqual(['PUT /api/v1/documents/doc-1/hidden']);
	});

	it('says why a document could not be hidden or shown again, and claims no change', async () => {
		const refused = () => problem(409, { detail: 'is being processed' });
		fetchMock = fakeApi({
			'PUT /api/v1/documents/doc-1/hidden': refused,
			'DELETE /api/v1/documents/doc-1/hidden': refused
		});
		vi.stubGlobal('fetch', fetchMock);
		const failure = vi.spyOn(toast, 'error');
		const onchanged = vi.fn();
		for (const [since, name] of [
			[null, m.document_hide()],
			[hidden, m.document_unhide()]
		] as const) {
			failure.mockClear();
			const shown = { ...document('ok'), hidden: since };
			const { unmount } = render(DocumentHeader, props({ document: shown, onchanged }));
			await takeFromMenu(more(), name);
			await waitFor(() => expect(failure).toHaveBeenCalledExactlyOnceWith('is being processed'));
			await settled(fetchMock);
			unmount();
		}
		expect(onchanged).not.toHaveBeenCalled();
	});

	it('says of a hidden document since when, and its editors show it again from the menu or the banner', async () => {
		const onchanged = vi.fn();
		render(DocumentHeader, props({ document: { ...document('ok'), hidden }, onchanged }));
		const banner = screen.getByText(m.hidden_banner_title({ date: formatDate(hidden.since) }));
		expect(banner).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.document_unhide() }));
		await waitFor(() => expect(onchanged).toHaveBeenCalledTimes(1));
		await takeFromMenu(more(), m.document_unhide());
		await waitFor(() => expect(onchanged).toHaveBeenCalledTimes(2));
		expect(sent()).toEqual([
			'DELETE /api/v1/documents/doc-1/hidden',
			'DELETE /api/v1/documents/doc-1/hidden'
		]);
	});

	it('shows a reader the banner of a hidden document, and neither "Einblenden" nor "Wiedervorlegen"', () => {
		render(
			DocumentHeader,
			props({ document: { ...document('ok'), access: 'read' as const, hidden } })
		);
		expect(
			screen.getByText(m.hidden_banner_title({ date: formatDate(hidden.since) }))
		).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.document_unhide() })).toBeNull();
		expect(screen.queryByRole('button', { name: m.document_resubmit() })).toBeNull();
	});
});

describe('a document in the trash', () => {
	const trashed = (): Document => ({
		...document('ok'),
		trash: trashOf()
	});

	beforeEach(() => {
		fetchMock = fakeApi({
			'POST /api/v1/documents/doc-1/restore': () => json({ ...trashed(), trash: null }),
			'DELETE /api/v1/documents/trash/doc-1': () => noContent()
		});
		vi.stubGlobal('fetch', fetchMock);
	});

	it('is read only, says since when and until when, and is restored', async () => {
		const onchanged = vi.fn();
		render(DocumentHeader, props({ document: trashed(), onchanged }));
		expect(screen.getByText(m.trash_badge())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.doc_more() })).toBeNull();
		expect(screen.queryByRole('button', { name: m.move_title() })).toBeNull();
		const banner = screen.getByRole('status');
		expect(banner.textContent).toContain(m.trash_reason_deleted({ name: m.user_unknown() }));
		expect(within(banner).queryByRole('button', { name: m.trash_purge() })).toBeNull();
		// Its keys change nothing there.
		await userEvent.setup().keyboard('#');
		expect(fetchMock).not.toHaveBeenCalled();

		await userEvent.click(within(banner).getByRole('button', { name: m.trash_restore() }));
		await waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(calls(fetchMock)).toContain('POST /api/v1/documents/doc-1/restore');
	});

	it('is deleted for good by an admin, after asking', async () => {
		signIn('admin', { id: 'admin-1' });
		const onleave = vi.fn();
		render(DocumentHeader, props({ document: trashed(), onleave }));
		const user = userEvent.setup();
		await user.click(screen.getByRole('button', { name: m.trash_purge() }));
		const dialog = await screen.findByRole('alertdialog', { name: m.trash_purge_title() });
		expect(fetchMock).not.toHaveBeenCalled();
		await user.click(within(dialog).getByRole('button', { name: m.trash_purge() }));
		await waitFor(() => expect(onleave).toHaveBeenCalled());
		expect(calls(fetchMock)).toContain('DELETE /api/v1/documents/trash/doc-1');
	});
});
