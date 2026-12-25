/**
 * A rule as the builder edits it: the API's definition with a key on every group, condition
 * and action, by which errors and focus find their block. Values keep the API's JSON form:
 * `toApi(fromApi(definition))` gives the definition back unchanged.
 *
 * The tables and limits mirror `lekto.core.domain.rules`; the API checks everything again.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-rules.md`.
 */
import { fieldKey } from '#lib/check-fields.ts';
import type { components } from '#lib/api/schema.ts';
import { characters } from '#lib/characters.ts';
import { everyOf } from '#lib/every-of.ts';
import {
	conditionsOf,
	depthOf,
	levelOf,
	move,
	newGroup as newTreeGroup,
	nextKey,
	treeFromApi,
	treeToApi,
	TREE_LIMITS,
	type ApiTree,
	type TreeGroup
} from '#lib/rules/tree.ts';
import { emptyValue, isMoney, isPeriod } from '#lib/fields.ts';
import { FOLDER_FIELD_OPERATORS } from '#lib/folder-fields.ts';
import { isKeyword, MAIL_FIELD_OPERATORS, type MailField } from '#lib/mail-traits.ts';
import { readIsoDay } from '#lib/dates.ts';
import { readPeriod, writePeriod } from '#lib/periods.ts';
import { TIMEOUT } from '#lib/tasks.ts';

type Schemas = components['schemas'];

export type ConditionField = Schemas['ConditionSchema']['field'];
export type Operator = Schemas['Operator'];
export type Trigger = Schemas['Trigger'];
export type Channel = Schemas['Channel'];
export type FieldType = Schemas['FieldType'];
export type Money = Schemas['MoneyValue'];
export type Period = Schemas['PeriodValue'];
export type Value =
	string | boolean | number | Money | Period | string[] | (string | number | boolean)[] | null;
export type ApiCondition = Schemas['ConditionSchema'];
export type ApiGroup =
	Schemas['AllGroup_ConditionSchema_-Output'] | Schemas['AnyGroup_ConditionSchema_-Output'];
/** An action as the API answers with it: a condition step whose conditions an update dropped
 * has none (`conditions` null). */
export type ApiAction = Schemas['RuleOut']['actions'][number];
/** An action as the builder writes it: a condition step has its conditions. */
export type WrittenAction =
	Exclude<ApiAction, { type: 'condition' }> | { type: 'condition'; conditions: ApiGroup };
export type ActionType = ApiAction['type'];
export type Missing = Schemas['Missing'];
export type ApiDate = Schemas['DateTriggerSchema'];
export type DateBase = Schemas['DateBase'];
export type Unit = Schemas['Unit'];
export type End = Schemas['End'];
export type Bound = Schemas['Bound'];
export type ApiDefinition = Pick<
	Schemas['RuleOut'],
	'name' | 'priority' | 'triggers' | 'date' | 'conditions' | 'actions'
>;
/** A rule as the builder writes it (`toApi`) and the API takes it. */
export type WrittenDefinition = Omit<ApiDefinition, 'actions'> & { actions: WrittenAction[] };
/** A rule or one of its versions to read: a version whose conditions an update dropped has
 * none (`conditions` null), and so has a condition step of it. */
export type ReadDefinition = Pick<
	Schemas['RuleVersionOut'],
	'name' | 'priority' | 'triggers' | 'date' | 'conditions' | 'actions'
>;

export interface ConditionNode {
	kind: 'condition';
	key: string;
	field: ConditionField;
	op: Operator;
	value: Value;
	fieldId: string | null;
	caseSensitive: boolean;
	/** A condition on what a step brought: `<step>.<key>…`; null for other fields. */
	path: string | null;
	/** A condition on the document's facts: their kind; null for other fields. */
	factKind: string | null;
}

/** A group of a document rule's conditions: the tree every rule has (`tree.ts`). */
export type GroupNode = TreeGroup<ConditionNode>;

export type RuleNode = ConditionNode | GroupNode;
/** A step that checks: its conditions as the builder edits them. */
export interface ConditionStepNode {
	key: string;
	type: 'condition';
	conditions: GroupNode;
}
export type ActionNode =
	| (Exclude<ApiAction, { type: 'condition' | 'set_field' }> & { key: string })
	| SetFieldNode
	| ConditionStepNode;
/** An action of one kind. */
export type ActionOf<T extends ActionType> = Extract<ActionNode, { type: T }>;
/** Setting a field: `templated` says whether the value is edited as a template or as a fixed
 * value (the builder's own, not sent; unset: `isTemplated` decides from the value). */
export type SetFieldNode = Extract<ApiAction, { type: 'set_field' }> & {
	key: string;
	templated?: boolean;
};

/** The trigger `date` as the builder edits it: the shift by its direction and size, which
 * stay while "on the day" is chosen. The API's form: `dateFromApi`, `dateToApi`. */
export interface DateNode {
	base: DateBase;
	/** The field of the base `field`; null for the others. */
	fieldId: string | null;
	/** Of a period field: its start or end; null for a date field and the other bases. */
	bound: Bound | null;
	direction: 'on' | 'before' | 'after';
	count: number;
	unit: Unit;
	endOf: End | null;
}

/** The document the trigger `date` reaches next, as the server counts it
 * (`POST /rules/dates/sample`). */
export type DateSample = components['schemas']['RuleDateSampleOut'];

export interface RuleModel {
	name: string;
	priority: number;
	triggers: Trigger[];
	/** The trigger `date`'s, kept while the trigger is off; sent only with it. */
	date: DateNode;
	conditions: GroupNode;
	actions: ActionNode[];
}

/** What the builder needs to know about a field. */
export interface FieldInfo {
	id: string;
	data_type: FieldType;
	choices: readonly string[];
}

