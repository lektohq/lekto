import { describe, expect, it } from 'vitest';
import openapi from '../../openapi.json';
import WRITTEN from './preset-settings.json';
import { PALETTE } from '#lib/colors.ts';
import { WEBHOOK_EVENT_TYPES } from '#lib/events.svelte.ts';
import { formatMoney } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { namedFields, type NamedFields } from '#lib/preset-names.ts';
import { settingLabel, settingValue } from '#lib/preset-settings.ts';
import { THING_KINDS, type PresetKind } from '#lib/presets.ts';
import { ACTION_TYPES, type ActionType } from '#lib/rules/model.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { presetPreviewOf, presetThingOf } from '#lib/testing/presets.ts';

const { schemas } = openapi.components;

type Settings = Record<string, unknown>;

/** The fields the presets of these tests name: two of the preset, and one that is here with a
 * type of its own. */
const FIELDS: NamedFields = namedFields(
	presetPreviewOf([
		presetThingOf({ kind: 'field', name: 'Betrag', settings: { data_type: 'amount' } }),
		presetThingOf({ kind: 'field', name: 'Laufzeit', settings: { data_type: 'period' } }),
		presetThingOf({ kind: 'field', name: 'fällig am', settings: { data_type: 'number' } })
	]),
	lookupOf({ fields: [{ id: 'f1', name: 'Fällig am', data_type: 'date' }] })
);

/** How the import writes the value of `setting` among the `settings` of a thing of `kind`. */
const said = (kind: PresetKind, setting: string, settings: Settings) =>
	settingValue(setting, { kind, settings, fields: FIELDS });

/** The settings with a fixed choice, each with its codes. */
const OF_TAG = { assignment: ['auto', 'manual'], color: PALETTE };
const CHOICES: Partial<Record<PresetKind, Record<string, readonly string[]>>> = {
	tag: OF_TAG,
	contact_group: OF_TAG,
	document_type_group: OF_TAG,
	topic: OF_TAG,
	field: { data_type: schemas.FieldType.enum, assignment: schemas.Assignment.enum },
	webhook: { event_types: [...WEBHOOK_EVENT_TYPES, '*'], body: schemas.BodyFormat.enum },
	rule: { triggers: schemas.Trigger.enum, scope: schemas.RuleScope.enum },
	lens: {
		sort: schemas.LensSort.enum,
		grouping: schemas.Grouping.enum,
		layout: schemas.Layout.enum
	}
};
/** Those of them that hold a list. */
const LISTS = ['event_types', 'triggers'];
/** The settings of text, of names, of a number, of yes or no, then those whose parts have words
 * of their own. */
const OTHERS = [
	...['description', 'title_pattern', 'template', 'body_template', 'query', 'choices', 'headers'],
	...['groups', 'parent', 'icon', 'document_types', 'required_document_types', 'space'],
	...['sort_field', 'card_fields', 'due_field', 'position', 'priority', 'max_open_tasks'],
	...['relation_target', 'shown', 'required', 'signed'],
	...['retention', 'date', 'conditions', 'actions', 'filter']
];

