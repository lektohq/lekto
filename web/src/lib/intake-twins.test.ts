// The cases mail and folder intake share, once for each channel: their rules, their logs and
// the comparisons they offer. What only one channel has stays in its own test.
import { describe, expect, it } from 'vitest';
import openapi from '../../openapi.json';
import { ApiError } from '#lib/api/problem.ts';
import { m } from '#lib/paraglide/messages.js';
import { formatMoment, formatNumber } from '#lib/i18n.ts';
import type { Reason } from '#lib/reasons.ts';
import { folderOf, mailboxOf } from '#lib/testing/system.ts';
import { saveErrorsAt, type Places } from '#lib/rules/errors.ts';
import { LIMITS } from '#lib/rules/model.ts';
import { newGroup, TREE_LIMITS, type TreeCondition, type TreeGroup } from '#lib/rules/tree.ts';
import { refusal } from '#lib/testing/api.ts';
import { spaceOf, memberOf } from '#lib/testing/master-data.ts';
import { FOLDER_FIELD_OPERATORS, type FolderField } from './folder-fields.ts';
import {
	noteOf as folderNoteOf,
	takenText as folderTakenText,
	viewCount as folderViewCount,
	VIEW_LABELS as FOLDER_VIEW_LABELS,
	VIEW_TONE as FOLDER_VIEW_TONE,
	waitingText as folderWaitingText,
	type FolderFile,
	type FolderSummary
} from './folder-log.ts';
import {
	actionTexts as folderActionTexts,
	canAddCondition as folderCanAddCondition,
	canAddGroup as folderCanAddGroup,
	conditionText as folderConditionText,
	createBody as folderCreateBody,
	dryRunBody as folderDryRunBody,
	folderRulePlaces,
	formOf as folderFormOf,
	newCondition as folderNewCondition,
	patchBody as folderPatchBody,
	summaryOf as folderSummaryOf,
	treeOf as folderTreeOf,
	validate as folderValidate,
	type FolderRule,
	type FolderRuleForm
} from './folder-rules.ts';
import {
	noteOf as mailNoteOf,
	takenText as mailTakenText,
	viewCount as mailViewCount,
	VIEW_LABELS as MAIL_VIEW_LABELS,
	VIEW_TONE as MAIL_VIEW_TONE,
	waitingText as mailWaitingText,
	type MailItem,
	type MailSummary
} from './mail-log.ts';
import {
	actionTexts as mailActionTexts,
	canAddCondition as mailCanAddCondition,
	canAddGroup as mailCanAddGroup,
	conditionText as mailConditionText,
	createBody as mailCreateBody,
	dryRunBody as mailDryRunBody,
	mailRulePlaces,
	formOf as mailFormOf,
	newCondition as mailNewCondition,
	newStep as mailNewStep,
	patchBody as mailPatchBody,
	summaryOf as mailSummaryOf,
	treeOf as mailTreeOf,
	validate as mailValidate,
	type MailRule,
	type MailRuleForm
} from './mail-rules.ts';
import { MAIL_FIELD_OPERATORS, type MailField } from './mail-traits.ts';
import {
	cautions as mailboxCautions,
	statusOf as mailboxStatusOf,
	summaryOf as mailboxLineOf
} from './mailboxes.ts';
import {
	cautions as folderCautions,
	statusOf as folderStatusOf,
	summaryOf as folderLineOf
} from './intake-folders.ts';

type Spaces = Parameters<typeof mailValidate>[1];

const MAIL_RULE: MailRule = {
	id: 'r1',
	mailbox_id: 'm1',
	name: 'Strom',
	priority: 1,
	conditions: {
		all: [{ field: 'sender', op: 'ends_with', value: '@stadtwerke.example' }],
		not: false
	},
	parts: 'all',
	user_id: 'u1',
	space_id: 's1',
	text_type_id: null,
	after: [],
	enabled: true,
	disabled_reason: null,
	created_at: '2026-11-04T10:00:00Z',
	updated_at: '2026-11-04T10:00:00Z'
};

