/**
 * What a preset writes of a thing, in the words of the UI: the name of each setting, and its value
 * as the editor of the thing says it (a data type, a period, the conditions and steps of a rule,
 * the filter of a lens).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-masterdata.md`.
 */
import { COLOR_LABELS } from '#lib/color-labels.ts';
import { ASSIGNMENT_LABELS, fieldTypeLabel, isFieldType } from '#lib/fields.ts';
import { filterChips } from '#lib/filter-chips.ts';
import type { FilterConditions } from '#lib/filter-conditions.svelte.ts';
import { conditionParts } from '#lib/filter-tree.ts';
import { formatNumber } from '#lib/i18n.ts';
import { kindLabel, printed } from '#lib/identifiers.ts';
import { list, object, text, texts, type Json } from '#lib/json.ts';
import { filtersOf, GROUPING_LABELS, type LensFilter, type LensSort } from '#lib/lenses.ts';
import { LAYOUT_LABELS, sortLabel } from '#lib/listing.ts';
import type { Lookup } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { lookupOfNames, withIds, type NamedFields } from '#lib/preset-names.ts';
import { keyOf, type PresetKind } from '#lib/presets.ts';
import { periodLong, type Period } from '#lib/resubmission.ts';
import {
	describeAction,
	describeCondition,
	describeDate,
	TRIGGER_LABELS
} from '#lib/rules/describe.ts';
import {
	dateFromApi,
	groupFromApi,
	type ApiAction,
	type ApiDate,
	type ApiGroup
} from '#lib/rules/model.ts';
import { treeText } from '#lib/rules/tree.ts';
import { serverDay } from '#lib/server-day.svelte.ts';
import { own } from '#lib/utils.ts';
import { BODY_LABELS, eventLabel } from '#lib/webhooks.ts';

/** What a preset writes of a thing: its kind, its settings, and the fields they may name. */
interface Written {
	kind: PresetKind;
	settings: Json;
	fields: NamedFields;
}

interface Setting {
	label: () => string;
	/** Its value in words, where it is more than text, names, a number, yes or no (`plain`). */
	value?: (value: unknown, of: Written) => string;
	/** What stands there without a value, where that says something. */
	none?: () => string;
}

const NONE = '—';

/** Text, names, a number, yes or no; what no setting has words for as it is written. */
function plain(value: unknown): string {
	if (typeof value === 'boolean') return value ? m.value_yes() : m.value_no();
	if (typeof value === 'number') return formatNumber(value);
	if (Array.isArray(value)) return value.map(plain).join(', ') || NONE;
	return typeof value === 'object' ? JSON.stringify(value) : String(value) || NONE;
}

/** One of a fixed choice by its label; another as it is written. */
function labelled(labels: Record<string, () => string>): (value: unknown) => string {
	return (value) => own(labels, String(value))?.() ?? plain(value);
}

const ofTag = labelled({ auto: m.tag_assignment_auto, manual: m.tag_assignment_manual });
const ofField = labelled(ASSIGNMENT_LABELS);

const SETTINGS: Record<string, Setting> = {
	description: { label: m.preset_setting_description },
	title_pattern: { label: m.preset_setting_title_pattern },
	groups: { label: m.preset_setting_groups },
	icon: { label: m.preset_setting_icon },
	color: { label: m.preset_setting_color, value: labelled(COLOR_LABELS) },
	relation_target: { label: m.preset_setting_relation_target },
	retention: { label: m.preset_setting_retention, value: periodText },
	parent: { label: m.preset_setting_parent },
	assignment: {
		label: m.preset_setting_assignment,
		value: (value, { kind }) => (kind === 'field' ? ofField : ofTag)(value)
	},
	shown: { label: m.preset_setting_shown },
	data_type: {
		label: m.preset_setting_data_type,
		value: (value) => (isFieldType(value) ? fieldTypeLabel(value) : plain(value))
	},
	document_types: { label: m.master_types, none: m.field_def_scope_global },
	required: { label: m.preset_setting_required },
	required_document_types: { label: m.preset_setting_required_document_types },
	choices: { label: m.preset_setting_choices },
	template: { label: m.preset_setting_template },
	position: { label: m.preset_setting_position },
	event_types: { label: m.webhook_events, value: eventsText },
	signed: { label: m.preset_setting_signed },
	headers: { label: m.webhook_headers },
	body: { label: m.webhook_body, value: labelled(BODY_LABELS) },
	body_template: { label: m.preset_setting_body_template },
	max_open_tasks: { label: m.preset_setting_max_open_tasks },
	priority: { label: m.preset_setting_priority },
	triggers: {
		label: m.preset_setting_triggers,
		value: (value) => list(value).map(labelled(TRIGGER_LABELS)).join(' · ')
	},
	date: { label: m.preset_setting_date, value: dateText },
	conditions: {
		label: m.preset_setting_conditions,
		value: (value, { fields }) => conditionsText(value, lookupOfNames(value, fields)),
		none: m.rule_conditions_dropped
	},
	actions: { label: m.preset_setting_actions, value: stepsText },
	scope: {
		label: m.preset_setting_scope,
		value: labelled({ global: m.rule_scope_global, space: m.thing_space })
	},
	space: { label: m.thing_space },
	filter: { label: m.preset_setting_filter, value: filterText },
	query: { label: m.preset_setting_query },
	sort: { label: m.lens_sort, value: sortText, none: m.lens_sort_default },
	sort_field: { label: m.preset_setting_sort_field },
	grouping: { label: m.lens_grouping, value: labelled(GROUPING_LABELS) },
	layout: { label: m.lens_layout, value: labelled(LAYOUT_LABELS) },
	card_fields: { label: m.lens_fields },
	due_field: { label: m.lens_due }
};