describe('the settings of a preset in words', () => {
	it('are those the core writes, by kind (backend/tests/unit/test_preset_settings_web.py)', () => {
		expect(Object.keys(WRITTEN).sort()).toEqual([...THING_KINDS].sort());
	});

	it.each(Object.entries(WRITTEN) as [PresetKind, string[]][])(
		'have a name each, and words for each fixed choice: %s',
		(kind, settings) => {
			for (const setting of settings) {
				expect(settingLabel(setting), setting).not.toBe(setting);
				const codes = CHOICES[kind]?.[setting];
				// A new setting is one or the other.
				expect(codes !== undefined, setting).toBe(!OTHERS.includes(setting));
				for (const code of codes ?? []) {
					const value = LISTS.includes(setting) ? [code] : code;
					const text = said(kind, setting, { [setting]: value });
					expect([code, '', '—'], `${kind}.${setting}`).not.toContain(text);
				}
			}
		}
	);

	const AT_YEARS_END = m.rule_date_at_end_year({
		when: m.rule_date_after({
			shift: m.rule_date_years({ count: '10' }),
			base: m.rule_date_base_document_date()
		})
	});
	const TWO_WEEKS_AFTER = m.rule_date_after({
		shift: m.rule_date_days({ count: '14' }),
		base: 'Fällig am'
	});

	it.each([
		['nothing', 'tag', { color: null }, '—'],
		['no text', 'document_type', { description: '' }, '—'],
		['no names', 'document_type', { groups: [] }, '—'],
		['yes', 'document_type', { relation_target: true }, m.value_yes()],
		['no', 'webhook', { signed: false }, m.value_no()],
		['a number', 'rule', { priority: 90 }, '90'],
		['names', 'document_type', { groups: ['Haus', 'Auto'] }, 'Haus, Auto'],
		['an icon as its picker shows it', 'tag', { icon: 'receipt' }, 'receipt'],
		['a colour of the palette', 'tag', { color: 'teal' }, m.color_teal()],
		['an own colour', 'tag', { color: '#336699' }, '#336699'],
		['a tag set by hand', 'tag', { assignment: 'manual' }, m.tag_assignment_manual()],
		['a field set by hand', 'field', { assignment: 'manual' }, m.field_def_manual()],
		['a data type', 'field', { data_type: 'period' }, m.field_def_type_period()],
		['every type', 'field', { document_types: null }, m.field_def_scope_global()],
		['some types', 'field', { document_types: ['Rechnung'] }, 'Rechnung'],
		[
			'events',
			'webhook',
			{ event_types: ['document.filed', 'document.trashed'] },
			`${m.event_filed()}, ${m.event_trashed()}`
		],
		['every event', 'webhook', { event_types: ['*', 'document.filed'] }, m.webhook_events_all()],
		['no event', 'webhook', { event_types: [] }, '—'],
		[
			'a period',
			'document_type',
			{
				retention: {
					base: 'document_date',
					shift: { count: 10, unit: 'years' },
					end_of: 'year'
				}
			},
			AT_YEARS_END
		],
		[
			'a period from a field',
			'tag',
			{ retention: { base: 'field', field: 'Fällig am', shift: { count: 14, unit: 'days' } } },
			TWO_WEEKS_AFTER
		],
		['no end', 'tag', { retention: { never: true } }, m.retention_for_good()],
		[
			'when a rule runs',
			'rule',
			{ triggers: ['change', 'date'] },
			`${m.rule_trigger_change()} · ${m.rule_trigger_date()}`
		],
		[
			'the date of a rule',
			'rule',
			{ date: { base: 'field', field: 'Laufzeit', bound: 'end' } },
			m.rule_date_on({ base: m.rule_date_base_end({ field: 'Laufzeit' }) })
		],
		['a place', 'rule', { scope: 'global' }, m.rule_scope_global()],
		[
			'a sort by a field',
			'lens',
			{ sort: '-field', sort_field: 'Fällig am' },
			m.sort_field_desc_date({ field: 'Fällig am' })
		],
		[
			'a sort by an amount',
			'lens',
			{ sort: '-field', sort_field: 'Betrag' },
			m.sort_field_desc_number({ field: 'Betrag' })
		],
		['the sort of the list', 'lens', { sort: null }, m.lens_sort_default()],
		['what is not known here', 'tag', { unknown: { a: 1 } }, '{"a":1}']
	] as [string, PresetKind, Settings, string][])('says %s', (_, kind, settings, text) => {
		expect(said(kind, Object.keys(settings)[0], settings)).toBe(text);
	});

	const IS = m.rule_op_is();
	const FROM_TELEKOM = { field: 'contact', op: 'is', value: 'Muster Telekom' };
	const TELEKOM = `${m.field_contact()} ${IS} Muster Telekom`;
	const OVER_100 = {
		field: 'field',
		op: 'gt',
		field_name: 'Betrag',
		value: { amount: '100.00', currency: 'EUR' }
	};
	const LARGE = `Betrag ${m.rule_op_number_gt()} ${formatMoney('100.00', 'EUR')}`;

	it('says the conditions of a rule with the names the preset gives', () => {
		const conditions = {
			all: [
				FROM_TELEKOM,
				{ any: [OVER_100, { field: 'tags', op: 'contains', value: 'Steuer' }], not: true }
			],
			not: false
		};
		const inner = [LARGE, `${m.field_tags()} ${m.rule_op_tags_contains()} Steuer`];
		expect(said('rule', 'conditions', { conditions })).toBe(
			`${TELEKOM}${m.rule_and()}${m.rule_not_text({ text: inner.join(m.rule_or()) })}`
		);
		expect(said('rule', 'conditions', { conditions: null })).toBe(m.rule_conditions_dropped());
	});

	/** Each step as a preset writes it, and what follows its name. */
	const STEPS: Record<ActionType, [Settings, string]> = {
		set_space: [{ space: 'Haushalt' }, ': Haushalt'],
		set_contact: [{ contact: 'Muster Telekom' }, ': Muster Telekom'],
		set_document_type: [{ document_type: 'Rechnung' }, ': Rechnung'],
		set_topic: [{ topic: 'Auto' }, ': Auto'],
		set_title: [
			{ template: 'Rechnung {{ contact }}' },
			`: ${m.rule_quoted({ text: 'Rechnung {{ contact }}' })}`
		],
		add_tags: [{ tags: ['Steuer', 'Strom'] }, ': Steuer, Strom'],
		remove_tags: [{ tags: ['Steuer'] }, ': Steuer'],
		set_field: [
			{ field: 'Betrag', value: { amount: '5.00', currency: 'EUR' } },
			`: Betrag = ${formatMoney('5.00', 'EUR')}`
		],
		force_review: [{ reason: 'Prüfen' }, `: ${m.rule_quoted({ text: 'Prüfen' })}`],
		send_webhook: [{ webhook: 'ntfy' }, ': ntfy'],
		ask_webhook: [
			{ webhook: 'ntfy', name: 'antwort', timeout_seconds: 60, missing: 'red' },
			`: ntfy ${m.rule_ask_as({ name: 'antwort' })}`
		],
		notify: [
			{ recipients: 'users', users: ['erika'], title: 'Neu', text: '' },
			` erika: ${m.rule_quoted({ text: 'Neu' })}`
		],
		set_resubmission: [
			{
				date: { base: 'field', field: 'Fällig am', shift: { count: 14, unit: 'days' } },
				note: ''
			},
			`: ${TWO_WEEKS_AFTER}`
		],
		hide: [{}, ''],
		trash: [{}, ''],
		condition: [
			{ conditions: { any: [FROM_TELEKOM, OVER_100] } },
			`: ${TELEKOM}${m.rule_or()}${LARGE}`
		]
	};

	it.each(ACTION_TYPES)('says the step %s with the names the preset gives', (type) => {
		const [step, rest] = STEPS[type];
		const name = m[`rule_action_${type}`]();
		const actions = [{ type, ...step }, { type: 'hide' }];
		expect(said('rule', 'actions', { actions })).toBe(`${name}${rest} · ${m.rule_action_hide()}`);
	});

	it('says a step that lost its conditions', () => {
		expect(said('rule', 'actions', { actions: [{ type: 'condition', conditions: null }] })).toBe(
			`${m.rule_action_condition()}: ${m.rule_conditions_dropped()}`
		);
	});

	it('says the filter of a lens as its chips do', () => {
		const filter = {
			document_period: 'last_year',
			contacts: ['Muster Telekom'],
			not_tags: ['Steuer'],
			document_type_groups: ['Finanzen'],
			without: ['contact'],
			in_inbox: true,
			expired: false,
			field: 'Fällig am',
			facts: [{ kind: 'invoice_number', value: 'R1001' }],
			conditions: { all: [OVER_100, { field: 'lens', op: 'is_not', value: 'Offen' }], not: false }
		};
		const text = said('lens', 'filter', { filter });
		expect(text.split(' · ').sort()).toEqual(
			[
				m.facet_last_year(),
				'Muster Telekom',
				`${m.filter_not()} Steuer`,
				'Finanzen',
				m.filter_without_contact(),
				m.in_inbox(),
				`${m.filter_not()} ${m.status_expired()}`,
				`${m.filter_field()}: Fällig am`,
				`${m.filter_fact()}: ${m.identifier_kind_invoice_number()} R1001`,
				LARGE,
				m.filter_lens_not_in({ name: 'Offen' })
			].sort()
		);
		expect(said('lens', 'filter', { filter: {} })).toBe(m.lens_filter_none());
	});
});