const FOLDER_RULE: FolderRule = {
	id: 'r1',
	folder_id: 'f1',
	name: 'Post',
	priority: 10,
	conditions: { all: [{ field: 'subfolder', op: 'matches', value: '**/post' }], not: false },
	user_id: 'u1',
	space_id: 's1',
	enabled: true,
	disabled_reason: null,
	created_at: '2026-12-01T08:00:00Z',
	updated_at: '2026-12-01T08:00:00Z'
};

const MAIL_ITEM: MailItem = {
	id: 'r1',
	folder: 'INBOX',
	subject: 'Ihre Rechnung',
	sender: 'Stadtwerke <rechnung@stadtwerke.example>',
	sent_at: null,
	arrived_at: '2026-11-04T09:00:00Z',
	fetched_at: '2026-11-04T09:01:00Z',
	size: 1200,
	outcome: 'taken',
	reason: null,
	rule: 'Strom',
	rule_id: 'u1',
	decided_at: '2026-11-04T09:01:00Z',
	later: false,
	documents: [],
	documents_hidden: 0,
	steps: [],
	gone_at: null,
	forgotten: false,
	waiting: false,
	next_rule: null
};

const FOLDER_FILE: FolderFile = {
	id: 'r1',
	path: 'post/scan.pdf',
	subfolder: 'post',
	filename: 'scan.pdf',
	size: 1200,
	modified_at: '2026-12-09T08:59:00Z',
	file_type: 'pdf',
	outcome: 'taken',
	reason: null,
	rule: 'Strom',
	rule_id: 'u1',
	read_at: '2026-11-04T09:00:00Z',
	decided_at: '2026-11-04T09:01:00Z',
	later: false,
	document: null,
	document_hidden: false,
	after: 'deleted',
	moved_to: null,
	gone_at: null,
	waiting: false,
	leaving: false,
	next_rule: null
};

/** A rule form of a channel that files into `spaceId` for the person `u1`. */
interface RuleChannel {
	name: string;
	validate: (spaceId: string, spaces: Spaces) => Record<string, string>;
	places: () => { places: Places; keys: { condition: string } };
}

const RULE_CHANNELS: RuleChannel[] = [
	{
		name: 'mail',
		validate(spaceId, spaces) {
			const form = mailFormOf(MAIL_RULE);
			form.spaceId = spaceId;
			return mailValidate(form, spaces);
		},
		places() {
			const form = mailFormOf(MAIL_RULE);
			return { places: mailRulePlaces(form), keys: { condition: form.conditions.items[0].key } };
		}
	},
	{
		name: 'folder',
		validate(spaceId, spaces) {
			const form = { ...folderFormOf(FOLDER_RULE), space: true, spaceId };
			return folderValidate(form, spaces);
		},
		places() {
			const form = folderFormOf(FOLDER_RULE);
			return { places: folderRulePlaces(form), keys: { condition: form.conditions.items[0].key } };
		}
	}
];

describe.each(RULE_CHANNELS)('a $name rule', (channel) => {
	const member = (role: 'edit' | 'read') =>
		spaceOf({
			id: 's1',
			name: 'Haushalt',
			members: [memberOf('u1', { role })]
		}) as unknown as Spaces extends readonly (infer S)[] | undefined ? S : never;

	it.each([
		{ label: 'a space the person edits', spaceId: 's1', role: 'edit', refused: false },
		{ label: 'a space the person only reads', spaceId: 's1', role: 'read', refused: true },
		{ label: 'a space that is not there', spaceId: 'gone', role: 'edit', refused: true }
	] as const)('wants $label', ({ spaceId, role, refused }) => {
		const problems = channel.validate(spaceId, [member(role)]);
		expect(problems.space).toBe(refused ? m.rule_error_choose() : undefined);
	});

	it('puts what the API refuses next to the field or the condition it names', () => {
		const { places, keys } = channel.places();
		const refused = (detail: string) => refusal(422, { detail });
		expect(
			saveErrorsAt(
				refused("conditions.all[0]: 'present' takes no value; user_id: no such active user"),
				places
			)
		).toEqual({
			byKey: { [keys.condition]: "'present' takes no value", user: 'no such active user' },
			general: null
		});
		expect(saveErrorsAt(refused('space_id: a space the person files into'), places).byKey).toEqual({
			space: 'a space the person files into'
		});
		// A place the form has no block for stays a line of its own, with its place.
		expect(saveErrorsAt(refused('conditions.all[9]: gone'), places)).toEqual({
			byKey: {},
			general: 'conditions.all[9]: gone'
		});
		// Anything else in the user's language, as every failed call.
		expect(saveErrorsAt(new ApiError(409, null, null), places).general).toBe(
			m.error_unexpected({ status: 409 })
		);
	});
});

