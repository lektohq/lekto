import { describe, expect, it } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { newGroup } from '#lib/rules/tree.ts';
import {
	changeField,
	conditionText,
	createBody,
	dryRunBody,
	filesCount,
	FOLDER_VALUE_MAX,
	formOf,
	newCondition,
	patchBody,
	summaryOf,
	validate,
	type FolderRule
} from './folder-rules.ts';

const RULE: FolderRule = {
	id: 'r1',
	folder_id: 'f1',
	name: 'Post',
	priority: 10,
	conditions: {
		all: [
			{ field: 'subfolder', op: 'matches', value: '**/post' },
			{ field: 'file_type', op: 'is', value: 'pdf' }
		],
		not: false
	},
	user_id: 'u1',
	space_id: null,
	enabled: true,
	disabled_reason: null,
	created_at: '2026-12-01T08:00:00Z',
	updated_at: '2026-12-01T08:00:00Z'
};

const NAMES = { user: () => 'Erika', space: () => 'Haushalt' };

describe('a folder rule in the editor', () => {
	it('starts for a folder with a pattern on the subfolder, for nobody yet', () => {
		const form = formOf(null, 'f1');
		expect(form.folderId).toBe('f1');
		expect(form.conditions.items).toHaveLength(1);
		expect(form.conditions.items[0]).toMatchObject({ field: 'subfolder', op: 'matches' });
		expect(validate(form)).toMatchObject({
			name: m.rule_error_name(),
			user: m.rule_error_choose()
		});
	});

	it('keeps a comparison the new field takes, and chooses a type for the type', () => {
		const condition = { ...newCondition('filename'), value: 'scan' };
		changeField(condition, 'subfolder');
		expect([condition.op, condition.value]).toEqual(['contains', 'scan']);
		changeField(condition, 'file_type');
		expect([condition.op, condition.value]).toEqual(['is', 'pdf']);
		changeField(condition, 'filename');
		expect(condition.value).toBe('');
	});

	it('takes a pattern with a level and without . or ..', () => {
		const form = { ...formOf(RULE), name: 'Post' };
		const condition = form.conditions.items[0] as ReturnType<typeof newCondition>;
		expect(validate(form)).toEqual({});
		condition.value = '../post';
		expect(validate(form)[condition.key]).toBe(m.rule_error_pattern({ max: 4 }));
		condition.value = '';
		expect(validate(form)[condition.key]).toBe(m.rule_error_value());
	});

	it('refuses a value longer than the API takes, an emoji as one character', () => {
		const form = { ...formOf(RULE), name: 'Post' };
		const condition = form.conditions.items[0] as ReturnType<typeof newCondition>;
		condition.op = 'contains';
		condition.value = '😀'.repeat(FOLDER_VALUE_MAX);
		expect(validate(form)).toEqual({});
		condition.value = '😀'.repeat(FOLDER_VALUE_MAX + 1);
		expect(validate(form)[condition.key]).toBe(
			m.rule_error_text_long({ max: formatNumber(FOLDER_VALUE_MAX) })
		);
	});

	it('sends no conditions for every file, and the space only where added', () => {
		const form = { ...formOf(RULE), conditions: newGroup('all', []), spaceId: 's1' };
		expect(createBody(form)).toEqual({
			folder_id: 'f1',
			name: 'Post',
			priority: 10,
			conditions: null,
			user_id: 'u1',
			space_id: null
		});
		expect(patchBody({ ...form, space: true }).space_id).toBe('s1');
		expect(dryRunBody(RULE)).toMatchObject({ folder_id: 'f1', rule_id: 'r1' });
	});
});

describe('a folder rule in words', () => {
	it('says a pattern as it is, a part in quotes, a type by its name', () => {
		expect(conditionText({ field: 'subfolder', op: 'matches', value: '**/post' })).toBe(
			`${m.folder_rule_field_subfolder()} ${m.rule_op_path_matches()} **/post`
		);
		expect(conditionText({ field: 'file_type', op: 'is', value: 'image' })).toBe(
			`${m.folder_rule_field_file_type()} ${m.rule_op_is()} ${m.folder_file_type_image()}`
		);
	});

	it('reads as one line: priority, conditions, for whom', () => {
		const line = summaryOf(RULE, NAMES);
		expect(line).toContain('**/post');
		expect(line).toContain(m.mail_rule_summary_for({ name: 'Erika' }));
		expect(summaryOf({ ...RULE, conditions: null }, NAMES)).toContain(m.folder_rule_every());
		expect([filesCount(1), filesCount(3)]).toEqual([
			m.folder_rule_files_one(),
			m.folder_rule_files({ count: '3' })
		]);
	});
});
