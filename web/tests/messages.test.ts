// Every text exists in every language, with the same placeholders.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { describe, expect, it } from 'vitest';
import de from '../messages/de.json';
import en from '../messages/en.json';
import openapi from '../openapi.json';
import { m } from '#lib/paraglide/messages.js';
import { asComponent, nodesOf, product, treeOf, type Node } from './sources.ts';

const catalogues: Record<string, Record<string, string>> = { de, en };

// What asks before something is deleted through the API, by the path of the deletion, and says
// what becomes of the rules: the core pauses those that use what goes (`RULES_PAUSED`), deletes
// them with it or refuses (`RULES_NAMED`). What no rule uses stands in `UNUSED_BY_RULES`; a new
// deletion takes its place in one of the three.
const RULES_PAUSED: Record<string, readonly string[]> = {
	'/api/v1/auth/tokens/{id}': ['token_revoke_confirm'],
	'/api/v1/contacts/{id}': ['master_delete_confirm'],
	'/api/v1/document-types/{id}': ['master_delete_confirm'],
	'/api/v1/fields/{id}': [
		'master_delete_confirm',
		'field_delete_computed',
		'field_delete_computed_one',
		'field_delete_computed_some'
	],
	'/api/v1/spaces/{id}': ['space_delete_confirm'],
	'/api/v1/users/{id}': ['user_delete_confirm'],
	'/api/v1/webhooks/{id}': ['webhook_delete_confirm']
};
const RULES_NAMED: Record<string, readonly string[]> = {
	'/api/v1/folder-rules/{id}': ['folder_rule_delete_confirm'],
	'/api/v1/intake-folders/{id}': ['folder_delete_description'],
	'/api/v1/mail-rules/{id}': ['mail_rule_delete_confirm'],
	'/api/v1/mailboxes/{id}': ['mailbox_delete_description'],
	'/api/v1/rules/{id}': ['rule_delete_confirm'],
	'/api/v1/tags/{id}': [
		'tag_delete_confirm',
		'topic_delete_confirm',
		'contact_group_delete_confirm',
		'type_group_delete_confirm'
	]
};
const UNUSED_BY_RULES: readonly string[] = [
	'/api/v1/auth/oidc/link',
	'/api/v1/auth/sessions',
	'/api/v1/contacts/{id}/logo',
	'/api/v1/documents/trash/{id}',
	'/api/v1/documents/{id}',
	'/api/v1/documents/{id}/hidden',
	'/api/v1/documents/{id}/relations/{other_id}',
	'/api/v1/documents/{id}/resubmission',
	'/api/v1/documents/{id}/retention',
	'/api/v1/documents/{id}/seen',
	'/api/v1/lenses/{id}',
	'/api/v1/push/devices/{id}',
	'/api/v1/roles/{id}',
	'/api/v1/spaces/{id}/members/{user_id}',
	'/api/v1/users/{id}/oidc',
	'/api/v1/users/{id}/totp',
	'/api/v1/webhooks/{id}/secret'
];

function keys(catalogue: Record<string, string>): string[] {
	return Object.keys(catalogue)
		.filter((key) => key !== '$schema')
		.sort();
}

function placeholders(text: string): string[] {
	return [...text.matchAll(/\{(\w+)\}/g)].map((match) => match[1]).sort();
}

/** The keys of the texts a piece of code names (`m.<key>`). */
function textsIn(code: unknown): string[] {
	return nodesOf(
		code,
		({ type, object }) => type === 'MemberExpression' && (object as Node).name === 'm'
	).map(({ property }) => (property as Node).name!);
}