/** What the forms of both channels have: the head, the conditions, the person and the space. */
interface Form {
	name: string;
	priority: string;
	conditions: TreeGroup<TreeCondition & { value: string }>;
	userId: string;
	spaceId: string;
}

/** A rule form of a channel, loosely typed: what the cases below ask of it. */
interface FormChannel {
	name: string;
	/** The key of the channel's place (`mailbox`, `folder`) and its field in the API. */
	place: { key: string; field: string };
	rule: MailRule | FolderRule;
	/** The form of the channel's stored rule (`rule`), or of a new one without a place. */
	formOf: (stored: boolean) => Form;
	/** Whether the action "In Space ablegen" is there. */
	showSpace: (form: Form, shown: boolean) => void;
	newCondition: () => TreeCondition & { value: string };
	validate: (form: Form, spaces?: Spaces) => Record<string, string>;
	canAddCondition: (form: Form) => boolean;
	canAddGroup: (form: Form, group: Form['conditions']) => boolean;
	createBody: (form: Form) => Record<string, unknown>;
	patchBody: (form: Form) => Record<string, unknown>;
	dryRunBody: (rule: MailRule | FolderRule) => Record<string, unknown>;
	treeOf: (conditions: null) => Form['conditions'];
	summaryOf: (rule: MailRule | FolderRule) => string;
	/** The rule's only condition and what it does, in words; and the words for every item. */
	words: (rule: MailRule | FolderRule) => { when: string; does: string[] };
	every: () => string;
}

const NAMES = { user: () => 'Erika', space: () => 'Haushalt', type: () => 'E-Mail' };

const asMail = (form: Form) => form as unknown as MailRuleForm;
const asFolder = (form: Form) => form as unknown as FolderRuleForm;

const FORM_CHANNELS: FormChannel[] = [
	{
		name: 'mail',
		place: { key: 'mailbox', field: 'mailbox_id' },
		rule: MAIL_RULE,
		formOf: (stored) => mailFormOf(stored ? MAIL_RULE : null) as unknown as Form,
		showSpace(form, shown) {
			asMail(form).shown = shown ? ['space'] : [];
		},
		newCondition: () => mailNewCondition(),
		validate: (form, spaces) => mailValidate(asMail(form), spaces),
		canAddCondition: (form) => mailCanAddCondition(asMail(form)),
		canAddGroup: (form, group) => mailCanAddGroup(asMail(form), group as never),
		createBody: (form) => mailCreateBody(asMail(form)),
		patchBody: (form) => mailPatchBody(asMail(form)),
		dryRunBody: (rule) => mailDryRunBody(rule as MailRule),
		treeOf: (conditions) => mailTreeOf({ conditions }) as unknown as Form['conditions'],
		summaryOf: (rule) => mailSummaryOf(rule as MailRule, NAMES),
		words: (rule) => ({
			when: mailConditionText(mailTreeOf(rule as MailRule).items[0] as never),
			does: mailActionTexts(rule as MailRule, NAMES)
		}),
		every: m.mail_rule_every
	},
	{
		name: 'folder',
		place: { key: 'folder', field: 'folder_id' },
		rule: FOLDER_RULE,
		formOf: (stored) => folderFormOf(stored ? FOLDER_RULE : null) as unknown as Form,
		showSpace(form, shown) {
			asFolder(form).space = shown;
		},
		newCondition: () => folderNewCondition(),
		validate: (form, spaces) => folderValidate(asFolder(form), spaces),
		canAddCondition: (form) => folderCanAddCondition(asFolder(form)),
		canAddGroup: (form, group) => folderCanAddGroup(asFolder(form), group as never),
		createBody: (form) => folderCreateBody(asFolder(form)),
		patchBody: (form) => folderPatchBody(asFolder(form)),
		dryRunBody: (rule) => folderDryRunBody(rule as FolderRule),
		treeOf: (conditions) => folderTreeOf({ conditions }) as unknown as Form['conditions'],
		summaryOf: (rule) => folderSummaryOf(rule as FolderRule, NAMES),
		words: (rule) => ({
			when: folderConditionText(folderTreeOf(rule as FolderRule).items[0] as never),
			does: folderActionTexts(rule as FolderRule, NAMES)
		}),
		every: m.folder_rule_every
	}
];

