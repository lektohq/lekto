import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { Decisions, settingLabel, type PresetPreview, type PresetThing } from '#lib/presets.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { signIn } from '#lib/testing/session.ts';
import PresetPreviewView from './PresetPreview.svelte';

/** A thing of a preview: a document type to make, unless the test says otherwise. */
function thingOf(given: Partial<PresetThing>): PresetThing {
	return {
		kind: 'document_type',
		name: 'Rechnung',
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

function shown(preview: PresetPreview) {
	const ondecide = vi.fn();
	render(PresetPreviewView, {
		preview,
		decisions: new Decisions(),
		lookup: { ...lookupOf(), lenses: [] },
		ondecide
	});
	return ondecide;
}

describe('the preview of an import', () => {
	beforeEach(() => signIn('admin'));

	it('shows each thing as a closed row that says what the import does with it', async () => {
		shown({
			things: [
				thingOf({ name: 'Rechnung', target: 'existing', status: 'same', existing_id: 'type-1' }),
				thingOf({
					name: 'Kontoauszug',
					target: 'existing',
					status: 'different',
					existing_id: 'type-2',
					differences: ['description'],
					skipped: [{ setting: 'unknown', reason: { code: 'error', params: {} } }]
				}),
				thingOf({ kind: 'field', name: 'Betrag' })
			],
			references: [],
			notes: []
		});

		const same = screen.getByRole('button', { name: /Rechnung/ });
		expect(same.getAttribute('aria-expanded')).toBe('false');
		expect(within(same).getByText(m.preset_state_same())).toBeTruthy();
		expect(within(same).getByText(m.preset_line_same())).toBeTruthy();
		const different = screen.getByRole('button', { name: /Kontoauszug/ });
		expect(
			within(different).getByText(
				[
					m.preset_line_keep({ settings: settingLabel('description') }),
					m.preset_line_skipped_one()
				].join(' · ')
			)
		).toBeTruthy();
		expect(screen.getByText(m.preset_line_create())).toBeTruthy();
		// Closed, a row hides its target; open, it shows it.
		expect(screen.queryByRole('button', { name: m.preset_target_skip() })).toBeNull();
		await userEvent.click(same);
		expect(same.getAttribute('aria-expanded')).toBe('true');
		expect(screen.getByRole('button', { name: m.preset_target_skip() })).toBeTruthy();
	});

	it('holds a rule that waits for its contact, and opens a webhook without its URL', () => {
		shown({
			things: [
				thingOf({
					kind: 'webhook',
					name: 'ntfy',
					refused: { code: 'preset_webhook_url_missing', params: {} }
				}),
				thingOf({
					kind: 'rule',
					name: 'Steuerbescheid',
					refused: { code: 'preset_unassigned', params: { kind: 'contact', name: 'Finanzamt' } },
					needs: [{ kind: 'contact', name: 'Finanzamt' }]
				})
			],
			references: [
				{
					kind: 'contact',
					name: 'Finanzamt',
					placeholder: true,
					existing_id: null,
					target: null,
					id: null
				}
			],
			notes: []
		});

		expect(screen.getByRole('heading', { name: m.preset_references() })).toBeTruthy();
		expect(screen.getByText(m.preset_state_open())).toBeTruthy();
		const rule = screen.getByRole('switch', {
			name: m.preset_rule_active_of({ name: 'Steuerbescheid' })
		});
		expect(rule.getAttribute('aria-checked')).toBe('false');
		expect(rule).toHaveProperty('disabled', true);
		expect(screen.getByText(m.preset_state_waiting())).toBeTruthy();
		const webhook = screen.getByRole('button', { name: /ntfy/ });
		expect(webhook.getAttribute('aria-expanded')).toBe('true');
		expect(screen.getByText(m.preset_state_url_missing())).toBeTruthy();
	});
});
