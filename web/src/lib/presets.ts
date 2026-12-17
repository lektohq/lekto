/**
 * Presets: setup shared as YAML (`docs/use/master-data.md`). What the import dialog and the export
 * read and send, and how they name and count what a preset holds.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { components } from '#lib/api/schema.ts';
import type { SearchOption } from '#lib/components/SearchSelect.svelte';
import { formatList, formatNumber, quoted } from '#lib/i18n.ts';
import { type Lookup, spaceLabel, type TagScope, userChoice } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { editableSpaces } from '#lib/permissions.ts';
import { ofScope, pathLabel } from '#lib/tags.ts';

type Schemas = components['schemas'];
export type PresetKind = Schemas['Kind'];
export type PresetTarget = Schemas['Target'];
export type PresetThing = Schemas['PresetThingOut'];
export type PresetReference = Schemas['PresetReferenceOut'];
export type PresetPreview = Schemas['PresetPreviewOut'];
export type PresetEntry = Schemas['PresetCatalogEntryOut'];
export type PresetDecision = Schemas['PresetDecisionIn'];
export type PresetImport = Schemas['PresetImportOut'];
export type PresetNeed = Schemas['PresetNeedOut'];

/** What is imported: pasted YAML, or files of `lektohq/lekto-presets`. */
export type PresetSource = { yaml: string } | { paths: string[] };

/** The kinds a preset holds, in the order the preview shows them. */
export const THING_KINDS: readonly PresetKind[] = [
	'document_type',
	'document_type_group',
	'field',
	'tag',
	'contact_group',
	'topic',
	'webhook',
	'rule',
	'lens'
];

/** The kinds an import only assigns, never makes. */
export const PLACEHOLDER_KINDS: readonly PresetKind[] = [
	'contact',
	'space',
	'user',
	'mailbox',
	'folder'
];

/** A kind's name, for one thing. */
export const KIND_NAMES: Record<PresetKind, () => string> = {
	document_type: m.thing_document_type,
	document_type_group: m.tag_kind_type,
	field: m.thing_field,
	tag: m.tag_kind_document,
	contact_group: m.tag_kind_contact,
	topic: m.tag_kind_topic,
	webhook: m.thing_webhook,
	rule: m.thing_rule,
	lens: m.thing_lens,
	contact: m.thing_contact,
	space: m.thing_space,
	user: m.thing_user,
	mailbox: m.thing_mailbox,
	folder: m.thing_intake_folder
};

/** A kind's name, for several: the headings of the preview, the kinds of the catalog. */
export const KIND_TITLES: Partial<Record<PresetKind, () => string>> = {
	document_type: m.master_types,
	document_type_group: m.master_type_groups,
	field: m.master_fields,
	tag: m.master_document_tags,
	contact_group: m.master_contact_groups,
	topic: m.master_topics,
	webhook: m.nav_webhooks,
	rule: m.nav_rules,
	lens: m.lens_title
};

/** A thing by kind and name, as the import tells them apart (names regardless of case). */
export function keyOf(kind: PresetKind, name: string): string {
	return `${kind}:${name.toLocaleLowerCase()}`;
}

/** "Dokumenttyp „Rechnung“". */
export function namedThing(need: PresetNeed): string {
	return `${KIND_NAMES[need.kind]()} ${quoted(need.name)}`;
}

/** The presets of `lektohq/lekto-presets`; 503 with its reason where Lekto may not or cannot
 * read them. */
export function catalog(): Promise<PresetEntry[]> {
	return unwrap(api.GET('/api/v1/presets'));
}

/** What importing `source` with `decisions` would do. */
export function preview(
	source: PresetSource,
	decisions: readonly PresetDecision[]
): Promise<PresetPreview> {
	return unwrap(
		api.POST('/api/v1/presets/preview', { body: { ...source, decisions: [...decisions] } })
	);
}

/** Import `source` with `decisions`, all or nothing. */
export function importPreset(
	source: PresetSource,
	decisions: readonly PresetDecision[]
): Promise<PresetImport> {
	return unwrap(
		api.POST('/api/v1/presets/import', { body: { ...source, decisions: [...decisions] } })
	);
}

/** What a thing of each kind exports from. */
export type Exported =
	| { kind: 'document_type'; id: string; fields: boolean }
	| { kind: 'tag' | 'field' | 'rule' | 'webhook' | 'lens'; id: string };

/** The preset of a thing here, as YAML: what it needs comes along, never an id, a URL or a
 * secret. */