/** A change of each field of a form; a field new to the form is a type error until it has one. */
type Changes<F> = { [K in keyof F]-?: (form: F) => void };

/** The fields of a form whose change the save of a stored rule does not send. */
function unsent<F extends object>(
	formOf: () => F,
	patchBody: (form: F) => object,
	changes: Changes<F>
): string[] {
	const sent = (change?: (form: F) => void) => {
		const form = formOf();
		change?.(form);
		return JSON.stringify(patchBody(form));
	};
	return Object.entries<(form: F) => void>(changes)
		.filter(([, change]) => sent(change) === sent())
		.map(([field]) => field);
}

describe('a change in the form of a stored rule', () => {
	it('goes with the save of a mail rule, but for its mailbox, which it keeps', () => {
		const stored: MailRule = { ...MAIL_RULE, text_type_id: 't1' };
		const changes: Changes<MailRuleForm> = {
			mailboxId: (form) => (form.mailboxId = 'm2'),
			name: (form) => (form.name = 'Gas'),
			priority: (form) => (form.priority = '2'),
			conditions: (form) => form.conditions.items.push(mailNewCondition()),
			parts: (form) => (form.parts = 'text'),
			userId: (form) => (form.userId = 'u2'),
			spaceId: (form) => (form.spaceId = 's2'),
			typeId: (form) => (form.typeId = 't2'),
			shown: (form) => (form.shown = []),
			steps: (form) => form.steps.push(mailNewStep('read'))
		};
		expect(unsent(() => mailFormOf(stored), mailPatchBody, changes)).toEqual(['mailboxId']);
	});

	it('goes with the save of a folder rule, but for its folder, which it keeps', () => {
		const changes: Changes<FolderRuleForm> = {
			folderId: (form) => (form.folderId = 'f2'),
			name: (form) => (form.name = 'Gas'),
			priority: (form) => (form.priority = '2'),
			conditions: (form) => form.conditions.items.push(folderNewCondition()),
			userId: (form) => (form.userId = 'u2'),
			spaceId: (form) => (form.spaceId = 's2'),
			space: (form) => (form.space = false)
		};
		expect(unsent(() => folderFormOf(FOLDER_RULE), folderPatchBody, changes)).toEqual(['folderId']);
	});
});