// A text with a number names what it counts in the plural ("{count} Dokumente"), and for 1 the
// caller takes its singular, `<key>_one` ("1 Dokument"): never "1 Dokumente". A text with a
// number that needs none stands here: nothing counted follows the number ("Seiten: {count}"),
// the number is never 1 (`merge_title`, from two on), or its singular has a name of its own
// (`master_topic_one` beside `master_topics_many`). A new text with `{count}` gets its `_one`,
// or its place in this list with the reason in mind. A reason of the API has no singular to
// choose: it says its number apart ("Versuche: {attempts}").
const NO_SINGULAR: ReadonlySet<string> = new Set([
	'automation_custom_decided_one_field',
	'automation_first_green',
	'automation_first_red',
	'automation_first_yellow',
	'automation_flow_done',
	'automation_flow_failed',
	'automation_flow_open',
	'automation_flow_review',
	'automation_flow_running',
	'bulk_all_hits_capped',
	'bulk_details_more',
	'bulk_merge_many',
	'bulk_select_all',
	'bulk_select_tab',
	'bulk_skipped',
	'classifier_history_examples',
	'classifier_signal_of',
	'details_characters_one_page',
	'details_characters_total',
	'details_page_characters',
	'details_separate_on_pages',
	'doc_pages',
	'doc_pages_short',
	'documents_total',
	'due_in',
	'expected_documents',
	'expected_every_days',
	'expected_spread',
	'facet_earlier_count',
	'facet_later_count',
	'facet_month_count',
	'facet_undated',
	'facet_year_count',
	'facts_more',
	'field_switch_checked',
	'field_switch_read_first',
	'field_valued_trash',
	'filter_dialog_count',
	'filters_expand_active',
	'filters_show',
	'folder_rule_preview_waiting',
	'holders_cases_first',
	'holders_of',
	'icon_search_more',
	'inbox_all_seen_done',
	'inbox_badge_new',
	'inbox_badge_processing',
	'inbox_badge_red',
	'inbox_badge_total',
	'inbox_badge_yellow',
	'mail_interval_hours',
	'mail_interval_minutes',
	'mail_rule_dry_run_attachments',
	'mail_rule_preview_before',
	'mail_rule_preview_waiting',
	'mail_test_ok',
	'mailbox_hidden_documents',
	'mailbox_waiting_rule',
	'maintenance_queued_contacts',
	'maintenance_queued_documents',
	'maintenance_waiting',
	'master_alias_more',
	'master_contacts_many',
	'master_fields_many',
	'master_groups_more',
	'master_identifiers_many',
	'master_required_count',
	'master_topics_many',
	'master_types_many',
	'matrix_chip_signals',
	'merge_title',
	'open_confirm_recommended',
	'open_confirm_recommended_do',
	'open_confirmed',
	'open_failed',
	'open_learned_at',
	'open_rejected',
	'overview_expected_more',
	'overview_failed_kind',
	'overview_lane_new',
	'overview_lane_red',
	'overview_lane_yellow',
	'page_edit_added',
	'page_edit_next_parts',
	'page_edit_parts_count',
	'preset_count_changed',
	'preset_count_created',
	'preset_count_mapped',
	'preset_count_refused',
	'preset_count_things',
	'preset_line_overwrite',
	'prompt_attempts',
	'prompt_requests',
	'push_rule_named',
	'push_rule_several',
	'push_waiting_many',
	'push_waiting_new',
	'reason_glyphs_repaired',
	'reason_glyphs_unrepaired',
	'reason_mail_attachments_left',
	'reason_recommend_confirm',
	'reason_recommend_confirm_named',
	'reason_recommend_reject_contacts',
	'reason_recommend_reject_foreign',
	'rule_preview_conflicts',
	'rule_preview_loading',
	'rule_preview_stopped',
	'search_total',
	'search_total_at_least',
	'search_total_meaning',
	'search_total_meaning_at_least',
	'selection_chip',
	'selection_selected',
	'stream_gap',
	'summary_characters',
	'summary_fields_partly',
	'tag_below',
	'token_scope_custom',
	'upload_summary_duplicates',
	'upload_summary_failed',
	'upload_summary_skipped',
	'upload_summary_uploaded',
	'user_delete_space',
	'users_deleted_count',
	'webhook_volume_run',
	'webhook_volume_times',
	'webhook_volume_total_exact'
]);

