import { describe, expect, it } from 'vitest';
import { filterChipsFor, filtersFor } from './liquid.ts';
import {
	completionSpot,
	insertFilter,
	insertValue,
	segments,
	tokenize,
	unclosed,
	type Edit,
	type TokenKind
} from './liquid.ts';

function kinds(template: string): [string, TokenKind][] {
	return tokenize(template).map((token) => [template.slice(token.from, token.to), token.kind]);
}

describe('colours of a template', () => {
	it('tells values, fields, filters and their arguments apart', () => {
		expect(kinds("Lohn {{ field.la_brutto | default: 'x' }} {{ pages | plus: 1 }}")).toEqual([
			['{{', 'delimiter'],
			['field', 'variable'],
			['.', 'operator'],
			['la_brutto', 'property'],
			['|', 'operator'],
			['default', 'filter'],
			[':', 'operator'],
			["'x'", 'string'],
			['}}', 'delimiter'],
			['{{', 'delimiter'],
			['pages', 'variable'],
			['|', 'operator'],
			['plus', 'filter'],
			[':', 'operator'],
			['1', 'number'],
			['}}', 'delimiter']
		]);
	});

	it('knows tags, keywords and whitespace control', () => {
		expect(kinds('{%- if contact and tags contains "Steuer" -%}')).toEqual([
			['{%-', 'delimiter'],
			['if', 'tag'],
			['contact', 'variable'],
			['and', 'operator'],
			['tags', 'variable'],
			['contains', 'operator'],
			['"Steuer"', 'string'],
			['-%}', 'delimiter']
		]);
	});

	it('leaves raw text and comments alone, and single braces are text', () => {
		const template = '{% raw %}{{ x }}{% endraw %} {% comment %}note{% endcomment %} {contact}';
		const parts = segments(template);
		expect(parts.map((part) => part.text).join('')).toBe(template);
		expect(parts.find((part) => part.text === '{{ x }}')?.kind).toBeNull();
		expect(parts.find((part) => part.text === 'note')?.kind).toBe('comment');
		expect(parts.at(-1)).toEqual({ text: ' {contact}', kind: null });
	});

	it('copes with a template typed halfway', () => {
		expect(kinds("{{ contact | date: '%Y")).toEqual([
			['{{', 'delimiter'],
			['contact', 'variable'],
			['|', 'operator'],
			['date', 'filter'],
			[':', 'operator'],
			["'%Y", 'string']
		]);
		// A quote left open ends with its expression, not at an apostrophe in the text after it.
		expect(kinds("{{ contact | date: '%Y }} don't").slice(-2)).toEqual([
			["'%Y ", 'string'],
			['}}', 'delimiter']
		]);
	});
});

describe('what fits at the cursor', () => {
	const at = (text: string) => completionSpot(text, text.length);

	it('offers values, field keys, filters and tags where they belong', () => {
		expect(at('Lohn {{')).toEqual({ kind: 'value', from: 7, value: true });
		expect(at('Lohn {{ con')).toEqual({ kind: 'value', from: 8, value: true });
		expect(at('{{ field.la')).toEqual({ kind: 'field', from: 9, value: true });
		expect(at('{{ contact | up')).toEqual({ kind: 'filter', from: 13, value: true });
		expect(at('{% ')).toEqual({ kind: 'tag', from: 3, value: false });
		expect(at('{% if do')).toEqual({ kind: 'value', from: 6, value: false });
		expect(at('{{ facts.inv')).toEqual({ kind: 'path', from: 9, value: true, path: 'facts.' });
		expect(at('{{ facts.girocode.')).toEqual({
			kind: 'path',
			from: 18,
			value: true,
			path: 'facts.girocode.'
		});
		expect(at('{{ series.previous.')).toEqual({
			kind: 'path',
			from: 19,
			value: true,
			path: 'series.previous.'
		});
		expect(at('{{ related.vertrag.fi')).toEqual({
			kind: 'path',
			from: 19,
			value: true,
			path: 'related.vertrag.'
		});
		// The fields of another document are not those of this one.
		expect(at('{{ related.vertrag.field.la')).toEqual({
			kind: 'path',
			from: 25,
			value: true,
			path: 'related.vertrag.field.'
		});
		expect(at('{{ trigger.da')).toEqual({ kind: 'path', from: 11, value: true, path: 'trigger.' });
	});

	it.each([
		'{{ pages | plus: ',
		"{{ title | replace: 'a', ",
		'{{ field[',
		'{% assign year = ',
		'{% if pages < ',
		'{% if pages > ',
		'{% if contact and ',
		'{% if contact or ',
		'{% if tags contains ',
		'{% if not ',
		'{% elsif ',
		'{% unless ',
		'{% case ',
		'{% when ',
		'{% for tag in ',
		'{% for page in ('
	])('offers values where one has to follow: %s', (text) => {
		expect(at(text)).toEqual({ kind: 'value', from: text.length, value: text.startsWith('{{') });
	});

	it('offers nothing outside an expression or after a value', () => {
		expect(at('Lohn {{ contact }} ')).toBeNull();
		expect(at('{{ contact ')).toBeNull();
		expect(at('{{ field.la_brutto.')).toBeNull();
		expect(at('{contact')).toBeNull();
	});

	it('knows whether a value still needs its closing braces', () => {
		expect(unclosed('{{ con', 6)).toBe(true);
		expect(unclosed('{{ con }}', 6)).toBe(false);
		expect(unclosed('{{ con {{ x }}', 6)).toBe(true);
	});
});

