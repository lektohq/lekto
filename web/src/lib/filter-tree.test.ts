import Bookmark from '@lucide/svelte/icons/bookmark';
import Folder from '@lucide/svelte/icons/folder';
import Mail from '@lucide/svelte/icons/mail';
import { describe, expect, it } from 'vitest';
import type { FilterConditions } from '#lib/filter-conditions.svelte.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { m } from '#lib/paraglide/messages.js';
import { newGroup } from '#lib/rules/tree.ts';
import {
	completeTree,
	conditionIcon,
	conditionParts,
	conditionsOfTree,
	FILTER_CONDITION_FIELDS,
	fieldPresent,
	holdsCondition,
	newFilterCondition,
	newTree,
	toLens,
	treeOf,
	withCondition,
	withoutCondition,
	type FilterNode
} from './filter-tree.ts';

const lookup = lookupOf({ fields: [{ id: 'f1', name: 'Betrag', data_type: 'amount' }] });
const lensName = (id: string) => (id === 'l1' ? 'Erledigt' : '?');
const inLens = { field: 'lens' as const, op: 'is_not' as const, value: 'l1' };
const hasAmount = { field: 'field' as const, op: 'present' as const, field_id: 'f1', value: null };
const iban = { field: 'fact' as const, op: 'present' as const, fact_kind: 'iban' as const };

describe('the conditions of the filters', () => {
	it('look at what no row has, a lens too, no text', () => {
		expect(FILTER_CONDITION_FIELDS).toContain('relation');
		expect(FILTER_CONDITION_FIELDS).toContain('mail_sender');
		expect(FILTER_CONDITION_FIELDS).toContain('folder_filename');
		for (const row of ['contact', 'tags', 'topic', 'text', 'document_date'] as const) {
			expect(FILTER_CONDITION_FIELDS).not.toContain(row);
		}
	});

	it('go to the editor and back as the API has them', () => {
		const conditions: FilterConditions = {
			all: [inLens, { any: [hasAmount, iban], not: true }],
			not: false
		};
		expect(conditionsOfTree(treeOf(conditions))).toEqual({
			all: [inLens, { any: [hasAmount, { ...iban, value: null }], not: true }],
			not: false
		});
	});

	it('apply only where complete: a half one waits, an empty group goes', () => {
		const tree = newTree();
		// A field condition without its field.
		expect(completeTree(tree, lookup.fields)).toBeNull();
		const lens = tree.items[0] as FilterNode;
		toLens(lens);
		expect(completeTree(tree, lookup.fields)).toBeNull();
		lens.value = 'l1';
		tree.items.push(newGroup('any', [newFilterCondition()]));
		expect(conditionsOfTree(completeTree(tree, lookup.fields)!)).toEqual({
			all: [{ field: 'lens', op: 'is', value: 'l1' }],
			not: false
		});
	});

	it('stand as a chip each of a root of all, one chip for any other root', () => {
		const all = conditionParts({ all: [inLens, iban], not: false }, lookup, lensName);
		expect(all.map((part) => part.name)).toEqual([
			m.filter_lens_not_in({ name: 'Erledigt' }),
			expect.stringContaining('IBAN')
		]);
		// Each names its item, to let it go by itself.
		expect(all.map((part) => part.item)).toEqual([inLens, iban]);
		const any = conditionParts({ any: [inLens, iban], not: false }, lookup, lensName);
		expect(any).toHaveLength(1);
		expect(any[0].item).toBeUndefined();
		expect(any[0].name).toContain(m.rule_or().trim());
	});

	it('take a field from the search as an item of their root, and let it go', () => {
		const present = fieldPresent('f1');
		const one = withCondition(null, present);
		expect(one).toEqual({ all: [present], not: false });
		expect(holdsCondition(one, present)).toBe(true);
		expect(withoutCondition(one, present)).toBeNull();
		// A root of any goes with it into a new one of all.
		const any: FilterConditions = { any: [inLens, iban], not: false };
		expect(withCondition(any, present)).toEqual({ all: [any, present], not: false });
		expect(holdsCondition(any, present)).toBe(false);
	});

	it('let an item go whatever the API adds to it, a group too, and stay where they lack it', () => {
		const told = { ...hasAmount, fact_kind: null };
		const group: FilterConditions = { any: [inLens, { ...iban, value: null }], not: true };
		const conditions: FilterConditions = { all: [told, group], not: false };
		expect(withoutCondition(conditions, fieldPresent('f1'))).toEqual({ all: [group], not: false });
		expect(withoutCondition(conditions, { any: [inLens, iban], not: true })).toEqual({
			all: [told],
			not: false
		});
		// The very same: there is nothing to seal.
		expect(withoutCondition(conditions, iban)).toBe(conditions);
		expect(withCondition(conditions, fieldPresent('f1'))).toBe(conditions);
		expect(withoutCondition(null, iban)).toBeNull();
	});

	it('turn a root around into one chip, and keep it whole beside a condition taken', () => {
		const turned: FilterConditions = { all: [inLens, iban], not: true };
		const parts = conditionParts(turned, lookup, lensName);
		expect(parts).toHaveLength(1);
		expect(parts[0].item).toBeUndefined();
		// What it holds is no item of its own: it is neither held nor to be let go.
		expect(holdsCondition(turned, iban)).toBe(false);
		expect(withoutCondition(turned, iban)).toBe(turned);
		const present = fieldPresent('f1');
		expect(withCondition(turned, present)).toEqual({ all: [turned, present], not: false });
	});

	it('take the value of one field for another than that of the next', () => {
		const one = withCondition(null, fieldPresent('f1'));
		expect(holdsCondition(one, fieldPresent('f2'))).toBe(false);
		expect(withoutCondition(one, fieldPresent('f2'))).toBe(one);
	});

	it.each([
		['mail_sender', Mail],
		['folder_filename', Folder],
		['lens', Bookmark]
	] as const)('mark a condition on %s with the icon of what it looks at', (field, icon) => {
		const node = { ...newFilterCondition(), field } as FilterNode;
		expect(conditionIcon(node, lookup)).toBe(icon);
	});
});
