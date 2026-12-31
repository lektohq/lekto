import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { ownDevice } from '#lib/push-subscription.ts';
import {
	calls,
	fakeApi,
	held,
	holdReads,
	noContent,
	problem,
	sentTo,
	type Routes
} from '#lib/testing/api.ts';
import { pushBrowser } from '#lib/testing/browser.ts';
import { fakeCaches } from '#lib/testing/caches.ts';
import { signIn } from '#lib/testing/session.ts';
import { pushDeviceOf } from '#lib/testing/users.ts';
import NotificationsCard from './NotificationsCard.svelte';
import { settled } from '#lib/testing/time.ts';
import { left } from '#lib/testing/layers.ts';

afterEach(() => session.clear());

/** The words that name a switch, by the label its row gives it. */
const labelOf = (item: Element) =>
	document.getElementById(item.getAttribute('aria-labelledby') ?? '')?.textContent ?? '';

describe('NotificationsCard', () => {
	it('keeps the latest switch when an earlier answer comes last', async () => {
		const user = userEvent.setup();
		const first = held();
		const sent: unknown[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/push': () => ({ enabled: true, public_key: 'key' }),
				'GET /api/v1/push/devices': () => [],
				'GET /api/v1/push/preferences': () => ({
					kinds: [],
					titles: true,
					offered: ['waiting', 'rule', 'webhook_disabled']
				}),
				'PUT /api/v1/push/preferences': async (request) => {
					const body = (await request.json()) as { kinds: string[]; titles: boolean };
					sent.push(body);
					if (sent.length === 1) await first.route();
					return { ...(body as object), offered: ['waiting', 'rule', 'webhook_disabled'] };
				}
			})
		);
		render(NotificationsCard);
		const waiting = await screen.findByRole('switch', { name: m.notifications_kind_waiting() });
		const disabled = screen.getByRole('switch', {
			name: m.notifications_kind_webhook_disabled()
		});
		await user.click(waiting);
		await waitFor(() => expect(sent).toHaveLength(1));
		await user.click(disabled);
		await waitFor(() => expect(sent).toHaveLength(2));
		first.answer();
		await settled();
		expect(disabled.getAttribute('aria-checked')).toBe('true');
		expect(waiting.getAttribute('aria-checked')).toBe('true');
	});

	describe('a switch that fails', () => {
		const offered = ['waiting', 'rule', 'webhook_disabled'];
		/** The card with two switches flipped one after the other, whose answers `saves` holds. */
		async function flipTwo() {
			const saves = held();
			vi.stubGlobal(
				'fetch',
				fakeApi({
					'GET /api/v1/push': () => ({ enabled: true, public_key: 'key' }),
					'GET /api/v1/push/devices': () => [],
					'GET /api/v1/push/preferences': () => ({ kinds: ['rule'], titles: true, offered }),
					'PUT /api/v1/push/preferences': saves.route
				})
			);
			const user = userEvent.setup();
			render(NotificationsCard);
			await user.click(await screen.findByRole('switch', { name: m.notifications_kind_waiting() }));
			await user.click(screen.getByRole('switch', { name: m.notifications_titles() }));
			await waitFor(() => expect(saves.asked).toBe(2));
			return saves;
		}
		/** What the switches show: of what waits, of rules, of the titles. */
		const shown = () =>
			[m.notifications_kind_waiting(), m.notifications_kind_rule(), m.notifications_titles()].map(
				(name) => screen.getByRole('switch', { name }).getAttribute('aria-checked')
			);

		it('shows what the server has when the one before it failed too', async () => {
			const saves = await flipTwo();
			expect(shown()).toEqual(['true', 'true', 'false']);
			saves.answer(problem(500), 0);
			saves.answer(problem(500), 1);
			await settled();
			expect(shown()).toEqual(['false', 'true', 'true']);
		});

		it('keeps the one before it, also when its answer comes last', async () => {
			const saves = await flipTwo();
			saves.answer(problem(500), 1);
			saves.answer({ kinds: ['rule', 'waiting'], titles: true, offered }, 0);
			await settled();
			expect(shown()).toEqual(['true', 'true', 'true']);
		});
	});

	describe('this device', () => {
		const PUSH = 'https://push.example/own';
		const phone = pushDeviceOf('d2', 'https://push.example/phone', { name: 'Handy' });
		/** The card of a signed-in person whose devices the API keeps, the phone among them. */
		function show(endpoint: string | null, more: Routes = {}) {
			fakeCaches();
			signIn('user', { id: 'u1' });
			const browser = pushBrowser(endpoint, { next: PUSH });
			const own = pushDeviceOf('d1', PUSH, { name: 'Laptop' });
			let kept = endpoint === null ? [phone] : [own, phone];
			const remove = (id: string) => () => {
				kept = kept.filter((device) => device.id !== id);
				return noContent();
			};
			const served = fakeApi({
				'GET /api/v1/push': () => ({ enabled: true, public_key: 'BAUG' }),
				'GET /api/v1/push/devices': () => kept,
				'GET /api/v1/push/preferences': () => ({ kinds: [], titles: true, offered: ['waiting'] }),
				'POST /api/v1/push/devices': () => {
					kept = [own, phone];
					return own;
				},
				'DELETE /api/v1/push/devices/d1': remove('d1'),
				'DELETE /api/v1/push/devices/d2': remove('d2'),
				...more
			});
			vi.stubGlobal('fetch', served);
			render(NotificationsCard);
			return { ...browser, api: served, user: userEvent.setup() };
		}
		const switchOff = () => screen.findByRole('button', { name: m.notifications_switch_off() });
		const confirm = async (user: ReturnType<typeof userEvent.setup>) =>
			user.click(
				within(await screen.findByRole('alertdialog')).getByRole('button', {
					name: m.notifications_remove()
				})
			);

		it('is entered as it is switched on, and notes for whom', async () => {
			const { api, user } = show(null);
			await user.click(await screen.findByRole('button', { name: m.notifications_switch_on() }));
			await switchOff();
			expect(calls(api)).toContain('POST /api/v1/push/devices');
			expect(await ownDevice()).toMatchObject({ user: 'u1', endpoint: PUSH });
			// In the language it shows, which the server writes to it in.
			expect(await sentTo(api, 'POST /api/v1/push/devices')).toMatchObject({ locale: 'en' });
		});

		it('says of a test whether the push service took it', async () => {
			let outcome = 'delivered';
			const { user } = show(PUSH, { 'POST /api/v1/push/devices/d1/test': () => ({ outcome }) });
			const [taken, refused] = [vi.spyOn(toast, 'success'), vi.spyOn(toast, 'error')];
			const test = await screen.findByRole('button', { name: m.notifications_test() });
			await user.click(test);
			await waitFor(() =>
				expect(taken).toHaveBeenCalledExactlyOnceWith(m.notifications_test_sent())
			);
			expect(refused).not.toHaveBeenCalled();
			outcome = 'failed';
			await user.click(test);
			await waitFor(() =>
				expect(refused).toHaveBeenCalledExactlyOnceWith(m.notifications_test_failed())
			);
			expect(taken).toHaveBeenCalledOnce();
		});

		it('is switched off once the push service no longer knows it', async () => {
			let devices = [pushDeviceOf('d1', PUSH, { name: 'Laptop' }), phone];
			const { user } = show(PUSH, {
				'GET /api/v1/push/devices': () => devices,
				'POST /api/v1/push/devices/d1/test': () => {
					devices = [phone];
					return { outcome: 'gone' };
				}
			});
			const refused = vi.spyOn(toast, 'error');
			await user.click(await screen.findByRole('button', { name: m.notifications_test() }));
			await screen.findByRole('button', { name: m.notifications_switch_on() });
			expect(refused).toHaveBeenCalledExactlyOnceWith(m.notifications_test_gone());
		});

		it('says how to allow notifications to who refuses them', async () => {
			const { api, user } = show(null);
			vi.stubGlobal('Notification', {
				permission: 'default',
				requestPermission: async () => 'denied'
			});
			await user.click(await screen.findByRole('button', { name: m.notifications_switch_on() }));
			expect(await screen.findByText(m.notifications_blocked())).toBeTruthy();
			expect(calls(api)).not.toContain('POST /api/v1/push/devices');
		});

		it('offers none where the server sends none, and says so', async () => {
			show(null, { 'GET /api/v1/push': () => ({ enabled: false, public_key: null }) });
			expect(await screen.findByText(m.notifications_off_server())).toBeTruthy();
			expect(screen.queryByRole('button', { name: m.notifications_switch_on() })).toBeNull();
		});

		it('gives its subscription up as it is switched off', async () => {
			const { subscription, user } = show(PUSH);
			await user.click(await switchOff());
			await confirm(user);
			await screen.findByRole('button', { name: m.notifications_switch_on() });
			expect(subscription!.unsubscribe).toHaveBeenCalledOnce();
		});

		it('stays switched on as another one is removed', async () => {
			const { subscription, user } = show(PUSH);
			await switchOff();
			await user.click(
				screen.getByRole('button', { name: m.notifications_remove_named({ name: phone.name }) })
			);
			await confirm(user);
			await waitFor(() => expect(screen.queryByText(phone.name)).toBeNull());
			await settled();
			expect(subscription!.unsubscribe).not.toHaveBeenCalled();
			expect(await switchOff()).toBeTruthy();
		});
	});

	describe('a removed device', () => {
		const device = (id: string, name: string) =>
			pushDeviceOf(id, `https://push.example.test/${id}`, { name });
		const both = [device('d1', 'Tablet'), device('d2', 'Laptop')];
		const start = (devices: () => unknown, more: Routes = {}) => {
			const served = fakeApi({
				'GET /api/v1/push': () => ({ enabled: true, public_key: 'key' }),
				'GET /api/v1/push/devices': devices,
				'GET /api/v1/push/preferences': () => ({
					kinds: [],
					titles: true,
					offered: ['waiting', 'rule', 'webhook_disabled']
				}),
				'DELETE /api/v1/push/devices/d1': () => noContent(),
				'DELETE /api/v1/push/devices/d2': () => noContent(),
				...more
			});
			vi.stubGlobal('fetch', served);
			render(NotificationsCard);
			return served;
		};
		async function remove(user: ReturnType<typeof userEvent.setup>, name: string) {
			await user.click(
				await screen.findByRole('button', { name: m.notifications_remove_named({ name }) })
			);
			const ask = await screen.findByRole('alertdialog');
			await user.click(within(ask).getByRole('button', { name: m.notifications_remove() }));
			await left('alertdialog');
		}

		it('is gone at once, before the list is read again', async () => {
			const api = start(() => both);
			await screen.findByText('Tablet');
			holdReads(api);
			await remove(userEvent.setup(), 'Tablet');
			expect(screen.queryByText('Tablet')).toBeNull();
			expect(screen.getByText('Laptop')).toBeTruthy();
			const title = screen.getByRole('heading', { name: m.notifications_devices() });
			await waitFor(() => expect(document.activeElement).toBe(title));
		});

		it('stays gone when the answer of an earlier read comes last', async () => {
			const reads = held();
			start(reads.route);
			const user = userEvent.setup();
			await waitFor(() => expect(reads.asked).toBe(1));
			reads.answer(both);
			await remove(user, 'Tablet');
			await remove(user, 'Laptop');
			await waitFor(() => expect(reads.asked).toBe(3));
			reads.answer([], 2);
			reads.answer([both[1]], 1); // read before the second was removed
			await settled();
			expect(screen.queryByText('Laptop')).toBeNull();
		});

		it.each(['before', 'while'])(
			'leaves a switch flipped %s the card reads all of it again',
			async (when) => {
				const [reads, saves] = [held(), held()];
				const old = { kinds: [], titles: true, offered: ['waiting'] };
				const api = start(() => both, {
					'GET /api/v1/push/preferences': reads.route,
					'PUT /api/v1/push/preferences': saves.route
				});
				await waitFor(() => expect(reads.asked).toBe(1));
				reads.answer(old);
				const user = userEvent.setup();
				const waiting = await screen.findByRole('switch', { name: m.notifications_kind_waiting() });
				if (when === 'before') await user.click(waiting);
				await remove(user, 'Tablet');
				await waitFor(() => expect(reads.asked).toBe(2));
				if (when === 'while') await user.click(waiting);
				await waitFor(() => expect(saves.asked).toBe(1));
				saves.answer({ ...old, kinds: ['waiting'] });
				const open = () => api.mock.settledResults.filter(({ type }) => type === 'incomplete');
				await waitFor(() => expect(open()).toHaveLength(1));
				reads.answer(old, 1); // read before the switch was saved
				await settled();
				expect(waiting.getAttribute('aria-checked')).toBe('true');
			}
		);
	});

	it('switches off only the kind whose switch was turned', async () => {
		const offered = ['waiting', 'rule'];
		const sent: unknown[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/push': () => ({ enabled: true, public_key: 'key' }),
				'GET /api/v1/push/devices': () => [],
				'GET /api/v1/push/preferences': () => ({ kinds: offered, titles: true, offered }),
				'PUT /api/v1/push/preferences': async (request) => {
					const body = (await request.json()) as object;
					sent.push(body);
					return { ...body, offered };
				}
			})
		);
		render(NotificationsCard);
		await userEvent.click(
			await screen.findByRole('switch', { name: m.notifications_kind_waiting() })
		);
		await waitFor(() => expect(sent).toEqual([{ kinds: ['rule'], titles: true }]));
	});

	it('has a switch for the kinds the API offers the person', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/push': () => ({ enabled: true, public_key: 'key' }),
				'GET /api/v1/push/devices': () => [],
				'GET /api/v1/push/preferences': () => ({
					kinds: ['job_failed', 'waiting'],
					titles: true,
					offered: ['proposals', 'waiting', 'webhook_disabled']
				})
			})
		);
		render(NotificationsCard);
		await screen.findByRole('switch', { name: m.notifications_kind_waiting() });
		const switches = screen.getAllByRole('switch');
		expect(switches.map((item) => [labelOf(item), item.getAttribute('aria-checked')])).toEqual([
			[m.notifications_kind_waiting(), 'true'],
			[m.notifications_kind_webhook_disabled(), 'false'],
			[m.notifications_kind_proposals(), 'false'],
			[m.notifications_titles(), 'true']
		]);
	});
});
