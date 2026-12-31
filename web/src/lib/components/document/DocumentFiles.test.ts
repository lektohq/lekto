import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import { calls, fakeApi, held, inTurn, problem, sentTo } from '#lib/testing/api.ts';
import {
	documentOf,
	filesOf,
	metadataOf,
	processingOf,
	versionOf,
	changedOf
} from '#lib/testing/documents.ts';
import { streamEvents } from '#lib/testing/events.ts';
import { openMenu } from '#lib/testing/layers.ts';
import { goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import { nodeState } from '#lib/testing/pipeline.ts';
import { signIn } from '#lib/testing/session.ts';
import { session } from '#lib/session.svelte.ts';
import DocumentHeader from './DocumentHeader.svelte';
import { formatDate, formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { localMinute } from '#lib/file-passport.ts';
import DocumentFiles from './DocumentFiles.svelte';
import { fixedDate, settled } from '#lib/testing/time.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

let fetchMock = fakeApi();

const SHA = 'a'.repeat(64);
const PASSPORT = metadataOf({
	pdf_version: '1.4',
	pages: 2,
	entries: [{ source: 'info', key: 'Producer', value: 'Scanner 2.1' }]
});
const FILES = filesOf({
	added: '2026-07-03T08:40:36Z',
	modified: '2026-07-07T10:12:00Z',
	original_filename: 'scan-2026-07-03.pdf',
	page_count: 2,
	original: { size: 10_812_334, sha256: SHA, metadata: PASSPORT },
	versions: [
		versionOf(1, {
			original_filename: 'scan-2026-07-03.pdf',
			created_at: '2026-07-03T08:40:36Z'
		})
	]
});
let files = FILES;

beforeEach(() => {
	files = FILES;
	fetchMock = fakeApi({
		'GET /api/v1/documents/doc-1/files': () => files,
		'PATCH /api/v1/documents/doc-1': () => changedOf(documentOf({ id: 'doc-1' }))
	});
	vi.stubGlobal('fetch', fetchMock);
	signIn('user', { id: 'user-1' });
});
afterEach(() => session.clear());

/** That the life of the document shows `names` as its steps, in this order. */
function expectSteps(steps: HTMLElement[], names: string[]) {
	expect(steps).toHaveLength(names.length);
	for (const [index, name] of names.entries()) {
		expect(within(steps[index]).getByText(name)).toBeTruthy();
	}
}

describe('DocumentFiles', () => {
	it('tells the life of the file and shows the original’s passport, without an archive yet', async () => {
		const original = {
			...FILES.original,
			metadata: metadataOf({
				...PASSPORT,
				entries: [
					{ source: 'info', key: 'Producer', value: 'Scanner 2.1' },
					{ source: 'info', key: 'CreationDate', value: "D:20260702173000+02'00'" }
				]
			})
		};
		files = { ...FILES, original };
		render(DocumentFiles, { documentId: 'doc-1' });
		const life = within(await screen.findByRole('region', { name: m.files_life() })).getByRole(
			'list'
		);
		expectSteps(within(life).getAllByRole('listitem'), [
			m.files_step_created(),
			m.files_step_added(),
			m.files_step_modified()
		]);
		expect(within(life).getByText(m.files_step_sender())).toBeTruthy();
		const passport = screen.getByRole('article', { name: m.files_original() });
		expect(within(passport).getByText(/10[.,]8\s?MB/)).toBeTruthy();
		expect(within(passport).getByText('PDF 1.4')).toBeTruthy();
		expect(within(passport).getByText(`${'a'.repeat(16)}…${'a'.repeat(8)}`)).toBeTruthy();
		expect(within(passport).getByRole('img', { name: m.files_fingerprint() })).toBeTruthy();
		expect(within(passport).getByText(m.files_made_with())).toBeTruthy();
		expect(within(passport).getAllByText('Scanner 2.1').length).toBeGreaterThan(0);
		expect(within(passport).getByRole('button', { name: m.files_copy_hash() })).toBeTruthy();
		const archive = screen.getByRole('region', { name: m.files_archive() });
		expect(within(archive).getByText(m.files_no_archive())).toBeTruthy();
		// Read once, not again for the same document.
		await settled(fetchMock);
		expect(calls(fetchMock)).toEqual(['GET /api/v1/documents/doc-1/files']);
	});

	it('lists every entry of the file chosen, to search, in columns that keep their width', async () => {
		const user = userEvent.setup();
		const archive = {
			size: 12_000_000,
			sha256: 'b'.repeat(64),
			metadata: metadataOf({
				...PASSPORT,
				pdfa: '2B',
				entries: [{ source: 'xmp', key: 'pdfaid:part', value: '2' }]
			})
		};
		files = { ...FILES, archive };
		render(DocumentFiles, { documentId: 'doc-1' });
		const table = await screen.findByRole('table');
		expect(table.querySelectorAll('col')).toHaveLength(3);
		expect(within(table).getByText('Producer')).toBeTruthy();
		// As the DOM's text is read: the no-break space before "%" as a space.
		expect(
			screen.getByText(m.files_size_more({ percent: '11' }).replace(/\s+/g, ' '))
		).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.files_archive() }));
		expect(within(table).getByText('pdfaid:part')).toBeTruthy();
		expect(within(table).queryByText('Producer')).toBeNull();
		// By the name of an entry as well as by its value.
		const search = screen.getByLabelText(m.files_search());
		await user.type(search, 'PDFAID');
		expect(within(table).getByText('pdfaid:part')).toBeTruthy();
		await user.clear(search);
		await user.type(search, 'nichts');
		expect(within(table).getByText(m.assignment_none_found())).toBeTruthy();
	});

	it('says of an archive a few bytes larger that it is as large as the original', async () => {
		files = { ...FILES, archive: { ...FILES.original, size: FILES.original.size + 100 } };
		render(DocumentFiles, { documentId: 'doc-1' });
		expect(await screen.findByText(m.files_size_same())).toBeTruthy();
	});

	it('ends the life with a review still to come, and says how long lay between the steps', async () => {
		fixedDate('2026-07-09T10:12:00Z');
		files = FILES;
		render(DocumentFiles, {
			documentId: 'doc-1',
			document: documentOf({
				lane: 'yellow',
				first_lane: 'yellow',
				confirmed_at: null,
				channel: 'web',
				processing: processingOf({ status: 'review', nodes: [] })
			})
		});
		const life = within(await screen.findByRole('region', { name: m.files_life() })).getByRole(
			'list'
		);
		const steps = within(life).getAllByRole('listitem');
		expectSteps(steps, [m.files_step_added(), m.files_step_modified(), m.files_step_confirmed()]);
		const review = steps.at(-1)!;
		expect(within(review).getByText(m.files_step_pending())).toBeTruthy();
		expect(review.querySelector('time')).toBeNull();
		const days = (value: number) =>
			m.files_gap_after({
				duration: formatNumber(value, { style: 'unit', unit: 'day', unitDisplay: 'long' })
			});
		// Received to changed: four days; the review to come says since when instead.
		expect(within(steps[1]).getByText(days(4))).toBeTruthy();
		expect(within(review).queryByText(days(2))).toBeNull();
		expect(
			within(review).getByText(
				m.files_step_since({ date: formatDate(FILES.added, { dateStyle: 'medium' }) })
			)
		).toBeTruthy();
	});

	it('says how the first processing ended, whatever a person decided since', async () => {
		files = FILES;
		const document = documentOf({
			lane: 'green',
			first_lane: 'yellow',
			confirmed_at: '2026-07-04T09:00:00Z',
			channel: 'web',
			processing: processingOf({ run: 2, nodes: [] })
		});
		const { rerender } = render(DocumentFiles, { documentId: 'doc-1', document });
		const label = await screen.findByText(m.files_first_lane());
		expect(label.tagName).toBe('DT');
		expect(label.nextElementSibling?.textContent?.trim()).toBe(m.files_first_lane_yellow());
		await rerender({ documentId: 'doc-1', document: { ...document, first_lane: null } });
		expect(screen.queryByText(m.files_first_lane())).toBeNull();
	});

	it.each([
		['migration', m.files_step_taken_over(), m.files_step_taken_over()],
		['web', m.files_step_lekto(), m.files_step_by_hand()]
	] as const)(
		'tells who received and who reviewed a document from the channel %s',
		async (channel, received, reviewed) => {
			render(DocumentFiles, {
				documentId: 'doc-1',
				document: documentOf({
					channel,
					confirmed_at: '2026-10-14T08:49:05Z',
					processing: processingOf({ nodes: [nodeState('file')] })
				})
			});
			const step = async (name: string) =>
				(await screen.findByText(name)).closest('li')?.textContent ?? '';
			expect(await step(m.files_step_added())).toContain(received);
			expect(await step(m.files_step_confirmed())).toContain(reviewed);
		}
	);

	it('sets anew when the document came in, at its milestone', async () => {
		const onchanged = vi.fn();
		render(DocumentFiles, { documentId: 'doc-1', editable: true, onchanged });
		await userEvent.click(await screen.findByRole('button', { name: m.files_received_edit() }));
		// The popover counts as hidden here; its name is read by hand.
		const dialog = await screen.findByRole('dialog', { hidden: true });
		const title = globalThis.document.getElementById(dialog.getAttribute('aria-labelledby')!);
		expect(title?.textContent).toBe(m.files_received_label());
		const field = within(dialog).getByLabelText(m.files_received_label()) as HTMLInputElement;
		expect(field.value).toBe(localMinute(new Date(FILES.added)));
		await userEvent.clear(field);
		await userEvent.type(field, '2026-06-30T09:15');
		await userEvent.click(within(dialog).getByText(m.save()));
		await waitFor(() => expect(onchanged).toHaveBeenCalledOnce());
		expect(await sentTo(fetchMock, 'PATCH /api/v1/documents/doc-1')).toEqual({
			created_at: new Date('2026-06-30T09:15').toISOString()
		});
	});

	it('offers no pencil to someone who may not change the document', async () => {
		files = FILES;
		render(DocumentFiles, { documentId: 'doc-1' });
		await screen.findByRole('region', { name: m.files_life() });
		expect(screen.queryByRole('button', { name: m.files_received_edit() })).toBeNull();
	});

	it('keeps the files, the problem above, when they cannot be read anew', async () => {
		fetchMock = fakeApi({
			'GET /api/v1/documents/doc-1/files': inTurn(
				() => FILES,
				() => problem(500)
			)
		});
		vi.stubGlobal('fetch', fetchMock);
		const send = streamEvents();
		onTestFinished(() => events.stop());
		render(DocumentFiles, { documentId: 'doc-1' });
		const life = await screen.findByText(m.files_step_added());
		send('document.node_completed', {
			document_id: 'doc-1',
			node: 'archive',
			run: 1,
			outcome: 'ok'
		});
		expect(await screen.findByRole('alert')).toBeTruthy();
		expect(life.isConnected).toBe(true);
	});

	it('lists the entries of one source alone where one is chosen', async () => {
		const user = userEvent.setup();
		const entries = [
			{ source: 'info', key: 'Producer', value: 'Scanner 2.1' },
			{ source: 'xmp', key: 'pdfaid:part', value: '2' }
		] as const;
		files = {
			...FILES,
			original: { ...FILES.original, metadata: metadataOf({ entries: [...entries] }) }
		};
		render(DocumentFiles, { documentId: 'doc-1' });
		const table = await screen.findByRole('table');
		const keys = () =>
			within(table)
				.getAllByRole('row')
				.slice(1)
				.map((row) => row.querySelector('td')?.textContent?.trim());
		expect(keys()).toEqual(['Producer', 'pdfaid:part']);
		await user.click(screen.getByRole('button', { name: m.files_source_xmp() }));
		expect(keys()).toEqual(['pdfaid:part']);
		await user.click(screen.getByRole('button', { name: m.files_source_all() }));
		expect(keys()).toEqual(['Producer', 'pdfaid:part']);
	});

	it.each([
		['the files of before', () => FILES],
		['an error', () => problem(500)]
	])('keeps the files read last when %s come late', async (_name, late) => {
		const slow = held();
		fetchMock = fakeApi({ 'GET /api/v1/documents/doc-1/files': slow.route });
		vi.stubGlobal('fetch', fetchMock);
		const send = streamEvents();
		onTestFinished(() => events.stop());
		render(DocumentFiles, { documentId: 'doc-1' });
		const completed = (document_id: string) =>
			send('document.node_completed', { document_id, node: 'archive', run: 1, outcome: 'ok' });
		completed('doc-1');
		await waitFor(() => expect(slow.asked).toBe(2));
		const entries = [{ source: 'info' as const, key: 'Producer', value: 'Scanner 3.0' }];
		const original = { ...FILES.original, metadata: metadataOf({ entries }) };
		slow.answer({ ...FILES, original }, 1);
		const table = await screen.findByRole('table');
		expect(within(table).getByText('Scanner 3.0')).toBeTruthy();
		slow.answer(late(), 0);
		await settled(fetchMock);
		expect(within(table).getByText('Scanner 3.0')).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('says when a file’s metadata cannot be read', async () => {
		files = { ...FILES, original: { ...FILES.original, metadata: null } };
		render(DocumentFiles, { documentId: 'doc-1' });
		expect((await screen.findAllByText(m.files_unreadable())).length).toBeGreaterThan(0);
	});

	it('lists the versions of the original, the current one first and marked', async () => {
		const lookup = { users: [{ id: 'u-1', username: 'john', display_name: 'John Doe' }] };
		files = {
			...FILES,
			versions: [
				{ ...FILES.versions[0], current: false },
				versionOf(2, {
					original_filename: 'november.pdf',
					kind: 'edited',
					created_at: '2026-11-10T14:42:00Z',
					created_by: 'u-1',
					detail: { from: 1, pages: [5, 6] }
				})
			]
		};
		render(DocumentFiles, { documentId: 'doc-1', lookup: lookup as never });
		const card = await screen.findByRole('region', { name: m.files_versions() });
		const rows = within(card).getAllByRole('listitem');
		expect(rows.map((row) => row.textContent)).toEqual([
			expect.stringContaining(m.version_number({ number: '2' })),
			expect.stringContaining(m.version_number({ number: '1' }))
		]);
		expect(within(rows[0]).getByText(m.version_current())).toBeTruthy();
		expect(rows[0].textContent).toContain(m.version_edited({ from: '1' }));
		expect(rows[0].textContent).toContain('John Doe');
		expect(within(rows[1]).queryByText(m.version_current())).toBeNull();
		expect(rows[1].textContent).toContain(m.version_received());
	});

	it('says what a merge was made of and where a version came from', async () => {
		const scan = { document: 'doc-2', title: 'scan_0412', version: 1 };
		files = {
			...FILES,
			versions: [
				{ ...FILES.versions[0], current: false },
				{
					...FILES.versions[0],
					number: 2,
					current: false,
					detail: { moved: scan }
				},
				{
					...FILES.versions[0],
					number: 3,
					current: true,
					kind: 'merged',
					detail: {
						from: 1,
						documents: [
							{ document: 'doc-1', title: 'Bescheid', version: 1 },
							{ ...scan, version: 2 }
						]
					}
				}
			]
		};
		render(DocumentFiles, { documentId: 'doc-1' });
		const card = await screen.findByRole('region', { name: m.files_versions() });
		const [merged, moved] = within(card).getAllByRole('listitem');
		expect(merged.textContent).toContain(
			m.version_merged({ sources: `${m.version_merged_self({ version: '1' })} and “scan_0412”` })
		);
		expect(moved.textContent).toContain(
			`${m.version_moved({ title: 'scan_0412', version: '1' })} · ${m.version_received()}`
		);
	});

	it('names the document a version was split off, and shows that one in the Beam', async () => {
		goTo('/ui/documents/doc-1');
		const origin = { id: 'doc-2', title: 'Zeugenladung' };
		files = { ...FILES, versions: [versionOf(1, { kind: 'split', origin })] };
		render(DocumentFiles, { documentId: 'doc-1', title: 'Scan' });
		await userEvent.click(
			await screen.findByRole('button', { name: m.beam_open_named({ title: 'Zeugenladung' }) })
		);
		await waitFor(() =>
			expect(testPage.state.beam).toMatchObject({ ids: ['doc-2'], index: 0, from: 'Scan' })
		);
	});

	it('replaces the file with a new version after asking, for an editor only', async () => {
		files = { ...FILES, versions: [versionOf(1, { current: false }), versionOf(2)] };
		const posted: string[] = [];
		fetchMock = fakeApi({
			'GET /api/v1/documents/doc-1/files': () => files,
			'POST /api/v1/documents/doc-1/versions': (request) => {
				posted.push(request.headers.get('content-type') ?? '');
				return documentOf({ id: 'doc-1' });
			}
		});
		vi.stubGlobal('fetch', fetchMock);
		const onchanged = vi.fn();
		const user = userEvent.setup();
		render(DocumentFiles, {
			documentId: 'doc-1',
			document: documentOf(),
			title: '2022/11',
			editable: true,
			onchanged
		});
		const card = await screen.findByRole('region', { name: m.files_versions() });
		await user.click(within(card).getByRole('button', { name: m.version_upload() }));
		const picker = card.querySelector('input[type="file"]') as HTMLInputElement;
		await user.upload(
			picker,
			new File(['%PDF-1.7 nov'], 'november.pdf', { type: 'application/pdf' })
		);
		const dialog = await screen.findByRole('alertdialog', {
			name: m.version_replace_title({ title: '2022/11', file: 'november.pdf' })
		});
		expect(dialog.textContent).toContain(m.version_replace_text({ number: '2' }));
		await user.click(within(dialog).getByRole('button', { name: m.version_replace() }));
		await waitFor(() => expect(onchanged).toHaveBeenCalledOnce());
		expect(posted[0]).toContain('multipart/form-data');
	});

	it('offers no new version to who may not change the document', async () => {
		const read = documentOf({ access: 'read' });
		render(DocumentFiles, { documentId: 'doc-1', document: read, title: '2022/11' });
		const card = await screen.findByRole('region', { name: m.files_versions() });
		expect(within(card).queryByRole('button', { name: m.version_upload() })).toBeNull();
	});
});

describe('a new version, offered by the head and the card of the versions alike', () => {
	async function headOffers(document: ReturnType<typeof documentOf>): Promise<boolean> {
		render(DocumentHeader, {
			document,
			lookup: null,
			graph: [],
			archive: false,
			inbox: null,
			onchanged: vi.fn()
		});
		await openMenu(screen.getByRole('button', { name: m.doc_more() }));
		await screen.findByRole('menuitem', { name: new RegExp(m.trash_move()) });
		return screen.queryByRole('menuitem', { name: m.version_upload() }) !== null;
	}

	async function cardOffers(document: ReturnType<typeof documentOf>): Promise<boolean> {
		render(DocumentFiles, { documentId: 'doc-1', document, title: 'Scan', editable: true });
		const card = await screen.findByRole('region', { name: m.files_versions() });
		return within(card).queryByRole('button', { name: m.version_upload() }) !== null;
	}

	it('neither while it is processed', async () => {
		const processing = documentOf({ processing: processingOf({ status: 'processing' }) });
		expect(await headOffers(processing)).toBe(false);
		document.body.innerHTML = '';
		expect(await cardOffers(processing)).toBe(false);
	});

	it('neither for a mail', async () => {
		const mail = documentOf({ media_type: 'message/rfc822' });
		expect(await headOffers(mail)).toBe(false);
		document.body.innerHTML = '';
		expect(await cardOffers(mail)).toBe(false);
	});

	it('both for a PDF at rest', async () => {
		expect(await headOffers(documentOf())).toBe(true);
		document.body.innerHTML = '';
		expect(await cardOffers(documentOf())).toBe(true);
	});
});