// The same for a number of another name ("{pages} Seiten"), where it stands right before what it
// counts. Here stand those that are never 1 (what Lekto sets, a size, more than a limit) and one
// whose singular has a name of its own (`details_characters_one_page`).
const NEVER_ONE: ReadonlySet<string> = new Set([
	'bulk_reprocess_model',
	'classifier_model_trained',
	'classifier_model_trained_until',
	'classifier_tested',
	'details_characters_total',
	'details_separate_stack_kept',
	'details_separate_stack_pages',
	'field_values_since',
	'folder_log_info',
	'lens_due_hint',
	'lens_group_soon',
	'mailbox_log_info',
	'prompt_characters',
	'prompt_image',
	'prompt_input',
	'prompt_output',
	'reason_document_too_many_pages',
	'reason_edit_too_many_pages',
	'reason_image_too_large',
	'reason_preview_too_many_pages',
	'reason_search_embed_dimensions',
	'reason_training_needs_examples',
	'reason_webhook_tests_too_many',
	'search_model_label',
	'text_length',
	'tokens_timed'
]);

// A help text (DESIGN.md, "Help and tooltips") has about 200 characters, and none more than this.
// The one text that is longer describes a dialog.
const HELP_LIMIT = 220;
const NO_HELP: ReadonlySet<string> = new Set(['open_confirm_recommended_hint']);

