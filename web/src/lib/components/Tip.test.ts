import { describe, expect, it } from 'vitest';
import { quiet } from './Tip.svelte';

describe('what a Tip hands to its element', () => {
	it('drops what makes a control of it, and nothing else', () => {
		const enter = () => {};
		expect(
			quiet({ id: 'tip', tabindex: 0, disabled: false, type: 'button', onpointerenter: enter })
		).toEqual({ id: 'tip', onpointerenter: enter });
	});

	it('keeps the attachment under its symbol, by which the tooltip learns its element', () => {
		// As bits-ui hands it over (`attachRef`); without it the box opens but stands nowhere.
		const attachment = Symbol('attachment');
		const props = { id: 'tip', tabindex: 0, [attachment]: () => {} };
		expect(Object.getOwnPropertySymbols(quiet(props))).toEqual([attachment]);
	});
});
