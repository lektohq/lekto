import { fireEvent, render, screen } from '@testing-library/svelte';
import { toast } from 'svelte-sonner';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { forgetRetries, RETRY_FIRST_MS } from '#lib/backoff.ts';
import { m } from '#lib/paraglide/messages.js';
import Logo from './Logo.svelte';
import OnDemand from './OnDemand.svelte';
import { updated } from '#lib/testing/app-state.ts';
import { elapseUntil } from '#lib/testing/time.ts';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const part = () => Promise.resolve({ default: Logo as never });
/** The part's file does not arrive the first time. */
const gone = () =>
	vi
		.fn<typeof part>()
		.mockRejectedValueOnce(new TypeError('Failed to fetch dynamically imported module'))
		.mockImplementation(part);

beforeEach(() => vi.useFakeTimers());

describe('a part loaded when it is wanted', () => {
	it('is not loaded with the page, but as soon as something asks for it', async () => {
		const load = vi.fn(part);
		const { rerender } = render(OnDemand, { load, wanted: false });
		expect(load).not.toHaveBeenCalled();
		expect(screen.queryByRole('img')).toBeNull();
		await rerender({ load, wanted: true });
		expect(load).toHaveBeenCalledOnce();
		await elapseUntil(() => expect(screen.getByRole('img')).toBeTruthy());
	});

	it('leaves "Lädt …" in its place until it is there, and over the page nothing', async () => {
		const { promise, resolve } = Promise.withResolvers<Awaited<ReturnType<typeof part>>>();
		const { rerender } = render(OnDemand, { load: () => promise, wanted: false });
		expect(screen.queryByRole('status')).toBeNull();
		await rerender({ load: () => promise, wanted: true });
		expect(screen.getByRole('status').textContent).toBe(m.loading());
		await rerender({ load: () => promise, wanted: true, onfail: () => {} });
		expect(screen.queryByRole('status')).toBeNull();
		await rerender({ load: () => promise, wanted: true, onfail: undefined });
		resolve(await part());
		await elapseUntil(() => expect(screen.getByRole('img')).toBeTruthy());
		expect(screen.queryByRole('status')).toBeNull();
	});

	it('is loaded ahead once the page stands, so that the first opening does not wait', async () => {
		const load = vi.fn(part);
		const { rerender } = render(OnDemand, { load, wanted: false });
		await vi.advanceTimersByTimeAsync(3000);
		expect(load).toHaveBeenCalledOnce();
		await rerender({ load, wanted: true });
		expect(load).toHaveBeenCalledOnce();
	});

	it('is loaded ahead in an idle moment where the browser tells of one', () => {
		const idle = vi.fn((run: () => void) => (run(), 1));
		vi.stubGlobal('requestIdleCallback', idle);
		vi.stubGlobal('cancelIdleCallback', vi.fn());
		const load = vi.fn(part);
		render(OnDemand, { load, wanted: false });
		expect(load).toHaveBeenCalledOnce();
	});

	it('says in its place that its file did not arrive, and loads it again when asked', async () => {
		const load = gone();
		render(OnDemand, { load, wanted: true });
		await elapseUntil(() => expect(screen.getByText(m.error_network())).toBeTruthy());
		await fireEvent.click(screen.getByRole('button', { name: m.retry() }));
		await elapseUntil(() => expect(screen.getByRole('img')).toBeTruthy());
		expect(screen.queryByRole('alert')).toBeNull();
		expect(load).toHaveBeenCalledTimes(2);
	});

	it('goes on trying by itself while the server cannot be reached', async () => {
		forgetRetries();
		const load = gone().mockRejectedValueOnce(new TypeError('Failed to fetch the module'));
		render(OnDemand, { load, wanted: true });
		await elapseUntil(() => expect(screen.getByText(m.error_retrying())).toBeTruthy());
		await vi.advanceTimersByTimeAsync(10 * RETRY_FIRST_MS);
		expect(load).toHaveBeenCalledTimes(3);
		expect(screen.getByRole('img')).toBeTruthy();
	});

	it('takes back what opened it where it opens over the page, says so, and loads it on the next', async () => {
		const failed = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const load = gone();
		const onfail = vi.fn();
		const { rerender } = render(OnDemand, { load, wanted: true, onfail });
		await elapseUntil(() => expect(failed).toHaveBeenCalledWith(m.error_network()));
		expect(onfail).toHaveBeenCalledOnce();
		expect(screen.queryByRole('alert')).toBeNull();
		await rerender({ load, wanted: false, onfail });
		await rerender({ load, wanted: true, onfail });
		await elapseUntil(() => expect(screen.getByRole('img')).toBeTruthy());
		expect(load).toHaveBeenCalledTimes(2);
	});

	it('offers to load the app anew where an update took its file away', async () => {
		vi.spyOn(updated, 'check').mockResolvedValue(true);
		const failed = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const inPlace = render(OnDemand, { load: gone(), wanted: true });
		await elapseUntil(() => expect(screen.getByText(m.part_gone())).toBeTruthy());
		expect(screen.getByRole('button', { name: m.app_update_reload() })).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.retry() })).toBeNull();
		inPlace.unmount();

		render(OnDemand, { load: gone(), wanted: true, onfail: vi.fn() });
		await elapseUntil(() =>
			expect(failed).toHaveBeenCalledWith(m.part_gone(), {
				action: expect.objectContaining({ label: m.app_update_reload() })
			})
		);
	});

	it('keeps to itself that it could not be loaded ahead', async () => {
		const failed = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const load = gone();
		const { rerender } = render(OnDemand, { load, wanted: false });
		await vi.advanceTimersByTimeAsync(3000);
		expect(load).toHaveBeenCalledOnce();
		expect(failed).not.toHaveBeenCalled();
		expect(screen.queryByRole('alert')).toBeNull();
		await rerender({ load, wanted: true });
		await elapseUntil(() => expect(screen.getByRole('img')).toBeTruthy());
	});

	it('is loaded only when wanted where it is not to be loaded ahead', async () => {
		const load = vi.fn(part);
		render(OnDemand, { load, wanted: false, ahead: false });
		await vi.advanceTimersByTimeAsync(3000);
		expect(load).not.toHaveBeenCalled();
	});
});
