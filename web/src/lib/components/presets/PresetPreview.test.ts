import { fireEvent, render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import type { ComponentProps } from 'svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDate, formatMoney } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { settingLabel } from '#lib/preset-settings.ts';
import {
	Decisions,
	namedThing,
	type PresetDecision,
	type PresetKind,
	type PresetPreview,
	type PresetThing
} from '#lib/presets.ts';
import { lookupOf, memberOf, spaceOf } from '#lib/testing/master-data.ts';
import { presetPreviewOf, presetThingOf, presetReferenceOf } from '#lib/testing/presets.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { choose, optionsOf, selectedValue } from '#lib/testing/select.ts';
import { signIn } from '#lib/testing/session.ts';
import PresetPreviewView from './PresetPreview.svelte';

function shown(
	preview: PresetPreview,
	decisions = new Decisions(),
	lookup = lookupOf(),
	more: Partial<ComponentProps<typeof PresetPreviewView>> = {}
) {
	const ondecide = vi.fn();
	render(PresetPreviewView, {
		preview,
		decisions,
		lookup: { ...lookup, lenses: [] },
		ondecide,
		...more
	});
	return ondecide;
}

/** What was decided before the control of the test is operated. */
const taken = (
	thing: { kind: PresetKind; name: string },
	decision: Partial<PresetDecision> = {}
): Decisions =>
	new Decisions([
		{
			kind: thing.kind,
			name: thing.name,
			target: 'create',
			overwrite: false,
			enabled: true,
			...decision
		}
	]);

/** Refused as the file is read: no choice changes it. */
const unreadable = (name: string) =>
	reasonOf('preset_unreadable', { line: 1, kind: 'document_type', name, detail: 'unknown' });

const open = (name: RegExp) => userEvent.click(screen.getByRole('button', { name }));
const lastDecision = (ondecide: ReturnType<typeof shown>) => ondecide.mock.lastCall?.[0];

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

describe('the things of an import, decided one by one', () => {
	beforeEach(() => signIn('admin', { id: 'me' }));

	const WEBHOOK = presetThingOf({
		kind: 'webhook',
		name: 'ntfy',
		settings: { headers: ['X-Token', 'X-Topic'], body_template: '{"text":"{{title}}"}' },
		refused: { code: 'preset_webhook_url_missing', params: {} }
	});

	it('takes a webhook’s URL and every header value, hidden, with those given before', async () => {
		const ondecide = shown(
			presetPreviewOf([WEBHOOK]),
			taken(WEBHOOK, { headers: { 'X-Token': 'a' } })
		);
		const header = (name: string) => screen.getByLabelText(m.preset_webhook_header({ name }));
		expect(header('X-Token').getAttribute('type')).toBe('password');
		expect(screen.getByLabelText(m.preset_webhook_body()).textContent).toBe('{"text":"{{title}}"}');
		await fireEvent.input(header('X-Topic'), { target: { value: 'b' } });
		expect(lastDecision(ondecide)?.headers).toEqual({ 'X-Token': 'a', 'X-Topic': 'b' });
		await fireEvent.input(screen.getByLabelText(m.webhook_url()), {
			target: { value: 'https://example.com/hook' }
		});
		expect(lastDecision(ondecide)?.url).toBe('https://example.com/hook');
	});

	it('lets what one may not make be assigned to one here or left out', async () => {
		const type = presetThingOf({
			name: 'Kontoauszug',
			refused: reasonOf('token_lacks_right', { right: 'write:master-data' })
		});
		const ondecide = shown(presetPreviewOf([type]));
		await open(/Kontoauszug/);
		await userEvent.click(screen.getByRole('button', { name: m.preset_target_map() }));
		expect(lastDecision(ondecide)).toMatchObject({ name: 'Kontoauszug', target: 'map' });
		expect(screen.getByRole('button', { name: m.preset_target_skip() })).toBeTruthy();
	});

	it('offers to overwrite only what the person may change, and says so of the rest', async () => {
		const different: Partial<PresetThing> = {
			target: 'existing',
			status: 'different',
			existing_id: 't1',
			differences: ['description'],
			settings: { description: 'Neu' }
		};
		shown(
			presetPreviewOf([
				presetThingOf({ ...different, name: 'Beleg', here: { description: 'Alt' } }),
				presetThingOf({ ...different, name: 'Police', here: null })
			])
		);
		await open(/Police/);
		expect(screen.getByText(m.preset_keep_only())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.preset_overwrite() })).toBeNull();
		await open(/Beleg/);
		expect(screen.getAllByRole('button', { name: m.preset_overwrite() })).toHaveLength(1);
		expect(screen.getAllByText(m.preset_keep_only())).toHaveLength(1);
	});

	it('offers no other target for what is refused for good, and says what is left out', async () => {
		shown(
			presetPreviewOf([
				presetThingOf({
					name: 'Kontoauszug',
					refused: unreadable('Kontoauszug'),
					skipped: [{ setting: 'unknown', reason: { code: 'error', params: {} } }]
				}),
				presetThingOf({ name: 'Police', refused: unreadable('Police') })
			])
		);
		await open(/Kontoauszug/);
		await open(/Police/);
		expect(screen.queryByRole('button', { name: m.preset_target_skip() })).toBeNull();
		const left = screen.getByRole('list', { name: m.preset_skipped() });
		expect(within(left).getByText('unknown')).toBeTruthy();
	});

	it('names the one it is assigned to and for whom it is needed', () => {
		const field = presetThingOf({ kind: 'document_type', name: 'Rechnung' });
		const rule = presetThingOf({
			kind: 'rule',
			name: 'Ablage',
			needs: [{ kind: 'document_type', name: 'Rechnung' }]
		});
		shown(
			presetPreviewOf([field, rule]),
			taken(field, { target: 'map', id: 't2' }),
			lookupOf({
				documentTypes: [
					{ id: 't1', name: 'Beleg' },
					{ id: 't2', name: 'Quittung' }
				]
			})
		);
		expect(
			screen.getByText(
				`${m.preset_line_mapped({ name: 'Quittung' })} · ${m.preset_named_by({ names: 'Ablage' })}`
			)
		).toBeTruthy();
	});

	it('switches a rule it makes off, and keeps the one it overwrites switchable', async () => {
		const made = presetThingOf({ kind: 'rule', name: 'Neu' });
		const over = presetThingOf({
			kind: 'rule',
			name: 'Alt',
			target: 'existing',
			status: 'different',
			existing_id: 'rule-1',
			overwrite: true,
			differences: ['priority']
		});
		const ondecide = shown(presetPreviewOf([made, over]));
		const active = (name: string) =>
			screen.getByRole('switch', { name: m.preset_rule_active_of({ name }) });
		expect(active('Alt')).toHaveProperty('disabled', false);
		expect(active('Alt').getAttribute('aria-checked')).toBe('true');
		await userEvent.click(active('Neu'));
		expect(lastDecision(ondecide)).toMatchObject({ name: 'Neu', enabled: false });
		await open(/Neu/);
		expect(screen.getByText(m.preset_rule_active_line())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.preset_target_map() })).toBeNull();
	});

	it('counts what an overwrite takes, and says what it also changes', async () => {
		const settings = { retention: null, description: 'Neu' };
		const type = presetThingOf({
			target: 'existing',
			status: 'different',
			existing_id: 'type-1',
			overwrite: true,
			differences: ['retention', 'description'],
			settings,
			here: { retention: null, description: 'Alt' }
		});
		shown(
			presetPreviewOf([type]),
			taken(type, {
				target: 'existing',
				overwrite: true,
				settings: { retention: null }
			})
		);
		expect(screen.getByText(m.preset_line_overwrite({ count: '1', total: '2' }))).toBeTruthy();
		await open(/Rechnung/);
		expect(screen.getByText(m.preset_retention_recount())).toBeTruthy();
		const rows = within(screen.getByRole('table', { name: m.preset_differences() }))
			.getAllByRole('row')
			.slice(1);
		const [here, file] = within(rows[1]).getAllByRole('cell');
		expect([here.textContent.trim(), file.textContent.trim()]).toEqual(['Alt', 'Neu']);
	});

	it('says nothing of the retention where it does not differ', async () => {
		shown(
			presetPreviewOf([
				presetThingOf({
					target: 'existing',
					status: 'different',
					existing_id: 'type-1',
					overwrite: true,
					differences: ['description'],
					here: { description: 'Alt' },
					settings: { description: 'Neu' }
				})
			])
		);
		await open(/Rechnung/);
		expect(screen.queryByText(m.preset_retention_recount())).toBeNull();
	});

	it('offers the full editor only for what it can edit', async () => {
		const onedit = vi.fn();
		const lens = presetThingOf({ kind: 'lens', name: 'Ansicht' });
		shown(presetPreviewOf([presetThingOf(), lens]), new Decisions(), lookupOf(), {
			onedit,
			editable: ['document_type']
		});
		await open(/Rechnung/);
		await open(/Ansicht/);
		await userEvent.click(screen.getByRole('button', { name: m.preset_edit() }));
		expect(onedit).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ name: 'Rechnung' }));
	});

	it('says what Lekto does not read, and in which file', () => {
		shown({
			...presetPreviewOf([presetThingOf()]),
			notes: [{ reason: { code: 'error', params: {} }, file: 'de/rechnung.yaml' }]
		});
		expect(screen.getByText(m.preset_notes())).toBeTruthy();
		expect(screen.getByText(m.preset_in_file({ file: 'de/rechnung.yaml' }))).toBeTruthy();
	});

	/** What the preset names without bringing it along, as it stands, and what can be done. */
	it.each([
		['a contact nobody has yet', { placeholder: true }, [], true],
		[
			'a type the import could make',
			{ kind: 'document_type', placeholder: false },
			[m.preset_target_create, m.preset_target_map],
			false
		],
		[
			'one there is here',
			{ existing_id: 'contact-1', target: 'existing', id: 'contact-1' },
			[m.preset_target_existing, m.preset_target_map],
			false
		]
	] as const)('offers the targets of %s', (_what, given, labels, picker) => {
		const reference = presetReferenceOf(given);
		const thing = presetThingOf({ kind: 'rule', name: 'Ablage', needs: [reference] });
		shown(presetPreviewOf([thing], [reference]));
		const row = screen.getByText(namedThing(reference)).closest('li')!;
		expect(within(row).getByText(m.preset_named_by({ names: 'Ablage' }))).toBeTruthy();
		for (const label of [m.preset_target_create, m.preset_target_existing, m.preset_target_map]) {
			expect(within(row).queryByRole('button', { name: label() }) !== null).toBe(
				(labels as readonly unknown[]).includes(label)
			);
		}
		expect(
			within(row).queryByLabelText(m.preset_map_label({ thing: namedThing(reference) })) !== null
		).toBe(picker);
	});

	it.each([
		['nothing decided', new Decisions()],
		[
			'made, then left out after all',
			new Decisions([
				{ kind: 'field', name: 'Betrag', target: 'skip', id: null, overwrite: false, enabled: true }
			])
		]
	])('says that what it names is open: %s', (_, decisions) => {
		const reference = presetReferenceOf({ kind: 'field', name: 'Betrag', placeholder: false });
		shown(presetPreviewOf([], [reference]), decisions);
		const row = screen.getByText(namedThing(reference)).closest('li')!;
		expect(within(row).getByText(m.preset_state_open())).toBeTruthy();
		for (const label of [m.preset_target_create(), m.preset_target_map()]) {
			expect(within(row).getByRole('button', { name: label, pressed: false })).toBeTruthy();
		}
	});

	it('takes the choice of one it names: the target, then the one here', async () => {
		const reference = presetReferenceOf({
			target: 'existing',
			existing_id: 'contact-1',
			id: 'contact-1'
		});
		const preview = presetPreviewOf([], [reference]);
		const lookup = lookupOf({
			contacts: [
				{ id: 'contact-1', name: 'Stadtwerke', aliases: [] },
				{ id: 'contact-2', name: 'Versorger', aliases: [] }
			]
		});
		const ondecide = shown(preview, new Decisions(), lookup);
		await userEvent.click(screen.getByRole('button', { name: m.preset_target_map() }));
		expect(lastDecision(ondecide)).toMatchObject({ target: 'map', id: null });
	});

	it('shows the one chosen for one it names, and takes another', async () => {
		const reference = presetReferenceOf({ target: 'map', id: 'contact-1' });
		const lookup = lookupOf({
			contacts: [
				{ id: 'contact-1', name: 'Stadtwerke', aliases: [] },
				{ id: 'contact-2', name: 'Versorger', aliases: [] }
			]
		});
		const decisions = taken(reference, { target: 'map', id: 'contact-2' });
		const ondecide = shown(presetPreviewOf([], [reference]), decisions, lookup);
		expect(screen.getByText(m.preset_state_mapped())).toBeTruthy();
		const picker = screen.getByLabelText(m.preset_map_label({ thing: namedThing(reference) }));
		expect(selectedValue(picker)).toBe('contact-2');
		await choose(userEvent, picker, 'Stadtwerke');
		expect(lastDecision(ondecide)).toEqual({
			kind: 'contact',
			name: 'Stadtwerke',
			target: 'map',
			id: 'contact-1',
			overwrite: false,
			enabled: true
		});
	});

	it('calls the own space "Persönlich" among those to assign to', async () => {
		const reference = presetReferenceOf({ kind: 'space', name: 'Ablage' });
		shown(
			presetPreviewOf([], [reference]),
			new Decisions(),
			lookupOf({
				spaces: [
					spaceOf({
						id: 's1',
						name: 'Jane',
						personal_of: 'me',
						members: [memberOf('me', { role: 'edit' })]
					})
				]
			})
		);
		const picker = screen.getByLabelText(m.preset_map_label({ thing: namedThing(reference) }));
		expect((await optionsOf(picker)).map((option) => option.label)).toContain(m.space_personal());
	});
});
