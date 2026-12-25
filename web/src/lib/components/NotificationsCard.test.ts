import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, held, holdReads, noContent, problem, type Routes } from '#lib/testing/api.ts';
import NotificationsCard from './NotificationsCard.svelte';
import { settled } from '#lib/testing/time.ts';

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
			saves.answer(problem(503), 0);
			saves.answer(problem(503), 1);
			await settled();
			expect(shown()).toEqual(['false', 'true', 'true']);
		});

		it('keeps the one before it, also when its answer comes last', async () => {
			const saves = await flipTwo();
			saves.answer(problem(503), 1);
			saves.answer({ kinds: ['rule', 'waiting'], titles: true, offered }, 0);
			await settled();
			expect(shown()).toEqual(['true', 'true', 'true']);
		});
	});

	describe('a removed device', () => {
		const device = (id: string, name: string) => ({
			id,
			name,
			endpoint: `https://push.example.test/${id}`,
			created_at: '2026-12-01T09:00:00Z',
			last_success_at: null
		});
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
			await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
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
