import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { TYPING_PAUSE_MS } from '#lib/coalesce.ts';
import { formatList, quoted } from '#lib/i18n.ts';
import { KINDS } from '#lib/masterdata-api.ts';
import { m } from '#lib/paraglide/messages.js';
import { settingLabel } from '#lib/preset-settings.ts';
import {
	type PresetDecision,
	type PresetEntry,
	type PresetImport,
	type PresetPreview,
	type PresetThing
} from '#lib/presets.ts';
import {
	fakeApi,
	held,
	inTurn,
	masterData,
	problem,
	recording,
	type Route,
	type Routes,
	type Sent
} from '#lib/testing/api.ts';
import { left } from '#lib/testing/layers.ts';
import { leave } from '#lib/testing/leaving.ts';
import { lensOf } from '#lib/testing/documents.ts';
import { documentTypeOf } from '#lib/testing/master-data.ts';
import { presetThingOf, presetPreviewOf } from '#lib/testing/presets.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { choose, optionsOf } from '#lib/testing/select.ts';
import { signIn } from '#lib/testing/session.ts';
import { elapse, fakeTime, settled } from '#lib/testing/time.ts';
import PresetImportDialog from './PresetImportDialog.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

function entryOf(given: Partial<PresetEntry> & Pick<PresetEntry, 'path' | 'name'>): PresetEntry {
	return {
		language: 'de',
		kind: 'document_type',
		description: null,
		things: [],
		placeholders: [],
		exists: false,
		...given
	};
}

const ENTRIES = [
	entryOf({ path: 'de/rechnung.yaml', name: 'Rechnung' }),
	entryOf({ path: 'de/abschlag.yaml', name: 'Abschlag zuordnen', kind: 'rule' })
];

const THING = presetThingOf({ settings: { description: 'Eine Rechnung.' } });

const IMPORTED: PresetImport = {
	things: [{ kind: 'document_type', name: 'Rechnung', id: 'type-1', action: 'created' }],
	refused: [],
	secrets: [{ name: 'Home', secret: 'placeholder-secret' }]
};

/** Opens the row of the thing named so: it starts closed where nothing waits for a hand. */
async function opened(name: RegExp) {
	await userEvent.click(await screen.findByRole('button', { name, expanded: false }));
}

/** The preview as the server answers it: a thing left out where the caller said so. */
async function previewFor(request: Request): Promise<PresetPreview> {
	const { decisions } = (await request.json()) as { decisions: PresetDecision[] };
	return presetPreviewOf([
		{ ...THING, target: decisions[0]?.target === 'skip' ? 'skip' : 'create' }
	]);
}

