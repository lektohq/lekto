import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { forgetParts, showPages } from '#lib/beam.svelte.ts';
import { quoted } from '#lib/i18n.ts';
import { TURNED } from '#lib/page-edit.ts';
import { m } from '#lib/paraglide/messages.js';
import { low, phone } from '#lib/phone.svelte.ts';
import { fakeApi, held, problem } from '#lib/testing/api.ts';
import PageEditor from './PageEditor.svelte';
import { documentOf, filesOf, versionOf } from '#lib/testing/documents.ts';
import { left, takeFromMenu } from '#lib/testing/layers.ts';
import { choose, optionsOf, selectedValue } from '#lib/testing/select.ts';
import { settled } from '#lib/testing/time.ts';
import { toast } from 'svelte-sonner';

// The Beam is the app's: here only what the editor hands it.
vi.mock('#lib/beam.svelte.ts', async (original) => ({
	...(await original<typeof import('#lib/beam.svelte.ts')>()),
	showPages: vi.fn(),
	forgetParts: vi.fn()
}));

const DOCUMENT = documentOf({ title: '2022/11', page_count: 3 });
const LONG = { ...DOCUMENT, page_count: 5 };

let sent: FormData | null = null;
let fetchMock: ReturnType<typeof fakeApi>;

beforeEach(() => {
	sent = null;
	fetchMock = fakeApi({
		'POST /api/v1/documents/doc-1/edit/pages': () => ({
			pages: ['data:image/webp;base64,AA==', 'data:image/webp;base64,AQ==']
		}),
		'POST /api/v1/documents/doc-1/edit': async (request) => {
			sent = await request.formData();
			return { documents: [], deleted: false, merged: [] };
		},
		'GET /api/v1/documents/doc-1/files': () =>
			filesOf({ versions: [versionOf(1, { current: false }), versionOf(2)] }),
		'GET /api/v1/documents/doc-2/files': () => filesOf(),
		'GET /api/v1/documents/doc-3/files': () => filesOf()
	});
	vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
	phone.override(null);
	low.override(null);
});

function open(onedited = vi.fn()) {
	render(PageEditor, { open: true, document: DOCUMENT, onedited });
	return onedited;
}

const page = (number: number) =>
	screen.getByRole('checkbox', { name: m.page_edit_page({ page: String(number) }) });
/** The pages on the stack, in its order, by their number in the document. */
const images = () =>
	screen
		.getAllByRole('checkbox')
		.map((box) => box.closest('label')?.querySelector('img')?.getAttribute('src')?.at(-1));
/** Those of them that are chosen. */
const chosenPages = () =>
	images().filter((_, index) => {
		const box = screen.getAllByRole('checkbox')[index] as HTMLInputElement;
		return box.checked;
	});
const parts = () => JSON.parse(String(sent?.get('parts')));
/** The question "Übernehmen" asks: the window of a document's form before saving. */
const summary = () => screen.getByRole('dialog', { name: m.dryrun_title() });
const agree = () => within(summary()).getByRole('button', { name: m.page_edit_apply() });
/** Its rows, each label and value. */
const rows = () =>
	[...summary().querySelectorAll('dt')].map((label) => [
		label.textContent?.trim(),
		label.nextElementSibling?.textContent?.replace(/\s+/g, ' ').trim()
	]);

/** "Übernehmen", then the question's. */
async function apply(user: ReturnType<typeof userEvent.setup>) {
	await user.click(screen.getByRole('button', { name: m.page_edit_apply() }));
	await user.click(agree());
}