export const LIMITS = {
	...TREE_LIMITS,
	actions: 20,
	list: 100,
	text: 500,
	pattern: 200,
	/** `*` in one level of a pattern of paths. */
	stars: 4,
	/** The path of a condition on a step's answer. */
	path: 200,
	name: 200,
	priorityMin: 0,
	priorityMax: 1000,
	stepName: 50,
	/** Persons a rule notifies by name at most. */
	notifyUsers: 20
} as const;

export const DEFAULT_PRIORITY = 100;
/** The triggers, in the order the builder offers them. */
export const TRIGGERS = everyOf<Trigger>()(['ingest', 'change', 'date']);
/** The triggers of a new rule. */
export const DEFAULT_TRIGGERS: readonly Trigger[] = ['ingest', 'change'];
export const UNITS = everyOf<Unit>()(['days', 'weeks', 'months', 'years']);
export const ENDS = everyOf<End>()(['month', 'quarter', 'year']);
/** How far the trigger `date` shifts at least and at most (`lekto.core.domain.dates`). */
export const MIN_SHIFT = 1;
export const MAX_SHIFT = 100_000;
/** The shift of a new trigger `date`: 14 days before. */
const DEFAULT_SHIFT = 14;
export const CHANNELS = everyOf<Channel>()(['web', 'api', 'migration', 'mail', 'folder']);
/** The fields of a rule's head; a condition step has `step` too. */
export const CONDITION_FIELDS = everyOf<Exclude<ConditionField, 'step'>>()([
	'contact',
	'contact_group',
	'document_type',
	'document_type_group',
	'topic',
	'tags',
	'channel',
	'document_date',
	'resubmission',
	'retention',
	'hidden',
	'text',
	'field',
	'fact',
	'relation',
	'mail_mailbox',
	'mail_sender',
	'mail_recipient',
	'mail_to',
	'mail_cc',
	'mail_subject',
	'mail_importance',
	'mail_keyword',
	'mail_flag',
	'folder',
	'folder_subfolder',
	'folder_filename'
]);
export const STEP_CONDITION_FIELDS: readonly ConditionField[] = ['step', ...CONDITION_FIELDS];
/** Where a document came from, as a condition looks at it: the mail it came with, the intake
 * folder its file lay in. The subject choice names the source ("Mail", "Ordner"), a second
 * choice its part (as "Feld" is followed by the field), in the order of the channel's rules. */
export const SOURCES = ['mail', 'folder'] as const;
export type Source = (typeof SOURCES)[number];

/** The source a condition field is a part of; null for the others. */
export function sourceOf(field: string): Source | null {
	return SOURCES.find((source) => field === source || field.startsWith(`${source}_`)) ?? null;
}

/** The parts of a source, in the order of `CONDITION_FIELDS`. */
export const SOURCE_PARTS: Record<Source, readonly ConditionField[]> = {
	mail: CONDITION_FIELDS.filter((field) => sourceOf(field) === 'mail'),
	folder: CONDITION_FIELDS.filter((field) => sourceOf(field) === 'folder')
};

/** What a condition compares its field with: an id chosen by name (`REFERENCES`), one of a fixed
 * list, a day, a text, a path (`matches` takes a pattern of paths there, `*`, `**`, `?`, no
 * regular expression), yes or no, or what a step answered. */
export type ComparedKind =
	| 'contact'
	| 'document_type'
	| 'tag'
	| 'mailbox'
	| 'folder'
	| 'channel'
	| 'importance'
	| 'flag'
	| 'keyword'
	| 'day'
	| 'text'
	| 'path'
	| 'yes_no'
	| 'answer';

const COMPARED: Record<Exclude<ConditionField, 'field'>, ComparedKind> = {
	contact: 'contact',
	contact_group: 'tag',
	document_type: 'document_type',
	document_type_group: 'tag',
	topic: 'tag',
	tags: 'tag',
	channel: 'channel',
	text: 'text',
	document_date: 'day',
	resubmission: 'day',
	retention: 'day',
	hidden: 'yes_no',
	step: 'answer',
	fact: 'text',
	relation: 'document_type',
	mail_mailbox: 'mailbox',
	mail_sender: 'text',
	mail_recipient: 'text',
	mail_to: 'text',
	mail_cc: 'text',
	mail_subject: 'text',
	mail_importance: 'importance',
	mail_keyword: 'keyword',
	mail_flag: 'flag',
	folder: 'folder',
	folder_subfolder: 'path',
	folder_filename: 'path'
};

/** What a condition on `field` compares with; null for a field of the documents, whose type
 * tells (`FIELD_TYPE_OPERATORS`). */
export function comparedKind(field: ConditionField): ComparedKind | null {
	return field === 'field' ? null : COMPARED[field];
}

/** What is chosen by name and kept as an id. */
const REFERENCES: ReadonlySet<ComparedKind | null> = new Set([
	'contact',
	'document_type',
	'tag',
	'mailbox',
	'folder'
] as const);

/** The part of the mail a condition looks at, by the mail rules' name of it; null for other
 * fields and the mailbox. */
export function mailPart(field: ConditionField): MailField | null {
	const parts = Object.keys(MAIL_FIELD_OPERATORS) as MailField[];
	return parts.find((part) => field === `mail_${part}`) ?? null;
}

/** Whether a condition runs a regular expression: `matches`, but on a path a pattern. Only
 * then it may heed the case. */
export function isRegex(condition: Pick<ConditionNode, 'field' | 'op'>): boolean {
	return condition.op === 'matches' && comparedKind(condition.field) !== 'path';
}

/** A `[…]` of a pattern, as the core reads it: what stands in it is no `*` of the pattern. */
const BRACKETS = /\[!?\]?[^\]]*\]/g;

