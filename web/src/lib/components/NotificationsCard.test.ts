import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { PROPOSAL_RIGHTS } from '#lib/proposals.ts';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, holdReads, noContent } from '#lib/testing/api.ts';
import { signIn } from '#lib/testing/session.ts';
import type { Right } from '#lib/token-rights.ts';
import NotificationsCard from './NotificationsCard.svelte';
import { settled } from '#lib/testing/time.ts';

afterEach(() => session.clear());

/** The words that name a switch, by the label its row gives it. */
const labelOf = (item: Element) =>
	document.getElementById(item.getAttribute('aria-labelledby') ?? '')?.textContent ?? '';

describe('NotificationsCard', () => {
	it('keeps the latest switch when an earlier answer comes last', async () => {
		const user = userEvent.setup();
		let first: (() => void) | null = null;
		const sent: unknown[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/push': () => ({ enabled: true, public_key: 'key' }),
				'GET /api/v1/push/devices': () => [],
				'GET /api/v1/push/preferences': () => ({ kinds: [], titles: true }),
				'PUT /api/v1/push/preferences': async (request) => {
					const body = (await request.json()) as { kinds: string[]; titles: boolean };
					sent.push(body);
					if (sent.length === 1) await new Promise<void>((resolve) => (first = resolve));
					return body;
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
		first!();
		await settled();
		expect(disabled.getAttribute('aria-checked')).toBe('true');
		expect(waiting.getAttribute('aria-checked')).toBe('true');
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
		const start = (devices: () => unknown) => {
			const served = fakeApi({
				'GET /api/v1/push': () => ({ enabled: true, public_key: 'key' }),
				'GET /api/v1/push/devices': devices,
				'GET /api/v1/push/preferences': () => ({ kinds: [], titles: true }),
				'DELETE /api/v1/push/devices/d1': () => noContent(),
				'DELETE /api/v1/push/devices/d2': () => noContent()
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
			const reads: ((found: unknown) => void)[] = [];
			start(() => new Promise((resolve) => reads.push(resolve)));
			const user = userEvent.setup();
			await waitFor(() => expect(reads).toHaveLength(1));
			reads[0](both);
			await remove(user, 'Tablet');
			await remove(user, 'Laptop');
			await waitFor(() => expect(reads).toHaveLength(3));
			reads[2]([]);
			reads[1]([both[1]]); // read before the second was removed
			await settled();
			expect(screen.queryByText('Laptop')).toBeNull();
		});
	});

	describe('offers the kinds by the rights of the user', () => {
		const EVERYONE = [
			m.notifications_kind_waiting(),
			m.notifications_kind_rule(),
			m.notifications_kind_webhook_disabled()
		];
		const serve = () =>
			vi.stubGlobal(
				'fetch',
				fakeApi({
					'GET /api/v1/push': () => ({ enabled: true, public_key: 'key' }),
					'GET /api/v1/push/devices': () => [],
					'GET /api/v1/push/preferences': () => ({ kinds: [], titles: true })
				})
			);
		/** The kinds the card has a switch for, with `roles` held. */
		async function kindsWith(roles: Right[]): Promise<string[]> {
			signIn('user', { roles });
			serve();
			const view = render(NotificationsCard);
			await screen.findByRole('switch', { name: m.notifications_kind_waiting() });
			const names = screen.getAllByRole('switch').map((item) => labelOf(item));
			view.unmount();
			return names;
		}
		const kindNames = (...labels: (() => string)[]) => [...EVERYONE, ...labels.map((l) => l())];

		it.each([
			['no role', [], kindNames()],
			['the neighbour: fields', ['manage:fields_create'], kindNames()],
			[
				'the intake',
				['manage:intake'],
				kindNames(m.notifications_kind_mailbox_failed, m.notifications_kind_folder_failed)
			],
			['the system', ['manage:system'], kindNames(m.notifications_kind_job_failed)]
		] as [string, Right[], string[]][])('with %s', async (_, roles, expected) => {
			const names = await kindsWith(roles);
			expect(names.filter((name) => name !== m.notifications_titles())).toEqual(expected);
		});

		it.each(Object.entries(PROPOSAL_RIGHTS))(
			'offers the proposals to who may create the %s',
			async (_, right) => {
				const names = await kindsWith([right]);
				expect(names).toContain(m.notifications_kind_proposals());
				// Nothing else of the roles: the intake and the jobs stay out.
				expect(names).not.toContain(m.notifications_kind_mailbox_failed());
				expect(names).not.toContain(m.notifications_kind_job_failed());
			}
		);

		it('offers no proposals to who may create fields only, and all kinds to an admin', async () => {
			expect(await kindsWith(['manage:fields_create'])).not.toContain(
				m.notifications_kind_proposals()
			);
			signIn('admin');
			serve();
			render(NotificationsCard);
			await screen.findByRole('switch', { name: m.notifications_kind_proposals() });
			for (const label of [
				m.notifications_kind_mailbox_failed,
				m.notifications_kind_folder_failed,
				m.notifications_kind_job_failed
			]) {
				expect(screen.getByRole('switch', { name: label() })).toBeTruthy();
			}
		});
	});
});