describe('PageEditor', () => {
	it('shows the pages and has nothing to apply as they came', () => {
		open();
		expect(screen.getAllByRole('checkbox')).toHaveLength(3);
		expect(screen.getByRole('button', { name: m.page_edit_next() })).toHaveProperty(
			'disabled',
			true
		);
	});

	it.each([
		['under the title', false, false],
		['before the parts on a phone, whose bar has no line for it', true, false],
		['before the parts on a phone held sideways too', false, true]
	])('says how many pages there are %s', (_name, narrow, flat) => {
		phone.override(narrow);
		low.override(flat);
		open();
		const count = m.page_edit_pages({ count: '3' });
		const row = screen.getByRole('group', { name: m.page_edit_parts() });
		expect(within(row).queryAllByText(count)).toHaveLength(narrow || flat ? 1 : 0);
		const described = screen.queryAllByText(`${count} · ${m.page_edit_parts_one()}`);
		expect(described).toHaveLength(narrow || flat ? 0 : 1);
	});

	it('turns, cuts, and lets the chosen part replace the document', async () => {
		const user = userEvent.setup();
		const onedited = open();
		await user.click(page(3));
		const bar = screen.getByRole('region', { name: m.page_edit_chosen_one() });
		await user.click(within(bar).getByRole('button', { name: m.page_edit_turn_left() }));
		await user.click(screen.getByRole('button', { name: m.page_cut_after({ page: '1' }) }));
		expect(
			screen.getByText(
				// As the DOM's text is read: the no-break space of "S. 2–3" as a space.
				`${m.page_edit_part({ number: '2' })} · ${m.page_edit_part_pages({ first: '2', last: '3' })}`.replace(
					/\s+/g,
					' '
				)
			)
		).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.page_edit_next_parts({ count: 2 }) }));
		// The first part replaces it at first; the second takes over.
		const replaces = screen.getAllByRole('button', {
			name: m.page_edit_version()
		});
		await user.click(replaces[1]);
		// "Übernehmen" asks first: what becomes of each part, nothing sent yet.
		await user.click(screen.getByRole('button', { name: m.page_edit_apply() }));
		expect(sent).toBeNull();
		expect(within(summary()).getByText(m.page_edit_preview_hint())).toBeTruthy();
		expect(rows()).toEqual([
			[
				`${m.page_edit_part({ number: '1' })} · ${m.page_edit_part_page({ page: '1' })}`,
				m.page_edit_new()
			],
			[
				`${m.page_edit_part({ number: '2' })} · ${m.page_edit_part_pages({ first: '2', last: '3' })}`,
				`${m.page_edit_version_of({ version: '3', title: '2022/11' })} ${m.page_edit_kept_decisions()}`
			]
		]);
		expect(within(summary()).getByText(m.page_edit_inbox_two())).toBeTruthy();
		expect(agree().className).not.toContain('text-destructive');
		await user.click(agree());
		expect(parts()).toEqual([
			{ pages: [{ source: 0, page: 1, rotate: 0 }], replaces: false },
			{
				pages: [
					{ source: 0, page: 2, rotate: 0 },
					{ source: 0, page: 3, rotate: 270 }
				],
				replaces: true
			}
		]);
		expect(onedited).toHaveBeenCalledExactlyOnceWith('doc-1');
		await left('dialog', m.page_edit_title({ title: DOCUMENT.title }));
	});

	it('shows the first pages of a part as they are turned', async () => {
		const user = userEvent.setup();
		open();
		await user.click(page(2));
		await user.click(screen.getByRole('button', { name: m.page_edit_turn_left() }));
		await user.click(page(1));
		await user.click(screen.getByRole('button', { name: m.page_edit_turn_right() }));
		await user.click(screen.getByRole('button', { name: m.page_edit_next() }));
		const part = screen.getByRole('button', {
			name: m.beam_open_named({ title: m.page_edit_part({ number: '1' }) })
		});
		const turned = [...part.querySelectorAll('img')].map((image) => [
			image.getAttribute('src')?.at(-1),
			[TURNED[90], TURNED[180], TURNED[270]].filter((turn) => image.classList.contains(turn))
		]);
		// Page 2 was turned left, then right with page 1.
		expect(turned).toEqual([
			['2', []],
			['1', [TURNED[90]]]
		]);
	});

	it('starts afresh when it opens again: at the pages, the first part replacing the document', async () => {
		const user = userEvent.setup();
		const props = { document: DOCUMENT, onedited: vi.fn() };
		const shown = render(PageEditor, { open: true, ...props });
		const toParts = async () => {
			await user.click(screen.getByRole('button', { name: m.page_cut_after({ page: '1' }) }));
			await user.click(screen.getByRole('button', { name: m.page_edit_next_parts({ count: 2 }) }));
		};
		const replaces = () =>
			screen
				.getAllByRole('button', { name: m.page_edit_version() })
				.map((button) => button.getAttribute('aria-pressed'));
		await toParts();
		await user.click(screen.getAllByRole('button', { name: m.page_edit_version() })[1]);
		expect(replaces()).toEqual(['false', 'true']);
		await shown.rerender({ open: false, ...props });
		await shown.rerender({ open: true, ...props });
		expect(screen.getAllByRole('checkbox')).toHaveLength(3);
		await toParts();
		expect(replaces()).toEqual(['true', 'false']);
	});

	it('lets the first part replace the document where the one that did is gone', async () => {
		const user = userEvent.setup();
		open();
		await user.click(screen.getByRole('button', { name: m.page_cut_after({ page: '1' }) }));
		await user.click(screen.getByRole('button', { name: m.page_edit_next_parts({ count: 2 }) }));
		await user.click(screen.getAllByRole('button', { name: m.page_edit_version() })[1]);
		await user.click(screen.getByRole('button', { name: m.editor_back() }));
		// One part again, its first page turned.
		await user.click(screen.getByRole('button', { name: m.page_cut_after({ page: '1' }) }));
		await user.click(page(1));
		await user.click(screen.getByRole('button', { name: m.page_edit_turn_left() }));
		await user.click(screen.getByRole('button', { name: m.page_edit_next() }));
		await apply(user);
		expect(parts().map((part: { replaces: boolean }) => part.replaces)).toEqual([true]);
	});

	it('lets the Beam forget its parts when it closes', async () => {
		const shown = render(PageEditor, { open: true, document: DOCUMENT, onedited: vi.fn() });
		vi.mocked(forgetParts).mockClear();
		await shown.rerender({ open: false, document: DOCUMENT, onedited: vi.fn() });
		expect(forgetParts).toHaveBeenCalled();
	});

	it('lets go of the window when it closes in the middle of a press', async () => {
		const removed = vi.spyOn(window, 'removeEventListener');
		const { unmount } = render(PageEditor, {
			open: true,
			document: DOCUMENT,
			onedited: vi.fn()
		});
		const tile = page(1).closest('[data-page-tile]') as HTMLElement;
		await fireEvent.pointerDown(tile, { button: 0, pointerType: 'touch' });
		unmount();
		const gone = removed.mock.calls.map(([type]) => type);
		expect(gone).toEqual(expect.arrayContaining(['pointermove', 'pointerup', 'pointercancel']));
		removed.mockRestore();
	});

	it('chooses all pages or none from "Auswählen", the tools staying where they are', async () => {
		open();
		const bar = () => screen.getByRole('region', { name: /selected|gewählt/ });
		const tools = () =>
			within(bar())
				.getAllByRole('button')
				.map((button) => button.textContent?.trim());
		const before = tools();
		const choose = async (item: string) => {
			const chooser = within(bar()).getByRole('button', { name: m.bulk_mode() });
			await takeFromMenu(chooser, item);
		};
		await choose(m.page_edit_select_all());
		expect(screen.getByRole('region', { name: m.page_edit_chosen({ count: 3 }) })).toBeTruthy();
		// The count is said as it changes, also by "Alle wählen".
		expect(within(bar()).getByRole('status').textContent).toBe(m.page_edit_chosen({ count: 3 }));
		expect(tools()).toEqual(before);
		await choose(m.bulk_select_none());
		expect(screen.getByRole('region', { name: m.page_edit_none() })).toBeTruthy();
	});

	it('shows a page in the Beam among the parts as they are to be, by its eye or B', async () => {
		const user = userEvent.setup();
		open();
		await user.click(page(3));
		const bar = screen.getByRole('region', { name: m.page_edit_chosen_one() });
		await user.click(within(bar).getByRole('button', { name: m.page_edit_turn_right() }));
		await user.click(screen.getByRole('button', { name: m.page_cut_after({ page: '1' }) }));
		await user.click(
			screen.getByRole('button', {
				name: m.beam_open_named({ title: m.page_edit_page({ page: '3' }) })
			})
		);
		const [parts, index, , start] = vi.mocked(showPages).mock.lastCall!;
		expect(parts.map((part) => [part.title, part.meta])).toEqual([
			[m.page_edit_part({ number: '1' }), m.page_edit_part_page({ page: '1' })],
			[m.page_edit_part({ number: '2' }), m.page_edit_part_pages({ first: '2', last: '3' })]
		]);
		expect(parts[1].pages.map((shown) => shown.turn)).toEqual([0, 90]);
		expect([index, start]).toEqual([1, 2]);
		page(1).focus();
		await user.keyboard('b');
		expect(vi.mocked(showPages).mock.lastCall?.slice(1, 2)).toEqual([0]);
		expect(vi.mocked(showPages).mock.lastCall?.[3]).toBe(1);
		// In the second step a part is the button that shows it, saying what it becomes.
		await user.click(screen.getByRole('button', { name: m.page_edit_next_parts({ count: 2 }) }));
		await user.click(
			screen.getByRole('button', {
				name: m.beam_open_named({ title: m.page_edit_part({ number: '2' }) })
			})
		);
		const [shown, at] = vi.mocked(showPages).mock.lastCall!;
		expect(at).toBe(1);
		expect(shown[1].meta).toContain(m.page_edit_new());
	});

	it('deletes the document where no part replaces it, and says so first', async () => {
		const user = userEvent.setup();
		const onedited = open();
		await user.click(screen.getByRole('button', { name: m.page_cut_after({ page: '2' }) }));
		await user.click(screen.getByRole('button', { name: m.page_edit_next_parts({ count: 2 }) }));
		await user.click(screen.getAllByRole('button', { name: m.page_edit_new() })[0]);
		// Back to the pages and on again keeps the stack.
		await user.click(screen.getByRole('button', { name: m.editor_back() }));
		expect(screen.getAllByRole('checkbox')).toHaveLength(3);
		await user.click(screen.getByRole('button', { name: m.page_edit_next_parts({ count: 2 }) }));
		await user.click(screen.getByRole('button', { name: m.page_edit_apply() }));
		expect(rows().at(-1)).toEqual([
			m.page_edit_to_trash(),
			`${quoted('2022/11')} ${m.page_edit_gone_lost()}`
		]);
		// The original is lost: the summary's "Übernehmen" is red.
		expect(agree().className).toContain('text-destructive');
		await user.click(agree());
		expect(parts().map((part: { replaces: boolean }) => part.replaces)).toEqual([false, false]);
		// No document to show after it.
		expect(onedited).toHaveBeenCalledExactlyOnceWith(null);
	});

	it('sends nothing when the summary is cancelled, and keeps it open on an error', async () => {
		const user = userEvent.setup();
		const onedited = open();
		await user.click(screen.getByRole('button', { name: m.page_cut_after({ page: '1' }) }));
		await user.click(screen.getByRole('button', { name: m.page_edit_next_parts({ count: 2 }) }));
		await user.click(screen.getByRole('button', { name: m.page_edit_apply() }));
		await user.click(within(summary()).getByRole('button', { name: m.cancel() }));
		await left('dialog', m.dryrun_title());
		expect(sent).toBeNull();
		// Still the parts, as they were.
		expect(screen.getAllByRole('button', { name: m.page_edit_version() })).toHaveLength(2);
		fetchMock = fakeApi({
			'POST /api/v1/documents/doc-1/edit': () => problem(409, { detail: 'Being processed.' })
		});
		vi.stubGlobal('fetch', fetchMock);
		await apply(user);
		expect(await within(summary()).findByText('Being processed.')).toBeTruthy();
		expect(onedited).not.toHaveBeenCalled();
	});

	it('sends the file its pages were shown of, not one that came meanwhile, and says why it was refused', async () => {
		const user = userEvent.setup();
		const shown = render(PageEditor, { open: true, document: DOCUMENT, onedited: vi.fn() });
		await user.click(page(3));
		await user.click(screen.getByRole('button', { name: m.page_edit_remove() }));
		// Another version meanwhile, with more pages: the stack stays the one the person works on.
		const now = { ...DOCUMENT, sha256: 'd'.repeat(64), page_count: 5 };
		await shown.rerender({ open: true, document: now, onedited: vi.fn() });
		await user.click(screen.getByRole('button', { name: m.page_edit_next() }));
		await user.click(screen.getByRole('button', { name: m.page_edit_apply() }));
		expect(rows().at(-1)).toEqual([
			m.page_edit_removed(),
			`${m.page_edit_pages_one()} ${m.page_edit_removed_kept_one()}`
		]);
		fetchMock = fakeApi({
			'POST /api/v1/documents/doc-1/edit': async (request) => {
				sent = await request.formData();
				return problem(409, {
					detail: 'changed',
					code: 'pages_changed_meanwhile',
					params: { document: DOCUMENT.title }
				});
			}
		});
		vi.stubGlobal('fetch', fetchMock);
		await user.click(agree());
		expect(
			await within(summary()).findByText(
				m.reason_pages_changed_meanwhile({ document: DOCUMENT.title })
			)
		).toBeTruthy();
		expect(JSON.parse(String(sent?.get('originals')))).toEqual({ 'doc-1': DOCUMENT.sha256 });
	});

	it('names the pages removed and the number after the last version, whatever is free below it', async () => {
		const user = userEvent.setup();
		fetchMock = fakeApi({
			'GET /api/v1/documents/doc-1/files': () =>
				filesOf({ versions: [versionOf(1, { current: false }), versionOf(3)] })
		});
		vi.stubGlobal('fetch', fetchMock);
		open();
		await user.click(page(1));
		await user.click(page(2));
		await user.click(screen.getByRole('button', { name: m.page_edit_remove() }));
		await user.click(screen.getByRole('button', { name: m.page_edit_next() }));
		await user.click(screen.getByRole('button', { name: m.page_edit_apply() }));
		expect(rows()).toEqual([
			[
				`${m.page_edit_part({ number: '1' })} · ${m.page_edit_part_page({ page: '1' })}`,
				`${m.page_edit_version_of({ version: '4', title: '2022/11' })} ${m.page_edit_kept_decisions()}`
			],
			[m.page_edit_removed(), `${m.page_edit_pages({ count: '2' })} ${m.page_edit_removed_kept()}`]
		]);
	});

	it('puts the pages of a file on no stack but the one it was added to', async () => {
		const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
		const user = userEvent.setup();
		const slow = held();
		fetchMock = fakeApi({
			'POST /api/v1/documents/doc-1/edit/pages': slow.route,
			'GET /api/v1/documents/doc-1/files': () => filesOf()
		});
		vi.stubGlobal('fetch', fetchMock);
		const props = { document: DOCUMENT, onedited: vi.fn() };
		const shown = render(PageEditor, { open: true, ...props });
		const picker = () => document.body.querySelector<HTMLInputElement>('input[type=file]')!;
		const add = () => screen.getByRole('button', { name: m.page_edit_add() });
		await user.upload(picker(), new File(['%PDF-1.7'], 'late.pdf', { type: 'application/pdf' }));
		// One file at a time: the next waits until this one is read.
		expect(add()).toHaveProperty('disabled', true);
		await shown.rerender({ open: false, ...props });
		await shown.rerender({ open: true, ...props });
		// The new stack can take a file at once.
		expect(add()).toHaveProperty('disabled', false);
		slow.answer({ pages: ['data:image/webp;base64,AA=='] });
		await settled(fetchMock);
		expect(screen.getAllByRole('checkbox')).toHaveLength(3);
		expect(success).not.toHaveBeenCalled();
	});

	it('says why a file could not be read, and takes the next one', async () => {
		const failure = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const user = userEvent.setup();
		fetchMock = fakeApi({
			'POST /api/v1/documents/doc-1/edit/pages': () => problem(422, { detail: 'No PDF.' }),
			'GET /api/v1/documents/doc-1/files': () => filesOf()
		});
		vi.stubGlobal('fetch', fetchMock);
		open();
		const picker = document.body.querySelector<HTMLInputElement>('input[type=file]')!;
		await user.upload(picker, new File(['?'], 'broken.pdf', { type: 'application/pdf' }));
		await waitFor(() => expect(failure).toHaveBeenCalledExactlyOnceWith('No PDF.'));
		expect(screen.getAllByRole('checkbox')).toHaveLength(3);
		const add = screen.getByRole('button', { name: m.page_edit_add() });
		await waitFor(() => expect(add).toHaveProperty('disabled', false));
	});

	it('adds a range to the pages chosen before', async () => {
		const user = userEvent.setup();
		render(PageEditor, { open: true, document: LONG, onedited: vi.fn() });
		await user.click(page(1));
		await user.click(page(3));
		await user.keyboard('{Shift>}');
		await user.click(page(5));
		await user.keyboard('{/Shift}');
		expect(chosenPages()).toEqual(['1', '3', '4', '5']);
	});

	it('leaves no page chosen that a part of its own took, nor one an undone step brought', async () => {
		const user = userEvent.setup();
		open();
		await user.click(page(2));
		await user.click(screen.getByRole('button', { name: m.page_edit_split_short() }));
		expect(screen.getByRole('region', { name: m.page_edit_none() })).toBeTruthy();
		const picker = document.body.querySelector<HTMLInputElement>('input[type=file]')!;
		await user.upload(picker, new File(['%PDF-1.7'], 'more.pdf', { type: 'application/pdf' }));
		// The pages it brought are chosen.
		await screen.findByRole('region', { name: m.page_edit_chosen({ count: 2 }) });
		await user.click(screen.getByRole('button', { name: m.page_edit_undo() }));
		expect(screen.getAllByRole('checkbox')).toHaveLength(3);
		expect(screen.getByRole('region', { name: m.page_edit_none() })).toBeTruthy();
	});

	it('sends no file whose pages all left the stack', async () => {
		const user = userEvent.setup();
		open();
		const picker = document.body.querySelector<HTMLInputElement>('input[type=file]')!;
		await user.upload(picker, new File(['%PDF-1.7'], 'more.pdf', { type: 'application/pdf' }));
		await screen.findByRole('region', { name: m.page_edit_chosen({ count: 2 }) });
		await user.click(screen.getByRole('button', { name: m.page_edit_remove() }));
		await user.click(screen.getByRole('button', { name: m.page_cut_after({ page: '1' }) }));
		await user.click(screen.getByRole('button', { name: m.page_edit_next_parts({ count: 2 }) }));
		const appended = vi.spyOn(FormData.prototype, 'append');
		await apply(user);
		await waitFor(() => expect(sent).not.toBeNull());
		const names = appended.mock.calls.map(([name]) => name);
		appended.mockRestore();
		expect(names).toContain('parts');
		expect(names).not.toContain('files');
	});

	describe('dragging', () => {
		const tiles = () => [...document.querySelectorAll<HTMLElement>('[data-page-tile]')];
		/** The middle of the page at `place`, in a row of pages 100 px wide. */
		const at = (place: number) => ({ clientX: place * 100 - 50, clientY: 50 });

		function row() {
			render(PageEditor, { open: true, document: LONG, onedited: vi.fn() });
			for (const tile of tiles()) {
				tile.getBoundingClientRect = () => new DOMRect(tiles().indexOf(tile) * 100, 0, 100, 100);
			}
		}

		/** Takes the page at `from` past the middle of the one at `to`; the browser clicks it then. */
		async function drag(from: number, to: number) {
			const tile = tiles()[from - 1];
			const beyond = { ...at(to), clientX: at(to).clientX + 20 };
			await fireEvent.pointerDown(tile, { button: 0, ...at(from) });
			await fireEvent.pointerMove(window, beyond);
			await fireEvent.pointerUp(window, beyond);
			await fireEvent.click(tile);
		}

		it('moves the chosen pages together, and keeps them chosen', async () => {
			const user = userEvent.setup();
			row();
			await user.click(page(1));
			await user.click(page(2));
			await drag(1, 3);
			expect(images()).toEqual(['3', '1', '2', '4', '5']);
			expect(chosenPages()).toEqual(['1', '2']);
		});

		it('moves a page that is not chosen alone, and chooses it not', async () => {
			const user = userEvent.setup();
			row();
			await user.click(page(2));
			await drag(4, 1);
			expect(images()).toEqual(['1', '4', '2', '3', '5']);
			expect(chosenPages()).toEqual(['2']);
		});
	});

	it('moves the chosen pages without dragging: by one place, or to any', async () => {
		const user = userEvent.setup();
		open();
		const move = () => screen.getByRole('button', { name: m.page_edit_move() });
		expect(move()).toHaveProperty('disabled', true);
		await user.click(page(3));
		await takeFromMenu(move(), m.page_edit_move_front());
		expect(images()).toEqual(['1', '3', '2']);
		// Still chosen, for the next step.
		await takeFromMenu(move(), m.page_edit_move_back());
		expect(images()).toEqual(['1', '2', '3']);
		await takeFromMenu(move(), m.page_edit_move_to());
		const ask = await screen.findByRole('dialog', { name: m.page_edit_move_title_one() });
		const place = within(ask).getByLabelText(m.page_edit_move_where());
		expect((await optionsOf(place)).map(({ label }) => label)).toEqual([
			m.page_edit_move_start(),
			m.page_edit_move_after({ page: '1' }),
			m.page_edit_move_after({ page: '2' })
		]);
		await user.click(within(ask).getByRole('button', { name: m.page_edit_move() }));
		await left('dialog', m.page_edit_move_title_one());
		expect(images()).toEqual(['3', '1', '2']);
	});

	it('asks before Escape loses the work on the pages, while there is something to undo', async () => {
		const user = userEvent.setup();
		open();
		await user.click(screen.getByRole('button', { name: m.page_cut_after({ page: '1' }) }));
		await user.keyboard('{Escape}');
		const question = () => screen.getByRole('alertdialog', { name: m.unsaved_title() });
		await user.click(within(question()).getByRole('button', { name: m.cancel() }));
		await left('alertdialog', m.unsaved_title());
		// The cut stands: two parts.
		expect(screen.getByRole('button', { name: m.page_edit_next_parts({ count: 2 }) })).toBeTruthy();

		await user.click(screen.getByRole('button', { name: m.page_edit_undo() }));
		// Choosing a page is no work on it.
		await user.click(page(2));
		await user.keyboard('{Escape}');
		await left('dialog', m.page_edit_title({ title: DOCUMENT.title }));
		expect(screen.queryByRole('alertdialog')).toBeNull();
	});

	it('tells who left meanwhile what became of it, and leads nobody back', async () => {
		const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
		const failure = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const onedited = vi.fn();
		const done = { documents: [], deleted: false, merged: [] };
		for (const answer of [done, problem(409, { detail: 'Being processed.' })]) {
			const slow = held();
			fetchMock = fakeApi({
				'POST /api/v1/documents/doc-1/edit': slow.route,
				'GET /api/v1/documents/doc-1/files': () => filesOf()
			});
			vi.stubGlobal('fetch', fetchMock);
			const user = userEvent.setup();
			const view = render(PageEditor, { open: true, document: DOCUMENT, onedited });
			await user.click(screen.getByRole('button', { name: m.page_cut_after({ page: '1' }) }));
			await user.click(screen.getByRole('button', { name: m.page_edit_next_parts({ count: 2 }) }));
			await apply(user);
			view.unmount();
			slow.answer(answer);
			await settled(fetchMock);
		}
		expect(onedited).not.toHaveBeenCalled();
		expect(success).toHaveBeenCalledExactlyOnceWith(m.page_edit_done());
		expect(failure).toHaveBeenCalledExactlyOnceWith('Being processed.');
	});

	it('moves a page with Ctrl and an arrow, and undoes it', async () => {
		const user = userEvent.setup();
		open();
		page(1).focus();
		await user.keyboard('{Control>}{ArrowRight}{/Control}');
		const names = () =>
			screen
				.getAllByRole('checkbox')
				.map((box) => box.closest('label')?.querySelector('img')?.getAttribute('src'));
		expect(names()[1]).toContain('/pages/1');
		await user.click(screen.getByRole('button', { name: m.page_edit_undo() }));
		expect(names()[0]).toContain('/pages/1');
	});

	it('cuts after a page by Enter, and goes on by Ctrl+Enter, the cut kept', async () => {
		const user = userEvent.setup();
		open();
		page(1).focus();
		await user.keyboard('{Enter}');
		expect(screen.getByRole('button', { name: m.page_edit_next_parts({ count: 2 }) })).toBeTruthy();
		// The focus stays on the page, where it stands in this editor.
		fireEvent.keyDown(page(1), { key: 'Enter', ctrlKey: true });
		expect(await screen.findByRole('button', { name: m.page_edit_apply() })).toBeTruthy();
		expect(screen.getAllByRole('button', { name: m.page_edit_version() })).toHaveLength(2);
	});

	it('adds the pages of a file after the chosen page and sends the file along', async () => {
		// What goes into the form is checked, not what reaches the fake API.
		const appended = vi.spyOn(FormData.prototype, 'append');
		const user = userEvent.setup();
		open();
		await user.click(page(1));
		const picker = document.body.querySelector<HTMLInputElement>('input[type=file]');
		const file = new File(['%PDF-1.7'], 'forgotten.pdf', { type: 'application/pdf' });
		await user.upload(picker!, file);
		expect(await screen.findAllByRole('checkbox')).toHaveLength(5);
		await user.click(screen.getByRole('button', { name: m.page_edit_next() }));
		await apply(user);
		const fields = appended.mock.calls.filter(([name]) => name !== 'file');
		const [, text] = fields.find(([name]) => name === 'parts')!;
		const picks = JSON.parse(String(text))[0].pages.map(
			(pick: { source: number; page: number }) => `${pick.source}:${pick.page}`
		);
		expect(picks).toEqual(['0:1', '1:1', '1:2', '0:2', '0:3']);
		expect(fields.find(([name]) => name === 'files')?.[1]).toBe(file);
		appended.mockRestore();
	});

	it('merges documents: marks their pages, needs a part for the target, sends the documents', async () => {
		const user = userEvent.setup();
		const scan = { id: 'doc-2', title: 'scan_0412', page_count: 2, sha256: 'b'.repeat(64) };
		const onedited = vi.fn();
		render(PageEditor, { open: true, document: DOCUMENT, mergeWith: [scan], onedited });
		expect(screen.getByText(m.merge_title({ count: '2' }))).toBeTruthy();
		expect(screen.getByText(m.page_edit_source({ mark: 'B', title: 'scan_0412' }))).toBeTruthy();
		const from = screen.getByRole('checkbox', {
			name: m.page_edit_page_from({ page: '4', title: 'scan_0412' })
		});
		expect(from.closest('label')?.textContent).toContain('B');
		// The scan's first page goes (its blank back, say).
		await user.click(from);
		await user.click(
			within(screen.getByRole('region', { name: m.page_edit_chosen_one() })).getByRole('button', {
				name: m.page_edit_remove()
			})
		);
		await user.click(screen.getByRole('button', { name: m.page_edit_next() }));
		// Without a part that continues a document, nothing is merged.
		await user.click(screen.getByRole('button', { name: m.page_edit_new() }));
		expect(screen.getByText(m.merge_needs_target())).toBeTruthy();
		expect(screen.getByRole('button', { name: m.page_edit_apply() })).toHaveProperty(
			'disabled',
			true
		);
		await user.click(screen.getByRole('button', { name: m.page_edit_version() }));
		expect(screen.queryByText(m.merge_needs_target())).toBeNull();
		await user.click(screen.getByRole('button', { name: m.page_edit_apply() }));
		// The scan's version comes along before the merged one: 2 + 1, then 4.
		expect(rows()).toEqual([
			[
				`${m.page_edit_part({ number: '1' })} · ${m.page_edit_part_pages({ first: '1', last: '4' })}`,
				`${m.page_edit_version_of({ version: '4', title: '2022/11' })} ${m.page_edit_kept_decisions()}`
			],
			[m.page_edit_removed(), `${m.page_edit_pages_one()} ${m.page_edit_removed_kept_one()}`],
			[m.page_edit_to_trash(), `${quoted('scan_0412')} ${m.merge_moved({ target: '2022/11' })}`]
		]);
		// Its versions stay: no red.
		expect(agree().className).not.toContain('text-destructive');
		await user.click(agree());
		expect(parts()).toEqual([
			{
				pages: [
					{ source: 0, page: 1, rotate: 0 },
					{ source: 0, page: 2, rotate: 0 },
					{ source: 0, page: 3, rotate: 0 },
					{ source: 1, page: 2, rotate: 0 }
				],
				replaces: true
			}
		]);
		expect(JSON.parse(String(sent?.get('documents')))).toEqual(['doc-2']);
		expect(sent?.get('target')).toBeNull();
		expect(JSON.parse(String(sent?.get('originals')))).toEqual({
			'doc-1': DOCUMENT.sha256,
			'doc-2': scan.sha256
		});
		expect(onedited).toHaveBeenCalledWith('doc-1');
	});

	it('continues the document chosen, asks for it again once its pages are gone', async () => {
		const user = userEvent.setup();
		const other = (id: string, title: string) => ({
			id,
			title,
			page_count: 1,
			sha256: id.at(-1)!.repeat(64)
		});
		const onedited = vi.fn();
		render(PageEditor, {
			open: true,
			document: DOCUMENT,
			mergeWith: [other('doc-2', 'scan_0412'), other('doc-3', 'scan_0413')],
			onedited
		});
		const next = () => user.click(screen.getByRole('button', { name: m.page_edit_next() }));
		const target = () => screen.getByRole('combobox', { name: m.merge_target() });
		await next();
		await choose(user, target(), 'doc-2');
		await user.click(screen.getByRole('button', { name: m.editor_back() }));
		// Its page leaves the stack: it can be continued no more.
		const gone = m.page_edit_page_from({ page: '4', title: 'scan_0412' });
		await user.click(screen.getByRole('checkbox', { name: gone }));
		await user.click(screen.getByRole('button', { name: m.page_edit_remove() }));
		await next();
		expect(selectedValue(target())).toBe('doc-1');
		await choose(user, target(), 'doc-3');
		await apply(user);
		await waitFor(() => expect(onedited).toHaveBeenCalledExactlyOnceWith('doc-3'));
		expect(sent?.get('target')).toBe('doc-3');
		expect(JSON.parse(String(sent?.get('documents')))).toEqual(['doc-3']);
	});

	it('merges documents of one title: the question names each of them', async () => {
		const user = userEvent.setup();
		// A title pattern gives the same title to every statement of a month.
		const same = (id: string) => ({
			id,
			title: 'Kontoauszug 2026-03',
			page_count: 1,
			sha256: 'c'.repeat(64)
		});
		render(PageEditor, {
			open: true,
			document: DOCUMENT,
			mergeWith: [same('doc-2'), same('doc-3')],
			onedited: vi.fn()
		});
		await user.click(screen.getByRole('button', { name: m.page_edit_next() }));
		await user.click(screen.getByRole('button', { name: m.page_edit_apply() }));

		const title = quoted('Kontoauszug 2026-03');
		expect(rows().at(-1)).toEqual([
			m.page_edit_to_trash(),
			`${title}${title} ${m.merge_moved({ target: '2022/11' })}`
		]);
	});

	it('merges no document whose pages all left the stack', async () => {
		const user = userEvent.setup();
		const scan = { id: 'doc-2', title: 'scan_0412', page_count: 2, sha256: 'b'.repeat(64) };
		render(PageEditor, { open: true, document: DOCUMENT, mergeWith: [scan], onedited: vi.fn() });
		for (const number of [4, 5]) {
			await user.click(
				screen.getByRole('checkbox', {
					name: m.page_edit_page_from({ page: '4', title: 'scan_0412' })
				})
			);
			await user.click(
				within(screen.getByRole('region', { name: m.page_edit_chosen_one() })).getByRole('button', {
					name: m.page_edit_remove()
				})
			);
			expect(screen.getAllByRole('checkbox')).toHaveLength(8 - number);
		}
		expect(screen.getByText(m.page_edit_title({ title: '2022/11' }))).toBeTruthy();
		expect(screen.queryByText(m.page_edit_source({ mark: 'B', title: 'scan_0412' }))).toBeNull();
		// The document's own pages as they came: nothing to apply, nothing merged.
		expect(screen.getByRole('button', { name: m.page_edit_next() })).toHaveProperty(
			'disabled',
			true
		);
	});
});
