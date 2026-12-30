import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { formatPercent } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { TEXT_HINT } from '#lib/viewer/text-hint.ts';
import PageViewer from './PageViewer.svelte';
import { elapse, fakeTime } from '#lib/testing/time.ts';

// The viewer gets a width and its paddings by hand.
let clientWidth: PropertyDescriptor | undefined;

beforeEach(() => {
	// Zooming keeps its place by scrolling the window.
	vi.spyOn(window, 'scrollBy').mockImplementation(() => {});
	clientWidth = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'clientWidth');
	Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, value: 800 });
	vi.spyOn(window, 'getComputedStyle').mockReturnValue({
		paddingLeft: '12px',
		paddingRight: '12px',
		columnGap: '12px',
		// Finding a button by its name reads styles too.
		getPropertyValue: () => ''
	} as unknown as CSSStyleDeclaration);
	// Zooming looks for the page under the pointer.
	document.elementFromPoint ??= () => null;
	vi.stubGlobal(
		'IntersectionObserver',
		class {
			observe() {}
			unobserve() {}
			disconnect() {}
		}
	);
});

afterEach(() => {
	if (clientWidth) Object.defineProperty(HTMLElement.prototype, 'clientWidth', clientWidth);
});

const page = createRawSnippet(() => ({ render: () => '<span></span>' }));

