// Every text a user reads comes from `messages/`: no words written straight into markup.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { describe, expect, it } from 'vitest';
import { READ_ATTRIBUTES } from './read-attributes.ts';
import {
	attributesOf,
	components,
	line,
	nodesOf,
	offenders,
	treeOf,
	type Node
} from './sources.ts';

// Props of components that end up as such a text.
const READ_PROPS = [...READ_ATTRIBUTES, 'label', 'description', 'hint'];

/** Text with letters, not only separators and numbers such as " · " or "42". */
function isText(value: string): boolean {
	return /\p{L}/u.test(value);
}

/** The texts with letters an expression gives: a string, also one of the two of a condition, one
 * that stands in for a missing value, a part of a sum or of a template string. */
function texts(expression: unknown): string[] {
	const node = expression as Node | null | undefined;
	switch (node?.type) {
		case 'Literal':
			return typeof node.value === 'string' && isText(node.value) ? [node.value] : [];
		case 'ConditionalExpression':
			return [...texts(node.consequent), ...texts(node.alternate)];
		case 'LogicalExpression':
			return [...texts(node.left), ...texts(node.right)];
		case 'BinaryExpression':
			return node.operator === '+' ? [...texts(node.left), ...texts(node.right)] : [];
		case 'TemplateLiteral':
			return [
				...(node.quasis as { value: { cooked: string } }[]).map(({ value }) => value.cooked),
				...(node.expressions as Node[]).flatMap(texts)
			].filter(isText);
		default:
			return [];
	}
}

/** The raw texts of a component's markup. The values of the attributes nobody reads (classes,
 * types) and of a style are code. */
function findings(source: string): string[] {
	const written = (part: Node): string[] =>
		part.type === 'Text'
			? isText(String(part.data))
				? [String(part.data).trim()]
				: []
			: part.type === 'ExpressionTag'
				? texts(part.expression)
				: [];
	return nodesOf(
		treeOf(source).fragment,
		(node) => ['Text', 'ExpressionTag'].includes(node.type ?? '') || Array.isArray(node.attributes),
		['Attribute', 'StyleDirective']
	).flatMap((node) => {
		if (!Array.isArray(node.attributes)) {
			return written(node).map((text) => (node.type === 'Text' ? text : `{'${text}'}`));
		}
		// A component's props that a user reads count as its element's attributes do.
		const read = node.type === 'Component' ? READ_PROPS : READ_ATTRIBUTES;
		return attributesOf(node)
			.filter((attribute) => read.includes(attribute.name ?? ''))
			.flatMap((attribute) =>
				([attribute.value].flat() as Node[])
					.flatMap((part) => written(part))
					.map((text) => `${attribute.name}="${text}"`)
			);
	});
}

describe('markup', () => {
	it('has no raw text', () => {
		expect(Object.keys(components).length).toBeGreaterThan(20);
		expect(
			offenders((source) => findings(source)[0] ?? null, {
				files: components,
				except: [
					// The wordmark.
					'/src/lib/components/Logo.svelte',
					// A field as a template names it (`field.<key>`).
					'/src/lib/components/FieldDialog.svelte'
				]
			})
		).toEqual([]);
	});

	it('notices raw text', () => {
		expect(findings('<p>Hello</p>')).toEqual(['Hello']);
		expect(findings('<input placeholder="Name" />')).toEqual(['placeholder="Name"']);
		expect(findings('<p>{m.x()} · {m.app_name()}</p><p>42</p>')).toEqual([]);
		expect(findings(`<p>{'Hello'}</p>`)).toEqual([`{'Hello'}`]);
		expect(findings('<Field label="Name" hint={m.x()} />')).toEqual(['label="Name"']);
		expect(findings(`<Field description={'Hello'} kind="text" />`)).toEqual([
			'description="Hello"'
		]);
		expect(findings('<input label="Name" />')).toEqual([]); // no attribute of an element
		expect(findings(`<p>{open ? 'Yes' : m.no()}</p>`)).toEqual([`{'Yes'}`]);
		expect(findings(`<p>{name || 'Unknown'}{'by ' + name}</p>`)).toEqual([
			`{'Unknown'}`,
			`{'by '}`
		]);
		expect(findings('<button aria-label={`Close ${name}`}></button>')).toEqual([
			'aria-label="Close "'
		]);
		expect(findings('<div role="meter" aria-valuetext="Half"></div>')).toEqual([
			'aria-valuetext="Half"'
		]);
		// What an expression compares is no text, nor what it joins with a separator.
		expect(findings("<p>{kind === 'open' ? m.x() : `${a} · ${b}`}</p>")).toEqual([]);
	});
});

// Quotation marks belong to the language (`m.rule_quoted`, `quoted` in `lib/i18n.ts`): no „…“ or
// “…” in code, comments aside.
describe('quotation marks', () => {
	it('come from the messages, never from code', () => {
		expect(
			offenders((source) => {
				const bare = source
					.replace(/\/\*[\s\S]*?\*\//g, '')
					.replace(/<!--[\s\S]*?-->/g, '')
					.replace(/(^|[^:'"`])\/\/.*$/gm, '$1');
				return line(bare, /[„“”‚‘]/);
			})
		).toEqual([]);
	});
});