describe.each(FORM_CHANNELS)('the form of a $name rule', (channel) => {
	it('names what is wrong with its head, by the key of its block', () => {
		const form = channel.formOf(false);
		form.priority = '1001';
		expect(channel.validate(form)).toMatchObject({
			name: m.rule_error_name(),
			priority: m.rule_error_priority(),
			[channel.place.key]: m.rule_error_choose(),
			user: m.rule_error_choose()
		});
		const stored = channel.formOf(true);
		expect(channel.validate(stored)).toEqual({});
		stored.name = 'x'.repeat(LIMITS.name + 1);
		expect(channel.validate(stored).name).toBe(
			m.rule_error_text_long({ max: formatNumber(LIMITS.name) })
		);
		stored.name = ` ${'x'.repeat(LIMITS.name)} `;
		expect(channel.validate(stored).name).toBeUndefined();
		for (const priority of ['1.5', 'x', String(LIMITS.priorityMin - 1)]) {
			stored.priority = priority;
			expect(channel.validate(stored).priority, priority).toBe(m.rule_error_priority());
		}
		for (const priority of [LIMITS.priorityMin, LIMITS.priorityMax]) {
			stored.priority = String(priority);
			expect(channel.validate(stored).priority).toBeUndefined();
		}
	});

	it('refuses an empty group and a missing name, and takes an empty root', () => {
		const form = channel.formOf(true);
		expect(channel.validate(form)).toEqual({});
		const group = newGroup<TreeCondition & { value: string }>('any', []);
		form.conditions.items.push(group);
		expect(channel.validate(form)).toEqual({ [group.key]: m.rule_error_group_empty() });
		form.conditions.items = [];
		expect(channel.validate(form)).toEqual({});
		form.name = '';
		expect(channel.validate(form)).not.toEqual({});
	});

	it('checks the space only where it was added and the spaces are known', () => {
		const form = channel.formOf(true);
		const reading = spaceOf({ id: 's1', members: [memberOf('u1', { role: 'read' })] });
		expect(channel.validate(form).space).toBeUndefined();
		expect(channel.validate(form, [reading]).space).toBe(m.rule_error_choose());
		channel.showSpace(form, false);
		expect(channel.validate(form, [reading]).space).toBeUndefined();
	});

	it('adds conditions and groups within the limits of the tree', () => {
		const form = channel.formOf(true);
		expect(channel.canAddCondition(form)).toBe(true);
		let deepest = form.conditions;
		for (let level = 1; level < TREE_LIMITS.depth; level++) {
			expect(channel.canAddGroup(form, deepest), String(level)).toBe(true);
			const group = newGroup<TreeCondition & { value: string }>('all', [channel.newCondition()]);
			deepest.items.push(group);
			deepest = group;
		}
		expect(channel.canAddGroup(form, deepest)).toBe(false);
		const count = () => JSON.stringify(form.conditions).split('"kind":"condition"').length - 1;
		while (count() < TREE_LIMITS.conditions) form.conditions.items.push(channel.newCondition());
		expect(channel.canAddCondition(form)).toBe(false);
		expect(channel.canAddGroup(form, form.conditions)).toBe(false);
	});

	it('sends the head, the conditions, the person and the space where added', () => {
		const form = channel.formOf(true);
		form.name = '  Strom  ';
		form.priority = '7';
		const sent = {
			name: 'Strom',
			priority: 7,
			conditions: channel.rule.conditions,
			user_id: 'u1',
			space_id: 's1'
		};
		expect(channel.createBody(form)).toMatchObject({
			...sent,
			[channel.place.field]: channel.rule[channel.place.field as keyof typeof channel.rule]
		});
		expect(channel.patchBody(form)).toMatchObject(sent);
		expect(channel.patchBody(form)).not.toHaveProperty(channel.place.field);
		form.conditions.items = [];
		channel.showSpace(form, false);
		expect(channel.patchBody(form)).toMatchObject({ conditions: null, space_id: null });
	});

	it('sends a stored rule to its dry run as it is, in place of itself', () => {
		const rule = channel.rule;
		expect(channel.dryRunBody(rule)).toMatchObject({
			[channel.place.field]: rule[channel.place.field as keyof typeof rule],
			name: rule.name,
			priority: rule.priority,
			conditions: rule.conditions,
			user_id: rule.user_id,
			space_id: rule.space_id,
			rule_id: rule.id
		});
		expect(channel.dryRunBody(rule)).not.toHaveProperty('id');
	});

	it('says a rule in one line: its priority, its conditions, what it does', () => {
		const rule = channel.rule;
		const { when, does } = channel.words(rule);
		const priority = m.rule_priority_short({ priority: rule.priority });
		expect(channel.summaryOf(rule)).toBe(`${priority} · ${when} → ${does.join(', ')}`);
		expect(channel.summaryOf({ ...rule, conditions: null })).toBe(
			`${priority} · ${channel.every()} → ${does.join(', ')}`
		);
		expect(channel.treeOf(null)).toMatchObject({
			kind: 'group',
			mode: 'all',
			negate: false,
			items: []
		});
	});
});

