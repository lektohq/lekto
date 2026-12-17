import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import type { PresetEntry, PresetImport, PresetPreview, PresetThing } from '#lib/presets.ts';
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
			title: m.preset_import(),
			kinds: ['document_type'],
			onimported
		});

		// Opened for types, the catalog offers no rule.
		await userEvent.click(await screen.findByRole('checkbox', { name: /Rechnung/ }));
		expect(screen.queryByRole('checkbox', { name: /Abschlag/ })).toBeNull();
		expect(screen.getByText(m.preset_chosen_one())).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.preset_to_preview() }));

		// Nothing is saved before "Übernehmen"; a choice asks for the preview again.
		const skip = await screen.findByRole('button', { name: m.preset_target_skip() });
		expect(
			screen.getByText(m.preset_takes({ parts: m.preset_count_created({ count: '1' }) }))
		).toBeTruthy();
		await userEvent.click(skip);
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
		render(PresetImportDialog, { open: true, title: m.preset_import() });

		expect(await screen.findByText(m.preset_paste_instead())).toBeTruthy();
		// Switched off: trying again changes nothing.
		expect(screen.queryByRole('button', { name: m.retry() })).toBeNull();

		await userEvent.click(screen.getByRole('button', { name: m.preset_way_paste() }));
		const yaml = 'document_types:\n  - name: Rechnung\n';
		await userEvent.type(screen.getByRole('textbox', { name: m.preset_yaml() }), yaml);
		await userEvent.click(screen.getByRole('button', { name: m.preset_to_preview() }));

		expect(await screen.findByRole('button', { name: m.preset_target_skip() })).toBeTruthy();
		expect(sent[0].body).toEqual({ yaml, decisions: [] });
	});
});
