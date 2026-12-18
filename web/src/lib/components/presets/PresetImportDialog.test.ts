import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import {
	settingLabel,
	type PresetDecision,
	type PresetEntry,
	type PresetImport,
	type PresetPreview,
	type PresetThing
} from '#lib/presets.ts';
import { fakeApi, masterData, problem, recording, type Sent } from '#lib/testing/api.ts';
import { signIn } from '#lib/testing/session.ts';
import PresetImportDialog from './PresetImportDialog.svelte';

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

const THING: PresetThing = {
	kind: 'document_type',
	name: 'Rechnung',
	line: 1,
	file: null,
	target: 'create',
	status: 'new',
	existing_id: null,
	differences: [],
	settings: { description: 'Eine Rechnung.' },
	here: null,
	skipped: [],
	needs: [],
	refused: null,
	overwrite: false,
	in_preset: true
};

const IMPORTED: PresetImport = {
	things: [{ kind: 'document_type', name: 'Rechnung', id: 'type-1', action: 'created' }],
	refused: [],
	secrets: [{ name: 'Home', secret: 'placeholder-secret' }]
};

/** The preview as the server answers it: a thing left out where the caller said so. */
/** Opens the row of the thing named so: it starts closed where nothing waits for a hand. */
async function opened(name: RegExp) {
	await userEvent.click(await screen.findByRole('button', { name, expanded: false }));
}

function previewFor(request: Request): Promise<PresetPreview> {
	return request.json().then((body: { decisions: { target: string }[] }) => ({
		things: [{ ...THING, target: body.decisions[0]?.target === 'skip' ? 'skip' : 'create' }],
		references: [],
		notes: []
	})) as Promise<PresetPreview>;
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
	/** Pasted YAML, previewed with `answer`; the requests of the previews in `sent`. */
	async function previewed(answer: (decision: PresetDecision | undefined) => PresetThing) {
		const sent: Sent[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/lenses': () => [],
				'GET /api/v1/presets': () => [],
				...recording(
					{
						'POST /api/v1/presets/preview': (request) =>
							request.json().then((body: { decisions: PresetDecision[] }) => ({
								things: [answer(body.decisions[0])],
								references: [],
								notes: []
							}))
					},
					sent
				)
			})
		);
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
		const icon = await screen.findByRole('checkbox', {
			name: m.preset_overwrite_setting({ setting: settingLabel('icon') })
		});
		await userEvent.click(icon);

		await waitFor(() =>
			expect((sent.at(-1)?.body as { decisions: PresetDecision[] }).decisions[0]).toMatchObject({
				target: 'existing',
				overwrite: true,
				settings: { description: 'Neu' }
			})
		);
		// What was taken off stays in the table, to tick again.
		expect(
			await screen.findByRole('checkbox', {
				name: m.preset_overwrite_setting({ setting: settingLabel('icon') })
			})
		).toHaveProperty('checked', false);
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
});