/** The `*` of a level of a pattern, `*` beside `*` once. */
function starsOf(level: string): number {
	return level.replace(BRACKETS, '?').match(/\*+/g)?.length ?? 0;
}

/** A pattern of paths `matches` takes: some level besides the slashes, no `.` or `..`, at most
 * `LIMITS.stars` `*` in a level (a level `**` not counted). */
export function isPathPattern(value: string): boolean {
	const levels = value.trim().split('/').filter(Boolean);
	return (
		levels.length > 0 &&
		levels.every(
			(level) =>
				level !== '.' && level !== '..' && (level === '**' || starsOf(level) <= LIMITS.stars)
		)
	);
}

const ALL_OPERATORS = everyOf<Operator>()([
	'is',
	'in',
	'contains',
	'matches',
	'gt',
	'lt',
	'present',
	'missing',
	'starts_with',
	'ends_with',
	'overlaps'
]);
const REFERENCE: readonly Operator[] = ['is', 'in', 'present', 'missing'];
const ORDERED: readonly Operator[] = ['is', 'gt', 'lt', 'present', 'missing'];
const TEXTUAL: readonly Operator[] = ['is', 'in', 'contains', 'matches', 'present', 'missing'];
const TAGS: readonly Operator[] = ['contains', 'in', 'present', 'missing'];

/** The condition fields on tags, and the scope of the tags each names. */
export const TAG_FIELDS = {
	tags: 'document',
	contact_group: 'contact',
	document_type_group: 'document_type'
} as const satisfies Partial<Record<ConditionField, Schemas['TagScope']>>;

export function isTagField(field: ConditionField): field is keyof typeof TAG_FIELDS {
	return field in TAG_FIELDS;
}

export const CONDITION_FIELD_OPERATORS: Record<
	Exclude<ConditionField, 'field'>,
	readonly Operator[]
> = {
	contact: REFERENCE,
	contact_group: TAGS,
	document_type: REFERENCE,
	document_type_group: TAGS,
	topic: REFERENCE,
	tags: TAGS,
	channel: ['is', 'in'],
	text: ['contains', 'matches'],
	document_date: ORDERED,
	resubmission: ORDERED,
	retention: ORDERED,
	hidden: ['is'],
	step: ['is', 'in', 'contains', 'gt', 'lt', 'present', 'missing'],
	fact: ['present', 'missing', 'is', 'in', 'matches'],
	relation: ['present', 'missing', 'is', 'in'],
	mail_mailbox: ['is', 'in', 'present', 'missing'],
	// The mail's fields take the comparisons the mail rules give them.
	mail_sender: MAIL_FIELD_OPERATORS.sender,
	mail_recipient: MAIL_FIELD_OPERATORS.recipient,
	mail_to: MAIL_FIELD_OPERATORS.to,
	mail_cc: MAIL_FIELD_OPERATORS.cc,
	mail_subject: MAIL_FIELD_OPERATORS.subject,
	mail_importance: MAIL_FIELD_OPERATORS.importance,
	mail_keyword: MAIL_FIELD_OPERATORS.keyword,
	mail_flag: MAIL_FIELD_OPERATORS.flag,
	folder: REFERENCE,
	// The file's fields take the comparisons the folder rules give them.
	folder_subfolder: FOLDER_FIELD_OPERATORS.subfolder,
	folder_filename: FOLDER_FIELD_OPERATORS.filename
};

export const FIELD_TYPE_OPERATORS: Record<FieldType, readonly Operator[]> = {
	text: TEXTUAL,
	link: TEXTUAL,
	number: ORDERED,
	amount: ORDERED,
	date: ORDERED,
	boolean: ['is', 'present', 'missing'],
	choice: REFERENCE,
	period: ['is', 'overlaps', 'gt', 'lt', 'present', 'missing']
};

export const ACTION_TYPES = everyOf<ActionType>()([
	'set_space',
	'set_contact',
	'set_document_type',
	'set_topic',
	'set_title',
	'add_tags',
	'remove_tags',
	'set_field',
	'force_review',
	'set_resubmission',
	'hide',
	'trash',
	'notify',
	'send_webhook',
	'ask_webhook',
	'condition'
]);

/** A step's name, as the API takes it (`STEP_NAME`). */
export const STEP_NAME = /^[a-z][a-z0-9_]{0,49}$/;
/** What a step condition looks at: a step's name, then keys of its answer. */
export const STEP_PATH = /^[a-z][a-z0-9_]{0,49}(\.[A-Za-z0-9_-]{1,100})*$/;
export const MISSING = everyOf<Missing>()(['red', 'yellow', 'continue']);

// --- from and to the API ------------------------------------------------------------------

export function fromApi(definition: ApiDefinition): RuleModel {
	return {
		name: definition.name,
		priority: definition.priority,
		triggers: [...definition.triggers],
		date: definition.date ? dateFromApi(definition.date) : newDate(),
		conditions: groupFromApi(definition.conditions),
		actions: definition.actions.map(actionFromApi)
	};
}

export function dateFromApi(date: ApiDate): DateNode {
	const count = date.shift?.count ?? 0;
	return {
		base: date.base,
		fieldId: date.field_id ?? null,
		bound: date.bound ?? null,
		direction: count === 0 ? 'on' : count < 0 ? 'before' : 'after',
		count: count === 0 ? DEFAULT_SHIFT : Math.abs(count),
		unit: date.shift?.unit ?? 'days',
		endOf: date.end_of ?? null
	};
}

export function dateToApi(date: DateNode): ApiDate {
	const field = date.base === 'field';
	return {
		base: date.base,
		field_id: field ? date.fieldId : null,
		bound: field ? date.bound : null,
		shift:
			date.direction === 'on'
				? null
				: { count: date.direction === 'before' ? -date.count : date.count, unit: date.unit },
		end_of: date.endOf
	};
}

