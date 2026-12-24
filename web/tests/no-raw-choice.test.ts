// Every checkbox and radio button is a `ChoiceBox` (alone, or within a `Choice` with its text):
// no raw `<input type="checkbox">` or `<input type="radio">` in the markup.
import { describe, expect, it } from 'vitest';
import { attributesOf, components, elementsOf, offenders, type Node } from './sources.ts';

const CHOICE_TYPES = ['checkbox', 'radio'];

/** The type of each `<input>` that is, or may be, a checkbox or a radio button: its static value,
 * or null when it is an expression. */
function findings(source: string): (string | null)[] {
	return elementsOf(source, 'input')
		.flatMap((node) => attributesOf(node).filter(({ name }) => name === 'type'))
		.map(({ value }) => {
			const [part, ...more] = [value].flat() as Node[];
			return part.type === 'Text' && more.length === 0 ? String(part.data) : null;
		})
		.filter((type) => type === null || CHOICE_TYPES.includes(type));
}

describe('choices', () => {
	it('are no raw checkbox or radio', () => {
		expect(Object.keys(components).length).toBeGreaterThan(20);
		expect(
			offenders(
				(source) => {
					const [type] = findings(source);
					return type === undefined ? null : `<input type=${type}>`;
				},
				{
					files: components,
					// The component itself, and the text input, whose type is a prop.
					except: [
						'/src/lib/components/ui/choice/choice-box.svelte',
						'/src/lib/components/ui/input/input.svelte'
					]
				}
			)
		).toEqual([]);
	});

	it('notices raw checkboxes, radios and dynamic types', () => {
		expect(findings('<input type="checkbox" />')).toEqual(['checkbox']);
		expect(findings('<label><input type="radio" name="a" /></label>')).toEqual(['radio']);
		expect(findings('<input type={kind} />')).toEqual([null]);
		expect(findings('<input type="text" /><input />')).toEqual([]);
	});
});
