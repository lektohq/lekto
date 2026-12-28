// The browser's back button closes what stands over a page first (`lib/open-layers.svelte.ts`):
// whatever opens over it says so there, the app's own steps in the history go through there, and
// SvelteKit numbers its history entries as that module reads them.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import * as library from 'bits-ui';
import { describe, expect, it } from 'vitest';
import {
	attributesOf,
	components,
	elementsOf,
	line,
	nodesOf,
	offenders,
	product,
	tagOf,
	testing,
	treeOf,
	type Node,
	type Rule
} from './sources.ts';

const MODULE = '/src/lib/open-layers.svelte.ts';

/** The parts of the library that open something over the page: each has a portal. A tooltip shows
 * only while the mouse or the focus is on what it explains. */
const OPENS = Object.entries(library as Record<string, unknown>)
	.filter(([, part]) => typeof part === 'object' && 'Root' in part! && 'Portal' in part)
	.map(([name]) => name)
	.filter((name) => name !== 'Tooltip');

/** What a script imports from the library that opens something, by the name it has there. */
function opening(source: string): string[] {
	const { instance } = treeOf(source);
	return nodesOf(instance, ({ type }) => type === 'ImportDeclaration')
		.filter((node) => (node.source as { value: string }).value === 'bits-ui')
		.flatMap((node) => node.specifiers as { imported?: Node; local: Node }[])
		.filter(({ imported }) => OPENS.includes(imported?.name ?? ''))
		.map(({ local }) => local.name!);
}

/** A root of the library that opens something without telling the module. */
const unheard: Rule = (source) => {
	const roots = opening(source).map((name) => `${name}.Root`);
	const root = elementsOf(source).find(({ name }) => roots.includes(name!));
	return root && !/\bclosesOnBack\(/.test(source) ? tagOf(root, source) : null;
};

/** Something of its own over the page, beside the library. */
const ownLayer: Rule = (source) => {
	const hit = elementsOf(source).find(
		(node) =>
			node.type === 'RegularElement' &&
			(node.name === 'dialog' ||
				attributesOf(node).some(({ name, value }) => {
					const [text] = [value].flat() as Node[];
					return (
						name === 'popover' ||
						name === 'aria-modal' ||
						(name === 'role' && ['dialog', 'alertdialog', 'menu'].includes(String(text.data)))
					);
				}))
	);
	return hit ? tagOf(hit, source) : null;
};

const steps: Rule = (source) => line(source, /\bhistory\s*\.\s*(back|forward|go)\b/);

describe('the back button', () => {
	it('closes whatever opens over a page', () => {
		expect(OPENS).toEqual(expect.arrayContaining(['Dialog', 'DropdownMenu', 'Popover', 'Select']));
		expect(offenders(unheard, { files: components })).toEqual([]);
		expect(offenders(ownLayer, { files: components })).toEqual([]);
	});

	it('is not mistaken for a step of the app itself', () => {
		expect(offenders(steps, { except: [MODULE] })).toEqual([]);
	});

	it('counts by the numbers SvelteKit gives its history entries', async () => {
		const client = '../node_modules/@sveltejs/kit/src/runtime/client';
		const { HISTORY_METADATA_KEY: key } = (await import(`${client}/constants.js`)) as {
			HISTORY_METADATA_KEY: string;
		};
		for (const source of [product[MODULE], testing['/src/lib/testing/back.ts']])
			expect(source).toContain(`= '${key}'`);
		// One more for each new entry, of a page and of what opens over it.
		const { default: router } = (await import(`${client}/client.js?raw`)) as { default: string };
		expect(router.match(/\bhistoryIndex: \(current_history_index \+=/g)).toHaveLength(2);
	});

	it('is heard by these', () => {
		const sheet = (more = '') =>
			`<script>import { Dialog as Sheet } from 'bits-ui';${more}</script><Sheet.Root bind:open />`;
		expect(unheard(sheet(), '')).toBe('<Sheet.Root bind:open />');
		expect(unheard(sheet('closesOnBack(() => open, close);'), '')).toBeNull();
		expect(
			unheard(`<script>import { Tooltip } from 'bits-ui';</script><Tooltip.Root />`, '')
		).toBeNull();
		for (const own of [
			'<dialog open></dialog>',
			'<div popover="auto"></div>',
			'<div role="alertdialog"></div>',
			'<div aria-modal="true"></div>'
		])
			expect(ownLayer(own, '')).toBe(own.slice(0, own.indexOf('>') + 1));
		expect(ownLayer('<Popover.Content role="dialog" /><div role="group"></div>', '')).toBeNull();
		expect(steps('if (from) window.history.back();', '')).not.toBeNull();
		expect(steps('goInHistory(-1);', '')).toBeNull();
	});
});