/** A condition step whose conditions an update dropped comes with an empty group: the builder
 * asks for a condition there before the rule is saved. */
function actionFromApi(action: ApiAction): ActionNode {
	if (action.type === 'condition') {
		const conditions = action.conditions === null ? newGroup() : groupFromApi(action.conditions);
		return { key: nextKey(), type: 'condition', conditions };
	}
	return { ...clone(action), key: nextKey() };
}

export function groupFromApi(group: ApiGroup): GroupNode {
	return treeFromApi(group as ApiTree<ApiCondition>, conditionFromApi);
}

function conditionFromApi(condition: ApiCondition): ConditionNode {
	return {
		kind: 'condition',
		key: nextKey(),
		field: condition.field,
		op: condition.op,
		value: valueFromApi(condition),
		fieldId: condition.field_id ?? null,
		caseSensitive: condition.case_sensitive ?? false,
		path: condition.path ?? null,
		factKind: condition.fact_kind ?? null
	};
}

/** A condition's value as the builder edits it: a number a step condition compares with is
 * text, as the API takes it (a rule saved before may have a JSON number). */
function valueFromApi({ field, value }: ApiCondition): Value {
	const written = (item: string | number | boolean) =>
		typeof item === 'number' ? String(item) : item;
	if (field === 'step' && Array.isArray(value)) return value.map(written);
	if (field === 'step' && typeof value === 'number') return String(value);
	return clone(value ?? null);
}

/** Whether an update dropped every condition of the rule's head or of one of its condition
 * steps: the version matches no document, and is neither saved, applied nor switched on. */
export function conditionsDropped(definition: ReadDefinition): boolean {
	return (
		definition.conditions === null ||
		definition.actions.some((action) => action.type === 'condition' && action.conditions === null)
	);
}

/** The definition in the form the API answers with (and accepts). */
export function toApi(model: RuleModel): WrittenDefinition {
	return {
		name: model.name,
		priority: model.priority,
		triggers: [...model.triggers].sort(),
		date: model.triggers.includes('date') ? dateToApi(model.date) : null,
		conditions: groupToApi(model.conditions),
		actions: model.actions.map(actionToApi)
	};
}

function groupToApi(group: GroupNode): ApiGroup {
	return treeToApi(group, conditionToApi) as ApiGroup;
}

function conditionToApi(condition: ConditionNode): ApiCondition {
	return {
		field: condition.field,
		op: condition.op,
		value: clone(condition.value),
		field_id: condition.fieldId,
		case_sensitive: condition.caseSensitive,
		...(condition.path === null ? {} : { path: condition.path }),
		...(condition.field === 'fact'
			? { fact_kind: condition.factKind as ApiCondition['fact_kind'] }
			: {})
	};
}

function actionToApi(node: ActionNode): WrittenAction {
	if (node.type === 'condition')
		return { type: 'condition', conditions: groupToApi(node.conditions) };
	const action = clone(node) as Partial<ActionNode> & { templated?: boolean };
	delete action.key;
	delete action.templated;
	const plain = action as WrittenAction;
	if (plain.type === 'notify' && plain.recipients !== 'users') return { ...plain, user_ids: [] };
	if (plain.type === 'add_tags' || plain.type === 'remove_tags') {
		return { ...plain, tag_ids: [...plain.tag_ids].sort() };
	}
	return plain;
}

function clone<T>(value: T): T {
	return value === null || typeof value !== 'object'
		? value
		: (JSON.parse(JSON.stringify(value)) as T);
}

// --- building -----------------------------------------------------------------------------

export function newModel(): RuleModel {
	return {
		name: '',
		priority: DEFAULT_PRIORITY,
		triggers: [...DEFAULT_TRIGGERS],
		date: newDate(),
		conditions: newGroup('all', [newCondition()]),
		actions: []
	};
}

/** The trigger `date` as the builder starts it: 14 days before the document date. */
export function newDate(): DateNode {
	return {
		base: 'document_date',
		fieldId: null,
		bound: null,
		direction: 'before',
		count: DEFAULT_SHIFT,
		unit: 'days',
		endOf: null
	};
}

/** Whether a field can be the base of the trigger `date`: a date or a period. */
export function isDateBase(field: Pick<FieldInfo, 'data_type'>): boolean {
	return field.data_type === 'date' || field.data_type === 'period';
}

export function newGroup(mode: 'all' | 'any' = 'all', items: RuleNode[] = []): GroupNode {
	return newTreeGroup<ConditionNode>(mode, items);
}

export function newCondition(field: ConditionField = 'contact'): ConditionNode {
	const op = (field === 'field' ? ALL_OPERATORS : CONDITION_FIELD_OPERATORS[field])[0];
	return {
		kind: 'condition',
		key: nextKey(),
		field,
		op,
		value: defaultValue(field, op, null),
		fieldId: null,
		caseSensitive: false,
		path: field === 'step' ? '' : null,
		factKind: field === 'fact' ? 'invoice_number' : null
	};
}

/** What a new action of each kind holds before it is filled in. */
const NEW_ACTIONS: { [T in ActionType]: () => Omit<ActionOf<T>, 'key' | 'type'> } = {
	set_space: () => ({ space_id: '' }),
	set_contact: () => ({ contact_id: '' }),
	set_document_type: () => ({ document_type_id: '' }),
	set_topic: () => ({ topic_id: '' }),
	set_title: () => ({ template: '' }),
	add_tags: () => ({ tag_ids: [] }),
	remove_tags: () => ({ tag_ids: [] }),
	set_field: () => ({ field_id: '', value: '' }),
	force_review: () => ({ reason: '' }),
	send_webhook: () => ({ webhook_id: '' }),
	ask_webhook: () => ({
		name: '',
		webhook_id: '',
		timeout_seconds: TIMEOUT.default,
		missing: 'red'
	}),
	notify: () => ({ recipients: 'editors', user_ids: [], title: '', text: '' }),
	// Fourteen days after the day the rule runs.
	set_resubmission: () => ({
		date: dateToApi({ ...newDate(), base: 'run_day', direction: 'after' }),
		note: ''
	}),
	hide: () => ({}),
	trash: () => ({}),
	condition: () => ({ conditions: newGroup('all', [newCondition('step')]) })
};

