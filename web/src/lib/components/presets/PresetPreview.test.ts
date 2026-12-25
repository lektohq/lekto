import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDate, formatMoney } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { settingLabel } from '#lib/preset-settings.ts';
import { Decisions, namedThing, type PresetDecision, type PresetPreview } from '#lib/presets.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { presetPreviewOf, presetThingOf, presetReferenceOf } from '#lib/testing/presets.ts';
import { selectedValue } from '#lib/testing/select.ts';
import { signIn } from '#lib/testing/session.ts';
import PresetPreviewView from './PresetPreview.svelte';

function shown(preview: PresetPreview, decisions = new Decisions(), lookup = lookupOf()) {
	const ondecide = vi.fn();
	render(PresetPreviewView, {
		preview,
		decisions,
		lookup: { ...lookup, lenses: [] },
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

	it('compares what differs in the words of the editors', async () => {
		const date = (field: string, count: number) => ({
			base: 'field',
			field,
			shift: { count, unit: 'days' }
		});
		const above = (amount: string) => ({
			all: [
				{
					field: 'field',
					op: 'gt',
					field_name: 'Betrag',
					value: { amount, currency: 'EUR' }
				}
			]
		});
		shown(
			presetPreviewOf([
				presetThingOf({ kind: 'field', name: 'Betrag', settings: { data_type: 'amount' } }),
				presetThingOf({
					kind: 'rule',
					name: 'Hohe Beträge',
					target: 'existing',
					status: 'different',
					existing_id: 'rule-1',
					differences: ['triggers', 'date', 'conditions'],
					here: {
						triggers: ['ingest'],
						date: null,
						conditions: {
							all: [{ field: 'field', op: 'gt', field_name: 'Fällig am', value: '2026-01-31' }]
						}
					},
					settings: { triggers: ['date'], date: date('Fällig am', 14), conditions: above('100.00') }
				})
			]),
			new Decisions(),
			lookupOf({ fields: [{ id: 'due', name: 'Fällig am', data_type: 'date' }] })
		);
		await userEvent.click(screen.getByRole('button', { name: /Hohe Beträge/ }));
		const table = screen.getByRole('table', { name: m.preset_differences() });
		const cells = within(table)
			.getAllByRole('row')
			.slice(1)
			.map((row) => within(row).getAllByRole('cell'))
			.map(([here, file]) => [here.textContent.trim(), file.textContent.trim()]);
		expect(cells).toEqual([
			[m.rule_trigger_ingest(), m.rule_trigger_date()],
			['—', m.rule_date_after({ shift: m.rule_date_days({ count: '14' }), base: 'Fällig am' })],
			[
				`Fällig am ${m.rule_op_date_gt()} ${formatDate('2026-01-31')}`,
				`Betrag ${m.rule_op_number_gt()} ${formatMoney('100.00', 'EUR')}`
			]
		]);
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
		expect(screen.getByLabelText(m.webhook_url())).toHaveProperty('value', '');
		expect(screen.getByText(m.preset_state_url_missing())).toBeTruthy();
	});

	describe('of what is to be assigned to one here', () => {
		// One of its name is here for each; the type waits for a contact besides.
		const TYPE = presetThingOf({
			target: 'existing',
			existing_id: 'type-1',
			refused: { code: 'preset_unassigned', params: { kind: 'contact', name: 'Finanzamt' } }
		});
		const CONTACT = presetReferenceOf({
			target: 'existing',
			existing_id: 'contact-1',
			id: 'contact-1'
		});
		const PREVIEW = presetPreviewOf([TYPE], [CONTACT]);

		it('decides so at once, without a target', async () => {
			const ondecide = shown(PREVIEW);
			await userEvent.click(screen.getByRole('button', { name: /Rechnung/ }));
			const assign = screen.getAllByRole('button', { name: m.preset_target_map() });
			expect(assign).toHaveLength(2);
			for (const button of assign) await userEvent.click(button);
			expect(ondecide.mock.calls.map(([decision]) => decision)).toEqual([
				expect.objectContaining({ kind: 'contact', target: 'map', id: null }),
				expect.objectContaining({ kind: 'document_type', target: 'map', id: null })
			]);
		});

		it.each([
			[null, m.preset_state_target_missing, m.preset_state_mapped],
			['another', m.preset_state_mapped, m.preset_state_target_missing]
		])('calls it assigned once a target is chosen: %s', (id, says, not) => {
			const decisions = [TYPE, CONTACT].map(({ kind, name }): PresetDecision => ({
				kind,
				name,
				target: 'map',
				id,
				enabled: true,
				overwrite: false
			}));
			shown(PREVIEW, new Decisions(decisions));
			expect(screen.getAllByText(says())).toHaveLength(2);
			expect(screen.queryByText(not())).toBeNull();
			expect(screen.queryByText(m.preset_state_waiting())).toBeNull();
			// Never the one of its name, as if it were chosen.
			const picker = screen.getByLabelText(m.preset_map_label({ thing: namedThing(CONTACT) }));
			expect(selectedValue(picker)).toBe(id ?? '');
		});
	});
});
