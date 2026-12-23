import { afterEach, describe, expect, it } from 'vitest';
import { focusAfterDelete } from './after-delete.ts';
import { settled } from './testing/time.ts';

afterEach(() => document.body.replaceChildren());

describe('the focus once an entry of a list is deleted', () => {
	const place = () => {
		document.body.innerHTML = `<h1>Nutzer</h1><h2>Geräte</h2><button>Neu</button>`;
		return ['h1', 'h2', 'button'].map((tag) => document.querySelector<HTMLElement>(tag)!);
	};

	it('goes to the button that makes a new one', async () => {
		const [, title, button] = place();
		focusAfterDelete(button, title);
		await settled();
		expect(document.activeElement).toBe(button);
	});

	it.each([['none'], ['gone meanwhile']])('without that button (%s), to the title', async (why) => {
		const [page, title, button] = place();
		const given = why === 'none' ? null : button;
		focusAfterDelete(given, title);
		button.remove();
		await settled();
		expect(document.activeElement).toBe(title);
		focusAfterDelete(given);
		await settled();
		expect(document.activeElement).toBe(page);
	});
});
