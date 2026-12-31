import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fakeApi, recording, type Sent } from '#lib/testing/api.ts';
import { lensOf } from '#lib/testing/documents.ts';
import type { Lens } from '#lib/lenses.ts';
import { m } from '#lib/paraglide/messages.js';
import LensOrder from './LensOrder.svelte';

const HOME = lensOf({ id: 'a', name: 'Haushalt' });
const TAX = lensOf({ id: 'b', name: 'Steuer' });
const CAR = lensOf({ id: 'c', name: 'Auto' });
const GARDEN = lensOf({ id: 'd', name: 'Garten' });

const requests: Sent[] = [];

/** The API with `now` as the lenses it holds when the dialog saves. */
function api(now: Lens[]) {
	vi.stubGlobal(
		'fetch',
		fakeApi(
			recording(
				{
					'GET /api/v1/lenses': () => now,
					'PUT /api/v1/lenses/order': () => now
				},
				requests
			)
		)
	);
}

function dialog(lenses: Lens[]) {
	const onchanged = vi.fn();
	const { rerender } = render(LensOrder, { open: true, lenses, onchanged });
	return { onchanged, rerender, frame: screen.getByRole('dialog') };
}

const rows = (frame: HTMLElement) =>
	within(within(frame).getByRole('list')).getAllByRole('listitem');

const names = (frame: HTMLElement) => rows(frame).map((row) => row.textContent?.trim());

afterEach(() => {
	requests.length = 0;
});

describe('ordering the lenses', () => {
	it('moves a lens with the arrows and by dragging, and saves the order', async () => {
		api([HOME, TAX, CAR]);
		const user = userEvent.setup();
		const { onchanged, frame } = dialog([HOME, TAX, CAR]);
		expect(names(frame)).toEqual(['Haushalt', 'Steuer', 'Auto']);
		// The first goes no higher, the last no lower.
		const up = (name: string) => within(frame).getByRole('button', { name: m.order_up({ name }) });
		const down = (name: string) =>
			within(frame).getByRole('button', { name: m.order_down({ name }) });
		expect((up('Haushalt') as HTMLButtonElement).disabled).toBe(true);
		expect((down('Auto') as HTMLButtonElement).disabled).toBe(true);

		await user.click(up('Auto'));
		expect(names(frame)).toEqual(['Haushalt', 'Auto', 'Steuer']);
		// A mouse drags the first onto the last.
		await fireEvent.dragStart(rows(frame)[0]);
		await fireEvent.drop(rows(frame)[2]);
		expect(names(frame)).toEqual(['Auto', 'Steuer', 'Haushalt']);

		await user.click(within(frame).getByRole('button', { name: m.save() }));
		await waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(requests).toEqual([
			{ method: 'GET', path: '/api/v1/lenses', body: null },
			{ method: 'PUT', path: '/api/v1/lenses/order', body: { ids: ['c', 'b', 'a'] } }
		]);
	});

	it('keeps the focus on the row when an arrow reaches the end and goes dark', async () => {
		api([HOME, TAX, CAR]);
		const user = userEvent.setup();
		const { frame } = dialog([HOME, TAX, CAR]);
		const button = (kind: 'up' | 'down', name: string) =>
			within(frame).getByRole('button', {
				name: kind === 'up' ? m.order_up({ name }) : m.order_down({ name })
			});
		await user.click(button('up', 'Auto'));
		expect(document.activeElement).toBe(button('up', 'Auto'));
		// At the top: "up" is disabled now, "down" takes the focus.
		await user.click(button('up', 'Auto'));
		expect(names(frame)).toEqual(['Auto', 'Haushalt', 'Steuer']);
		await waitFor(() => expect(document.activeElement).toBe(button('down', 'Auto')));
		// And at the bottom the other way round.
		await user.click(button('down', 'Auto'));
		await user.click(button('down', 'Auto'));
		expect(names(frame)).toEqual(['Haushalt', 'Steuer', 'Auto']);
		await waitFor(() => expect(document.activeElement).toBe(button('up', 'Auto')));
	});

	it('keeps the order begun when the page reads the lenses again meanwhile', async () => {
		const { frame, rerender } = dialog([HOME, TAX, CAR]);
		await userEvent.click(
			within(frame).getByRole('button', { name: m.order_up({ name: 'Auto' }) })
		);
		await rerender({ lenses: [HOME, TAX, CAR, GARDEN] });
		expect(names(frame)).toEqual(['Haushalt', 'Auto', 'Steuer']);
	});

	it('drops a lens deleted meanwhile and puts one added meanwhile at the end', async () => {
		// In another tab, "Steuer" was deleted and "Garten" added.
		api([HOME, CAR, GARDEN]);
		const user = userEvent.setup();
		const { onchanged, frame } = dialog([HOME, TAX, CAR]);
		await user.click(within(frame).getByRole('button', { name: m.order_up({ name: 'Auto' }) }));
		await user.click(within(frame).getByRole('button', { name: m.save() }));
		await waitFor(() => expect(onchanged).toHaveBeenCalled());
		expect(requests).toEqual([
			{ method: 'GET', path: '/api/v1/lenses', body: null },
			{ method: 'PUT', path: '/api/v1/lenses/order', body: { ids: ['a', 'c', 'd'] } }
		]);
	});
});
