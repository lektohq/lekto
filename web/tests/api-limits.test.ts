/**
 * The limits of the forms are the API's: each constant against `openapi.json`, which a backend
 * test keeps current, so a changed limit in the backend fails here until the web UI follows.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
 */
import { describe, expect, it } from 'vitest';
import openapi from '../openapi.json';
import { DUE_SOON_DAYS } from '#lib/card-fields.ts';
import { CODE_MAX } from '#lib/components/CodeDialog.svelte';
import { HOLDER_CASES_MAX } from '#lib/holder-cases.ts';
import { IDENTIFIER_VALUE_MAX } from '#lib/identifiers.ts';
import { LENS_LIMITS } from '#lib/lenses.ts';
import { LIMITS as FOLDER_LIMITS } from '#lib/intake-folders.ts';
import { LIMITS as MAILBOX_LIMITS } from '#lib/mailboxes.ts';
import { FOLDER_VALUE_MAX } from '#lib/folder-rules.ts';
import { MAIL_VALUE_MAX, MAX_STEPS } from '#lib/mail-rules.ts';
import { KEYWORD_MAX, MAIL_TEXT_MAX } from '#lib/mail-traits.ts';
import { MAX_DOCUMENTS, MAX_HITS } from '#lib/bulk.ts';
import { SEARCH_PAGE_MAX } from '#lib/list-places.ts';
import { MAX_MERGED } from '#lib/merge.ts';
import { MAX_NOTE } from '#lib/resubmission.ts';
import { MAX_PROPOSAL_NOTE } from '#lib/proposals.ts';
import { ROLE_NAME_MAX } from '#lib/roles.ts';
import { MASTER_LIMITS } from '#lib/masterdata-api.ts';
import { PROFILE_LIMITS } from '#lib/profile.ts';
import { LIMITS, MAX_SHIFT } from '#lib/rules/model.ts';
import { TREE_LIMITS } from '#lib/rules/tree.ts';
import { MAX_CHOSEN } from '#lib/bulk.ts';
import { MAX_SELECTED } from '#lib/selection.ts';
import { TIMEOUT, TIMEOUT_MINUTES } from '#lib/tasks.ts';
import { TOKEN_NAME_MAX } from '#lib/tokens.svelte.ts';
import { WEBHOOK_LIMITS } from '#lib/webhooks.ts';
import { components, line, offenders, product, testing } from './sources.ts';

type Node = {
	$ref?: string;
	anyOf?: Node[];
	type?: string;
	properties?: Record<string, Node>;
	items?: Node;
	[key: string]: unknown;
};

const schemas = (openapi as unknown as { components: { schemas: Record<string, Node> } }).components
	.schemas;

/** A node with its reference resolved, of a union the branch that has `key` (a list's
 * `maxItems` beside a text), else the first that is not null. */
function resolve(node: Node, key?: string): Node {
	if (node.$ref !== undefined) return resolve(schemas[node.$ref.split('/').pop()!], key);
	if (node.anyOf !== undefined) {
		const branches = node.anyOf.map((each) => resolve(each));
		return (
			branches.find((each) => key !== undefined && key in each) ??
			branches.find((each) => each.type !== 'null')!
		);
	}
	return node;
}

/** `Schema.property.property[]`: `[]` steps into the items. A path that is gone throws. */
function at(path: string, key?: string): Node {
	const [name, ...steps] = path.split('.');
	let node = schemas[name];
	if (node === undefined) throw new Error(`no schema ${name}`);
	for (const step of steps) {
		const items = step.endsWith('[]');
		const child = resolve(node).properties?.[items ? step.slice(0, -2) : step];
		if (child === undefined) throw new Error(`no ${step} in ${path}`);
		node = items ? resolve(child).items! : child;
	}
	return resolve(node, key);
}