interface LogChannel {
	name: string;
	/** What a taken item says without a rule. */
	fallback: () => string;
	note: (given: Record<string, unknown>) => string;
	taken: (given: Record<string, unknown>) => string;
	waiting: (waiting: never[]) => string;
	notice: { next: () => string; gone: () => string };
	/** The note over the log for waiting items: `rules` is the list of the rules and their counts. */
	waitingOf: (items: [name: string, count: number][]) => string;
	waitingNote: { one: (rules: string) => string; many: (count: string, rules: string) => string };
	/** What a view of the page counts, says and is coloured as, for a log of these counts. */
	view: {
		count: (counts: Record<string, number>, view: string) => number;
		label: (view: string) => string;
		tone: (view: string) => string;
	};
}

const mailItem = (given: Record<string, unknown>) => ({ ...MAIL_ITEM, ...given }) as MailItem;
const folderFile = (given: Record<string, unknown>) => ({ ...FOLDER_FILE, ...given }) as FolderFile;

const LOG_CHANNELS: LogChannel[] = [
	{
		name: 'mail',
		fallback: m.mailbox_by_fallback,
		note: (given) => mailNoteOf(mailItem(given)),
		taken: (given) => mailTakenText(mailItem(given)),
		waiting: (waiting) =>
			mailWaitingText({ counts: {}, rules: [], waiting, kept: 0 } as unknown as MailSummary),
		notice: { next: () => m.mailbox_next_rule({ name: 'Test' }), gone: m.mailbox_gone },
		waitingOf: (items) =>
			mailWaitingText({
				counts: {},
				rules: [],
				waiting: items.map(([name, mails]) => ({ rule: { id: name, name, enabled: true }, mails })),
				kept: 0
			} as unknown as MailSummary),
		waitingNote: {
			one: (rules) => m.mailbox_waiting_note_one({ rules }),
			many: (count, rules) => m.mailbox_waiting_note({ count, rules })
		},
		view: {
			count: (counts, view) =>
				mailViewCount({ counts } as unknown as MailSummary, view as keyof typeof MAIL_VIEW_LABELS),
			label: (view) => MAIL_VIEW_LABELS[view as keyof typeof MAIL_VIEW_LABELS](),
			tone: (view) => MAIL_VIEW_TONE[view as keyof typeof MAIL_VIEW_TONE]
		}
	},
	{
		name: 'folder',
		fallback: m.folder_by_fallback,
		note: (given) => folderNoteOf(folderFile(given)),
		taken: (given) => folderTakenText(folderFile(given)),
		waiting: (waiting) =>
			folderWaitingText({ counts: {}, rules: [], waiting, kept: 0 } as unknown as FolderSummary),
		notice: { next: () => m.folder_next_rule({ name: 'Test' }), gone: m.folder_gone },
		waitingOf: (items) =>
			folderWaitingText({
				counts: {},
				rules: [],
				waiting: items.map(([name, files]) => ({ rule: { id: name, name, enabled: true }, files })),
				kept: 0
			} as unknown as FolderSummary),
		waitingNote: {
			one: (rules) => m.folder_waiting_note_one({ rules }),
			many: (count, rules) => m.folder_waiting_note({ count, rules })
		},
		view: {
			count: (counts, view) =>
				folderViewCount(
					{ counts } as unknown as FolderSummary,
					view as keyof typeof FOLDER_VIEW_LABELS
				),
			label: (view) => FOLDER_VIEW_LABELS[view as keyof typeof FOLDER_VIEW_LABELS](),
			tone: (view) => FOLDER_VIEW_TONE[view as keyof typeof FOLDER_VIEW_TONE]
		}
	}
];

