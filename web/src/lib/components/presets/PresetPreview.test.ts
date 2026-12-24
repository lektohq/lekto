import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { Decisions, settingLabel, type PresetPreview } from '#lib/presets.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { presetPreviewOf, presetThingOf, presetReferenceOf } from '#lib/testing/presets.ts';
import { signIn } from '#lib/testing/session.ts';
import PresetPreviewView from './PresetPreview.svelte';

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
		shown(
			presetPreviewOf([
				presetThingOf({
					name: 'Rechnung',
					target: 'existing',
					status: 'same',
					existing_id: 'type-1'
				}),
				presetThingOf({
					name: 'Kontoauszug',
					target: 'existing',
					status: 'different',
					existing_id: 'type-2',
					differences: ['description'],
					skipped: [{ setting: 'unknown', reason: { code: 'error', params: {} } }]
				}),
				presetThingOf({ kind: 'field', name: 'Betrag' })
			])
		);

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
		shown(
			presetPreviewOf(
				[
					presetThingOf({
						kind: 'webhook',
						name: 'ntfy',
						refused: { code: 'preset_webhook_url_missing', params: {} }
					}),
					presetThingOf({
						kind: 'rule',
						name: 'Steuerbescheid',
						refused: { code: 'preset_unassigned', params: { kind: 'contact', name: 'Finanzamt' } },
						needs: [{ kind: 'contact', name: 'Finanzamt' }]
					})
				],
				[presetReferenceOf({ name: 'Finanzamt' })]
			)
		);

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
