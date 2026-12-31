import { render, screen, waitFor, within } from '@testing-library/svelte';
import { flushSync } from 'svelte';
import { describe, expect, it } from 'vitest';
import userEvent from '@testing-library/user-event';
import { formatNumber } from '#lib/i18n.ts';
import { session } from '#lib/session.svelte.ts';
import { oneWay, SHORTCUTS } from '#lib/shortcuts.ts';
import { coarsePointer } from '#lib/touch.svelte.ts';
import TabBar from './TabBar.svelte';

const TABS = [
	{ key: '', href: '/ui/inbox', label: 'All', count: 3 },
	{ key: 'new', href: '/ui/inbox?tab=new', label: 'New', count: 0 },
	{ key: 'log', href: '/ui/inbox?tab=log', label: 'Log', marker: 'needs a look' }
];

/** The text of the tooltips that show. */
function tips(): string[] {
	return [
		...document.querySelectorAll('[data-slot="tooltip-content"]:not([data-state="closed"])')
	].map((tip) => tip.textContent?.replace(/\s+/g, ' ').trim() ?? '');
}

function bar(current: string) {
	const view = render(TabBar, { label: 'Tabs', tabs: TABS, current });
	const nav = screen.getByRole('navigation', { name: 'Tabs' });
	const pill = nav.querySelector<HTMLElement>('[data-pill]')!;
	return { ...view, nav, pill };
}

describe('TabBar', () => {
	it('marks the current tab, with its count, a count of 0 left out, and a marker read out', () => {
		const { nav } = bar('');
		const links = within(nav).getAllByRole('link');
		expect(links.map((link) => link.getAttribute('aria-current'))).toEqual(['page', null, null]);
		expect(links[0].textContent).toContain('3');
		expect(links[1].textContent?.trim()).toBe('New');
		expect(within(links[2]).getByText('needs a look').className).toContain('sr-only');
	});

	it('keeps the focus and the place of the page as another tab is chosen', () => {
		const { nav } = bar('');
		for (const link of within(nav).getAllByRole('link')) {
			// SvelteKit's word for it; `focus.spec.ts` presses Enter on each.
			expect(link.getAttribute('data-sveltekit-reset')).toBe('false');
		}
	});

	it("shares a phone's width equally among its tabs only where it is to fill it", async () => {
		const { nav, rerender } = bar('');
		expect(nav.className).not.toContain('max-sm:auto-cols-fr');
		await rerender({ fill: true });
		expect(nav.className).toContain('max-sm:auto-cols-fr');
	});

	it('writes a count as the app writes numbers', () => {
		render(TabBar, {
			label: 'Tabs',
			tabs: [{ key: 'done', href: '/ui/inbox?tab=done', label: 'Done', count: 1284 }],
			current: 'done'
		});
		expect(screen.getByRole('link').textContent).toContain(formatNumber(1284));
		expect(screen.getByRole('link').textContent).not.toContain('1284');
	});

	it('lays the pill under the current tab, moving only after its first placing', async () => {
		const { nav, pill, rerender } = bar('new');
		expect(pill.hidden).toBe(false);
		expect(pill.getAttribute('aria-hidden')).toBe('true');
		await waitFor(() => expect(pill.dataset.moving).toBe(''));
		await rerender({ current: 'log' });
		expect(within(nav).getByRole('link', { name: /Log/ }).getAttribute('aria-current')).toBe(
			'page'
		);
		expect(pill.hidden).toBe(false);
	});

	it('names the key that goes to a tab, while the keys of one character act', () => {
		const tabs = TABS.map((tab, index) => ({
			...tab,
			shortcut: index < 2 ? oneWay(SHORTCUTS.inboxTabs, index) : undefined
		}));
		render(TabBar, { label: 'Tabs', tabs, current: '' });
		const keys = () =>
			screen.getAllByRole('link').map((link) => link.getAttribute('aria-keyshortcuts'));
		expect(keys()).toEqual(['1', '2', null]);
		try {
			session.characterKeys = false;
			flushSync();
			expect(keys()).toEqual([null, null, null]);
		} finally {
			session.characterKeys = true;
		}
	});

	it('names a tab and its key in a tooltip, while the key acts and not on a touch device', async () => {
		const user = userEvent.setup();
		const tabs = TABS.map((tab, index) => ({
			...tab,
			shortcut: index < 2 ? oneWay(SHORTCUTS.inboxTabs, index) : undefined
		}));
		render(TabBar, { label: 'Tabs', tabs, current: '' });
		const link = (name: string) => screen.getByRole('link', { name: new RegExp(name) });
		await user.hover(link('All'));
		await waitFor(() => expect(tips()).toEqual(['All 1']));
		// A tab without a key has none, as a button with text.
		expect(link('Log').hasAttribute('data-tooltip-trigger')).toBe(false);
		try {
			session.characterKeys = false;
			flushSync();
			expect(link('All').hasAttribute('data-tooltip-trigger')).toBe(false);
			session.characterKeys = true;
			coarsePointer.override(true);
			flushSync();
			expect(link('All').hasAttribute('data-tooltip-trigger')).toBe(false);
			coarsePointer.override(false);
			flushSync();
			expect(link('All').hasAttribute('data-tooltip-trigger')).toBe(true);
		} finally {
			session.characterKeys = true;
			coarsePointer.override(null);
		}
	});

	it('brings the current tab into view again once the fonts have loaded and widened the row', () => {
		const fonts = new EventTarget();
		Object.defineProperty(document, 'fonts', { value: fonts, configurable: true });
		try {
			const { nav } = bar('log');
			const current = within(nav).getByRole('link', { name: /Log/ });
			Object.defineProperty(nav, 'clientWidth', { value: 100, configurable: true });
			Object.defineProperties(current, {
				offsetLeft: { value: 150, configurable: true },
				offsetWidth: { value: 40, configurable: true }
			});
			fonts.dispatchEvent(new Event('loadingdone'));
			// 150 - (100 - 40) / 2
			expect(nav.scrollLeft).toBe(120);
		} finally {
			Reflect.deleteProperty(document, 'fonts');
		}
	});

	it('hides the pill when no tab is current', () => {
		const { pill } = bar('none');
		expect(pill.hidden).toBe(true);
	});
});