describe.each(LOG_CHANNELS)('the log of a $name channel', (channel) => {
	it('says who took an item, afterwards too', () => {
		expect(channel.taken({})).toBe(m.mailbox_by_rule({ name: 'Strom' }));
		expect(channel.taken({ rule: null, rule_id: null })).toBe(channel.fallback());
		expect(channel.taken({ later: true })).toBe(
			[m.mailbox_by_rule({ name: 'Strom' }), m.mailbox_later({ date: '11/4/26' })].join(' · ')
		);
		expect(channel.taken({ outcome: 'no_rule' })).toBe('');
	});

	it('notes the rule that takes a waiting item, and an item gone that no rule took', () => {
		const waiting = { outcome: 'no_rule', waiting: true };
		expect(channel.note({ ...waiting, next_rule: { id: 'u2', name: 'Test', enabled: true } })).toBe(
			channel.notice.next()
		);
		expect(channel.note({ ...waiting, waiting: false, gone_at: '2026-11-06T07:00:00Z' })).toBe(
			channel.notice.gone()
		);
		expect(channel.note({ gone_at: '2026-11-06T07:00:00Z' })).toBe('');
		expect(channel.note({})).toBe('');
	});

	it('notes at a taken item why it was taken as it was', () => {
		const reason = { code: 'mail_attachments_left', params: { count: 3, max: 100 } } as const;
		expect(channel.note({ reason })).toBe(
			m.reason_mail_attachments_left({ count: '3', max: '100' })
		);
	});

	it('notes at a failed item why it failed', () => {
		const reason = { code: 'mail_attachments_left', params: { count: 3, max: 100 } } as const;
		expect(channel.note({ outcome: 'failed', reason })).toBe(
			m.reason_mail_attachments_left({ count: '3', max: '100' })
		);
	});

	it('says nothing of waiting items when none waits', () => {
		expect(channel.waiting([])).toBe('');
	});

	it('names the rules that take the waiting items, one note for one item, one for more', () => {
		const rule = (name: string, count: string) => m.mailbox_waiting_rule({ name, count });
		expect(channel.waitingOf([['Strom', 1]])).toBe(channel.waitingNote.one(rule('Strom', '1')));
		expect(
			channel.waitingOf([
				['Strom', 1200],
				['Gas', 2]
			])
		).toBe(
			channel.waitingNote.many(
				formatNumber(1202),
				[rule('Strom', formatNumber(1200)), rule('Gas', '2')].join(', ')
			)
		);
		expect(channel.waitingOf([['Strom', 0]])).toBe('');
	});

	it('counts and words the views of its page, all of them for "all"', () => {
		const counts = { taken: 4, no_rule: 2, known: 1, failed: 3 };
		expect(channel.view.count(counts, 'all')).toBe(10);
		expect(channel.view.count(counts, 'taken')).toBe(4);
		expect(channel.view.count(counts, 'no_rule')).toBe(2);
		expect(channel.view.count(counts, 'known')).toBe(1);
		expect(channel.view.count(counts, 'failed')).toBe(3);
		expect(channel.view.label('taken')).toBe(m.mailbox_view_taken());
		expect(channel.view.label('failed')).toBe(m.mailbox_view_failed());
		expect(channel.view.tone('taken')).toBe('green');
		expect(channel.view.tone('failed')).toBe('red');
		expect(channel.view.tone('no_rule')).toBe('muted');
		expect(channel.view.tone('known')).toBe('muted');
	});
});

interface RowChannel {
	name: string;
	/** The channel's row with the given state of its runs. */
	row: (given: {
		status?: Record<string, unknown>;
		fallback_reason?: Reason | null;
	}) => Parameters<typeof mailboxStatusOf>[0] & Parameters<typeof folderStatusOf>[0];
	statusOf: (row: never) => { tone: string; label: string };
	summaryOf: (row: never) => string;
	cautions: (row: never) => { key: string; text: string }[];
	labels: { failing: () => string; ok: () => string; never: () => string };
	/** The reason Lekto gives for taking the fallback away, and what it reads as. */
	dropped: { reason: Reason; text: () => string };
}

