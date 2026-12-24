// What one page writes into an address another reads: each pair against the other.
import { describe, expect, it } from 'vitest';
import {
	documentHref,
	justSaved,
	masterDataHref,
	newRuleHref,
	originOf,
	ruleApplyHref,
	ruleChannelOf,
	ruleEditHref,
	ruleHref,
	rulesHref,
	savedRuleHref,
	tabFrom,
	tabLink
} from './addresses.ts';

const paramsOf = (href: string) => new URL(href, 'http://lekto').searchParams;

describe('the addresses of the pages', () => {
	it('reads the origin of a document it wrote, and none from another link', () => {
		expect(originOf(paramsOf(documentHref('a', 'inbox')))).toBe('inbox');
		expect(originOf(paramsOf(documentHref('a', 'list')))).toBe('list');
		expect(documentHref('a b')).toBe('/ui/documents/a%20b');
		expect(originOf(paramsOf('/ui/documents/a?from=elsewhere'))).toBeNull();
	});

	it('leads to a rule of the documents, or of an intake channel', () => {
		expect(ruleHref('r1')).toBe('/ui/rules/r1');
		expect(ruleEditHref('r1', 'mail')).toBe('/ui/rules/mail/r1/edit');
		expect(newRuleHref('folder', { folder: 'f1' })).toBe('/ui/rules/folder/new?folder=f1');
		expect(ruleChannelOf(paramsOf(rulesHref('folder')))).toBe('folder');
		expect(ruleChannelOf(paramsOf(rulesHref()))).toBeNull();
		expect(ruleChannelOf(paramsOf('/ui/rules?kind=fax'))).toBeNull();
	});

	it('says that a rule was just saved', () => {
		expect(justSaved(paramsOf(savedRuleHref('r1', 'mail')))).toBe(true);
		expect(justSaved(paramsOf(ruleApplyHref('r1', 'mail')))).toBe(false);
	});

	it('names a tab, and falls back for an unknown one', () => {
		const tabs = ['one', 'two'] as const;
		expect(tabFrom(paramsOf(`/ui/x${tabLink('two')}`), tabs, 'one')).toBe('two');
		expect(tabFrom(paramsOf('/ui/x?tab=three'), tabs, 'one')).toBe('one');
		expect(tabFrom(paramsOf('/ui/x'), tabs, null)).toBeNull();
		expect(masterDataHref('contacts', { group: 'g1' })).toBe(
			'/ui/admin/master-data?tab=contacts&group=g1'
		);
	});
});