/** A new action of a kind, `changes` filled in. */
export function newAction<T extends ActionType>(
	type: T,
	changes: Partial<Omit<ActionOf<T>, 'key' | 'type'>> = {}
): ActionOf<T> {
	return { key: nextKey(), type, ...NEW_ACTIONS[type](), ...changes } as unknown as ActionOf<T>;
}

/** Operators that take no value. */
export function takesNoValue(op: Operator): boolean {
	return op === 'present' || op === 'missing';
}

/** The operators for a condition; for a field by its data type. An unknown field keeps
 * the operator it has. */
export function operatorsFor(
	condition: Pick<ConditionNode, 'field' | 'op' | 'fieldId'>,
	fields: readonly FieldInfo[]
): readonly Operator[] {
	if (condition.field !== 'field') return CONDITION_FIELD_OPERATORS[condition.field];
	if (condition.fieldId === null) return ALL_OPERATORS;
	const field = fields.find((entry) => entry.id === condition.fieldId);
	return field ? FIELD_TYPE_OPERATORS[field.data_type] : [condition.op];
}

/** The empty value for a field and operator. */
export function defaultValue(
	conditionField: ConditionField,
	op: Operator,
	field: FieldInfo | null
): Value {
	if (takesNoValue(op)) return null;
	if (op === 'in') return [];
	if (conditionField === 'hidden') return true;
	if (conditionField === 'field' && field && op !== 'contains' && op !== 'matches') {
		if (field.data_type === 'boolean') return true;
		if (field.data_type === 'amount') return emptyValue('amount');
		// A period's `gt` and `lt` compare with a date: it starts after, it ends before.
		if (field.data_type === 'period' && op !== 'gt' && op !== 'lt') return { start: '', end: '' };
	}
	return '';
}

/** A new condition field: the first operator for it and an empty value. */
export function changeConditionField(
	condition: ConditionNode,
	field: ConditionField,
	fields: readonly FieldInfo[]
): void {
	condition.field = field;
	condition.fieldId = null;
	condition.caseSensitive = false;
	condition.path = field === 'step' ? '' : null;
	condition.factKind = field === 'fact' ? 'invoice_number' : null;
	condition.op = operatorsFor(condition, fields)[0];
	condition.value = defaultValue(field, condition.op, null);
}

/** Another field: its first fitting operator unless the current one fits, empty value. */
export function changeField(
	condition: ConditionNode,
	fieldId: string,
	fields: readonly FieldInfo[]
): void {
	condition.fieldId = fieldId;
	const operators = operatorsFor(condition, fields);
	if (!operators.includes(condition.op)) condition.op = operators[0];
	if (!isRegex(condition)) condition.caseSensitive = false;
	const field = fields.find((entry) => entry.id === fieldId) ?? null;
	condition.value = defaultValue('field', condition.op, field);
}

/** Another operator; a value that still fits stays (one value into a list and back). */
export function changeOperator(
	condition: ConditionNode,
	op: Operator,
	fields: readonly FieldInfo[]
): void {
	const before = condition.value;
	const field = fields.find((entry) => entry.id === condition.fieldId) ?? null;
	condition.op = op;
	if (!isRegex(condition)) condition.caseSensitive = false;
	const empty = defaultValue(condition.field, op, field);
	if (empty === null) {
		condition.value = null;
	} else if (Array.isArray(empty)) {
		condition.value = typeof before === 'string' && before !== '' ? [before] : [];
	} else if (Array.isArray(before)) {
		condition.value = typeof empty === 'string' && before.length > 0 ? before[0] : empty;
	} else {
		condition.value =
			before !== null && typeof before === typeof empty && !isEmpty(before) ? before : empty;
	}
}

function isEmpty(value: Value): boolean {
	if (value === null || value === '') return true;
	if (Array.isArray(value)) return value.length === 0;
	if (isMoney(value)) return value.amount === '';
	if (isPeriod(value)) return value.start === '' || value.end === '';
	return false;
}

// --- the tree -----------------------------------------------------------------------------

export { conditionsOf, depthOf, levelOf, move };

/** The conditions of the rule's head and of its condition steps. */
export function allConditions(model: RuleModel): ConditionNode[] {
	return [
		...conditionsOf(model.conditions),
		...model.actions.flatMap((action) =>
			action.type === 'condition' ? conditionsOf(action.conditions) : []
		)
	];
}

/** The names of the steps that ask before the step at `index`: what its conditions and
 * templates may look at (`steps.<name>`). */
export function asksBefore(model: RuleModel, index: number): string[] {
	const names = model.actions
		.slice(0, index)
		.flatMap((action) => (action.type === 'ask_webhook' && action.name ? [action.name] : []));
	// Two steps may bear one name while the rule is edited (saving refuses it).
	return [...new Set(names)];
}

export function canAddCondition(model: RuleModel): boolean {
	return allConditions(model).length < LIMITS.conditions;
}

/** A subgroup in `group` stays within the depth limit and brings a condition with it. */
export function canAddGroup(model: RuleModel, group: GroupNode): boolean {
	const roots = [
		model.conditions,
		...model.actions.flatMap((action) => (action.type === 'condition' ? [action.conditions] : []))
	];
	const level = Math.max(...roots.map((root) => levelOf(root, group.key)));
	return canAddCondition(model) && level < LIMITS.depth;
}

