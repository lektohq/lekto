import { render, screen, within, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { kindLabel } from '#lib/identifiers.ts';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi, held, inTurn, newer, problem, type Route } from '#lib/testing/api.ts';
import { stepStands } from '#lib/testing/back.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { left } from '#lib/testing/layers.ts';
import { fakeBack, goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import { settled } from '#lib/testing/time.ts';
import HolderEvaluationCard from './HolderEvaluationCard.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

afterEach(() => {
	goTo('/ui/system?tab=automation');
});

const tally = (changes: Record<string, number> = {}) => ({
	right: 0,
	learned_rejected: 0,
	refused_confirmed: 0,
	unclear: 0,
	unread: 0,
	...changes
});

describe('the holders against the decisions', () => {
	it('shows each kind in a fixed order, the wrong in red, and the recommendation last', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				// A kind this build does not know stands after the known ones, as it comes.
				'GET /api/v1/automation/holders': () =>
					newer({
						kinds: [
							{ kind: 'email_domain', ...tally({ right: 2, refused_confirmed: 1, unclear: 1 }) },
							{ kind: 'iban', ...tally({ right: 29 }) },
							{ kind: 'lei', ...tally({ unread: 1 }) },
							{ kind: 'customer_number', ...tally({ unread: 3 }) }
						],
						recommendation: tally({ right: 40, learned_rejected: 3, unclear: 25 })
					})
			})
		);
		render(HolderEvaluationCard);
		const table = await screen.findByRole('table');
		const rows = within(table).getAllByRole('row').slice(1);
		expect(rows.map((row) => row.querySelector('td')?.textContent?.trim())).toEqual([
			kindLabel('iban'),
			kindLabel('email_domain'),
			kindLabel('customer_number'),
			'lei',
			m.holders_recommendation()
		]);
		expect(rows[0].textContent).toContain(m.holders_of({ count: '29' }));
		// Of the right and both ways wrong, without the unclear.
		expect(rows[1].textContent).toContain(m.holders_of({ count: '3' }));
		const cells = within(rows[4]).getAllByRole('cell');
		expect(cells[1].textContent).toContain(m.holders_of({ count: '43' }));
		const red = (row: HTMLElement) =>
			within(row)
				.getAllByRole('cell')
				.map((cell) => cell.className.includes('text-lane-red-foreground'));
		expect(red(rows[4])).toEqual([false, false, true, false, false, false]);
		expect(red(rows[1])).toEqual([false, false, false, true, false, false]);
		expect(red(rows[0])).not.toContain(true);
		// Nothing told yet: no share, no ways wrong.
		expect(within(rows[2]).getAllByRole('cell')[1].textContent?.trim()).toBe('–');
	});

	it('opens the cases behind a number, each value showing its documents in the Beam', async () => {
		const DOC = '0199a6c4-0000-7000-8000-0000000000d1';
		const asked: Record<string, string>[] = [];
		const api = fakeApi({
			'GET /api/v1/automation/holders': () => ({
				kinds: [
					{ kind: 'iban', ...tally({ right: 41, learned_rejected: 2, refused_confirmed: 1 }) }
				],
				recommendation: tally({ right: 40 })
			}),
			'GET /api/v1/automation/holders/cases': (_, url) => {
				asked.push(Object.fromEntries(url.searchParams));
				return {
					cases: [
						{
							kind: 'iban',
							value: 'DE89370400440532013000',
							ref: 'r-1',
							contact_id: 'c-1',
							contact: 'Musterbank AG',
							confirmed: false,
							document_ids: [DOC, 'd-2']
						}
					]
				};
			}
		});
		vi.stubGlobal('fetch', api);
		goTo('/ui/system?tab=automation');
		render(HolderEvaluationCard);
		const table = await screen.findByRole('table');
		const [iban, recommendation] = within(table).getAllByRole('row').slice(1);
		// "Stimmt" and the noughts stay numbers; a number above nought opens its cases.
		expect(within(recommendation).queryAllByRole('button')).toEqual([]);
		const number = within(iban).getByRole('button', {
			name: m.holders_cases_open({
				count: '2',
				measure: kindLabel('iban'),
				outcome: m.holders_learned_rejected()
			})
		});
		const which = { measure: kindLabel('iban'), outcome: m.holders_refused_confirmed() };
		expect(
			within(iban).getByRole('button', { name: m.holders_cases_open_one(which) }).textContent
		).toContain('1');
		await userEvent.click(number);
		expect(testPage.state.holders).toEqual({ measure: 'iban', outcome: 'learned_rejected' });
		const dialog = await screen.findByRole('dialog');
		expect(dialog.textContent).toContain(m.holders_cases_learned_rejected());
		// The request is checked here, not in the fake.
		await waitFor(() => expect(asked).toEqual([{ measure: 'iban', outcome: 'learned_rejected' }]));
		const value = await within(dialog).findByRole('button', {
			name: m.holders_cases_view({ value: 'DE89 3704 0044 0532 0130 00' })
		});
		expect(dialog.textContent).toContain('Musterbank AG');
		expect(dialog.textContent).toContain(m.holders_cases_rejected());
		expect(dialog.textContent).toContain(m.master_documents({ count: '2' }));
		await userEvent.click(value);
		expect(testPage.state.beam).toMatchObject({
			ids: [DOC, 'd-2'],
			index: 0,
			source: { kind: 'fact', identifier: 'iban', ref: 'r-1' }
		});
		// The dialog stays under the Beam, in the same history entry.
		expect(testPage.state.holders).toEqual({ measure: 'iban', outcome: 'learned_rejected' });
	});
});