/** A query parameter of `method path`. */
function param(path: string, method: 'get' | 'post', name: string): Node {
	const paths = (
		openapi as unknown as {
			paths: Record<string, Record<string, { parameters: { name: string; schema: Node }[] }>>;
		}
	).paths;
	const found = paths[path]?.[method]?.parameters.find((each) => each.name === name);
	if (found === undefined) throw new Error(`no ${name} at ${method} ${path}`);
	return resolve(found.schema);
}

/** A part of the multipart body of `POST path`, as the JSON it carries. */
function formPart(path: string, name: string): Node {
	const paths = (
		openapi as unknown as {
			paths: Record<
				string,
				{
					post: {
						requestBody: {
							content: Record<string, { schema: { properties: Record<string, Node> } }>;
						};
					};
				}
			>;
		}
	).paths;
	const part = paths[path]?.post.requestBody.content['multipart/form-data'].schema.properties[name];
	if (part === undefined) throw new Error(`no ${name} in POST ${path}`);
	return resolve((part.contentSchema as Node | undefined) ?? part);
}

type Key = 'maxLength' | 'maxItems' | 'minimum' | 'maximum' | 'default';

const W = WEBHOOK_LIMITS;
const M = MASTER_LIMITS;
const P = PROFILE_LIMITS;