/** A setting's name in the UI's words; one the UI does not know as the file writes it. */
export function settingLabel(setting: string): string {
	return own(SETTINGS, setting)?.label() ?? setting;
}

/** The value of `setting` in one line, in the UI's words; none as "—". */
export function settingValue(setting: string, of: Written): string {
	const value = of.settings[setting];
	const known = own(SETTINGS, setting);
	if (value === null || value === undefined) return known?.none?.() ?? NONE;
	return known?.value?.(value, of) ?? plain(value);
}

function periodText(value: unknown, { fields }: Written): string {
	return periodLong(withIds(value) as Period, lookupOfNames(value, fields));
}

function dateText(value: unknown, { fields }: Written): string {
	return describeDate(dateFromApi(withIds(value) as ApiDate), lookupOfNames(value, fields));
}

/** The events a webhook reports, or all of them (`*`). */
function eventsText(value: unknown): string {
	const types = texts(value);
	return types.includes('*') ? m.webhook_events_all() : plain(types.map(eventLabel));
}

function conditionsText(value: unknown, names: Lookup): string {
	return treeText(groupFromApi(withIds(value) as ApiGroup), (condition) =>
		describeCondition(condition, names)
	);
}

/** The steps of a rule; one that is a condition with what it asks for. */
function stepsText(value: unknown, { fields }: Written): string {
	const names = lookupOfNames(value, fields);
	return list(value)
		.map((step) => {
			const action = withIds(step) as ApiAction;
			const said = describeAction(action, names);
			if (action.type !== 'condition') return said;
			// An update may have dropped what it asked for.
			const asked = action.conditions
				? conditionsText(action.conditions, names)
				: m.rule_conditions_dropped();
			return `${said}: ${asked}`;
		})
		.join(' · ');
}

/** The filter of a lens as its chips say it: what is chosen, what is left out ("nicht Steuer"),
 * the facts with their values, the conditions. */
function filterText(value: unknown, { fields }: Written): string {
	const names = lookupOfNames(value, fields);
	const { facts, conditions, ...rows } = object(withIds(value));
	const chips = filterChips(filtersOf(rows as LensFilter, serverDay.today()), names);
	const parts = conditions
		? conditionParts(conditions as FilterConditions, names, (name) => name)
		: [];
	const said = [
		...chips.map(({ name, state }) => (state === 'not' ? `${m.filter_not()} ${name}` : name)),
		...list(facts).map(factText),
		...parts.map(({ name }) => name)
	];
	return said.join(' · ') || m.lens_filter_none();
}

/** A fact of a filter, with its value where it has one: "Fakt: Rechnungsnummer R1001". */
function factText(fact: unknown): string {
	const { kind, value } = object(fact);
	const name = kindLabel(String(kind));
	const shown = text(value);
	return `${m.filter_fact()}: ${shown ? `${name} ${printed(String(kind), shown)}` : name}`;
}

/** The sort of a lens; by a field with the name of that one (`sort_field`). */
function sortText(value: unknown, { settings, fields }: Written): string {
	const name = text(settings.sort_field) ?? '';
	const type = fields.get(keyOf('field', name))?.data_type ?? 'date';
	return sortLabel(value as LensSort, { name, data_type: type });
}
