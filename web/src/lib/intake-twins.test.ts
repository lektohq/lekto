// The cases mail and folder intake share, once for each channel: their rules, their logs and
// the comparisons they offer. What only one channel has stays in its own test.
import { describe, expect, it } from 'vitest';
import openapi from '../../openapi.json';
import { ApiError } from '#lib/api/problem.ts';
import { m } from '#lib/paraglide/messages.js';
import { saveErrorsAt, type Places } from '#lib/rules/errors.ts';
import { problemOf } from '#lib/testing/api.ts';
import { spaceOf } from '#lib/testing/master-data.ts';
import { FOLDER_FIELD_OPERATORS, type FolderField } from './folder-fields.ts';
import {
	noteOf as folderNoteOf,
	takenText as folderTakenText,
	waitingText as folderWaitingText,
	type FolderFile,
	type FolderSummary
} from './folder-log.ts';
import {
	folderRulePlaces,
	formOf as folderFormOf,
	validate as folderValidate,
	type FolderRule
} from './folder-rules.ts';
import {
	noteOf as mailNoteOf,
	takenText as mailTakenText,
	waitingText as mailWaitingText,
	type MailItem,
	type MailSummary
} from './mail-log.ts';
import {
	mailRulePlaces,
	formOf as mailFormOf,
	validate as mailValidate,
	type MailRule
} from './mail-rules.ts';
import { MAIL_FIELD_OPERATORS, type MailField } from './mail-traits.ts';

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
	const member = (role: 'edit' | 'view') =>
		spaceOf({
			id: 's1',
			name: 'Haushalt',
			members: [{ user_id: 'u1', role } as never]
		}) as unknown as Spaces extends readonly (infer S)[] | undefined ? S : never;

	it.each([
		{ label: 'a space the person edits', spaceId: 's1', role: 'edit', refused: false },
		{ label: 'a space the person only views', spaceId: 's1', role: 'view', refused: true },
		{ label: 'a space that is not there', spaceId: 'gone', role: 'edit', refused: true }
	] as const)('wants $label', ({ spaceId, role, refused }) => {
		const problems = channel.validate(spaceId, [member(role)]);
		expect(problems.space).toBe(refused ? m.rule_error_choose() : undefined);
	});

	it('puts what the API refuses next to the field or the condition it names', () => {
		const { places, keys } = channel.places();
		const refused = (detail: string) => new ApiError(422, problemOf(422, { detail }), null);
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

interface LogChannel {
	name: string;
	/** What a taken item says without a rule. */
	fallback: () => string;
	note: (given: Record<string, unknown>) => string;
	taken: (given: Record<string, unknown>) => string;
	waiting: (waiting: never[]) => string;
	notice: { next: () => string; gone: () => string };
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
		notice: { next: () => m.mailbox_next_rule({ name: 'Test' }), gone: m.mailbox_gone }
	},
	{
		name: 'folder',
		fallback: m.folder_by_fallback,
		note: (given) => folderNoteOf(folderFile(given)),
		taken: (given) => folderTakenText(folderFile(given)),
		waiting: (waiting) =>
			folderWaitingText({ counts: {}, rules: [], waiting, kept: 0 } as unknown as FolderSummary),
		notice: { next: () => m.folder_next_rule({ name: 'Test' }), gone: m.folder_gone }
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

	it('notes the rule that takes a waiting item, and an item gone', () => {
		const waiting = { outcome: 'no_rule', waiting: true };
		expect(channel.note({ ...waiting, next_rule: { id: 'u2', name: 'Test', enabled: true } })).toBe(
			channel.notice.next()
		);
		expect(channel.note({ ...waiting, waiting: false, gone_at: '2026-11-06T07:00:00Z' })).toBe(
			channel.notice.gone()
		);
		expect(channel.note({})).toBe('');
	});

	it('notes at a taken item why it was taken as it was', () => {
		const reason = { code: 'mail_attachments_left', params: { count: 3, max: 100 } } as const;
		expect(channel.note({ reason })).toBe(
			m.reason_mail_attachments_left({ count: '3', max: '100' })
		);
	});

	it('says nothing of waiting items when none waits', () => {
		expect(channel.waiting([])).toBe('');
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