const PAIRS: [label: string, ours: number, path: string, key: Key][] = [
	['HOLDER_CASES_MAX', HOLDER_CASES_MAX, 'HolderCasesOut.cases', 'maxItems'],
	['MAX_CHOSEN', MAX_CHOSEN, 'BulkRequest.document_ids', 'maxItems'],
	['WEBHOOK_LIMITS.name', W.name, 'WebhookCreate.name', 'maxLength'],
	['WEBHOOK_LIMITS.name', W.name, 'WebhookPatch.name', 'maxLength'],
	['WEBHOOK_LIMITS.url', W.url, 'WebhookCreate.url', 'maxLength'],
	['WEBHOOK_LIMITS.body', W.body, 'WebhookCreate.body_template', 'maxLength'],
	['WEBHOOK_LIMITS.headers', W.headers, 'WebhookCreate.headers', 'maxItems'],
	['WEBHOOK_LIMITS.headerName', W.headerName, 'HeaderIn.name', 'maxLength'],
	['WEBHOOK_LIMITS.headerValue', W.headerValue, 'HeaderIn.value', 'maxLength'],
	['WEBHOOK_LIMITS.openTasks.min', W.openTasks.min, 'WebhookCreate.max_open_tasks', 'minimum'],
	['WEBHOOK_LIMITS.openTasks.max', W.openTasks.max, 'WebhookCreate.max_open_tasks', 'maximum'],
	[
		'WEBHOOK_LIMITS.openTasks.default',
		W.openTasks.default,
		'WebhookCreate.max_open_tasks',
		'default'
	],
	['TIMEOUT.min', TIMEOUT.min, 'AskWebhookAction.timeout_seconds', 'minimum'],
	['TIMEOUT.max', TIMEOUT.max, 'AskWebhookAction.timeout_seconds', 'maximum'],
	['TIMEOUT.default', TIMEOUT.default, 'AskWebhookAction.timeout_seconds', 'default'],
	['TIMEOUT.min', TIMEOUT.min, 'WebhookModelCallIn.timeout_seconds', 'minimum'],
	['TIMEOUT.max', TIMEOUT.max, 'WebhookModelCallIn.timeout_seconds', 'maximum'],
	['TIMEOUT.default', TIMEOUT.default, 'WebhookModelCallIn.timeout_seconds', 'default'],
	['LIMITS.stepName', LIMITS.stepName, 'AskWebhookAction.name', 'maxLength'],
	['LIMITS.name', LIMITS.name, 'RuleCreate.name', 'maxLength'],
	['LIMITS.name', LIMITS.name, 'MailRuleCreate.name', 'maxLength'],
	['LIMITS.priorityMin', LIMITS.priorityMin, 'RuleCreate.priority', 'minimum'],
	['LIMITS.priorityMax', LIMITS.priorityMax, 'RuleCreate.priority', 'maximum'],
	['LIMITS.actions', LIMITS.actions, 'RuleCreate.actions', 'maxItems'],
	['LIMITS.text', LIMITS.text, 'SetTitleAction.template', 'maxLength'],
	['LIMITS.text', LIMITS.text, 'ForceReviewAction.reason', 'maxLength'],
	['LIMITS.text', LIMITS.text, 'NotifyAction.title', 'maxLength'],
	['LIMITS.text', LIMITS.text, 'NotifyAction.text', 'maxLength'],
	['LIMITS.text', LIMITS.text, 'SetResubmissionAction.note', 'maxLength'],
	['MAX_NOTE', MAX_NOTE, 'ResubmissionIn.note', 'maxLength'],
	['MAX_NOTE', MAX_NOTE, 'SetResubmissionAction.note', 'maxLength'],
	['MAX_PROPOSAL_NOTE', MAX_PROPOSAL_NOTE, 'ProposalReject.note', 'maxLength'],
	['LIMITS.notifyUsers', LIMITS.notifyUsers, 'NotifyAction.user_ids', 'maxItems'],
	['MAX_SHIFT', MAX_SHIFT, 'DateShiftSchema.count', 'maximum'],
	['LIMITS.list', LIMITS.list, 'ConditionSchema.value', 'maxItems'],
	['LIMITS.list', LIMITS.list, 'AddTagsAction.tag_ids', 'maxItems'],
	['LIMITS.path', LIMITS.path, 'ConditionSchema.path', 'maxLength'],
	['MAIL_VALUE_MAX', MAIL_VALUE_MAX, 'MailConditionBody.value', 'maxLength'],
	['FOLDER_VALUE_MAX', FOLDER_VALUE_MAX, 'FolderConditionBody.value', 'maxLength'],
	[
		'TREE_LIMITS.conditions',
		TREE_LIMITS.conditions,
		'GroupItems_ConditionSchema_-Input',
		'maxItems'
	],
	['MAX_STEPS', MAX_STEPS, 'MailRuleCreate.after', 'maxItems'],
	['FOLDER_LIMITS.name', FOLDER_LIMITS.name, 'IntakeFolderCreate.name', 'maxLength'],
	['FOLDER_LIMITS.path', FOLDER_LIMITS.path, 'IntakeFolderCreate.path', 'maxLength'],
	['FOLDER_LIMITS.path', FOLDER_LIMITS.path, 'IntakeFolderCreate.move_to', 'maxLength'],
	['FOLDER_LIMITS.path', FOLDER_LIMITS.path, 'IntakeFolderCreate.failed_to', 'maxLength'],
	['MAILBOX_LIMITS.name', MAILBOX_LIMITS.name, 'MailboxCreate.name', 'maxLength'],
	['MAILBOX_LIMITS.host', MAILBOX_LIMITS.host, 'MailboxCreate.host', 'maxLength'],
	['MAILBOX_LIMITS.username', MAILBOX_LIMITS.username, 'MailboxCreate.username', 'maxLength'],
	['MAILBOX_LIMITS.password', MAILBOX_LIMITS.password, 'MailboxCreate.password', 'maxLength'],
	['MAILBOX_LIMITS.clientId', MAILBOX_LIMITS.clientId, 'MailOAuthIn.client_id', 'maxLength'],
	[
		'MAILBOX_LIMITS.clientSecret',
		MAILBOX_LIMITS.clientSecret,
		'MailOAuthIn.client_secret',
		'maxLength'
	],
	['MAILBOX_LIMITS.tenant', MAILBOX_LIMITS.tenant, 'MailOAuthIn.tenant', 'maxLength'],
	['MAILBOX_LIMITS.url', MAILBOX_LIMITS.url, 'MailOAuthIn.authorize_url', 'maxLength'],
	['MAILBOX_LIMITS.url', MAILBOX_LIMITS.url, 'MailOAuthIn.token_url', 'maxLength'],
	['MAILBOX_LIMITS.scope', MAILBOX_LIMITS.scope, 'MailOAuthIn.scopes[]', 'maxLength'],
	['MAILBOX_LIMITS.scopes', MAILBOX_LIMITS.scopes, 'MailOAuthIn.scopes', 'maxItems'],
	['MAILBOX_LIMITS.folder', MAILBOX_LIMITS.folder, 'MailboxCreate.folders[]', 'maxLength'],
	['MAILBOX_LIMITS.folders', MAILBOX_LIMITS.folders, 'MailboxCreate.folders', 'maxItems'],
	['MAILBOX_LIMITS.folders', MAILBOX_LIMITS.folders, 'MailboxPatch.folders', 'maxItems'],
	...(['ContactCreate', 'DocumentTypeCreate', 'TagCreate', 'FieldCreate', 'SpaceCreate'].map(
		(schema) => ['MASTER_LIMITS.name', M.name, `${schema}.name`, 'maxLength']
	) as [string, number, string, Key][]),
	...(['DocumentTypeCreate', 'FieldCreate', 'SpaceCreate'].map((schema) => [
		'MASTER_LIMITS.description',
		M.description,
		`${schema}.description`,
		'maxLength'
	]) as [string, number, string, Key][]),
	['MASTER_LIMITS.alias', M.alias, 'ContactCreate.aliases[]', 'maxLength'],
	['MASTER_LIMITS.alias', M.alias, 'ContactPatch.aliases[]', 'maxLength'],
	['MASTER_LIMITS.aliases', M.aliases, 'ContactCreate.aliases', 'maxItems'],
	['MASTER_LIMITS.aliases', M.aliases, 'ContactPatch.aliases', 'maxItems'],
	['MASTER_LIMITS.titlePattern', M.titlePattern, 'DocumentTypeCreate.title_pattern', 'maxLength'],
	...(['FieldCreate', 'FieldPatch', 'FieldSwitchIn'].map((schema) => [
		'MASTER_LIMITS.template',
		M.template,
		`${schema}.template`,
		'maxLength'
	]) as [string, number, string, Key][]),
	['MASTER_LIMITS.position.min', M.position.min, 'FieldCreate.position', 'minimum'],
	['MASTER_LIMITS.position.max', M.position.max, 'FieldCreate.position', 'maximum'],
	['PROFILE_LIMITS.username', P.username, 'UserCreate.username', 'maxLength'],
	['PROFILE_LIMITS.displayName', P.displayName, 'UserCreate.display_name', 'maxLength'],
	['PROFILE_LIMITS.displayName', P.displayName, 'ProfilePatch.display_name', 'maxLength'],
	['PROFILE_LIMITS.alias', P.alias, 'ProfilePatch.aliases[]', 'maxLength'],
	['PROFILE_LIMITS.aliases', P.aliases, 'ProfilePatch.aliases', 'maxItems'],
	...(['IdentifierIn', 'PersonIdentifierIn', 'ContactNumberIn'].map((schema) => [
		'IDENTIFIER_VALUE_MAX',
		IDENTIFIER_VALUE_MAX,
		`${schema}.value`,
		'maxLength'
	]) as [string, number, string, Key][]),
	['LENS_LIMITS.name', LENS_LIMITS.name, 'LensCreate.name', 'maxLength'],
	['LENS_LIMITS.cardFields', LENS_LIMITS.cardFields, 'LensCreate.card_field_ids', 'maxItems'],
	['ROLE_NAME_MAX', ROLE_NAME_MAX, 'RoleCreate.name', 'maxLength'],
	['ROLE_NAME_MAX', ROLE_NAME_MAX, 'RolePatch.name', 'maxLength'],
	['TOKEN_NAME_MAX', TOKEN_NAME_MAX, 'TokenCreate.name', 'maxLength'],
	['CODE_MAX', CODE_MAX, 'CodeIn.code', 'maxLength']
];