/** What a rule holds at most once (`_single_key` of the core): the field an action sets, a webhook
 * it sends to, a step's name. Null for a step that may repeat. */
function singleKey(action: ActionNode): string | null {
	switch (action.type) {
		case 'set_field':
			return fieldKey(action.field_id);
		case 'send_webhook':
			return `send_webhook:${action.webhook_id}`;
		case 'ask_webhook':
			return `step:${action.name}`;
		case 'add_tags':
		case 'remove_tags':
		case 'force_review':
		case 'notify':
		case 'condition':
			return null;
	}
	return action.type;
}

/** The ids a condition or action refers to. */
export function referencedIds(node: ConditionNode | ActionNode): string[] {
	if ('kind' in node && node.kind === 'condition') {
		const ids: string[] = node.fieldId ? [node.fieldId] : [];
		if (REFERENCES.has(comparedKind(node.field))) {
			const values = Array.isArray(node.value) ? node.value : [node.value];
			ids.push(...values.filter((value): value is string => typeof value === 'string'));
		}
		return ids;
	}
	const action = node as ActionNode;
	switch (action.type) {
		case 'set_space':
			return [action.space_id];
		case 'set_contact':
			return [action.contact_id];
		case 'set_document_type':
			return [action.document_type_id];
		case 'set_topic':
			return [action.topic_id];
		case 'add_tags':
		case 'remove_tags':
			return [...action.tag_ids];
		case 'set_field':
			return [action.field_id];
		case 'send_webhook':
		case 'ask_webhook':
			return [action.webhook_id];
		case 'notify':
			return action.recipients === 'users' ? [...action.user_ids] : [];
		case 'condition':
			return conditionsOf(action.conditions).flatMap(referencedIds);
		case 'set_resubmission':
			return action.date.field_id ? [action.date.field_id] : [];
		case 'set_title':
		case 'force_review':
		case 'hide':
		case 'trash':
			return [];
		default:
			return action satisfies never;
	}
}

// --- checking before saving ----------------------------------------------------------------

export type ProblemCode =
	| 'name'
	| 'name_long'
	| 'after_trash'
	| 'priority'
	| 'triggers'
	| 'value'
	| 'choose'
	| 'list'
	| 'list_long'
	| 'text_long'
	| 'date'
	| 'number'
	| 'amount'
	| 'period'
	| 'field'
	| 'operator'
	| 'group_empty'
	| 'conditions_many'
	| 'depth'
	| 'actions_none'
	| 'actions_many'
	| 'twice'
	| 'triggers_ask'
	| 'step_name'
	| 'timeout'
	| 'path'
	| 'step_unknown'
	| 'pattern'
	| 'shift';

export interface Problem {
	code: ProblemCode;
	params?: Record<string, string | number>;
}

/** Problems by key: `name`, `priority`, `triggers`, `date`, `actions`, or a group's,
 * condition's or action's key. Empty if the rule may be saved. */
export function validate(model: RuleModel, fields: readonly FieldInfo[]): Record<string, Problem> {
	const problems: Record<string, Problem> = {};
	const name = model.name.trim();
	if (name === '') problems.name = { code: 'name' };
	else if (characters(name).length > LIMITS.name)
		problems.name = { code: 'name_long', params: { max: LIMITS.name } };
	if (
		!Number.isInteger(model.priority) ||
		model.priority < LIMITS.priorityMin ||
		model.priority > LIMITS.priorityMax
	) {
		problems.priority = { code: 'priority' };
	}
	if (model.triggers.length === 0) problems.triggers = { code: 'triggers' };
	const asks = model.actions.some((action) => action.type === 'ask_webhook');
	if (asks && (model.triggers.length !== 1 || model.triggers[0] !== 'ingest')) {
		problems.triggers = { code: 'triggers_ask' };
	}
	if (model.triggers.includes('date')) {
		const problem = checkDate(model.date, fields);
		if (problem) problems.date = problem;
	}
	checkGroup(model.conditions, problems, fields, []);
	if (depthOf(model.conditions) > LIMITS.depth) {
		problems[model.conditions.key] = { code: 'depth', params: { max: LIMITS.depth } };
	}
	if (allConditions(model).length > LIMITS.conditions) {
		problems[model.conditions.key] = {
			code: 'conditions_many',
			params: { max: LIMITS.conditions }
		};
	}
	if (model.actions.every((action) => action.type === 'condition')) {
		problems.actions = { code: 'actions_none' };
	}
	if (model.actions.length > LIMITS.actions) {
		problems.actions = { code: 'actions_many', params: { max: LIMITS.actions } };
	}
	const seen = new Set<string>();
	model.actions.forEach((action, index) => {
		if (action.type === 'condition') {
			checkGroup(action.conditions, problems, fields, asksBefore(model, index));
			if (depthOf(action.conditions) > LIMITS.depth) {
				problems[action.key] = { code: 'depth', params: { max: LIMITS.depth } };
			}
		}
		const problem = checkAction(action, fields);
		if (problem) problems[action.key] = problem;
		// "In den Papierkorb" is the last step.
		if (model.actions.slice(0, index).some((before) => before.type === 'trash')) {
			problems[action.key] ??= { code: 'after_trash' };
		}
		const single = singleKey(action);
		if (single !== null && seen.has(single)) problems[action.key] ??= { code: 'twice' };
		if (single !== null) seen.add(single);
	});
	return problems;
}

/** What keeps the trigger `date` from being complete: its field (a date or period, of a
 * period its start or end) and its shift. */