describe('inserting', () => {
	/** The text after the edit, `|` where the cursor is. */
	const edited = (text: string, { from, to, insert, cursor }: Edit) => {
		const next = text.slice(0, from) + insert + text.slice(to);
		return `${next.slice(0, cursor)}|${next.slice(cursor)}`;
	};

	it('writes a value in braces, or just its path inside an expression', () => {
		const value = (text: string, from: number, to: number, path: string, list = false) =>
			edited(text, insertValue(text, from, to, path, list));
		expect(value('Lohn ', 5, 5, 'contact')).toBe('Lohn {{ contact }}|');
		expect(value('Lohn und Gehalt', 5, 8, 'contact')).toBe('Lohn {{ contact }}| Gehalt');
		expect(value('', 0, 0, 'tags', true)).toBe("{{ tags | join: ', ' }}|");
		expect(value('{{ added }}', 11, 11, 'contact')).toBe('{{ added }} {{ contact }}|');
		expect(value('{% if  %}', 6, 6, 'field.x')).toBe('{% if field.x| %}');
		// Inside an expression a space parts it from the word before.
		expect(value('{% if', 5, 5, 'field.x')).toBe('{% if field.x|');
	});

	it('puts a filter into the expression it follows', () => {
		const filter = (text: string, at: number, name: string) =>
			edited(text, insertFilter(text, at, at, name));
		expect(filter('{{ contact }} Lohn', 13, 'upcase')).toBe('{{ contact | upcase }}| Lohn');
		expect(filter('{{ contact', 10, 'upcase')).toBe('{{ contact | upcase|');
		expect(filter('{{ contact ', 11, 'upcase')).toBe('{{ contact | upcase|');
		expect(filter('{{ contact | upcase }}', 22, 'truncate: 30')).toBe(
			'{{ contact | upcase | truncate: 30 }}|'
		);
	});
});

describe('the filters an editor offers', () => {
	it('offers json for the body of a webhook, and nowhere else', () => {
		// docs/reference/templates.md, "Webhook bodies": every value is written with it.
		expect(filtersFor('webhook').map((filter) => filter.name)).toContain('json');
		expect(filtersFor('rule').map((filter) => filter.name)).not.toContain('json');
		expect(filterChipsFor('webhook')[0]).toEqual({ name: 'json', insert: 'json' });
		expect(filterChipsFor('rule').map((filter) => filter.name)).not.toContain('json');
		expect(filterChipsFor('rule').every(Boolean)).toBe(true);
	});

	it("offers a template field's computing filters first, shift and end_of among them", () => {
		const chips = filterChipsFor('field').map((filter) => filter.name);
		expect(chips.slice(0, 2)).toEqual(['shift', 'end_of']);
		expect(chips).toContain('divided_by');
		expect(filterChipsFor('field').every(Boolean)).toBe(true);
		expect(filtersFor('field').map((filter) => filter.name)).not.toContain('json');
	});
});