/** The limits no field of a schema can say (`x-limits` of the API). */
const NAMED: [label: string, ours: number, name: string][] = [
	['LIMITS.stars', LIMITS.stars, 'pattern_stars'],
	['LIMITS.pattern', LIMITS.pattern, 'regex_length'],
	['TREE_LIMITS.depth', TREE_LIMITS.depth, 'condition_depth'],
	['MAIL_TEXT_MAX', MAIL_TEXT_MAX, 'mail_text_length'],
	['KEYWORD_MAX', KEYWORD_MAX, 'keyword_length'],
	['MAX_DOCUMENTS', MAX_DOCUMENTS, 'bulk_documents'],
	['DUE_SOON_DAYS', DUE_SOON_DAYS, 'due_soon_days']
];

const named = (openapi as unknown as { 'x-limits': Record<string, number> })['x-limits'];

/** A field that is a number or a length of its own and no limit of the API (`#rrggbb`, an ISO
 * 4217 currency, a sign-in code). This list may only shrink. */
const FORMATS = new Set([
	'/src/lib/components/ColorPicker.svelte',
	'/src/lib/components/FieldValueInput.svelte',
	'/src/lib/components/rules/ValueInput.svelte',
	'/src/routes/login/+page.svelte'
]);

/** Each exported constant whose name has `MAX` (`MAX_*`, `*_MAX*`) that is not a line of `PAIRS`,
 * with where it is held to the API or why it is not an API limit. A new one needs its line in
 * `PAIRS`, or its entry (and the check) here. */