export function checkDate(date: DateNode, fields: readonly FieldInfo[]): Problem | null {
	if (date.base === 'field') {
		if (!date.fieldId) return { code: 'field' };
		const field = fields.find((entry) => entry.id === date.fieldId);
		if (field && !isDateBase(field)) return { code: 'field' };
		if (field && (field.data_type === 'period') !== (date.bound !== null)) return { code: 'field' };
	}
	if (
		date.direction !== 'on' &&
		(!Number.isInteger(date.count) || date.count < MIN_SHIFT || date.count > MAX_SHIFT)
	) {
		return { code: 'shift', params: { max: MAX_SHIFT } };
	}
	return null;
}

/** `steps`: the steps that ask before (a condition step's); the head has none. */
function checkGroup(
	group: GroupNode,
	problems: Record<string, Problem>,
	fields: readonly FieldInfo[],
	steps: readonly string[]
): void {
	if (group.items.length === 0) problems[group.key] = { code: 'group_empty' };
	for (const item of group.items) {
		if (item.kind === 'group') {
			checkGroup(item, problems, fields, steps);
		} else {
			const problem = checkCondition(item, fields, steps);
			if (problem) problems[item.key] = problem;
		}
	}
}

/** What keeps a condition from being complete, or null: the rules' editor, and the filters,
 * where a complete condition applies at once. */
export function checkCondition(
	condition: ConditionNode,
	fields: readonly FieldInfo[],
	steps: readonly string[] = []
): Problem | null {
	if (condition.field === 'step') {
		const path = condition.path ?? '';
		if (!STEP_PATH.test(path)) return { code: 'path' };
		if (!steps.includes(path.split('.')[0])) return { code: 'step_unknown' };
	}
	if (condition.field === 'field' && !condition.fieldId) return { code: 'field' };
	if (condition.field === 'fact' && !condition.factKind) return { code: 'choose' };
	const field = fields.find((entry) => entry.id === condition.fieldId) ?? null;
	if (field && !FIELD_TYPE_OPERATORS[field.data_type].includes(condition.op)) {
		return { code: 'operator' };
	}
	if (takesNoValue(condition.op)) return null;
	const values = condition.op === 'in' ? condition.value : [condition.value];
	if (!Array.isArray(values)) return { code: 'list' };
	if (values.length === 0) return { code: 'list' };
	if (values.length > LIMITS.list) return { code: 'list_long', params: { max: LIMITS.list } };
	for (const value of values) {
		const problem = checkValue(condition, field, value);
		if (problem) return problem;
	}
	return null;
}

function checkValue(
	condition: ConditionNode,
	field: FieldInfo | null,
	value: Value
): Problem | null {
	const text = () => checkText(value, isRegex(condition) ? LIMITS.pattern : LIMITS.text);
	const kind = comparedKind(condition.field);
	switch (kind) {
		case 'text':
			return text();
		case 'path':
			if (condition.op !== 'matches') return text();
			return text() ?? (isPathPattern(value as string) ? null : { code: 'pattern' });
		case 'answer':
			return checkStepValue(condition.op, value);
		case 'contact':
		case 'document_type':
		case 'tag':
		case 'mailbox':
		case 'folder':
		case 'channel':
		case 'importance':
		case 'flag':
			return typeof value === 'string' && value !== '' ? null : { code: 'choose' };
		case 'keyword':
			return typeof value === 'string' && isKeyword(value) ? null : { code: 'value' };
		case 'day':
			return isDate(value) ? null : { code: 'date' };
		case 'yes_no':
			return typeof value === 'boolean' ? null : { code: 'value' };
		case null:
			if (condition.op === 'contains' || condition.op === 'matches') return text();
			if (field?.data_type === 'period' && (condition.op === 'gt' || condition.op === 'lt')) {
				return isDate(value) ? null : { code: 'date' };
			}
			return field ? checkFieldValue(field, value) : null;
		default:
			return kind satisfies never;
	}
}

/** Whether a text writes a number plainly (`84.20`), as a step condition compares it with a
 * number of the answer (`json_value.as_decimal`). */
export function isPlainNumber(value: Value): value is string {
	return typeof value === 'string' && /^-?\d+(\.\d+)?$/.test(value);
}

/** The number a number field holds, written plainly (`.5` as `0.5`); empty for none. */
export function plainNumber(typed: string): string {
	const [, sign, whole, fraction = ''] = /^([+-]?)(\d*)(?:\.(\d*))?$/.exec(typed.trim()) ?? [];
	if (!whole && !fraction) return '';
	return `${sign === '-' ? '-' : ''}${whole || '0'}${fraction && `.${fraction}`}`;
}

/** What a step condition compares with: a text (a number as one) or true/false; `gt` and `lt`
 * a number or a date; `contains` a text. */
function checkStepValue(op: Operator, value: Value): Problem | null {
	if (op === 'gt' || op === 'lt') {
		return isPlainNumber(value) || isDate(value) ? null : { code: 'number' };
	}
	if (op !== 'contains' && typeof value === 'boolean') return null;
	return checkText(value, LIMITS.text);
}

function checkText(value: Value, max: number): Problem | null {
	if (typeof value !== 'string' || value.trim() === '') return { code: 'value' };
	return characters(value).length > max ? { code: 'text_long', params: { max } } : null;
}

function checkFieldValue(field: FieldInfo, value: Value): Problem | null {
	switch (field.data_type) {
		case 'boolean':
			return typeof value === 'boolean' ? null : { code: 'value' };
		case 'amount':
			return isMoney(value) && isNumber(value.amount) && /^[A-Z]{3}$/.test(value.currency)
				? null
				: { code: 'amount' };
		case 'period':
			return isPeriod(value) && isDate(value.start) && isDate(value.end) && value.start <= value.end
				? null
				: { code: 'period' };
		case 'number':
			return isNumber(value) ? null : { code: 'number' };
		case 'date':
			return isDate(value) ? null : { code: 'date' };
		case 'choice':
			return typeof value === 'string' && value !== '' ? null : { code: 'choose' };
		default:
			// Text and links have no length limit as a whole value.
			return checkText(value, Infinity);
	}
}

