import { render } from '@testing-library/svelte';
import { createRawSnippet, tick } from 'svelte';
import { describe, expect, it, vi } from 'vitest';
import Table from './table.svelte';

const rows = createRawSnippet(() => ({ render: () => '<tbody><tr><td>x</td></tr></tbody>' }));

/** Every element reports these widths: the container is as wide as it is told. */
function widths(scrollWidth: number, clientWidth: number) {
	vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockReturnValue(scrollWidth);
	vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(clientWidth);
}

describe('a table wider than its room', () => {
	it('scrolls in a region with a name that the keyboard reaches', () => {
		widths(760, 301);
		const { container } = render(Table, { label: 'Jobs', children: rows });
		const room = container.querySelector('[data-slot="table-container"]')!;
		expect(room.getAttribute('role')).toBe('region');
		expect(room.getAttribute('aria-label')).toBe('Jobs');
		expect(room.getAttribute('tabindex')).toBe('0');
	});

	it('is measured anew as its room or its rows change, a pixel of rounding is none', async () => {
		const observed = new Map<Element, () => void>();
		vi.stubGlobal(
			'ResizeObserver',
			class {
				measure: () => void;
				constructor(measure: () => void) {
					this.measure = measure;
				}
				observe(element: Element) {
					observed.set(element, this.measure);
				}
				unobserve(element: Element) {
					observed.delete(element);
				}
				disconnect() {
					observed.clear();
				}
			}
		);
		widths(301, 300);
		const { container } = render(Table, { label: 'Jobs', children: rows });
		const room = container.querySelector('[data-slot="table-container"]')!;
		expect(room.hasAttribute('tabindex')).toBe(false);
		// The window gets narrower, then rows come that are wide.
		for (const changed of [room, container.querySelector('table')!]) {
			widths(760, 300);
			observed.get(changed)!();
			await tick();
			expect(room.getAttribute('tabindex')).toBe('0');
			widths(300, 300);
			observed.get(changed)!();
			await tick();
			expect(room.hasAttribute('tabindex')).toBe(false);
		}
	});

	it('is no stop of the keyboard and no region where the table fits', () => {
		widths(300, 300);
		const { container } = render(Table, { label: 'Jobs', children: rows });
		const room = container.querySelector('[data-slot="table-container"]')!;
		expect(room.hasAttribute('tabindex')).toBe(false);
		expect(room.hasAttribute('role')).toBe(false);
	});
});
