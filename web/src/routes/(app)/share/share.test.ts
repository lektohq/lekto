import { fireEvent, render, screen, within } from '@testing-library/svelte';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { SHARED_MAX_BYTES, SHARED_MAX_FILES, unkeptAddress } from '#lib/app-cache.ts';
import { BASE } from '#lib/base.ts';
import { formatNumber, formatTime } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import type { Share } from '#lib/shared-files.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { uploads } from '#lib/upload.svelte.ts';
import Page from './+page.svelte';

const goto = vi.hoisted(() => vi.fn(async () => {}));
vi.mock('$app/navigation', () => ({ goto }));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
const shared = vi.hoisted(() => ({
	readShares: vi.fn<(user: string) => Promise<Share[]>>(),
	forgetShared: vi.fn<(id: string) => Promise<void>>(),
	forgetSharedFile: vi.fn<(file: File) => Promise<void>>()
}));
vi.mock('#lib/shared-files.ts', () => shared);

const ID = '0b0e7c1e-2f2a-4d67-9a43-6f1f0c2d9e11';
const OLDER = '1c1f8d2f-3a3b-4e78-8b54-7a2a1d3e0f22';
const pdf = (name: string) => new File(['%PDF-1.7'], name, { type: 'application/pdf' });

/** Let what waits on promises run, and `ms` of the page's clock pass. */
const pass = (ms = 0) => vi.advanceTimersByTimeAsync(ms);
const button = (name: string, within_: HTMLElement = document.body) =>
	within(within_).getByRole('button', { name });