describe('PageViewer', () => {
	it('names each page and says where the text of the pages stands', () => {
		// The pages are images of the document.
		const sizes = [1, 2, 3].map(() => ({ width: 600, height: 800 }));
		render(PageViewer, {
			props: { sizes, label: 'Pages of “Muster Versicherung”', page },
			context: new Map([[TEXT_HINT, () => m.pages_text_hint()]])
		});
		const pages = screen.getAllByRole('img');
		expect(pages.map((image) => image.getAttribute('aria-label'))).toEqual([
			m.pdf_page({ current: '1', total: '3' }),
			m.pdf_page({ current: '2', total: '3' }),
			m.pdf_page({ current: '3', total: '3' })
		]);
		const view = screen.getByRole('document');
		const hint = document.getElementById(view.getAttribute('aria-describedby') ?? '');
		expect(hint?.textContent).toBe(m.pages_text_hint());
	});

	it('says nothing of a text where nobody told it of one', () => {
		render(PageViewer, { sizes: [{ width: 600, height: 800 }], label: 'PDF', page });
		expect(screen.getByRole('document').hasAttribute('aria-describedby')).toBe(false);
	});

	it('zooms with + and − but leaves the browser its shortcuts with Ctrl, ⌘ or Alt', async () => {
		render(PageViewer, { sizes: [{ width: 600, height: 800 }], label: 'PDF', page });
		const view = screen.getByRole('document');
		// Named by the percent it shows, then by what it does.
		const button = () =>
			screen.getByRole('button', {
				name: new RegExp(`^\\d+\\D*%, .*${m.pdf_zoom_reset().slice(1)}$`)
			});
		const zoom = () => button().textContent?.trim();
		expect(
			button()
				.getAttribute('aria-label')
				?.startsWith(zoom() ?? 'none')
		).toBe(true);
		const before = zoom();
		await fireEvent.keyDown(view, { key: '+', ctrlKey: true });
		await fireEvent.keyDown(view, { key: '-', metaKey: true });
		await fireEvent.keyDown(view, { key: '0', altKey: true });
		expect(zoom()).toBe(before);
		const percent = () => Number(/^\d+/.exec(zoom() ?? '')?.[0]);
		const start = percent();
		await fireEvent.keyDown(view, { key: '+' });
		expect(percent()).toBeGreaterThan(start);
		await fireEvent.keyDown(view, { key: '-' });
		await fireEvent.keyDown(view, { key: '-' });
		expect(percent()).toBeLessThan(start);
	});

	it('zooms in and out with its buttons', async () => {
		render(PageViewer, { sizes: [{ width: 600, height: 800 }], label: 'PDF', page });
		const width = () => parseFloat(screen.getByRole('img').style.width);
		const before = width();
		await fireEvent.click(screen.getByRole('button', { name: m.pdf_zoom_in() }));
		expect(width()).toBeCloseTo(before * 1.25, 6);
		await fireEvent.click(screen.getByRole('button', { name: m.pdf_zoom_out() }));
		expect(width()).toBeCloseTo(before, 6);
	});

	it('keeps the layout chosen where the room for it changes', async () => {
		let resized = () => {};
		vi.stubGlobal(
			'ResizeObserver',
			class {
				constructor(heard: () => void) {
					resized = heard;
				}
				observe() {}
				unobserve() {}
				disconnect() {}
			}
		);
		render(PageViewer, { sizes: [{ width: 600, height: 800 }], label: 'PDF', page, start: 'one' });
		const width = () => parseFloat(screen.getByRole('img').style.width);
		await waitFor(() => expect(width()).toBe(800 - 24 - 1));
		Object.defineProperty(HTMLElement.prototype, 'clientWidth', {
			configurable: true,
			value: 1000
		});
		resized();
		await waitFor(() => expect(width()).toBe(1000 - 24 - 1));
	});

	it('writes the zoom as the app writes a percent', () => {
		render(PageViewer, { sizes: [{ width: 600, height: 800 }], label: 'PDF', page });
		const reset = screen.getByRole('button', { name: new RegExp(m.pdf_zoom_reset().slice(1)) });
		const face = reset.textContent?.trim() ?? '';
		const zoom = Number(/^\d+/.exec(face)?.[0]) / 100;
		expect(face).toBe(formatPercent(zoom));
		expect(reset.getAttribute('aria-label')).toBe(
			m.pdf_zoom_reset_at({ percent: formatPercent(zoom) })
		);
	});

	it('names 0 as the key of the zoom, which it resets', () => {
		render(PageViewer, { sizes: [{ width: 600, height: 800 }], label: 'PDF', page });
		const reset = screen.getByRole('button', { name: new RegExp(m.pdf_zoom_reset().slice(1)) });
		expect(reset.getAttribute('aria-keyshortcuts')).toBe('0');
	});

	it('reveals a place asked for while the file still loads once its pages stand', async () => {
		const scroll = vi.spyOn(window, 'scrollBy').mockImplementation(() => {});
		const place = { page: 2, boxes: [{ x: 0.1, y: 0.5, width: 0.2, height: 0.05 }] };
		const { component, rerender } = render(PageViewer, {
			sizes: [],
			loading: true,
			label: 'PDF',
			page
		});
		component.reveal(place);
		expect(scroll).not.toHaveBeenCalled();
		await rerender({
			sizes: [
				{ width: 600, height: 800 },
				{ width: 600, height: 800 }
			],
			loading: false
		});
		await waitFor(() => expect(scroll).toHaveBeenCalledOnce());
		// Revealed once: a later fit does not scroll there again.
		await rerender({ sizes: [{ width: 600, height: 800 }] });
		expect(scroll).toHaveBeenCalledOnce();
	});

	it('never scrolls the page behind a dialog to reveal a place (the Beam)', async () => {
		fakeTime(); // what reveals a place runs a frame or more later: a second passes at once
		const scroll = vi.spyOn(window, 'scrollBy').mockImplementation(() => {});
		const dialog = document.body.appendChild(document.createElement('div'));
		dialog.setAttribute('role', 'dialog');
		const place = { page: 1, boxes: [{ x: 0.1, y: 0.5, width: 0.2, height: 0.05 }] };
		const { component, rerender } = render(PageViewer, {
			target: dialog,
			props: { sizes: [], loading: true, label: 'PDF', page }
		});
		component.reveal(place);
		await rerender({ sizes: [{ width: 600, height: 800 }], loading: false });
		await elapse(1000);
		expect(scroll).not.toHaveBeenCalled();
		dialog.remove();
	});

	/** Places the pages as the browser does in a view 600 px high, scrolled down by `scrolled`: as
	 * many in a row as fit, 12 px apart. Returns what scrolls. */
	function layOut(scrolled: number) {
		vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (
			this: Element
		) {
			if (!(this instanceof HTMLElement && this.dataset.page)) return new DOMRect(0, 0, 800, 600);
			let [left, top, row] = [12, 12, 0];
			for (const page of document.querySelectorAll<HTMLElement>('[role=document] [data-page]')) {
				const [width, height] = [parseFloat(page.style.width), parseFloat(page.style.height)];
				if (left > 12 && left + width > 800 - 12) [left, top, row] = [12, top + row + 12, 0];
				if (page === this) return new DOMRect(left, top - scrolled, width, height);
				left += width + 12;
				row = Math.max(row, height);
			}
			throw new Error('A page beside the viewer');
		});
		return vi.spyOn(window, 'scrollBy').mockImplementation(((by: ScrollToOptions) => {
			scrolled += by.top ?? 0;
			window.dispatchEvent(new Event('scroll'));
		}) as typeof window.scrollBy);
	}
	/** Six pages of this size at 100 %. */
	const six = (width: number, height: number) =>
		Array.from({ length: 6 }, () => ({ width, height }));

	describe('zooming, which wraps the pages into other rows', () => {
		/** Shows six pages in rows of two, scrolled to the third row. */
		async function thirdRow() {
			layOut(1000);
			render(PageViewer, { sizes: six(600, 800), label: 'PDF', page });
			await screen.findByText(m.pdf_pages({ first: '5', last: '6', total: '6' }));
		}
		/** What lies under a point of the window. */
		const under = (what: Element | null) =>
			vi.spyOn(document, 'elementFromPoint').mockReturnValue(what);
		const now = (number: string) => screen.findByText(m.pdf_page({ current: number, total: '6' }));

		it('keeps the page in view, whatever page of another viewer lies above it', async () => {
			const other = document.body.appendChild(document.createElement('div'));
			onTestFinished(() => other.remove());
			other.dataset.page = '2';
			await thirdRow();
			under(other);
			await fireEvent.keyDown(screen.getByRole('document'), { key: '+' });
			expect(await now('5')).toBeTruthy();
		});

		it('goes back to the overview with a second double click, where the first came from it', async () => {
			await thirdRow();
			const layout = () =>
				[m.pdf_layout_one(), m.pdf_layout_two(), m.pdf_layout_overview()].map((name) =>
					screen.getByRole('button', { name }).getAttribute('aria-pressed')
				);
			await fireEvent.click(screen.getByRole('button', { name: m.pdf_layout_overview() }));
			expect(layout()).toEqual(['false', 'false', 'true']);
			const [first] = screen.getAllByRole('img');
			await fireEvent.dblClick(first, { clientX: 100, clientY: 100 });
			expect(layout()).toEqual(['true', 'false', 'false']);
			await fireEvent.dblClick(first, { clientX: 100, clientY: 100 });
			expect(layout()).toEqual(['false', 'false', 'true']);
		});

		it('keeps what a double click pointed at under the pointer', async () => {
			await thirdRow();
			const sixth = screen.getAllByRole('img')[5];
			/** How far down the page the pointer stands. */
			const spot = () => {
				const { top, height } = sixth.getBoundingClientRect();
				return (300 - top) / height;
			};
			under(sixth);
			const before = spot();
			await fireEvent.dblClick(sixth, { clientX: 600, clientY: 300 });
			expect(await now('6')).toBeTruthy();
			expect(spot()).toBeCloseTo(before, 6);
		});
	});

	describe('other pages in place of these', () => {
		/** Shows six pages, scrolled down by `scrolled`. */
		async function shown(scrolled: number) {
			const scroll = layOut(scrolled);
			const viewer = render(PageViewer, { sizes: six(600, 800), label: 'PDF', page });
			const [first, last] = scrolled ? ['5', '6'] : ['1', '2'];
			await screen.findByText(m.pdf_pages({ first, last, total: '6' }));
			return {
				scroll,
				/** Puts pages of these sizes there. */
				exchange: (sizes: { width: number; height: number }[]) =>
					viewer.component.exchange(() => void viewer.rerender({ sizes }))
			};
		}
		const pages = () => screen.getAllByRole('img');
		const rectOf = (number: number) => pages()[number - 1].getBoundingClientRect();
		const zoom = () =>
			screen.getByRole('button', { name: new RegExp(m.pdf_zoom_reset().slice(1)) }).textContent;
		const twoInARow = () =>
			screen.getByRole('button', { name: m.pdf_layout_two() }).getAttribute('aria-pressed');

		it('are as wide as these, and what was read stays where it is', async () => {
			const { exchange } = await shown(1200);
			await fireEvent.keyDown(screen.getByRole('document'), { key: '+' });
			await screen.findByText(m.pdf_page({ current: '5', total: '6' }));
			/** How far down the page the upper third of the view stands. */
			const spot = () => (200 - rectOf(5).top) / rectOf(5).height;
			const [{ top, width }, read, percent] = [rectOf(5), spot(), zoom()];
			expect(top).toBeLessThan(0);
			// Of another width at 100 %, and longer: those above push the page down.
			await exchange(six(300, 500));
			expect(rectOf(5).width).toBeCloseTo(width, 6);
			expect(spot()).toBeCloseTo(read, 6);
			expect(zoom()).not.toBe(percent);
		});

		it('scroll nothing where they are the same size', async () => {
			const { exchange, scroll } = await shown(1000);
			await exchange(six(600, 800));
			expect(scroll).not.toHaveBeenCalled();
		});

		it('stand at the upper edge of a page where that was in view, also turned', async () => {
			const { exchange, scroll } = await shown(0);
			const { top } = rectOf(1);
			await exchange(six(800, 600));
			expect(rectOf(1).top).toBe(top);
			expect(scroll).not.toHaveBeenCalled();
		});

		it('keep the layout, also where one of them is wider', async () => {
			const { exchange } = await shown(0);
			expect(twoInARow()).toBe('true');
			const { width } = rectOf(1);
			await exchange([...six(600, 800), { width: 1200, height: 800 }]);
			expect(twoInARow()).toBe('true');
			expect(rectOf(7).width).toBeCloseTo(width, 6);
		});

		it('are laid out anew after there were none', async () => {
			const { exchange } = await shown(0);
			const { width } = rectOf(1);
			await fireEvent.keyDown(screen.getByRole('document'), { key: '+' });
			await exchange([]);
			await exchange(six(300, 400));
			expect(twoInARow()).toBe('true');
			expect(rectOf(1).width).toBeCloseTo(width, 6);
		});

		it('that did not come leave these, and say why above them', async () => {
			layOut(0);
			const onretry = vi.fn();
			render(PageViewer, { sizes: six(600, 800), label: 'PDF', page, problem: 'boom', onretry });
			expect(screen.getByRole('alert').textContent).toContain('boom');
			expect(pages()).toHaveLength(6);
			await fireEvent.click(screen.getByRole('button', { name: m.retry() }));
			expect(onretry).toHaveBeenCalledOnce();
		});
	});
});
