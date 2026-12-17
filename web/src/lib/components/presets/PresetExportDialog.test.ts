import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import type { PresetPreview, PresetThing } from '#lib/presets.ts';
import { calls, fakeApi } from '#lib/testing/api.ts';
import PresetExportDialog from './PresetExportDialog.svelte';

const YAML = 'document_types:\n  - name: Fällige Rechnung\nfields:\n  - name: Betrag\n';

function thingOf(given: Pick<PresetThing, 'kind' | 'name'>): PresetThing {
	return {
		line: 1,
		file: null,
		target: 'create',
		status: 'new',
		existing_id: null,
		differences: [],
		settings: {},
		here: null,
		skipped: [],
		needs: [],
		refused: null,
		overwrite: false,
		in_preset: true,
		...given
	};
}

const READ: PresetPreview = {
	things: [
		thingOf({ kind: 'document_type', name: 'fällige rechnung' }),
		thingOf({ kind: 'field', name: 'Betrag' })
	],
	references: [
		{
			kind: 'contact',
			name: 'Stadtwerke',
			placeholder: true,
			existing_id: null,
			target: null,
			id: null
		}
	],
	notes: []
};

describe('the export of a thing as a preset', () => {
	afterEach(() => vi.restoreAllMocks());

	it('shows the YAML with what comes along and its placeholders, and saves it as a file', async () => {
		const api = fakeApi({
			'GET /api/v1/document-types/type-1/export': () => ({ yaml: YAML }),
			'POST /api/v1/presets/preview': () => READ
		});
		vi.stubGlobal('fetch', api);
		const made = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:preset');
		vi.spyOn(URL, 'revokeObjectURL').mockReturnValue();
		const clicked = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockReturnValue();
		render(PresetExportDialog, {
			open: true,
			thing: { kind: 'document_type', id: 'type-1', name: 'Fällige Rechnung' }
		});

		const region = await screen.findByRole('region', { name: 'faellige-rechnung.yaml' });
		expect(region.textContent).toBe(YAML);
		// What comes along, not the thing itself; a placeholder by its name.
		expect(screen.getByText(`${m.thing_field()} Betrag`)).toBeTruthy();
		expect(screen.queryByText(/fällige rechnung/)).toBeNull();
		expect(
			screen.getByText(
				m.preset_export_placeholders({ names: `${m.thing_contact()} ${quoted('Stadtwerke')}` })
			)
		).toBeTruthy();
		expect(calls(api)).toContain('GET /api/v1/document-types/type-1/export?fields=true');

		// Without its fields, asked again.
		await userEvent.click(screen.getByRole('checkbox', { name: m.preset_export_fields() }));
		await waitFor(() =>
			expect(calls(api)).toContain('GET /api/v1/document-types/type-1/export?fields=false')
		);

		await userEvent.click(screen.getByRole('button', { name: m.preset_download() }));
		await waitFor(() => expect(clicked).toHaveBeenCalled());
		expect(made).toHaveBeenCalled();
	});
});
