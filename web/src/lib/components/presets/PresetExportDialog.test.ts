import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { fileSize } from '#lib/file-passport.ts';
import { quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { calls, fakeApi, held, inTurn, problem, type Route } from '#lib/testing/api.ts';
import { left } from '#lib/testing/layers.ts';
import PresetExportDialog from './PresetExportDialog.svelte';
import { presetPreviewOf, presetThingOf, presetReferenceOf } from '#lib/testing/presets.ts';
import { settled } from '#lib/testing/time.ts';

const YAML = 'document_types:\n  - name: Fällige Rechnung\nfields:\n  - name: Betrag\n';

// Besides what the file holds: what it builds on here, and what is found here by its name.
const READ = presetPreviewOf(
	[
		presetThingOf({ name: 'fällige rechnung' }),
		presetThingOf({ kind: 'field', name: 'Betrag' }),
		presetThingOf({ kind: 'field', name: 'Frist', in_preset: false })
	],
	[presetReferenceOf(), presetReferenceOf({ name: 'Musterbank', placeholder: false })]
);

describe('the export of a thing as a preset', () => {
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
		expect(screen.queryByText(/Frist/)).toBeNull();
		const size = fileSize(new TextEncoder().encode(YAML).length);
		expect(document.body.textContent).toContain(`faellige-rechnung.yaml · ${size}`);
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
		expect(await (made.mock.calls[0][0] as Blob).text()).toBe(YAML);
		expect(clicked.mock.contexts[0]).toHaveProperty('download', 'faellige-rechnung.yaml');
	});

	it('asks about the fields of a document type only', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/rules/rule-1/export': () => ({ yaml: 'rules: []' }),
				'POST /api/v1/presets/preview': () => presetPreviewOf([])
			})
		);
		render(PresetExportDialog, {
			open: true,
			thing: { kind: 'rule', id: 'rule-1', name: 'Abschlag zuordnen' }
		});
		await screen.findByText('rules: []');
		expect(screen.queryByRole('checkbox', { name: m.preset_export_fields() })).toBeNull();
	});

	const THING = { kind: 'document_type', id: 'type-1', name: 'Rechnung' } as const;

	/** The export of a type, with its fields and, unticked, as `without` answers. */
	function exported(without: Route) {
		const api = fakeApi({
			'GET /api/v1/document-types/type-1/export': (request, url) =>
				url.searchParams.get('fields') === 'true' ? { yaml: 'with fields' } : without(request, url),
			'POST /api/v1/presets/preview': () => presetPreviewOf([presetThingOf()])
		});
		vi.stubGlobal('fetch', api);
		return { api, view: render(PresetExportDialog, { open: true, thing: THING }) };
	}

	const fields = () => screen.getByRole('checkbox', { name: m.preset_export_fields() });
	/** Whether the file can be saved and copied. */
	const offered = () =>
		[m.preset_download(), m.preset_copy()].map(
			(name) => !(screen.getByRole('button', { name }) as HTMLButtonElement).disabled
		);

	it('offers the file once it is the one that is ticked', async () => {
		const without = held();
		const { api } = exported(without.route);
		expect(offered()).toEqual([false, false]);
		await screen.findByText('with fields');
		expect(offered()).toEqual([true, true]);

		await userEvent.click(fields());
		await waitFor(() => expect(without.asked).toBe(1));
		expect(screen.queryByText('with fields')).toBeNull();
		expect(offered()).toEqual([false, false]);

		// Ticked again before the other came: that one is late.
		await userEvent.click(fields());
		await screen.findByText('with fields');
		without.answer({ yaml: 'without' });
		await settled(api);
		expect(screen.getByText('with fields')).toBeTruthy();
		expect(screen.queryByText('without')).toBeNull();
	});

	it('offers no other file where the one ticked failed, and tries again', async () => {
		exported(
			inTurn(
				() => problem(500, { detail: 'the export failed' }),
				() => ({ yaml: 'without' })
			)
		);
		await screen.findByText('with fields');
		await userEvent.click(fields());
		expect((await screen.findByRole('alert')).textContent).toContain('the export failed');
		expect(offered()).toEqual([false, false]);

		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		await screen.findByText('without');
		expect(offered()).toEqual([true, true]);
	});

	it('stays open and says so when the file could not be copied, and closes once it was', async () => {
		const user = userEvent.setup();
		const writeText = vi.spyOn(navigator.clipboard, 'writeText');
		writeText.mockRejectedValueOnce(new Error('denied'));
		exported(() => ({ yaml: 'without' }));
		await screen.findByText('with fields');
		await user.click(screen.getByRole('button', { name: m.preset_copy() }));
		expect((await screen.findByRole('alert')).textContent?.trim()).toBe(m.copy_failed());
		expect(screen.getByText('with fields')).toBeTruthy();

		await user.click(screen.getByRole('button', { name: m.preset_copy() }));
		await left('dialog');
		expect(writeText).toHaveBeenLastCalledWith('with fields');
	});

	it('reads the file once, also when the page behind reads its thing anew', async () => {
		const { api, view } = exported(() => ({ yaml: 'without' }));
		await screen.findByText('with fields');
		const asked = calls(api);
		await view.rerender({ open: true, thing: { ...THING } });
		await settled(api);
		expect(screen.getByText('with fields')).toBeTruthy();
		expect(calls(api)).toEqual(asked);
	});
});