describe('messages', () => {
	it('have a singular beside every text that counts something', () => {
		const counting = keys(de).filter(
			(key) => de[key as keyof typeof de].includes('{count}') && !key.endsWith('_one')
		);
		const missing = counting.filter((key) => !(`${key}_one` in de) && !NO_SINGULAR.has(key));
		expect(missing).toEqual([]);
		// The list holds only what it is for.
		const stale = [...NO_SINGULAR].filter((key) => !counting.includes(key) || `${key}_one` in de);
		expect(stale).toEqual([]);
	});

	it('have a singular where a number of another name stands before what it counts', () => {
		// The names the callers give a formatted number, and the reasons of the API theirs. What a
		// number counts is a noun in German and a plural in English; "3 von 12 Dokumenten" keeps the
		// plural for one, and a limit (`max`, `min`) is more than one.
		const code = Object.values(product).join('\n');
		const numbers = new Set([
			...[...code.matchAll(/\b(\w+): formatNumber\(/g)].map(([, name]) => name),
			...Object.values(openapi['x-reasons']).flatMap((params) =>
				Object.entries(params)
					.filter(([, kind]) => kind === 'number')
					.map(([name]) => name)
			)
		]);
		for (const other of ['count', 'max', 'min']) numbers.delete(other);
		const counts = (name: string, german: string, english: string) => {
			const number = `(?<!\\b(?:von|of)(?: der| the)? )\\{${name}\\}[ \u00a0]`;
			return (
				new RegExp(`${number}(?:[a-zäöüß]+ )?(?!(?:MB|Min)\\b)[A-ZÄÖÜ]`).test(german) &&
				new RegExp(`${number}(?:(?!of )[a-z]+ )?[a-z-]{2,}s\\b`).test(english)
			);
		};
		expect(counts('pages', 'es hat {pages} leere Seiten', 'it has {pages} empty pages')).toBe(true);
		expect(counts('pages', '3 von {pages} Seiten', '3 of {pages} pages')).toBe(false);
		expect(counts('page', 'Seite {page} des Dokuments', 'page {page} of the document')).toBe(false);
		const counting = keys(de).filter(
			(key) =>
				!key.endsWith('_one') &&
				placeholders(catalogues.de[key]).some(
					(name) => numbers.has(name) && counts(name, catalogues.de[key], catalogues.en[key])
				)
		);
		const missing = counting.filter((key) => !(`${key}_one` in de) && !NEVER_ONE.has(key));
		expect(missing).toEqual([]);
		const stale = [...NEVER_ONE].filter((key) => !counting.includes(key) || `${key}_one` in de);
		expect(stale).toEqual([]);
	});

	it('have a singular for a mail rule where a folder rule has one, and the other way round', () => {
		// A text of a mail rule and its counterpart of a folder rule (`mail_rule_<x>`,
		// `folder_rule_<x>`) count alike: where one has `<key>_one`, so has the other.
		const counterpart = (key: string) =>
			key.startsWith('mail_rule_')
				? key.replace(/^mail_rule_/, 'folder_rule_')
				: key.replace(/^folder_rule_/, 'mail_rule_');
		const lonely = keys(de)
			.filter((key) => /^(?:mail|folder)_rule_.+_one$/.test(key))
			.filter((key) => counterpart(key).slice(0, -'_one'.length) in de)
			.filter((key) => !(counterpart(key) in de));
		expect(lonely).toEqual([]);
	});

	it('are each used somewhere in the UI', () => {
		// The UI never reads a text by a computed key (`m[…]`), so a key that stands nowhere as
		// `m.<key>` is a text nobody reads; it is deleted with what showed it.
		const code = Object.values(product).join('\n');
		expect(code).not.toMatch(/\bm\[/);
		const called = new Set([...code.matchAll(/\bm\.(\w+)\b/g)].map(([, key]) => key));
		expect(keys(de).filter((key) => !called.has(key))).toEqual([]);
	});

	it('say before a deletion what becomes of the rules, in both languages', () => {
		const deleted = Object.values(product).flatMap((source) =>
			[...source.matchAll(/\.DELETE\(\s*'([^']+)'/g)].map(([, path]) => path)
		);
		expect([...new Set(deleted)].sort()).toEqual(
			[...Object.keys(RULES_PAUSED), ...Object.keys(RULES_NAMED), ...UNUSED_BY_RULES].sort()
		);
		const silent = (questions: typeof RULES_NAMED, german: RegExp, english: RegExp) =>
			Object.values(questions)
				.flat()
				.filter((key) => !german.test(catalogues.de[key]) || !english.test(catalogues.en[key]));
		expect(silent(RULES_PAUSED, /\bRegeln\b.*\bpausiert\b/, /\brules\b.*\bpaused\b/i)).toEqual([]);
		expect(silent(RULES_NAMED, /\bRegeln?\b/, /\brules?\b/i)).toEqual([]);
	});

	it('quote the name of a thing a title deletes, in both languages', () => {
		// DESIGN.md, "Dialogs": "„Stromrechnung Oktober“ löschen". What a title deletes, revokes,
		// leaves or takes out of a relation or a filter stands in the language's quotation marks;
		// a person stands without.
		const PERSONS = new Set(['user_delete_named']);
		const { de: german, en: english } = catalogues;
		const named = keys(de).filter(
			(key) =>
				!PERSONS.has(key) &&
				(/\{(?:name|title)\}.? (?:löschen|widerrufen|verlassen)\??$/.test(german[key]) ||
					['filter_remove', 'master_filter_remove', 'relations_remove'].includes(key))
		);
		expect(named).toContain('rule_delete');
		expect(named.filter((key) => !/„\{\w+\}“/.test(german[key]))).toEqual([]);
		expect(named.filter((key) => !/“\{\w+\}”/.test(english[key]))).toEqual([]);
		for (const key of PERSONS) expect(german[key]).not.toMatch(/[„“]/);
	});

	it('have the same keys in every language', () => {
		expect(keys(de)).toEqual(keys(en));
	});

	it.each(Object.keys(catalogues))('are not empty in %s', (locale) => {
		const catalogue = catalogues[locale];
		const empty = keys(catalogue).filter((key) => !catalogue[key].trim());
		expect(empty).toEqual([]);
	});

	it('keep a help text short in every language', () => {
		const long = Object.values(catalogues).flatMap((catalogue) =>
			keys(catalogue).filter(
				(key) => /_(info|hint)$/.test(key) && catalogue[key].length > HELP_LIMIT
			)
		);
		expect([...new Set(long)]).toEqual([...NO_HELP]);
	});

	it('use the same placeholders in every language', () => {
		const differing = keys(en).filter(
			(key) =>
				placeholders(en[key as keyof typeof en]).join() !==
				placeholders(de[key as keyof typeof de]).join()
		);
		expect(differing).toEqual([]);
	});
});

describe('a text chosen by a name', () => {
	/** A name and the key of the text it chooses. */
	type Choice = [name: string, text: string];

	/** What a source chooses by a name, each table by itself: the entries of an object, the cases of a
	 * `switch`, the options of a list, called by their first string (`{ value: 'tls', label }`). */
	function tables(source: string): Choice[][] {
		const choices = (name: Node | null | undefined, code: unknown) =>
			textsIn(code).map((text): Choice => [String(name?.name ?? name?.value), text]);
		const isString = (node?: Node) => node?.type === 'Literal' && typeof node.value === 'string';
		const read: Record<string, (node: Node) => Choice[]> = {
			ObjectExpression: ({ properties }) =>
				(properties as Node[]).flatMap(({ key, value }) => choices(key as Node, value)),
			SwitchStatement: ({ cases }) =>
				(cases as Node[]).flatMap(({ test, consequent }) => choices(test as Node, consequent)),
			ArrayExpression: ({ elements }) =>
				(elements as (Node | null)[]).flatMap((element) => {
					const values = ((element?.properties ?? []) as Node[]).map(({ value }) => value as Node);
					return choices(values.find(isString), element);
				})
		};
		return nodesOf(treeOf(source), ({ type }) => type! in read).map((node) =>
			read[node.type!](node)
		);
	}

	/** A name as the key of a text writes it: `document.hidden` as `document_hidden` and `hidden`,
	 * `notFound` as `not_found`, `contact-groups` also as `contact_group`, `contact` and `group`. */
	const written = (name: string): string[] => {
		const forms = [name, name.replace(/^.*[.:/]/, '')].map((part) =>
			part
				.replace(/([a-z])([A-Z])/g, '$1_$2')
				.toLowerCase()
				.split(/[^a-z0-9]+/)
				.filter(Boolean)
				.join('_')
		);
		const parts = name.includes('-') ? name.split('-') : [];
		return [...forms, ...parts].flatMap((form) => [form, form.replace(/s$/, '')]);
	};

	/** The names of a table with the text of another one, though there is one of their own. */
	function swapped(table: Choice[]): string[] {
		const isWrong = ([name, text]: Choice) =>
			table
				.filter(([other]) => other !== name)
				.flatMap(([other]) => written(other))
				.filter((other) => !written(name).includes(other))
				.some((other) =>
					written(name).some((own) => {
						const right = `_${text}_`.replace(`_${other}_`, `_${own}_`).slice(1, -1);
						return right !== text && right in en;
					})
				);
		return table.filter(isWrong).map(([name, text]) => `${name}: ${text}`);
	}

	it('is found in an object, a `switch` and a list of options, by the name beside it', () => {
		const found = (code: string) => tables(asComponent(code)).flatMap(swapped);
		const events = (hidden: string, shown: string) =>
			`const EVENTS = { 'document.hidden': m.${hidden}, 'document.unhidden': m.${shown} };`;
		expect(found(events('event_hidden', 'event_unhidden'))).toEqual([]);
		expect(found(events('event_unhidden', 'event_hidden'))).toEqual([
			'document.hidden: event_unhidden',
			'document.unhidden: event_hidden'
		]);
		const notice = (mailbox: string) =>
			`switch (kind) {
				case 'webhook_disabled': body = m.push_webhook_disabled_body(); break;
				case 'mailbox_failed': body = m.${mailbox}({}, options);
			}`;
		expect(found(notice('push_mailbox_failed_body'))).toEqual([]);
		expect(found(notice('push_webhook_disabled_body'))).toEqual([
			'mailbox_failed: push_webhook_disabled_body'
		]);
		const security = (tls: string) =>
			`const OPTIONS = [{ value: 'tls', label: m.${tls}() }, { value: 'starttls', label: m.mail_security_starttls() }];`;
		expect(found(security('mail_security_tls'))).toEqual([]);
		expect(found(security('mail_security_starttls'))).toEqual(['tls: mail_security_starttls']);
		const nouns = (groups: string) =>
			`const NOUN = { 'type-groups': m.tag_kind_type, 'contact-groups': m.${groups}, topics: m.tag_kind_topic };`;
		expect(found(nouns('tag_kind_contact'))).toEqual([]);
		expect(found(nouns('tag_kind_type'))).toEqual(['contact-groups: tag_kind_type']);
	});

	it('is the one called by that name, not the one of a name beside it', () => {
		const read = Object.entries(product).map(([path, source]) =>
			tables(path.endsWith('.ts') ? asComponent(source) : source)
				.filter(({ length }) => length > 1)
				.map((table) => swapped(table).map((name) => `${path}: ${name}`))
		);
		expect(read.flat().length).toBeGreaterThan(300); // the tables are found
		expect(read.flat(2)).toEqual([]);
	});
});

describe('the words of a hand-over', () => {
	it('says the hand-over in the words of the move dialog, in both languages', () => {
		for (const locale of ['de', 'en'] as const) {
			const options = { locale };
			expect(m.space_suggestion_hand_over({ name: 'Erika' }, options)).toContain(
				m.move_hand_over({ name: 'Erika' }, options)
			);
			expect(m.move_handed_over({ name: 'Erika' }, options)).not.toMatch(/^An Erika/);
		}
	});
});

describe('a toast', () => {
	// A state over a second line: "Fertig", and below it what the rule changed.
	const STATES = ['rule_apply_done', 'rule_apply_failed', 'rule_apply_running'];

	/** The texts the calls of `toast` in a source say first. */
	function said(path: string, source: string): string[] {
		const toasts = nodesOf(
			treeOf(path.endsWith('.svelte') ? source : asComponent(source)),
			({ type, callee }) =>
				type === 'CallExpression' &&
				[callee as Node, (callee as Node).object as Node].some((node) => node?.name === 'toast')
		);
		return toasts.flatMap((toast) => textsIn((toast.arguments as Node[])[0]));
	}

	it('ends with a full stop, also a short one', () => {
		const keys = new Set(
			Object.entries(product)
				.filter(([path, source]) => !path.includes('/dev/') && /\btoast\b/.test(source))
				.flatMap(([path, source]) => said(path, source))
		);
		expect(keys.size).toBeGreaterThan(80);
		// A text that ends with a reason ends as the reason does.
		const open = [...keys].filter((key) =>
			Object.values(catalogues).some((texts) => !/(?:[.!?]|\{reason\})$/.test(texts[key]))
		);
		expect(open.sort()).toEqual(STATES);
	});
});

describe('a number and its unit', () => {
	it('never break apart: a no-break space joins them (DESIGN.md, "Formats")', () => {
		const apart = /\} (?:MB|KB|GB|kB|ms|dpi|px|%|min|Min\.)(?![\w])|\b(?:S|p|pp)\. \{/;
		const split = (catalog: Record<string, unknown>) =>
			Object.entries(catalog)
				.filter(([, text]) => typeof text === 'string' && apart.test(text))
				.map(([key]) => key);
		expect(split(de)).toEqual([]);
		expect(split(en)).toEqual([]);
		expect(apart.test('{size} MB')).toBe(true);
		expect(apart.test('S. {page}')).toBe(true);
		expect(apart.test('{size}\u00a0MB')).toBe(false);
	});
});
