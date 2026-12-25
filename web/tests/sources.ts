// The sources of the web UI as the tests over files read them (`design-system.test.ts`,
// `no-raw-*.test.ts` and the others): which files count, and how a rule looks into one.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { parse, type AST } from 'svelte/compiler';

/** Sources by path. */
export type Sources = Record<string, string>;

/** The components and pages, without the stand-ins of the tests (`lib/testing`). */
export const components: Sources = import.meta.glob<string>(
	['/src/**/*.svelte', '!/src/lib/testing/**'],
	{ query: '?raw', import: 'default', eager: true }
);

/** The modules: no test, no helper of the tests, nothing generated (`lib/paraglide`, the types
 * of the API). */
export const modules: Sources = import.meta.glob<string>(
	[
		'/src/**/*.ts',
		'!/src/**/*.test.ts',
		'!/src/lib/testing/**',
		'!/src/lib/paraglide/**',
		'!/src/lib/api/schema.ts'
	],
	{ query: '?raw', import: 'default', eager: true }
);

/** What the web UI is made of, by hand. */
export const product: Sources = { ...components, ...modules };

/** The tests beside the modules and components. */
export const tests: Sources = import.meta.glob<string>('/src/**/*.test.ts', {
	query: '?raw',
	import: 'default',
	eager: true
});

/** The helpers of the tests (`lib/testing`). */
export const testing: Sources = import.meta.glob<string>(
	['/src/lib/testing/*.ts', '!/src/**/*.test.ts'],
	{ query: '?raw', import: 'default', eager: true }
);

/** The files that break a rule: each with the first offending line. Those of `except` may break
 * it; one of them that does no longer is told too, so that a list of exceptions only shrinks. */
export function offenders(
	rule: (source: string, path: string) => string | null,
	{ files = product, except = [] }: { files?: Sources; except?: Iterable<string> } = {}
): string[] {
	const found: string[] = [];
	const unused = new Set(except);
	const allowed = new Set(unused);
	for (const [path, source] of Object.entries(files)) {
		const hit = rule(source, path);
		if (hit === null) continue;
		if (allowed.has(path)) unused.delete(path);
		else found.push(`${path}: ${hit.trim().slice(0, 120)}`);
	}
	return [...found, ...[...unused].map((path) => `${path}: an exception it needs no longer`)];
}

/** The first line of `source` that matches `pattern`, or null. */
export function line(source: string, pattern: RegExp): string | null {
	return source.split('\n').find((text) => pattern.test(text)) ?? null;
}

/** The opening tags of `name` (`<Button ...>`, across lines). */
export function tags(source: string, name: string): string[] {
	const found: string[] = [];
	const pattern = new RegExp(`<${name.replace('.', '\\.')}\\b`, 'g');
	for (const match of source.matchAll(pattern)) {
		let depth = 0;
		let end = match.index + match[0].length;
		for (; end < source.length; end++) {
			const char = source[end];
			if (char === '{') depth++;
			else if (char === '}') depth--;
			else if (char === '>' && depth === 0) break;
		}
		found.push(source.slice(match.index, end + 1));
	}
	return found;
}

/** The classes of a tag as its source gives them: its own `class`, and the constant of the same
 * file it names there (`class={action}`, `class={cn(action, …)}`). */
export function classOf(tag: string, source: string): string {
	const own = /\sclass=(?:"[^"]*"|\{[^}]*\})/.exec(tag)?.[0] ?? '';
	const named = /\sclass=\{(?:cn\()?(\w+)/.exec(tag)?.[1];
	const constant = named && new RegExp(`(?:const|@const) ${named} =([^;}]*)`).exec(source)?.[1];
	return `${own} ${constant ?? ''}`;
}

/** The anchor of a heading of a Markdown file, as GitHub builds it. */
export function slug(heading: string): string {
	return heading
		.trim()
		.toLowerCase()
		.replace(/[^\p{L}\p{N}\s_-]/gu, '')
		.replace(/ /g, '-');
}

/** A node of the tree the Svelte parser builds, of the markup or of a script. */
export interface Node {
	type?: string;
	name?: string;
	[key: string]: unknown;
}

const trees = new Map<string, AST.Root>();

/** The tree of a component's source, parsed once. */
export function treeOf(source: string): AST.Root {
	let tree = trees.get(source);
	if (!tree) trees.set(source, (tree = parse(source, { modern: true })));
	return tree;
}

/** The source of a module as the script of a component, which `treeOf` can parse. */
export function asComponent(source: string): string {
	return `<script lang="ts">\n${source}\n</script>`;
}

/** The nodes of a tree of the Svelte parser that `pick` takes, without what lies in a node of
 * one of the types `skip`. */
export function nodesOf(tree: unknown, pick: (node: Node) => boolean, skip: string[] = []): Node[] {
	const found: Node[] = [];
	const visit = (value: unknown): void => {
		if (Array.isArray(value)) {
			value.forEach(visit);
			return;
		}
		if (!value || typeof value !== 'object') return;
		const node = value as Node;
		if (pick(node)) found.push(node);
		if (skip.includes(node.type ?? '')) return;
		for (const [key, child] of Object.entries(node)) {
			if (key !== 'parent') visit(child);
		}
	};
	visit(tree);
	return found;
}

/** The elements and components of a component's markup that are called one of `names`. */
export function elementsOf(source: string, ...names: string[]): Node[] {
	return nodesOf(
		treeOf(source).fragment,
		(node) => Array.isArray(node.attributes) && names.includes(node.name ?? '')
	);
}

/** The attributes written on a node of the markup, by name; spread ones are left out. */
export function attributesOf(node: Node): Node[] {
	const attributes = Array.isArray(node.attributes) ? (node.attributes as Node[]) : [];
	return attributes.filter((attribute) => attribute.type === 'Attribute');
}

/** Whether `expression` is an object written out with the key `name` (`{ title: text }`), also
 * the one a rune holds (`$derived({ title })`). */
export function objectWith(expression: Node | undefined, name: string): boolean {
	if (expression?.type === 'CallExpression') {
		return objectWith((expression.arguments as Node[])[0], name);
	}
	return (
		expression?.type === 'ObjectExpression' &&
		(expression.properties as Node[]).some((property) => {
			const key = property.key as Node | undefined;
			return key?.name === name || key?.value === name;
		})
	);
}

/** Whether the markup node `node` carries the attribute `name`: written on it (`title="…"`,
 * `{title}`), or spread on it with an object that has it, written there (`{...{ title }}`) or in
 * the script under one of the names `objects` (`{...hover}`). */
export function carries(node: Node, name: string, objects = new Set<string>()): boolean {
	const attributes = Array.isArray(node.attributes) ? (node.attributes as Node[]) : [];
	return attributes.some((attribute) => {
		if (attribute.type === 'Attribute') return attribute.name === name;
		if (attribute.type !== 'SpreadAttribute') return false;
		const spread = attribute.expression as Node | undefined;
		return (
			objectWith(spread, name) || (spread?.type === 'Identifier' && objects.has(spread.name ?? ''))
		);
	});
}