const MAX_CONSTANTS: Record<string, string> = {
	MAX_HITS: 'the search in pages',
	MAX_MERGED: 'the merge',
	MAX_SELECTED: 'the selection by id',
	RETRY_MAX_MS: 'the longest wait before the event stream is opened again, no limit of the API',
	SEARCH_PAGE_MAX: 'the search in pages',
	SEARCH_PLACES_MAX: 'how far previous/next looks, no limit of the API',
	SHARED_MAX_BYTES: 'how much shared files wait on the device, no limit of the API',
	SHARED_MAX_FILES: 'how much shared files wait on the device, no limit of the API'
};

/** The objects of limits, by the name their lines carry. `LIMITS` spreads `TREE_LIMITS`, whose
 * keys stand under their own name. */
const OBJECTS: Record<string, object> = {
	FOLDER_LIMITS,
	LENS_LIMITS,
	LIMITS: Object.fromEntries(Object.entries(LIMITS).filter(([key]) => !(key in TREE_LIMITS))),
	MAILBOX_LIMITS,
	MASTER_LIMITS,
	PROFILE_LIMITS,
	TREE_LIMITS,
	WEBHOOK_LIMITS
};

/** The name of each number of an object of limits, `WEBHOOK_LIMITS.openTasks.min`. */
const leaves = (name: string, value: unknown): string[] =>
	typeof value === 'object' && value !== null
		? Object.entries(value).flatMap(([key, inner]) => leaves(`${name}.${key}`, inner))
		: [name];

