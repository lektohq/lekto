import { waitFor } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import { slidingPill } from './sliding-pill.ts';

afterEach(() => document.body.replaceChildren());

describe('the pill behind the chosen entry', () => {
	it('stands under it, and nowhere once none is chosen', async () => {
		document.body.innerHTML =
			'<nav><span data-pill hidden></span><a aria-current="page">one</a><a>two</a></nav>';
		const [chosen] = document.querySelectorAll('a');
		Object.defineProperty(chosen, 'offsetWidth', { value: 60 });
		const pill = document.querySelector<HTMLElement>('[data-pill]')!;
		const stop = slidingPill(document.querySelector('nav')!);
		expect(pill.hidden).toBe(false);
		expect(pill.style.width).toBe('60px');
		chosen.removeAttribute('aria-current');
		await waitFor(() => expect(pill.hidden).toBe(true));
		stop();
	});
});