// --- a field's value as a template ---------------------------------------------------------

/** Where Liquid begins an output or a tag. */
const MARKUP = /\{[{%]/;

/**
 * Whether an action's value for `field` is shown as a template: always for a text field; for
 * the other types, text that is not a fixed value in the field's JSON form (an amount, a
 * period and yes or no are fixed as JSON, a number and a date as their text, a choice as one of
 * its options or text without markup, a link as text without markup). An empty value is a
 * fixed one not given yet. The API takes text as a template for every type (a choice's option
 * as it is) and reads what it writes; the builder decides once, when it shows the action
 * (`SetFieldNode.templated`).
 */
export function isTemplated(field: FieldInfo | null, value: Value): boolean {
	if (typeof value !== 'string') return false;
	if (field?.data_type === 'text') return true;
	if (value === '') return false;
	switch (field?.data_type) {
		case 'boolean':
		case 'amount':
		case 'period':
			return true;
		case 'number':
			return !isNumber(value);
		case 'date':
			return !isDate(value);
		case 'choice':
			return !field.choices.includes(value) && MARKUP.test(value);
		default:
			return MARKUP.test(value);
	}
}

/** A fixed value as the text a template starts from: an amount with its currency, a period in
 * ISO 8601, yes or no as `true` or `false`. */
export function asTemplate(value: Value): string {
	if (typeof value === 'string') return value;
	if (typeof value === 'boolean' || typeof value === 'number') return String(value);
	if (isMoney(value)) return value.amount === '' ? '' : `${value.amount} ${value.currency}`;
	if (isPeriod(value)) return writePeriod(value.start, value.end);
	return '';
}

/** A template's text as a fixed value of `field`, where it is one (`12.50 EUR` an amount, a
 * date as `YYYY-MM-DD`); otherwise the field's empty value. */
export function asFixed(field: FieldInfo, value: Value): Value {
	const text = typeof value === 'string' ? value.trim() : '';
	const empty = defaultValue('field', 'is', field);
	switch (field.data_type) {
		case 'amount': {
			const found = /^(-?\d+(?:\.\d+)?) ?([A-Z]{3})$/.exec(text);
			return found ? { amount: found[1], currency: found[2] } : empty;
		}
		case 'boolean':
			return text === 'false' ? false : empty;
		case 'period':
			return readPeriod(text) ?? empty;
		case 'date':
			return readIsoDay(text) ?? empty;
		case 'text':
			return text;
		default:
			return isTemplated(field, text) ? empty : text;
	}
}

/** What the API reads as a finite decimal (Python's `Decimal`: exponent, `_` between digits). */
function isNumber(value: Value): boolean {
	if (typeof value === 'number') return Number.isFinite(value);
	return (
		typeof value === 'string' &&
		/^[+-]?(\d(_?\d)*(\.(\d(_?\d)*)?)?|\.\d(_?\d)*)(e[+-]?\d(_?\d)*)?$/i.test(value.trim())
	);
}

/** What the API reads as a date: a day of the calendar. */
function isDate(value: Value): boolean {
	return typeof value === 'string' && readIsoDay(value) !== null;
}

function checkAction(action: ActionNode, fields: readonly FieldInfo[]): Problem | null {
	switch (action.type) {
		case 'set_space':
			return action.space_id ? null : { code: 'choose' };
		case 'set_contact':
			return action.contact_id ? null : { code: 'choose' };
		case 'set_document_type':
			return action.document_type_id ? null : { code: 'choose' };
		case 'set_topic':
			return action.topic_id ? null : { code: 'choose' };
		case 'set_title':
			return checkText(action.template, LIMITS.text);
		case 'add_tags':
		case 'remove_tags':
			if (action.tag_ids.length === 0) return { code: 'list' };
			return action.tag_ids.length > LIMITS.list
				? { code: 'list_long', params: { max: LIMITS.list } }
				: null;
		case 'set_field': {
			if (!action.field_id) return { code: 'field' };
			const field = fields.find((entry) => entry.id === action.field_id);
			if (!field) return null;
			return (action.templated ?? isTemplated(field, action.value))
				? checkText(action.value, LIMITS.text)
				: checkFieldValue(field, action.value);
		}
		case 'force_review':
			return checkText(action.reason, LIMITS.text);
		case 'send_webhook':
			return action.webhook_id ? null : { code: 'choose' };
		case 'ask_webhook':
			if (!STEP_NAME.test(action.name)) return { code: 'step_name' };
			if (!action.webhook_id) return { code: 'choose' };
			return Number.isInteger(action.timeout_seconds) &&
				action.timeout_seconds >= TIMEOUT.min &&
				action.timeout_seconds <= TIMEOUT.max
				? null
				: { code: 'timeout', params: { min: TIMEOUT.min / 60, max: TIMEOUT.max / 3600 } };
		case 'notify':
			if (action.recipients === 'users') {
				if (action.user_ids.length === 0) return { code: 'list' };
				if (action.user_ids.length > LIMITS.notifyUsers)
					return { code: 'list_long', params: { max: LIMITS.notifyUsers } };
			}
			return checkText(action.title, LIMITS.text);
		case 'set_resubmission':
			return (
				checkDate(dateFromApi(action.date), fields) ??
				(characters(action.note).length > LIMITS.text
					? { code: 'text_long', params: { max: LIMITS.text } }
					: null)
			);
		case 'hide':
		case 'trash':
		case 'condition':
			return null;
	}
}