export async function exportPreset(what: Exported): Promise<string> {
	const path = { params: { path: { id: what.id } } };
	const call =
		what.kind === 'document_type'
			? api.GET('/api/v1/document-types/{id}/export', {
					params: { path: { id: what.id }, query: { fields: what.fields } }
				})
			: what.kind === 'tag'
				? api.GET('/api/v1/tags/{id}/export', path)
				: what.kind === 'field'
					? api.GET('/api/v1/fields/{id}/export', path)
					: what.kind === 'rule'
						? api.GET('/api/v1/rules/{id}/export', path)
						: what.kind === 'webhook'
							? api.GET('/api/v1/webhooks/{id}/export', path)
							: api.GET('/api/v1/lenses/{id}/export', path);
	return (await unwrap(call)).yaml;
}

/** The decisions of one import, by thing: each change of one replaces what was decided of it
 * before. */
export class Decisions {
	readonly #all: Map<string, PresetDecision>;

	constructor(all: Iterable<PresetDecision> = []) {
		this.#all = new Map(
			[...all].map((decision) => [keyOf(decision.kind, decision.name), decision])
		);
	}

	/** What was decided of the thing, if anything. */
	of(kind: PresetKind, name: string): PresetDecision | undefined {
		return this.#all.get(keyOf(kind, name));
	}

	/** A copy with `decision` in place of what was decided of its thing. */
	with(decision: PresetDecision): Decisions {
		const next = new Decisions(this.#all.values());
		next.#all.set(keyOf(decision.kind, decision.name), decision);
		return next;
	}

	get list(): PresetDecision[] {
		return [...this.#all.values()];
	}
}

/** The decision of `thing` as it stands, with `change` on it. */
export function decided(
	decisions: Decisions,
	thing: { kind: PresetKind; name: string; target: PresetTarget | null },
	change: Partial<PresetDecision>
): PresetDecision {
	const before = decisions.of(thing.kind, thing.name);
	return {
		kind: thing.kind,
		name: thing.name,
		target: thing.target ?? 'skip',
		overwrite: false,
		enabled: true,
		...before,
		...change
	};
}

/** How many things an import makes, changes, assigns, leaves as they are and leaves out. */
export interface Counts {
	created: number;
	changed: number;
	mapped: number;
	same: number;
	refused: number;
}

/** What the preview would do with its things. */
export function counts(preview: PresetPreview): Counts {
	const result: Counts = { created: 0, changed: 0, mapped: 0, same: 0, refused: 0 };
	for (const thing of preview.things) {
		if (thing.refused) result.refused += 1;
		else if (thing.target === 'create') result.created += 1;
		else if (thing.target === 'map') result.mapped += 1;
		else if (thing.target === 'existing' && thing.overwrite && thing.status === 'different')
			result.changed += 1;
		else if (thing.target === 'existing') result.same += 1;
	}
	return result;
}

/** The counts as words: "2 neu, 1 überschrieben"; nothing for none. */
export function countsText(of: Counts): string[] {
	const parts: string[] = [];
	const add = (count: number, word: (args: { count: string }) => string) => {
		if (count > 0) parts.push(word({ count: formatNumber(count) }));
	};
	add(of.created, m.preset_count_created);
	add(of.changed, m.preset_count_changed);
	add(of.mapped, m.preset_count_mapped);
	add(of.same, m.preset_count_same);
	add(of.refused, m.preset_count_refused);
	return parts;
}

/** The things of the preview that name `thing` ("kommt mit Rechnung und Kontoauszug"). */
export function namedBy(preview: PresetPreview, thing: PresetNeed): string[] {
	const wanted = keyOf(thing.kind, thing.name);
	return preview.things
		.filter((other) => other.needs.some((need) => keyOf(need.kind, need.name) === wanted))
		.map((other) => other.name);
}

/** "kommt mit Rechnung und Kontoauszug"; empty for a thing nothing names. */
export function comesWith(preview: PresetPreview, thing: PresetNeed): string {
	const names = namedBy(preview, thing);
	return names.length > 0 ? m.preset_comes_with({ names: formatList(names.map(quoted)) }) : '';
}

/** The labels of the settings a preset writes, where the UI names them. */
const SETTINGS: Record<string, () => string> = {
	description: m.preset_setting_description,
	title_pattern: m.preset_setting_title_pattern,
	groups: m.preset_setting_groups,
	icon: m.preset_setting_icon,
	color: m.preset_setting_color,
	relation_target: m.preset_setting_relation_target,
	retention: m.preset_setting_retention,
	parent: m.preset_setting_parent,
	assignment: m.preset_setting_assignment,
	shown: m.preset_setting_shown,
	data_type: m.preset_setting_data_type,
	document_types: m.master_types,
	required: m.preset_setting_required,
	required_document_types: m.preset_setting_required_document_types,
	choices: m.preset_setting_choices,
	template: m.preset_setting_template,
	position: m.preset_setting_position,
	event_types: m.webhook_events,
	signed: m.preset_setting_signed,
	headers: m.webhook_headers,
	body: m.webhook_body,
	body_template: m.preset_setting_body_template,
	max_open_tasks: m.preset_setting_max_open_tasks,
	priority: m.preset_setting_priority,
	triggers: m.preset_setting_triggers,
	date: m.preset_setting_date,
	conditions: m.preset_setting_conditions,
	actions: m.preset_setting_actions,
	scope: m.preset_setting_scope,
	space: m.thing_space,
	filter: m.preset_setting_filter
};

/** A setting's name in the UI's words; one the UI does not know as the file writes it. */
export function settingLabel(setting: string): string {
	return SETTINGS[setting]?.() ?? setting;
}

/** A setting's value in one line: a list by its entries, a part by its keys; none as "—". */
export function settingValue(value: unknown): string {
	if (value === null || value === undefined) return '—';
	if (typeof value === 'boolean') return value ? m.value_yes() : m.value_no();
	if (typeof value === 'number') return formatNumber(value);
	if (typeof value === 'string') return value === '' ? '—' : value;
	if (Array.isArray(value))
		return value.length === 0 ? '—' : value.map((entry) => settingValue(entry)).join(', ');
	return Object.entries(value as Record<string, unknown>)
		.filter(([, entry]) => entry !== null && entry !== undefined)
		.map(([key, entry]) => `${key}: ${settingValue(entry)}`)
		.join(' · ');
}

/** A preset's file name for a thing: lower case, umlauts written out, words joined by hyphens
 * (`Fällig am` → `faellig-am.yaml`), as `lektohq/lekto-presets` names its files. */
export function fileName(name: string): string {
	const words = name
		.toLocaleLowerCase()
		.replaceAll('ä', 'ae')
		.replaceAll('ö', 'oe')
		.replaceAll('ü', 'ue')
		.replaceAll('ß', 'ss')
		.normalize('NFKD')
		.replace(/[̀-ͯ]/g, '')
		.replace(/[^a-z0-9]+/g, '-')
		.replace(/^-+|-+$/g, '');
	return `${words || 'preset'}.yaml`;
}

/** Save `text` as the file `name` (an export to keep or share). */
export function download(name: string, text: string): void {
	const url = URL.createObjectURL(new Blob([text], { type: 'application/yaml' }));
	const link = document.createElement('a');
	link.href = url;
	link.download = name;
	link.click();
	URL.revokeObjectURL(url);
}

/** What the pickers of an import choose from: the master data with the webhooks, mailboxes and
 * intake folders the caller sees (`loadRuleLookup`) and their own lenses. */
export type PresetLookup = Lookup & { lenses: readonly { id: string; name: string }[] };

/** The scope of each kind of tag. */
export const TAG_SCOPES: Partial<Record<PresetKind, TagScope>> = {
	tag: 'document',
	contact_group: 'contact',
	document_type_group: 'document_type',
	topic: 'topic'
};

/** What a thing of `kind` can be assigned to here: one of the same kind; a space only one the
 * caller edits (a rule goes there). `me`: the caller, whose personal space is "Persönlich". */
export function optionsOf(
	kind: PresetKind,
	lookup: PresetLookup,
	me: string | undefined
): SearchOption[] {
	const named = (list: readonly { id: string; name: string }[]) =>
		list.map(({ id, name }) => ({ value: id, label: name }));
	const scope = TAG_SCOPES[kind];
	if (scope) {
		return ofScope(lookup.tags, scope).map((tag) => ({
			value: tag.id,
			label: tag.name,
			hint: tag.path.length > 1 ? pathLabel(tag) : undefined
		}));
	}
	switch (kind) {
		case 'document_type':
			return named(lookup.documentTypes);
		case 'field':
			return named(lookup.fields);
		case 'webhook':
			return named(lookup.webhooks ?? []);
		case 'lens':
			return named(lookup.lenses);
		case 'contact':
			return lookup.contacts.map((contact) => ({
				value: contact.id,
				label: contact.name,
				keywords: contact.aliases.join(' ')
			}));
		case 'space':
			return editableSpaces(lookup.spaces).map((space) => ({
				value: space.id,
				label: spaceLabel(space, lookup.users, me)
			}));
		case 'user':
			return lookup.users
				.filter((user) => !user.deleted_at && user.active !== false)
				.map((user) => ({ value: user.id, label: userChoice(user) }));
		case 'mailbox':
			return named(lookup.mailboxes ?? []);
		case 'folder':
			return named(lookup.folders ?? []);
		default:
			return [];
	}
}
