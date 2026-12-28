// How the tests over files read classes (`sources.ts`): a class taken apart, the classes of an
// element, and the rules over both.
import { describe, expect, it } from 'vitest';
import { classesOf, classRule, elementRule, elementsOf, utility } from './sources.ts';

describe('a class', () => {
	it.each([
		['mt-2', [], 'mt-2'],
		['max-sm:hover:-mt-2', ['max-sm', 'hover'], '-mt-2'],
		['data-[side=left]:motion-safe:zoom-in-95', ['data-[side=left]', 'motion-safe'], 'zoom-in-95'],
		['group-has-[:focus-visible]/row:block', ['group-has-[:focus-visible]/row'], 'block'],
		['[&_a:not(:hover)]:underline', ['[&_a:not(:hover)]'], 'underline'],
		['text-(length:--size)', [], 'text-(length:--size)'],
		['sm:[font-size:13px]', ['sm'], '[font-size:13px]'],
		['hover:bg-muted/50', ['hover'], 'bg-muted/50'],
		['sm:!mt-0', ['sm'], 'mt-0'],
		['sm:mt-0!', ['sm'], 'mt-0']
	])('is taken apart at its variants: %s', (written, variants, core) => {
		expect(utility(written)).toEqual({ written, variants, core });
	});
});

describe('the classes of an element', () => {
	const ofP = (source: string) =>
		classesOf(elementsOf(source, 'p')[0], source).map(({ written }) => written);

	it.each([
		['as text', '<p class="flex p-4">a</p>'],
		['around an expression', '<p class="flex {wide && \'p-4\'}">a</p>'],
		['in an expression', "<p class={cn('flex', wide ? 'p-4' : '')}>a</p>"],
		['in a template string', '<p class={`flex ${gap} p-4`}>a</p>'],
		['as a directive', '<p class="flex" class:p-4={wide}>a</p>'],
		['by a name', "<script>const LOOK = 'flex p-4';</script><p class={LOOK}>a</p>"],
		[
			'by a function',
			"<script>function look() { return 'flex p-4'; }</script><p class={look()}>a</p>"
		]
	])('are read %s', (_way, source) => {
		expect(ofP(source)).toEqual(['flex', 'p-4']);
	});

	it('are its own: none of what it holds, none of another attribute', () => {
		expect(ofP('<p title="flex" class="grid"><b class="p-4">a</b></p>')).toEqual(['grid']);
	});
});

describe('a rule over classes', () => {
	const red = classRule(/^text-red-/);
	const cut = classRule(
		({ core }, beside) => core === 'truncate' && beside.some((other) => other.core === 'text-right')
	);

	it('finds a class behind any variant, in a component and in a module', () => {
		expect(red('<p class="flex sm:text-red-500">a</p>', 'A.svelte')).toBe(
			'sm:text-red-500 in "flex sm:text-red-500"'
		);
		expect(red('<Row headClass="text-red-500" />', 'A.svelte')).not.toBeNull();
		expect(red("export const LOOK = { bad: 'text-red-500' };", 'look.ts')).not.toBeNull();
	});

	it('reads neither a comment nor what the page says', () => {
		expect(red('<!-- <p class="text-red-500"> --><p>text-red-500</p>', 'A.svelte')).toBeNull();
		expect(red('// text-red-500\nexport const LOOK = 1;', 'look.ts')).toBeNull();
	});

	it('sees the classes of one element together, not those of two', () => {
		expect(
			cut("<td class={cn('text-right', long && 'truncate')}>a</td>", 'A.svelte')
		).not.toBeNull();
		expect(cut('<td class="text-right"><b class="truncate">a</b></td>', 'A.svelte')).toBeNull();
	});

	it('judges an element by all its classes, and names it by its tag', () => {
		const bare = elementRule(['p', 'Text'], (classes) => classes.length === 0);
		expect(bare('<p class="flex">a</p><b>c</b><Text id="b">d</Text>', 'A.svelte')).toBe(
			'<Text id="b">'
		);
		expect(bare('<p class="flex">a</p><b>c</b>', 'A.svelte')).toBeNull();
		expect(elementRule([], (classes) => classes.length === 0)('<b>c</b>', 'A.svelte')).toBe('<b>');
	});
});