describe('the import of a preset', () => {
	beforeEach(() => signIn('admin'));

	it('takes a preset from the catalog: chosen, previewed, decided, taken', async () => {
		const sent: Sent[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/lenses': () => [],
				'GET /api/v1/presets': () => ENTRIES,
				...recording(
					{
						'POST /api/v1/presets/preview': previewFor,
						'POST /api/v1/presets/import': () => IMPORTED
					},
					sent
				)
			})
		);
		const onimported = vi.fn();
		render(PresetImportDialog, {
			open: true,
			title: m.preset_import_title(),
			kinds: ['document_type'],
			onimported
		});

		// Opened for types, the catalog offers no rule.
		await userEvent.click(await screen.findByRole('checkbox', { name: /Rechnung/ }));
		expect(screen.queryByRole('checkbox', { name: /Abschlag/ })).toBeNull();
		expect(screen.getByText(m.preset_chosen_one())).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.preset_to_preview() }));

		// Nothing is saved before "Übernehmen"; a choice asks for the preview again.
		expect(await screen.findByText(m.preset_preview_intro())).toBeTruthy();
		expect(
			screen.getByText(m.preset_takes({ parts: m.preset_count_created({ count: '1' }) }))
		).toBeTruthy();
		await opened(/Rechnung/);
		await userEvent.click(screen.getByRole('button', { name: m.preset_target_skip() }));
		await waitFor(() => expect(sent).toHaveLength(2));
		expect(sent[1].body).toEqual({
			paths: ['de/rechnung.yaml'],
			decisions: [
				{
					kind: 'document_type',
					name: 'Rechnung',
					target: 'skip',
					id: null,
					overwrite: false,
					settings: null,
					enabled: true
				}
			]
		});
		await waitFor(() =>
			expect(screen.getByRole('button', { name: m.preset_apply() })).toHaveProperty(
				'disabled',
				false
			)
		);
		await userEvent.click(screen.getByRole('button', { name: m.preset_apply() }));

		await waitFor(() => expect(onimported).toHaveBeenCalledWith(IMPORTED));
		expect(sent.map(({ path }) => path)).toEqual([
			'/api/v1/presets/preview',
			'/api/v1/presets/preview',
			'/api/v1/presets/import'
		]);
		expect(sent[2].body).toEqual(sent[1].body);
		// A webhook made shows its secret once.
		expect(await screen.findByText(m.webhook_secret_title({ name: 'Home' }))).toBeTruthy();
	});

	it('leads to pasting where the server reads no catalog, and sends the YAML', async () => {
		const sent: Sent[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/lenses': () => [],
				'GET /api/v1/presets': () => problem(503, { code: 'preset_source_off' }),
				...recording({ 'POST /api/v1/presets/preview': previewFor }, sent)
			})
		);
		render(PresetImportDialog, { open: true, title: m.preset_import_title() });

		expect(await screen.findByText(m.preset_paste_instead())).toBeTruthy();
		// Switched off: trying again changes nothing.
		expect(screen.queryByRole('button', { name: m.retry() })).toBeNull();

		await userEvent.click(screen.getByRole('button', { name: m.preset_way_paste() }));
		const yaml = 'document_types:\n  - name: Rechnung\n';
		await userEvent.type(screen.getByRole('textbox', { name: m.preset_yaml() }), yaml);
		await userEvent.click(screen.getByRole('button', { name: m.preset_to_preview() }));

		expect(await screen.findByRole('button', { name: /Rechnung/ })).toBeTruthy();
		expect(sent[0].body).toEqual({ yaml, decisions: [] });
	});

	/** The catalog of `ENTRIES`, each preview answered by `preview`, `routes` besides; what is
	 * asked for in `sent`. */
	function served(
		preview: Route,
		given: Parameters<typeof masterData>[0] = {},
		routes: Routes = {}
	): Sent[] {
		const sent: Sent[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(given),
				'GET /api/v1/lenses': () => [],
				'GET /api/v1/presets': () => ENTRIES,
				...recording(
					{
						'POST /api/v1/presets/preview': preview,
						'POST /api/v1/presets/import': () => ({ ...IMPORTED, secrets: [] })
					},
					sent
				),
				...routes
			})
		);
		return sent;
	}

	const button = (name: string | RegExp) => screen.getByRole('button', { name });
	const apply = () => button(m.preset_apply()) as HTMLButtonElement;

	it('imports the preset it shows, whatever answers late', async () => {
		const late = held();
		const rule = presetPreviewOf([{ ...THING, kind: 'rule', name: 'Abschlag zuordnen' }]);
		const sent = served(
			inTurn(
				() => presetPreviewOf([THING]),
				late.route,
				() => rule
			)
		);
		render(PresetImportDialog, { open: true, title: m.preset_import_title() });

		// The answer to a choice takes its time; meanwhile another preset is chosen.
		await userEvent.click(await screen.findByRole('checkbox', { name: /Rechnung/ }));
		await userEvent.click(button(m.preset_to_preview()));
		await opened(/Rechnung/);
		await userEvent.click(button(m.preset_target_skip()));
		await waitFor(() => expect(late.asked).toBe(1));
		await userEvent.click(button(m.editor_back()));
		await userEvent.click(await screen.findByRole('checkbox', { name: /Rechnung/ }));
		await userEvent.click(screen.getByRole('checkbox', { name: /Abschlag/ }));
		await userEvent.click(button(m.preset_to_preview()));
		await screen.findByRole('button', { name: /Abschlag/ });

		late.answer(presetPreviewOf([{ ...THING, target: 'skip' }]));
		await settled();
		expect(button(/Abschlag/)).toBeTruthy();
		expect(screen.queryByRole('button', { name: /Rechnung/ })).toBeNull();
		await userEvent.click(apply());
		await waitFor(() => expect(sent.at(-1)?.path).toBe('/api/v1/presets/import'));
		expect(sent.at(-1)?.body).toEqual({ paths: ['de/abschlag.yaml'], decisions: [] });
	});

	it('takes nothing before the preview knows the last choice, also after that failed', async () => {
		const answers = held();
		const sent = served(inTurn(() => presetPreviewOf([THING]), answers.route));
		render(PresetImportDialog, { open: true, title: m.preset_import_title() });
		await userEvent.click(await screen.findByRole('checkbox', { name: /Rechnung/ }));
		await userEvent.click(button(m.preset_to_preview()));
		await opened(/Rechnung/);
		expect(apply().disabled).toBe(false);

		await userEvent.click(button(m.preset_target_skip()));
		expect(apply().disabled).toBe(true);
		await waitFor(() => expect(answers.asked).toBe(1));
		answers.answer(problem(500, { detail: 'the preview failed' }));
		expect((await screen.findByRole('alert')).textContent).toContain('the preview failed');
		expect(apply().disabled).toBe(true);
		expect(screen.getByText(m.preset_stale())).toBeTruthy();

		await userEvent.click(button(m.retry()));
		await waitFor(() => expect(answers.asked).toBe(2));
		expect(apply().disabled).toBe(true);
		answers.answer(presetPreviewOf([{ ...THING, target: 'skip' }]), 1);
		await waitFor(() => expect(apply().disabled).toBe(false));
		expect(screen.queryByRole('alert')).toBeNull();
		await userEvent.click(apply());
		await waitFor(() => expect(sent).toHaveLength(4));
		expect(sent[2].body).toEqual(sent[1].body);
		expect(sent[3]).toMatchObject({ path: '/api/v1/presets/import', body: sent[1].body });
	});

	it('waits for the target of what is to be assigned, and says of what', async () => {
		// One of its name is here, with another description.
		const here = {
			...THING,
			existing_id: 'type-1',
			status: 'different',
			here: { description: 'Alt' }
		} as const;
		const sent = served(
			async (request) => {
				const [decision] = ((await request.json()) as { decisions: PresetDecision[] }).decisions;
				const { target, overwrite } = decision ?? { target: 'existing', overwrite: false };
				return presetPreviewOf([{ ...here, target, overwrite, differences: ['description'] }]);
			},
			{ 'document-types': [documentTypeOf({ id: 'type-2', name: 'Beleg' })] }
		);
		render(PresetImportDialog, { open: true, title: m.preset_import_title() });
		await userEvent.click(await screen.findByRole('checkbox', { name: /Rechnung/ }));
		await userEvent.click(button(m.preset_to_preview()));
		await opened(/Rechnung/);
		await userEvent.click(button(m.preset_overwrite()));
		await screen.findByText(m.preset_state_overwritten());

		await userEvent.click(button(m.preset_target_map()));
		const thing = `${m.thing_document_type()} ${quoted('Rechnung')}`;
		// Asked again without it: the API refuses one without its target.
		await waitFor(() => expect(sent).toHaveLength(3));
		expect(sent[2].body).toMatchObject({ decisions: [] });
		await settled();
		expect(screen.getByText(m.preset_targets_missing({ names: thing }))).toBeTruthy();
		expect(apply().disabled).toBe(true);

		await choose(userEvent, screen.getByLabelText(m.preset_map_label({ thing })), 'Beleg');
		await screen.findByText(m.preset_state_mapped());
		await waitFor(() => expect(apply().disabled).toBe(false));
		await userEvent.click(apply());
		await waitFor(() => expect(sent.at(-1)?.path).toBe('/api/v1/presets/import'));
		expect(sent.at(-1)?.body).toMatchObject({
			decisions: [{ name: 'Rechnung', target: 'map', id: 'type-2', overwrite: false }]
		});
	});

	it('starts anew when opened again, whatever the last opening waits for', async () => {
		const late = held();
		served(
			inTurn(
				() => presetPreviewOf([THING]),
				late.route,
				() => presetPreviewOf([THING])
			)
		);
		const title = m.preset_import_title();
		const view = render(PresetImportDialog, { open: true, title });
		const previewed = async () => {
			await userEvent.click(await screen.findByRole('checkbox', { name: /Rechnung/ }));
			await userEvent.click(button(m.preset_to_preview()));
			await opened(/Rechnung/);
		};
		await previewed();
		await userEvent.click(button(m.preset_target_skip()));
		await waitFor(() => expect(late.asked).toBe(1));

		await view.rerender({ open: false, title });
		await view.rerender({ open: true, title });
		await previewed();
		expect(apply().disabled).toBe(false);
		late.answer(presetPreviewOf([{ ...THING, target: 'skip' }]));
		await settled();
		expect(screen.getByText(m.preset_state_new())).toBeTruthy();
		expect(screen.queryByText(m.preset_state_skipped())).toBeNull();
	});

	it('knows at the next opening what came in since: in the catalog, and to assign to', async () => {
		let imported = false;
		served(
			() => presetPreviewOf([THING]),
			{},
			{
				'GET /api/v1/presets': () => [{ ...ENTRIES[0], exists: imported }],
				'GET /api/v1/document-types': () =>
					imported ? [documentTypeOf({ id: 'type-1', name: 'Beleg' })] : [],
				'POST /api/v1/presets/import': () => {
					imported = true;
					return { ...IMPORTED, secrets: [] };
				}
			}
		);
		const title = m.preset_import_title();
		const view = render(PresetImportDialog, { open: true, title });
		await userEvent.click(await screen.findByRole('checkbox', { name: /Rechnung/ }));
		expect(screen.queryByText(m.preset_exists())).toBeNull();
		await userEvent.click(button(m.preset_to_preview()));
		await userEvent.click(await screen.findByRole('button', { name: m.preset_apply() }));
		await left('dialog');

		await view.rerender({ open: true, title });
		expect(await screen.findByText(m.preset_exists())).toBeTruthy();
		await userEvent.click(screen.getByRole('checkbox', { name: /Rechnung/ }));
		await userEvent.click(button(m.preset_to_preview()));
		await opened(/Rechnung/);
		await userEvent.click(button(m.preset_target_map()));
		const thing = `${m.thing_document_type()} ${quoted('Rechnung')}`;
		await choose(userEvent, screen.getByLabelText(m.preset_map_label({ thing })), 'Beleg');
		await waitFor(() => expect(apply().disabled).toBe(false));
		expect(screen.getByText(m.preset_state_mapped())).toBeTruthy();
	});

	it('asks for no preview any more once it is closed', async () => {
		const sent = served(() => presetPreviewOf([THING]));
		const title = m.preset_import_title();
		const view = render(PresetImportDialog, { open: true, title });
		await userEvent.click(await screen.findByRole('checkbox', { name: /Rechnung/ }));
		await userEvent.click(button(m.preset_to_preview()));
		await opened(/Rechnung/);
		fakeTime();
		await userEvent
			.setup({ advanceTimers: vi.advanceTimersByTime })
			.click(button(m.preset_target_skip()));
		await view.rerender({ open: false, title });
		await elapse(TYPING_PAUSE_MS);
		expect(sent).toHaveLength(1);
	});

	it.each([
		['fails', () => problem(500, { detail: 'too late' })],
		['has another preset', () => [ENTRIES[0]]]
	])('shows the catalog this opening read when the late one of the last %s', async (_, last) => {
		const late = held();
		served(() => presetPreviewOf([THING]), {}, { 'GET /api/v1/presets': late.route });
		const title = m.preset_import_title();
		const view = render(PresetImportDialog, { open: true, title });
		await waitFor(() => expect(late.asked).toBe(1));
		await view.rerender({ open: false, title });
		await view.rerender({ open: true, title });
		await waitFor(() => expect(late.asked).toBe(2));
		late.answer([ENTRIES[1]], 1);
		expect(await screen.findByRole('checkbox', { name: /Abschlag/ })).toBeTruthy();
		late.answer(last(), 0);
		await settled();
		expect(screen.getByRole('checkbox', { name: /Abschlag/ })).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('reads the catalog again at the next opening after it failed', async () => {
		const catalog = inTurn(
			() => problem(500, { detail: 'no catalog' }),
			() => ENTRIES
		);
		served(() => presetPreviewOf([THING]), {}, { 'GET /api/v1/presets': catalog });
		const title = m.preset_import_title();
		const view = render(PresetImportDialog, { open: true, title });
		expect((await screen.findByRole('alert')).textContent).toContain('no catalog');
		await view.rerender({ open: false, title });
		await view.rerender({ open: true, title });
		expect(await screen.findByRole('checkbox', { name: /Rechnung/ })).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	/** Pasted YAML, previewed with `answer`; the requests of the previews in `sent`. */
	async function previewed(answer: (decision: PresetDecision | undefined) => PresetThing) {
		const sent = served(async (request) => {
			const { decisions } = (await request.json()) as { decisions: PresetDecision[] };
			return presetPreviewOf([answer(decisions[0])]);
		});
		render(PresetImportDialog, { open: true, title: m.preset_import_title(), way: 'paste' });
		await userEvent.type(
			screen.getByRole('textbox', { name: m.preset_yaml() }),
			'document_types:\n  - name: Rechnung\n'
		);
		await userEvent.click(screen.getByRole('button', { name: m.preset_to_preview() }));
		return sent;
	}

	it('edits a type the import makes in its full editor, saving nothing there', async () => {
		const sent = await previewed((decision) => ({
			...THING,
			settings: (decision?.settings as PresetThing['settings']) ?? THING.settings
		}));
		await opened(/Rechnung/);
		await userEvent.click(screen.getByRole('button', { name: m.preset_edit() }));

		expect(await screen.findByText(m.preset_draft_hint())).toBeTruthy();
		// The name is the thing's in the preset: it stays.
		expect(screen.getByDisplayValue('Rechnung')).toHaveProperty('readOnly', true);
		const description = screen.getByDisplayValue('Eine Rechnung.');
		await userEvent.clear(description);
		await userEvent.type(description, 'Mit Betrag');
		await userEvent.click(screen.getByRole('button', { name: m.preset_draft_take() }));

		await waitFor(() => expect(sent).toHaveLength(2));
		expect((sent[1].body as { decisions: PresetDecision[] }).decisions).toEqual([
			expect.objectContaining({
				kind: 'document_type',
				name: 'Rechnung',
				target: 'create',
				settings: expect.objectContaining({ description: 'Mit Betrag', groups: [] })
			})
		]);
		expect(sent.every(({ path }) => path === '/api/v1/presets/preview')).toBe(true);
	});

	it('says which file it cannot read, until another text comes in', async () => {
		served(() => presetPreviewOf([THING]));
		render(PresetImportDialog, { open: true, title: m.preset_import_title(), way: 'paste' });
		const field = await screen.findByRole('textbox', { name: m.preset_yaml() });
		const unread = m.preset_file_unreadable({ name: 'presets' });
		// A folder comes as a file that gives no text.
		const folder = new File([], 'presets');
		folder.text = () => Promise.reject(new DOMException('gone', 'NotFoundError'));
		const drop = (file: File) => fireEvent.drop(field, { dataTransfer: { files: [file] } });

		await drop(folder);
		expect((await screen.findByRole('alert')).textContent).toBe(unread);
		await drop(new File(['webhooks: []'], 'webhooks.yaml'));
		await waitFor(() => expect(field).toHaveProperty('value', 'webhooks: []'));
		expect(screen.queryByRole('alert')).toBeNull();

		await drop(folder);
		expect(await screen.findByText(unread)).toBeTruthy();
		expect(field).toHaveProperty('value', 'webhooks: []');
		await userEvent.type(field, '#');
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('takes the text of a file chosen, of the same one again too', async () => {
		served(() => presetPreviewOf([THING]));
		render(PresetImportDialog, { open: true, title: m.preset_import_title(), way: 'paste' });
		const field = await screen.findByRole('textbox', { name: m.preset_yaml() });
		const picker = document.querySelector<HTMLInputElement>('input[type="file"]')!;
		const file = new File(['webhooks: []'], 'webhooks.yaml', { type: 'application/yaml' });
		await userEvent.upload(picker, file);
		await waitFor(() => expect(field).toHaveProperty('value', 'webhooks: []'));
		await userEvent.clear(field);
		await userEvent.upload(picker, file);
		await waitFor(() => expect(field).toHaveProperty('value', 'webhooks: []'));
	});

	it("sends of a webhook's header values those that are given", async () => {
		const sent = await previewed(() => ({
			...THING,
			kind: 'webhook',
			settings: { headers: ['X-Token', 'X-Topic'] },
			refused: reasonOf('preset_webhook_url_missing')
		}));
		const header = (name: string) => screen.findByLabelText(m.preset_webhook_header({ name }));
		const given = () =>
			(sent.at(-1)?.body as { decisions: PresetDecision[] }).decisions[0]?.headers;
		await userEvent.type(await header('X-Token'), 'a');
		await userEvent.type(await header('X-Topic'), 'b');
		await waitFor(() => expect(given()).toEqual({ 'X-Token': 'a', 'X-Topic': 'b' }));
		await userEvent.clear(await header('X-Token'));
		await waitFor(() => expect(given()).toEqual({ 'X-Topic': 'b' }));
	});

	it('overwrites only the settings that stay ticked', async () => {
		const settings = { description: 'Neu', icon: 'receipt' };
		const sent = await previewed((decision) => {
			const taken = (decision?.settings as Record<string, unknown> | null) ?? settings;
			return {
				...THING,
				target: 'existing',
				status: 'different',
				existing_id: 'type-1',
				overwrite: decision?.overwrite ?? false,
				differences: Object.keys(taken),
				settings: taken,
				here: { description: 'Alt', icon: null }
			} as PresetThing;
		});
		await opened(/Rechnung/);
		await userEvent.click(screen.getByRole('button', { name: m.preset_overwrite() }));
		const icon = () =>
			screen.findByRole('checkbox', {
				name: m.preset_overwrite_setting({ setting: settingLabel('icon') })
			});
		const decision = () => (sent.at(-1)?.body as { decisions: PresetDecision[] }).decisions[0];
		await userEvent.click(await icon());

		await waitFor(() =>
			expect(decision()).toMatchObject({
				target: 'existing',
				overwrite: true,
				settings: { description: 'Neu' }
			})
		);
		// What was taken off stays in the table, to tick again: then all is taken as it is.
		expect(await icon()).toHaveProperty('checked', false);
		await userEvent.click(await icon());
		await waitFor(() => expect(decision()).toMatchObject({ overwrite: true, settings: null }));
	});

	it('edits a field the import makes in the field editor', async () => {
		const field: PresetThing = {
			...THING,
			kind: 'field',
			name: 'Rechnungsnummer',
			settings: { data_type: 'text', description: 'Nummer der Rechnung' }
		};
		const sent = await previewed((decision) => ({
			...field,
			settings: (decision?.settings as PresetThing['settings']) ?? field.settings
		}));
		await opened(/Rechnungsnummer/);
		await userEvent.click(screen.getByRole('button', { name: m.preset_edit() }));

		const description = await screen.findByDisplayValue('Nummer der Rechnung');
		await userEvent.clear(description);
		await userEvent.type(description, 'Wie gedruckt');
		await userEvent.click(screen.getByRole('button', { name: m.preset_draft_take() }));

		await waitFor(() => expect(sent).toHaveLength(2));
		expect((sent[1].body as { decisions: PresetDecision[] }).decisions[0]).toMatchObject({
			kind: 'field',
			target: 'create',
			settings: {
				data_type: 'text',
				description: 'Wie gedruckt',
				document_types: null,
				assignment: 'auto'
			}
		});
	});

	/** Chosen from the catalog and previewed. */
	async function chosen(...names: RegExp[]) {
		for (const name of names) await userEvent.click(await screen.findByRole('checkbox', { name }));
		await userEvent.click(button(m.preset_to_preview()));
		await screen.findByText(m.preset_preview_intro());
	}

	const title = () => m.preset_import_title();

	it('goes back from the preview to the choice, which stands as it was', async () => {
		served(() => presetPreviewOf([THING]));
		render(PresetImportDialog, { open: true, title: title() });
		await chosen(/Rechnung/);
		await userEvent.click(button(m.editor_back()));
		expect(await screen.findByRole('checkbox', { name: /Rechnung/ })).toHaveProperty(
			'checked',
			true
		);
		expect(screen.queryByText(m.preset_preview_intro())).toBeNull();
	});

	it('previews only once something is chosen or pasted, and counts what is chosen', async () => {
		served(() => presetPreviewOf([THING]));
		render(PresetImportDialog, { open: true, title: title() });
		const forward = () => button(m.preset_to_preview()) as HTMLButtonElement;
		await screen.findByRole('checkbox', { name: /Rechnung/ });
		expect(forward().disabled).toBe(true);
		await userEvent.click(screen.getByRole('checkbox', { name: /Rechnung/ }));
		await userEvent.click(screen.getByRole('checkbox', { name: /Abschlag/ }));
		expect(screen.getByText(m.preset_chosen({ count: '2' }))).toBeTruthy();
		expect(forward().disabled).toBe(false);
		await userEvent.click(button(m.preset_way_paste()));
		expect(forward().disabled).toBe(true);
	});

	it('offers to read the catalog again after it failed', async () => {
		served(
			() => presetPreviewOf([THING]),
			{},
			{
				'GET /api/v1/presets': inTurn(
					() => problem(500, { detail: 'no catalog' }),
					() => ENTRIES
				)
			}
		);
		render(PresetImportDialog, { open: true, title: title() });
		await userEvent.click(await screen.findByRole('button', { name: m.retry() }));
		expect(await screen.findByRole('checkbox', { name: /Rechnung/ })).toBeTruthy();
	});

	it('opens with nothing of the last time: not what was chosen, pasted or decided', async () => {
		const sent = served(() => presetPreviewOf([THING]));
		const view = render(PresetImportDialog, { open: true, title: title(), way: 'paste' });
		const paste = async (text: string) =>
			fireEvent.input(await screen.findByRole('textbox', { name: m.preset_yaml() }), {
				target: { value: text }
			});
		await paste('webhooks: []');
		await userEvent.click(button(m.preset_way_catalog()));
		await chosen(/Rechnung/);
		await opened(/Rechnung/);
		await userEvent.click(button(m.preset_target_skip()));
		await waitFor(() => expect(sent).toHaveLength(2));

		await view.rerender({ open: false, title: title(), way: 'paste' });
		await view.rerender({ open: true, title: title(), way: 'paste' });
		const field = await screen.findByRole('textbox', { name: m.preset_yaml() });
		expect(field).toHaveProperty('value', '');
		await userEvent.click(button(m.preset_way_catalog()));
		expect(await screen.findByRole('checkbox', { name: /Rechnung/ })).toHaveProperty(
			'checked',
			false
		);
		await chosen(/Rechnung/);
		expect(sent.at(-1)?.body).toEqual({ paths: ['de/rechnung.yaml'], decisions: [] });
	});

	it.each([
		[
			'what was made and overwritten',
			['created', 'changed', 'changed'],
			() =>
				m.preset_imported({
					parts: formatList([
						m.preset_count_created({ count: '1' }),
						m.preset_count_changed({ count: '2' })
					])
				})
		],
		[
			'what was only overwritten',
			['changed'],
			() => m.preset_imported({ parts: m.preset_count_changed({ count: '1' }) })
		],
		['that there was nothing to do', ['mapped'], () => m.preset_imported_nothing()]
	])('says after the import %s', async (_what, actions, words) => {
		const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
		served(
			() => presetPreviewOf([THING]),
			{},
			{
				'POST /api/v1/presets/import': () => ({
					...IMPORTED,
					things: actions.map((action) => ({ ...IMPORTED.things[0], action })),
					secrets: []
				})
			}
		);
		render(PresetImportDialog, { open: true, title: title() });
		await chosen(/Rechnung/);
		await userEvent.click(apply());
		await waitFor(() => expect(success).toHaveBeenCalledExactlyOnceWith(words()));
	});

	it('shows the secret of each webhook made, one after the other', async () => {
		served(
			() => presetPreviewOf([THING]),
			{},
			{
				'POST /api/v1/presets/import': () => ({
					...IMPORTED,
					secrets: [
						{ name: 'Home', secret: 'placeholder-secret' },
						{ name: 'Office', secret: 'placeholder-other' }
					]
				})
			}
		);
		render(PresetImportDialog, { open: true, title: title() });
		await chosen(/Rechnung/);
		await userEvent.click(apply());
		await screen.findByText(m.webhook_secret_title({ name: 'Home' }));
		await userEvent.click(button(m.secret_done()));
		expect(await screen.findByText(m.webhook_secret_title({ name: 'Office' }))).toBeTruthy();
		expect(screen.getByText('placeholder-other')).toBeTruthy();
	});

	const SECRETS = ['Home', 'Office', 'Archiv'].map((name) => ({
		name,
		secret: `secret of ${name}`
	}));
	const unseen = (...names: string[]) =>
		m.webhook_secret_unseen({ names: formatList(names.map(quoted)) });

	it('names every secret to who left before the answer, and that it is imported', async () => {
		const late = held();
		served(() => presetPreviewOf([THING]), {}, { 'POST /api/v1/presets/import': late.route });
		const said = vi.spyOn(toast, 'warning').mockImplementation(() => '');
		const view = render(PresetImportDialog, { open: true, title: title() });
		await chosen(/Rechnung/);
		await userEvent.click(apply());
		await waitFor(() => expect(late.asked).toBe(1));
		view.unmount();
		late.answer({ ...IMPORTED, secrets: SECRETS });
		await settled();
		expect(said).toHaveBeenCalledExactlyOnceWith(
			m.preset_imported({ parts: m.preset_count_created({ count: '1' }) }),
			{ description: unseen('Home', 'Office', 'Archiv') }
		);
	});

	it('names the secrets still waiting to who leaves the page at the first', async () => {
		served(
			() => presetPreviewOf([THING]),
			{},
			{ 'POST /api/v1/presets/import': () => ({ ...IMPORTED, secrets: SECRETS }) }
		);
		const said = vi.spyOn(toast, 'warning').mockImplementation(() => '');
		render(PresetImportDialog, { open: true, title: title() });
		await chosen(/Rechnung/);
		await userEvent.click(apply());
		await screen.findByText(m.webhook_secret_title({ name: 'Home' }));
		// Copied: nothing holds back who leaves.
		await userEvent.click(button(m.secret_copy()));
		await screen.findByRole('button', { name: m.secret_copied() });
		expect(leave(new URL('http://lekto/ui/documents'))).toBe(false);
		expect(said).toHaveBeenCalledExactlyOnceWith(unseen('Office', 'Archiv'));
		await left('dialog', m.webhook_secret_title({ name: 'Home' }));
		expect(screen.queryByText(m.webhook_secret_title({ name: 'Office' }))).toBeNull();
	});

	it('opens the editor of the kind of what it edits', async () => {
		await previewed(() => ({ ...THING, kind: 'contact_group', name: 'Versorger', settings: {} }));
		await opened(/Versorger/);
		await userEvent.click(button(m.preset_edit()));
		expect(await screen.findByRole('dialog', { name: KINDS['contact-groups'].add() })).toBeTruthy();
	});

	it('assigns a lens to one of the own ones', async () => {
		const lens = { ...THING, kind: 'lens', name: 'Offen' } as const;
		served(
			() => presetPreviewOf([lens]),
			{},
			{ 'GET /api/v1/lenses': () => [lensOf({ id: 'l1', name: 'Zu bezahlen' })] }
		);
		render(PresetImportDialog, { open: true, title: title() });
		await chosen(/Rechnung/);
		await opened(/Offen/);
		await userEvent.click(button(m.preset_target_map()));
		const thing = `${m.thing_lens()} ${quoted('Offen')}`;
		const picker = await screen.findByLabelText(m.preset_map_label({ thing }));
		expect((await optionsOf(picker)).map((option) => option.label)).toContain('Zu bezahlen');
	});
});
