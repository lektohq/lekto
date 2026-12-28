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

	describe('zooming, which wraps the pages into other rows', () => {
		/** Shows six pages in rows of two in a view 600 px high, scrolled to the third row, and
		 * places them as the browser does: as many in a row as fit, 12 px apart. */
		async function thirdRow() {
			let scrolled = 1000;
			vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (
				this: Element
			) {
				if (!(this instanceof HTMLElement && this.dataset.page)) return new DOMRect(0, 0, 800, 600);
				const [width, height] = [parseFloat(this.style.width), parseFloat(this.style.height)];
				const inRow = Math.floor((800 - 24 + 12) / (width + 12));
				const index = Number(this.dataset.page) - 1;
				const row = Math.floor(index / inRow);
				return new DOMRect(
					12 + (index % inRow) * (width + 12),
					12 + row * (height + 12) - scrolled,
					width,
					height
				);
			});
			vi.spyOn(window, 'scrollBy').mockImplementation(((by: ScrollToOptions) => {
				scrolled += by.top ?? 0;
				window.dispatchEvent(new Event('scroll'));
			}) as typeof window.scrollBy);
			const sizes = Array.from({ length: 6 }, () => ({ width: 600, height: 800 }));
			render(PageViewer, { sizes, label: 'PDF', page });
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
});
