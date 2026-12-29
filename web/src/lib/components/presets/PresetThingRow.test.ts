import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { Decisions } from '#lib/presets.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { presetPreviewOf, presetThingOf } from '#lib/testing/presets.ts';
import { signIn } from '#lib/testing/session.ts';
import PresetPreviewView from './PresetPreview.svelte';

describe('a thing of a preset', () => {
	beforeEach(() => signIn('admin'));

	it('keeps the choices of a thing that cannot be saved as it is, and its editor to mend it', async () => {
		const problem = { code: 'choice_needs_choices', params: {} };
		const refused = (kind: string, name: string) => ({
			code: 'preset_refused' as const,
			params: { line: 3, kind, name, problem }
		});
		const ondecide = vi.fn();
		const onedit = vi.fn();
		render(PresetPreviewView, {
			preview: presetPreviewOf([
				presetThingOf({ kind: 'webhook', name: 'ntfy', refused: refused('webhook', 'ntfy') }),
				presetThingOf({ kind: 'field', name: 'Status', refused: refused('field', 'Status') }),
				presetThingOf({
					kind: 'field',
					name: 'Eigenes',
					line: 0,
					in_preset: false,
					refused: { code: 'input_missing', params: {}, subject: 'data_type' }
				})
			]),
			decisions: new Decisions(),
			lookup: { ...lookupOf(), lenses: [] },
			ondecide,
			onedit,
			editable: ['field']
		});

		const status = screen.getByRole('button', { name: /Status/ });
		expect(within(status).getByText(m.preset_state_refused())).toBeTruthy();
		expect(status.textContent).toContain(m.reason_choice_needs_choices());
		await userEvent.click(status);
		await userEvent.click(screen.getByRole('button', { name: m.preset_edit() }));
		expect(onedit).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ name: 'Status' }));
		await userEvent.click(screen.getByRole('button', { name: m.preset_target_skip() }));
		expect(ondecide).toHaveBeenCalledWith(
			expect.objectContaining({ name: 'Status', target: 'skip' })
		);
		await userEvent.click(status);
		// The URL typed is what may be wrong: its input stays.
		await userEvent.click(screen.getByRole('button', { name: /ntfy/ }));
		expect(screen.getByLabelText(m.webhook_url())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.preset_edit() })).toBeNull();
		// One made here misses what only its editor gives it.
		await userEvent.click(screen.getByRole('button', { name: /Eigenes/ }));
		expect(screen.getByRole('button', { name: m.preset_edit() })).toBeTruthy();
	});

	it.each([
		{ code: 'preset_unassigned', params: { kind: 'document_type', name: 'Rechnung' } },
		{ code: 'token_lacks_right', params: { right: 'manage:fields_create' } }
	] as const)('has no editor for what editing does not mend: $code', async (refused) => {
		render(PresetPreviewView, {
			preview: presetPreviewOf([presetThingOf({ kind: 'field', name: 'Status', refused })]),
			decisions: new Decisions(),
			lookup: { ...lookupOf(), lenses: [] },
			ondecide: vi.fn(),
			onedit: vi.fn(),
			editable: ['field']
		});
		await userEvent.click(screen.getByRole('button', { name: /Status/ }));
		expect(screen.getByRole('button', { name: m.preset_target_skip() })).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.preset_edit() })).toBeNull();
	});
});