describe('the page of what was shared', () => {
	let add: ReturnType<typeof vi.spyOn>;

	const kept = Date.parse('2026-03-02T12:30:00Z');
	/** The shares on the device. */
	const waits = (...shares: [id: string, files: File[]][]) =>
		shared.readShares.mockResolvedValue(shares.map(([id, files]) => ({ id, kept, files })));
	/** The card of the share in the address, and of one shared earlier. */
	const own = () => screen.getByRole('region', { name: m.share_files() });
	const earlier = () =>
		screen.getByRole('region', { name: m.share_earlier({ time: formatTime(new Date(kept)) }) });

	beforeEach(() => {
		vi.useFakeTimers();
		signIn('user', { id: 'u1' });
		shared.forgetShared.mockResolvedValue();
		shared.forgetSharedFile.mockResolvedValue();
		add = vi.spyOn(uploads, 'add').mockImplementation(() => {});
		waits([ID, [pdf('Rechnung.pdf'), pdf('Rechnung.pdf')]]);
		goTo(`/ui/share?id=${ID}`);
	});

	afterEach(() => {
		uploads.reset();
		session.clear();
		goto.mockClear();
		shared.readShares.mockReset();
		shared.forgetShared.mockReset();
		shared.forgetSharedFile.mockReset();
	});

	it('shows the shared files and uploads nothing by itself', async () => {
		render(Page);
		await pass(60_000);

		// Two files of one name are two rows.
		expect(screen.getAllByText('Rechnung.pdf')).toHaveLength(2);
		expect(shared.readShares).toHaveBeenCalledWith('u1');
		expect(add).not.toHaveBeenCalled();
		expect(shared.forgetShared).not.toHaveBeenCalled();
		expect(goto).not.toHaveBeenCalled();
		expect(testPage.url.searchParams.get('id')).toBe(ID);
	});

	it('uploads on "Hochladen" and goes to the inbox; a file leaves the device with its result', async () => {
		const note = new File(['x'], 'notes.txt', { type: 'text/plain' });
		const [good, broken] = [pdf('Rechnung.pdf'), pdf('Mahnung.pdf')];
		waits([ID, [good, broken, note]]);
		render(Page);
		await pass(1000);
		await fireEvent.click(button(m.upload_title()));
		await pass();

		expect(add).toHaveBeenCalledTimes(1);
		const [intake, options] = add.mock.calls[0];
		expect(intake.files.map((entry: { name: string }) => entry.name)).toEqual([
			'Rechnung.pdf',
			'Mahnung.pdf'
		]);
		expect(goto).toHaveBeenCalledWith('/ui/inbox', { replace: true });
		// Nothing is gone yet but what the upload does not take: its result is known.
		expect(shared.forgetShared).not.toHaveBeenCalled();
		expect(shared.forgetSharedFile.mock.calls).toEqual([[note]]);

		// Uploaded: gone. Failed: it stays, and the inbox's list leads back to this share.
		options.settled(good, 'uploaded');
		options.settled(broken, 'failed');
		expect(shared.forgetSharedFile.mock.calls).toEqual([[note], [good]]);
		expect(options.again).toBe(`/ui/share?id=${ID}`);
	});

	it('discards without an upload', async () => {
		render(Page);
		await pass(1000);
		await fireEvent.click(button(m.share_discard()));
		await pass();

		expect(add).not.toHaveBeenCalled();
		expect(shared.forgetShared).toHaveBeenCalledWith(ID);
		expect(goto).toHaveBeenCalledWith('/ui/inbox', { replace: true });
	});

	it('stays with a share the device does not let go of', async () => {
		shared.forgetShared.mockRejectedValue(new Error('storage'));
		render(Page);
		await pass(1000);
		await fireEvent.click(button(m.share_discard()));
		await pass();

		expect(goto).not.toHaveBeenCalled();
		expect(screen.getAllByText('Rechnung.pdf')).toHaveLength(2);
	});

	it('counts neither button before the page was in front for a second', async () => {
		render(Page);
		await pass(999);
		for (const name of [m.upload_title(), m.share_discard()]) {
			expect(isOff(button(name)), name).toBe(true);
			await fireEvent.click(button(name));
		}
		await pass();
		expect(add).not.toHaveBeenCalled();
		expect(shared.forgetShared).not.toHaveBeenCalled();

		await pass(1);
		expect(isOff(button(m.upload_title()))).toBe(false);
		expect(isOff(button(m.share_discard()))).toBe(false);
	});

	it('holds "Hochladen" again whenever the page comes to the front', async () => {
		render(Page);
		await pass(1000);

		// Another window was in front; the click that brings this one up must not upload.
		window.dispatchEvent(new Event('blur'));
		window.dispatchEvent(new Event('focus'));
		await pass(500);
		await fireEvent.click(button(m.upload_title()));
		await pass();
		expect(add).not.toHaveBeenCalled();

		await pass(500);
		await fireEvent.click(button(m.upload_title()));
		await pass();
		expect(add).toHaveBeenCalledTimes(1);
	});

	it('counts no button while the page is out of sight', async () => {
		const state = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
		render(Page);
		await pass(1000);
		document.dispatchEvent(new Event('visibilitychange'));
		await pass(5000);
		await fireEvent.click(button(m.upload_title()));
		await pass();
		expect(add).not.toHaveBeenCalled();

		state.mockReturnValue('visible');
		document.dispatchEvent(new Event('visibilitychange'));
		await pass(1000);
		await fireEvent.click(button(m.upload_title()));
		await pass();
		expect(add).toHaveBeenCalledOnce();
	});

	it('uploads once, however often "Hochladen" is pressed, and discards nothing after it', async () => {
		render(Page);
		await pass(1000);
		await fireEvent.click(button(m.upload_title()));
		await fireEvent.click(button(m.upload_title()));
		await fireEvent.click(button(m.share_discard()));
		await pass();

		expect(add).toHaveBeenCalledTimes(1);
		expect(shared.forgetShared).not.toHaveBeenCalled();
	});

	it('asks about each share that waits, the one that just came first', async () => {
		waits([OLDER, [pdf('Brief-A.pdf')]], [ID, [pdf('Brief-B.pdf')]]);
		render(Page);
		await pass(1000);

		const [first, second] = screen.getAllByRole('region');
		expect(first).toBe(own());
		expect(second).toBe(earlier());
		expect(within(first).getByText('Brief-B.pdf')).toBeTruthy();
		expect(within(second).getByText('Brief-A.pdf')).toBeTruthy();
		// What happens to the files is said once.
		expect(screen.getAllByText(m.share_hint())).toHaveLength(1);

		// Any website can share files with the app: none of them goes up with those of another.
		await fireEvent.click(button(m.upload_title(), second));
		await pass();
		expect(add.mock.calls[0][0].files.map((entry: { name: string }) => entry.name)).toEqual([
			'Brief-A.pdf'
		]);
		expect(add.mock.calls[0][1].again).toBe(`/ui/share?id=${OLDER}`);
	});

	it('goes on asking about the others when one is discarded, held anew', async () => {
		waits([ID, [pdf('Brief-B.pdf')]], [OLDER, [pdf('Brief-A.pdf')]]);
		render(Page);
		await pass(1000);
		await fireEvent.click(button(m.share_discard(), own()));
		await pass();

		expect(shared.forgetShared.mock.calls).toEqual([[ID]]);
		expect(screen.queryByText('Brief-B.pdf')).toBeNull();
		// The address no longer names the one that is gone; the page stays.
		expect(goto.mock.calls).toEqual([['/ui/share', { replace: true }]]);
		// The other card moved up under the pointer: a second click decides nothing.
		await fireEvent.click(button(m.share_discard()));
		await pass();
		expect(shared.forgetShared).toHaveBeenCalledTimes(1);

		await pass(1000);
		await fireEvent.click(button(m.share_discard()));
		await pass();
		expect(shared.forgetShared.mock.calls).toEqual([[ID], [OLDER]]);
		expect(goto).toHaveBeenLastCalledWith('/ui/inbox', { replace: true });
	});

	it('does not ask again about a share this window is uploading', async () => {
		vi.spyOn(uploads, 'busy').mockImplementation((again) => again === `/ui/share?id=${OLDER}`);
		waits([ID, [pdf('Brief-B.pdf')]], [OLDER, [pdf('Brief-A.pdf')]]);
		render(Page);
		await pass();

		expect(screen.getAllByRole('region')).toHaveLength(1);
		expect(screen.queryByText('Brief-A.pdf')).toBeNull();
	});

	it('takes nobody back who went on while the shares were read or one left the device', async () => {
		const reading = Promise.withResolvers<Share[]>();
		shared.readShares.mockReturnValue(reading.promise);
		render(Page).unmount();
		reading.resolve([]);
		await pass();
		expect(goto).not.toHaveBeenCalled();

		waits([ID, [pdf('Rechnung.pdf')]]);
		const leaving = Promise.withResolvers<void>();
		shared.forgetShared.mockReturnValue(leaving.promise);
		const { unmount } = render(Page);
		await pass(1000);
		await fireEvent.click(button(m.share_discard()));
		unmount();
		leaving.resolve();
		await pass();
		expect(shared.forgetShared).toHaveBeenCalledExactlyOnceWith(ID);
		expect(goto).not.toHaveBeenCalled();
	});

	it('says that a share no longer waits, and drops its id', async () => {
		waits();
		render(Page);
		await pass();

		expect(screen.getByText(m.share_missing())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.upload_title() })).toBeNull();
		expect(goto).toHaveBeenCalledWith('/ui/share', { replace: true });
	});

	it('says so above the shares that still wait', async () => {
		waits([OLDER, [pdf('Brief-A.pdf')]]);
		render(Page);
		await pass();

		expect(screen.getByRole('alert').textContent?.trim()).toBe(m.share_missing());
		expect(within(earlier()).getByText('Brief-A.pdf')).toBeTruthy();
	});

	it('says that nothing waits where no share is asked for', async () => {
		goTo('/ui/share');
		waits();
		render(Page);
		await pass();

		expect(screen.getByText(m.share_none())).toBeTruthy();
		expect(goto).not.toHaveBeenCalled();
	});

	it('says that the device could not keep a share', async () => {
		goTo(unkeptAddress(BASE));
		waits();
		render(Page);
		await pass();

		expect(screen.getByText(m.share_unkept())).toBeTruthy();
		// A reload does not say it again.
		expect(goto).toHaveBeenCalledWith('/ui/share', { replace: true });
	});

	it('says that a share came while the app could not take it', async () => {
		goTo('/ui/share?missed');
		waits();
		render(Page);
		await pass();

		expect(screen.getByText(m.share_missed())).toBeTruthy();
		expect(goto).toHaveBeenCalledWith('/ui/share', { replace: true });
	});

	it('names how many shared files the limits of the device left out', async () => {
		goTo(`/ui/share?id=${ID}&left=3`);
		render(Page);
		await pass();

		const alert = screen.getByRole('alert');
		expect(alert.textContent?.trim()).toBe(
			m.share_left_out({
				count: formatNumber(3),
				most: formatNumber(SHARED_MAX_FILES),
				size: formatNumber(SHARED_MAX_BYTES / 1024 / 1024)
			})
		);
		expect(screen.getAllByText('Rechnung.pdf')).toHaveLength(2);
	});

	it('speaks of one file left out in the singular', async () => {
		goTo(`/ui/share?id=${ID}&left=1`);
		render(Page);
		await pass();

		const size = formatNumber(SHARED_MAX_BYTES / 1024 / 1024);
		expect(screen.getByRole('alert').textContent?.trim()).toBe(
			m.share_left_out_one({ most: formatNumber(SHARED_MAX_FILES), size })
		);
	});

	it('says why the shares of the device could not be read', async () => {
		const told = vi.spyOn(toast, 'error').mockImplementation(() => '');
		shared.readShares.mockRejectedValue(new Error('broken'));
		render(Page);
		await pass();

		expect(told).toHaveBeenCalledOnce();
	});

	it('says no file fitted where none did, rather than asking to share them again', async () => {
		goTo(`/ui/share?id=${ID}&left=1`);
		waits();
		render(Page);
		await pass();

		const size = formatNumber(SHARED_MAX_BYTES / 1024 / 1024);
		expect(document.body.textContent).toContain(m.share_too_large_one({ size }));
		expect(screen.queryByText(m.share_missing())).toBeNull();
	});

	it('says nothing of left-out files where the address names none', async () => {
		goTo(`/ui/share?id=${ID}&left=x`);
		render(Page);
		await pass();

		expect(screen.getAllByText('Rechnung.pdf')).toHaveLength(2);
		expect(screen.queryByRole('alert')).toBeNull();
	});
});