describe('the limits of the forms', () => {
	it.each(PAIRS)('%s is the API’s (%s %s)', (_, ours, path, key) => {
		// A default stands at the property itself, before a nullable branch is resolved.
		expect(ours).toBe(at(path, key)[key]);
	});

	it.each(NAMED)('%s is the API’s (x-limits %s)', (_, ours, name) => {
		expect(ours).toBe(named[name]);
	});

	it('shows the time to answer in minutes, as long as the API takes it in seconds', () => {
		const seconds = Object.entries(TIMEOUT_MINUTES).map(([key, minutes]) => [key, minutes * 60]);
		expect(Object.fromEntries(seconds)).toEqual(TIMEOUT);
	});

	it('holds each limit the API names', () => {
		expect(NAMED.map(([, , name]) => name).sort()).toEqual(Object.keys(named).sort());
	});

	it('holds every exported limit to the API, and lists none that is gone', () => {
		const exported = Object.values(product)
			.flatMap((source) => [...source.matchAll(/^\s*export const ([A-Z][A-Z0-9_]*)\b/gm)])
			.map((found) => found[1])
			.filter((name) => name.includes('MAX'))
			.sort();
		const paired = [...PAIRS, ...NAMED]
			.map(([name]) => name.split('.')[0])
			.filter((name) => name.includes('MAX'));
		// What is read: a floor under it, so that a pattern that finds nothing fails.
		expect(exported.length).toBeGreaterThan(20);
		expect(exported).toEqual([...new Set([...paired, ...Object.keys(MAX_CONSTANTS)])].sort());
		expect(paired.filter((name) => name in MAX_CONSTANTS)).toEqual([]);
	});

	it('holds each key of an object of limits to the API, and knows every such object', () => {
		const objects = Object.values(product).flatMap((source) => [
			...source.matchAll(/^\s*export const (?:[A-Z_]+_)?LIMITS\b/gm)
		]);
		expect(objects).toHaveLength(Object.keys(OBJECTS).length);
		const held = new Set([...PAIRS, ...NAMED].map(([name]) => name));
		const keys = Object.entries(OBJECTS).flatMap(([name, limits]) => leaves(name, limits));
		expect(keys.filter((key) => !held.has(key))).toEqual([]);
	});

	it('finds a limit in any branch of a union, not only the first', () => {
		// `ConditionSchema.value` is a text, a number, … or a list: its `maxItems` is the list's.
		expect(at('ConditionSchema.value', 'maxItems').maxItems).toBe(100);
		expect(at('ConditionSchema.value').type).toBe('string');
	});

	it('reads a search in pages as large as the API takes, as far as it looks', () => {
		expect(SEARCH_PAGE_MAX).toBe(param('/api/v1/documents/search', 'post', 'limit').maximum);
		// A search by words reaches its hits up to this offset.
		expect(MAX_HITS).toBe(param('/api/v1/documents/search', 'post', 'offset').maximum);
	});

	it('merges as many documents as an edit takes', () => {
		expect(MAX_MERGED).toBe(formPart('/api/v1/documents/{id}/edit', 'documents').maxItems);
	});

	it('selects as many documents by id as the list takes', () => {
		expect(MAX_SELECTED).toBe(param('/api/v1/documents', 'get', 'ids').maxItems);
	});

	it('types no limit into a component: each comes from its constant', () => {
		const literal = /\b(?:maxlength|min|max)=(?:\{-?\d|"-?\d)/;
		expect(
			offenders((source) => line(source, literal), { files: components, except: FORMATS })
		).toEqual([]);
	});

	it('counts the characters of a text as the API does, never by its length in JavaScript', () => {
		const own = /\b(?:value|text|name|note|title|template)\.length\s*(?:>|<=)\s*[A-Za-z]/;
		expect(line('if (name.length > LIMITS.name) {', own)).not.toBeNull();
		expect(line('if (tooLong(name, LIMITS.name)) {', own)).toBeNull();
		expect(
			offenders((source) => line(source, own), {
				// A keyword is of ASCII alone: there both count the same.
				except: ['/src/lib/mail-traits.ts']
			})
		).toEqual([]);
	});

	it('gives the template editors no limit of their own', () => {
		const own = /maxlength = \d|maxlength \?\? \d/;
		expect(
			offenders(
				(source, path) => (/\/templates?\/|template-editor/.test(path) ? line(source, own) : null),
				{ files: { ...product, ...testing } }
			)
		).toEqual([]);
	});
});