const ROW_CHANNELS: RowChannel[] = [
	{
		name: 'mailbox',
		row: (given) => mailboxOf(given as Parameters<typeof mailboxOf>[0]) as never,
		statusOf: mailboxStatusOf as RowChannel['statusOf'],
		summaryOf: mailboxLineOf as RowChannel['summaryOf'],
		cautions: mailboxCautions as RowChannel['cautions'],
		labels: {
			failing: m.mail_status_failing,
			ok: m.mail_status_ok,
			never: m.mail_status_never
		},
		dropped: {
			reason: { code: 'mail_fallback_person_gone', params: { user: 'anna' } },
			text: () => m.reason_mail_fallback_person_gone({ user: 'anna' })
		}
	},
	{
		name: 'folder',
		row: (given) => folderOf(given as Parameters<typeof folderOf>[0]) as never,
		statusOf: folderStatusOf as RowChannel['statusOf'],
		summaryOf: folderLineOf as RowChannel['summaryOf'],
		cautions: folderCautions as RowChannel['cautions'],
		labels: {
			failing: m.folder_status_failing,
			ok: m.folder_status_ok,
			never: m.folder_status_never
		},
		dropped: {
			reason: { code: 'folder_fallback_person_gone', params: { user: 'anna' } },
			text: () => m.reason_folder_fallback_person_gone({ user: 'anna' })
		}
	}
];

describe.each(ROW_CHANNELS)('the row of a $name', (channel) => {
	const worked = '2026-11-04T11:00:00Z';
	const tried = '2026-11-05T11:00:00Z';

	it('tells the state of its runs: failing, working, not run yet', () => {
		expect(channel.statusOf(channel.row({}) as never)).toEqual({
			tone: 'muted',
			label: channel.labels.never()
		});
		const fine = channel.row({ status: { last_success_at: worked } });
		expect(channel.statusOf(fine as never)).toEqual({ tone: 'green', label: channel.labels.ok() });
		const failing = channel.row({
			status: { last_success_at: worked, error: { code: 'mail_login_failed', params: {} } }
		});
		expect(channel.statusOf(failing as never)).toEqual({
			tone: 'red',
			label: channel.labels.failing()
		});
	});

	it('says in its line when it last worked, else when it last tried, else neither', () => {
		const success = m.mail_last_success({ when: formatMoment(worked) });
		const attempt = m.mail_last_attempt({ when: formatMoment(tried) });
		const line = (status: Record<string, unknown>) =>
			channel.summaryOf(channel.row({ status }) as never).split(' · ');
		expect(line({ last_success_at: worked, last_attempt_at: tried })).toContain(success);
		expect(line({ last_success_at: worked, last_attempt_at: tried })).not.toContain(attempt);
		expect(line({ last_attempt_at: tried })).toContain(attempt);
		const never = line({});
		expect(never).not.toContain(success);
		expect(never).not.toContain(attempt);
	});

	it('says why Lekto took the fallback away, as a caution', () => {
		expect(channel.cautions(channel.row({}) as never)).toEqual([]);
		const dropped = channel.row({ fallback_reason: channel.dropped.reason });
		expect(channel.cautions(dropped as never)).toEqual([
			{ key: 'fallback', text: channel.dropped.text() }
		]);
	});
});

describe.each([
	['mail', MAIL_FIELD_OPERATORS, 'x-mail-operators'],
	['folder', FOLDER_FIELD_OPERATORS, 'x-folder-operators']
] as [string, Record<MailField | FolderField, string[]>, string][])(
	'the fields of a %s channel',
	(_name, ours, key) => {
		it('take the operators the API takes for each, in the order of the UI', () => {
			const theirs = (openapi as unknown as Record<string, Record<string, string[]>>)[key];
			expect(Object.keys(ours).sort()).toEqual(Object.keys(theirs).sort());
			for (const [field, ops] of Object.entries(theirs)) {
				expect([...ours[field as keyof typeof ours]].sort(), field).toEqual([...ops].sort());
			}
		});
	}
);
