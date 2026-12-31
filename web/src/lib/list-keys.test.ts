// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { turn } from '#lib/testing/time.ts';
import { focusLeft, listKeys } from './list-keys.ts';

const actions = { open: vi.fn(), choose: vi.fn(), seen: vi.fn() };
let handle: (event: KeyboardEvent) => Promise<void>;

function press(key: string, init: KeyboardEventInit = {}): KeyboardEvent {
	const target = document.activeElement ?? document.body;
	const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init });
	target.dispatchEvent(event);
	return event;
}

const focused = () => document.activeElement?.closest<HTMLElement>('[data-list-item]')?.dataset;

beforeEach(() => {
	document.body.innerHTML = `
		<button id="before">Sortieren</button>
		<ul id="list">
			<li data-list-item="a"><a href="/ui/documents/a">A</a><button>Gesehen</button></li>
			<li data-list-item="b"><label><input type="checkbox" />B</label></li>
			<li data-list-item="c"><a href="/ui/documents/c">C</a></li>
		</ul>`;
	handle = listKeys({ list: () => document.querySelector('#list'), ...actions });
	window.addEventListener('keydown', handle);
});

afterEach(() => {
	window.removeEventListener('keydown', handle);
	document.body.innerHTML = '';
	vi.clearAllMocks();
});

describe('the keys of a list', () => {
	it('move the focus from item to item with J and K, from the first on', () => {
		const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView');
		document.querySelector<HTMLElement>('#before')!.focus();
		expect(press('j').defaultPrevented).toBe(true);
		expect(focused()?.listItem).toBe('a');
		// Into view with it.
		expect(scrolled.mock.contexts).toEqual([document.querySelector('[data-list-item="a"]')]);
		press('j');
		// While one chooses, the box takes the focus.
		expect(document.activeElement?.matches('input[type="checkbox"]')).toBe(true);
		press('j');
		press('j');
		expect(focused()?.listItem).toBe('c');
		press('k');
		press('k');
		press('k');
		expect(focused()?.listItem).toBe('a');
	});

	it('keep the focus on the chosen one of the items of a document that stands there twice', async () => {
		const list = document.querySelector('#list')!;
		list.insertAdjacentHTML('beforeend', list.querySelector('[data-list-item="a"]')!.outerHTML);
		const [, second] = list.querySelectorAll<HTMLElement>('[data-list-item="a"]');
		second.querySelector('a')!.focus();
		press('x');
		await turn();
		expect(actions.choose).toHaveBeenCalledWith('a');
		expect(second.contains(document.activeElement)).toBe(true);
	});

	it('open, choose and mark the focused item', async () => {
		document.querySelector<HTMLElement>('[data-list-item="a"] a')!.focus();
		expect(press('Enter', { shiftKey: true }).defaultPrevented).toBe(true);
		expect(actions.open).toHaveBeenCalledWith('a');
		press('m');
		expect(actions.seen).toHaveBeenCalledWith('a');
		press('j');
		press('x');
		expect(actions.choose).toHaveBeenCalledWith('b');
		await waitFor(() => expect(focused()?.listItem).toBe('b'));
	});

	it('keep the focus on an item that choosing draws anew, its box for its link', async () => {
		const item = document.querySelector<HTMLElement>('[data-list-item="a"]')!;
		// As the list draws it: after the key's handler, before its next step.
		actions.choose.mockImplementationOnce(() =>
			queueMicrotask(() => (item.innerHTML = '<label><input type="checkbox" />A</label>'))
		);
		item.querySelector('a')!.focus();
		press('x');
		expect(actions.choose).toHaveBeenCalledWith('a');
		await waitFor(() =>
			expect(document.activeElement).toBe(item.querySelector('input[type="checkbox"]'))
		);
	});

	it('stand on the document one comes back from, J going on from it', () => {
		const list = document.querySelector<HTMLElement>('#list')!;
		focusLeft(list, { id: 'c', order: ['a', 'b', 'c'] });
		expect(focused()?.listItem).toBe('c');
		focusLeft(list, { id: 'a', order: [] });
		expect(focused()?.listItem).toBe('a');
		press('j');
		expect(focused()?.listItem).toBe('b');
		// Gone from the list: the nearest after it, else the nearest before it.
		focusLeft(list, { id: 'x', order: ['a', 'x', 'y', 'c'] });
		expect(focused()?.listItem).toBe('c');
		focusLeft(list, { id: 'x', order: ['a', 'b', 'y', 'x'] });
		expect(focused()?.listItem).toBe('b');
		// Neither it nor its neighbours: the focus stays where it was.
		document.querySelector<HTMLElement>('#before')!.focus();
		focusLeft(list, { id: 'x', order: ['y', 'x', 'z'] });
		expect(document.activeElement?.id).toBe('before');
	});

	it('leave Enter to the link and keys outside the list alone', () => {
		document.querySelector<HTMLElement>('[data-list-item="a"] a')!.focus();
		expect(press('Enter').defaultPrevented).toBe(false);
		document.querySelector<HTMLElement>('#before')!.focus();
		press('x');
		press('Enter', { shiftKey: true });
		// Nor from an item of another list.
		document.body.insertAdjacentHTML(
			'beforeend',
			'<ul id="other"><li data-list-item="d"><a href="/ui/documents/d">D</a></li></ul>'
		);
		document.querySelector<HTMLElement>('#other a')!.focus();
		press('x');
		press('Enter', { shiftKey: true });
		expect(actions.choose).not.toHaveBeenCalled();
		expect(actions.open).not.toHaveBeenCalled();
	});

	it('leave M alone in a list that marks nothing as seen', () => {
		window.removeEventListener('keydown', handle);
		handle = listKeys({ list: () => document.querySelector('#list'), open: actions.open });
		window.addEventListener('keydown', handle);
		document.querySelector<HTMLElement>('[data-list-item="a"] a')!.focus();
		expect(press('m').defaultPrevented).toBe(false);
	});
});