describe('the cases behind a number of the holders', () => {
	const found = (count: number) => ({
		cases: Array.from({ length: count }, (_, nth) => ({
			kind: 'iban',
			value: `DE89 ${nth}`,
			ref: `r-${nth}`,
			contact_id: 'c-1',
			contact: 'Musterbank AG',
			confirmed: false,
			document_ids: ['d-1']
		}))
	});

	/** The card with its one number, the cases behind it opened. */
	async function opened(cases: Route) {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/automation/holders': () => ({
					kinds: [{ kind: 'iban', ...tally({ learned_rejected: 1 }) }],
					recommendation: tally()
				}),
				'GET /api/v1/automation/holders/cases': cases
			})
		);
		goTo('/ui/system?tab=automation');
		render(HolderEvaluationCard);
		await userEvent.click(
			await screen.findByRole('button', {
				name: m.holders_cases_open_one({
					measure: kindLabel('iban'),
					outcome: m.holders_learned_rejected()
				})
			})
		);
		return within(await screen.findByRole('dialog'));
	}

	it('close with the step back itself, which leaves the entry they stand in', async () => {
		await opened(() => found(1));
		expect(await stepStands()).toBe(true);
	});

	it('says that they could not be read, and reads them on request', async () => {
		const dialog = await opened(
			inTurn(
				() => problem(500, { detail: 'boom' }),
				() => found(1)
			)
		);
		expect((await dialog.findByRole('alert')).textContent).toContain('boom');
		await userEvent.click(dialog.getByRole('button', { name: m.retry() }));
		expect(await dialog.findByText('Musterbank AG')).toBeTruthy();
		expect(dialog.queryByRole('alert')).toBeNull();
	});

	it('says of each what was decided and in how many documents it stands', async () => {
		const [one] = found(1).cases;
		const dialog = await opened(() => ({
			cases: [
				one,
				{ ...one, value: 'DE89 1', confirmed: true, document_ids: ['d-1', 'd-2'] },
				{ ...one, value: 'DE89 2', document_ids: [] }
			]
		}));
		const rows = (await dialog.findAllByRole('listitem')).map((row) => within(row));
		const said = rows.map((row) => row.getByText(/confirmed|rejected/i));
		expect(said.map((badge) => badge.textContent?.trim())).toEqual([
			m.holders_cases_rejected(),
			m.holders_cases_confirmed(),
			m.holders_cases_rejected()
		]);
		expect(rows[0].getByText(m.master_documents_one())).toBeTruthy();
		expect(rows[1].getByText(m.master_documents({ count: '2' }))).toBeTruthy();
		expect(rows[2].getByText(m.master_documents({ count: '0' }))).toBeTruthy();
		// The Beam shows documents: a value that stands in none does not open it.
		expect(rows.map((row) => isOff(row.getByRole('button')))).toEqual([false, false, true]);
	});

	it('say what they are: the rule or the recommendation against the decision', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/automation/holders': () => ({ kinds: [], recommendation: tally() }),
				'GET /api/v1/automation/holders/cases': () => found(1)
			})
		);
		for (const [measure, outcome, text] of [
			['iban', 'learned_rejected', m.holders_cases_learned_rejected()],
			['iban', 'refused_confirmed', m.holders_cases_refused_confirmed()],
			['iban', 'unclear', m.holders_cases_unclear()],
			['iban', 'unread', m.holders_cases_unread()],
			['recommendation', 'learned_rejected', m.holders_cases_recommended_learned_rejected()],
			['recommendation', 'refused_confirmed', m.holders_cases_recommended_refused_confirmed()],
			['recommendation', 'unclear', m.holders_cases_recommended_unclear()]
		] as const) {
			goTo('/ui/system?tab=automation', {}, { holders: { measure, outcome } });
			const { unmount } = render(HolderEvaluationCard);
			expect(await screen.findByRole('dialog', { description: text })).toBeTruthy();
			unmount();
		}
	});

	it('say in red where the measure was wrong, not where it was unclear', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/automation/holders': () => ({
					kinds: [{ kind: 'iban', ...tally({ learned_rejected: 1, unclear: 1 }) }],
					recommendation: tally()
				}),
				'GET /api/v1/automation/holders/cases': () => found(1)
			})
		);
		const red = async (outcome: string) => {
			goTo('/ui/system?tab=automation');
			const { unmount } = render(HolderEvaluationCard);
			const name = m.holders_cases_open_one({ measure: kindLabel('iban'), outcome });
			await userEvent.click(await screen.findByRole('button', { name }));
			const badge = await screen.findByText(m.holders_cases_rejected());
			const is = badge.className.includes('text-lane-red-foreground');
			unmount();
			return is;
		};
		expect(await red(m.holders_learned_rejected())).toBe(true);
		expect(await red(m.holders_unclear())).toBe(false);
	});

	it('close with their button, and show those of the next number, not a late answer', async () => {
		vi.spyOn(history, 'go').mockImplementation(fakeBack);
		const answers = held();
		const [one] = found(1).cases;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/automation/holders': () => ({
					kinds: [{ kind: 'iban', ...tally({ learned_rejected: 1, unclear: 1 }) }],
					recommendation: tally()
				}),
				'GET /api/v1/automation/holders/cases': answers.route
			})
		);
		goTo('/ui/system?tab=automation');
		render(HolderEvaluationCard);
		const open = async (outcome: string) => {
			const name = m.holders_cases_open_one({ measure: kindLabel('iban'), outcome });
			await userEvent.click(await screen.findByRole('button', { name }));
			return within(await screen.findByRole('dialog'));
		};
		const first = await open(m.holders_learned_rejected());
		await userEvent.click(first.getByRole('button', { name: m.close() }));
		await waitFor(() => expect(testPage.state.holders).toBeUndefined());
		await left('dialog');
		const second = await open(m.holders_unclear());
		await waitFor(() => expect(answers.asked).toBe(2));
		answers.answer({ cases: [{ ...one, contact: 'Stadtwerke' }] }, 1);
		expect(await second.findByText('Stadtwerke')).toBeTruthy();
		answers.answer({ cases: [one] }, 0);
		await settled();
		expect(second.getByText('Stadtwerke')).toBeTruthy();
		expect(second.queryByText('Musterbank AG')).toBeNull();
	});

	it('says so where there is none any more', async () => {
		const dialog = await opened(() => found(0));
		expect(await dialog.findByText(m.holders_cases_none())).toBeTruthy();
	});

	it.each([
		[99, false],
		[100, true]
	])('says of %i cases whether only the first are shown: %s', async (count, cut) => {
		const dialog = await opened(() => found(count));
		await dialog.findByText(m.holders_cases_beam());
		expect(dialog.queryByText(m.holders_cases_first({ count: '100' })) !== null).toBe(cut);
	});
});

describe('the holders that could not be counted', () => {
	it('are said to be so, and counted on request', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/automation/holders': inTurn(
					() => problem(500, { detail: 'boom' }),
					() => ({ kinds: [], recommendation: tally() })
				)
			})
		);
		render(HolderEvaluationCard);
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		expect(await screen.findByRole('table')).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});
});
