import { cleanup, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { usageLabel } from '#lib/components/UsageCount.svelte';
import { refValue } from '#lib/fact-refs.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import type { OpenIdentifier } from '#lib/open-identifiers.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { forgetPipeline } from '#lib/pipeline.ts';
import { reasonText } from '#lib/reasons.ts';
import { session } from '#lib/session.svelte.ts';
import { fakeBack, goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import IdentifiersPanel from './IdentifiersPanel.svelte';
import { type Routes, calls, fakeApi, holdReads, problem, held } from '#lib/testing/api.ts';
import { contactOf } from '#lib/testing/master-data.ts';
import { pipelineOf } from '#lib/testing/pipeline.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { choose } from '#lib/testing/select.ts';
import { elapseUntil, settled } from '#lib/testing/time.ts';
import { left } from '#lib/testing/layers.ts';
import { leave } from '#lib/testing/leaving.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const UTILITY = { id: '0199a6c4-0000-7000-8000-0000000000c1', name: 'Stadtwerke Musterstadt' };
const LOGO = `/api/v1/contacts/${UTILITY.id}/logo`;
const BANK = { id: '0199a6c4-0000-7000-8000-0000000000c2', name: 'Bank' };

const CUSTOMER: OpenIdentifier = {
	kind: 'customer_number',
	value: '12345678',
	ref: 'MjAwNDc3MTg',
	written: '1234 5678',
	source: 'learned',
	contacts: [UTILITY],
	person: null,
	documents: 4,
	last: '2026-10-12',
	recommendation: {
		action: 'confirm',
		reason: reasonOf('recommend_confirm', { count: 4, name: 'Stadtwerke Musterstadt' })
	}
};
const DOMAIN: OpenIdentifier = {
	kind: 'email_domain',
	value: 'stadtwerke-nord.example',
	ref: 'c3RhZHQ',
	written: 'stadtwerke-nord.example',
	source: 'suggested',
	contacts: [UTILITY],
	person: null,
	documents: 3,
	last: '2026-10-30',
	recommendation: null
};

const SUGGESTION: OpenIdentifier = {
	kind: 'iban',
	value: 'DE89370400440532013000',
	ref: 'REU4OQ',
	written: 'DE89 3704 0044 0532 0130 00',
	source: 'suggested',
	contacts: [],
	person: { id: '0199a6c4-0000-7000-8000-0000000000a1', name: 'John Doe' },
	documents: 6,
	last: '2026-10-31',
	recommendation: null
};

let fetchMock: ReturnType<typeof fakeApi>;
let decisions: unknown[] = [];
let confirmedRecommended = 0;

/** A page of the open identifiers: of the source and advice the address asks for. */
function openPage(_request: Request, url: URL) {
	const source = url.searchParams.get('source');
	const advised = url.searchParams.get('recommended') === 'true';
	const items =
		source === 'suggested'
			? [SUGGESTION]
			: [DOMAIN, CUSTOMER].filter(
					(item) => (!source || item.source === source) && (!advised || item.recommendation)
				);
	return {
		items,
		total: items.length,
		counts: { learned: 1, suggested: 2 },
		kinds: { customer_number: 1, iban: 1 },
		recommended: 1,
		to_confirm: confirmedRecommended > 0 ? 0 : 1
	};
}

/** The API of the panel: the open identifiers with their places, the contacts, deciding;
 * `more` before these. */
function serve(more: Routes = {}) {
	const detail = (item: OpenIdentifier) => [
		`GET /api/v1/identifiers/open/${item.kind}/${item.ref}`,
		() => ({ identifier: item, places: [] })
	];
	fetchMock = fakeApi({
		'GET /api/v1/identifiers/open': openPage,
		'POST /api/v1/identifiers/open/search': openPage,
		'GET /api/v1/contacts': () => [
			contactOf({
				...UTILITY,
				logo: { url: LOGO, source: 'uploaded', domain: null, stored_at: '2026-10-01T00:00:00Z' }
			}),
			contactOf(BANK)
		],
		...Object.fromEntries([DOMAIN, SUGGESTION].map(detail)),
		[`GET /api/v1/identifiers/open/${CUSTOMER.kind}/${CUSTOMER.ref}`]: () => ({
			identifier: CUSTOMER,
			places: [
				{
					document_id: '0199a6c4-0000-7000-8000-0000000000d1',
					title: 'Rechnung Oktober',
					date: '2026-10-12',
					excerpt: { before: 'Kundennummer ', match: '1234 5678', after: ' bitte angeben' },
					occurrences: []
				}
			]
		}),
		'POST /api/v1/identifiers/open/recommended': () => {
			confirmedRecommended += 1;
			return [{ kind: CUSTOMER.kind, value: CUSTOMER.value, done: true, reason: null }];
		},
		'POST /api/v1/identifiers/open/decisions': async (request) => {
			const body = (await request.json()) as { decisions: { kind: string; value: string }[] };
			decisions.push(...body.decisions);
			return body.decisions.map((item) => ({
				kind: item.kind,
				value: item.value,
				done: true,
				reason: null
			}));
		},
		...more
	});
	vi.stubGlobal('fetch', fetchMock);
}

beforeEach(() => {
	forgetPipeline();
	goTo('/ui/admin/master-data?tab=identifiers');
	vi.spyOn(history, 'go').mockImplementation(fakeBack);
	signIn('admin', { id: 'admin', username: 'admin' });
	decisions = [];
	confirmedRecommended = 0;
	serve();
});

afterEach(() => {
	phone.override(null);
	session.clear();
});

/** The rows of the table (wider than a phone), its head left out. */
async function rows() {
	const table = await screen.findByRole('table', { name: m.master_identifiers() });
	return within(table).getAllByRole('row').slice(1);
}

/** The panel with the dialog of the open customer number 12345678. */
async function openCustomerNumber() {
	const user = userEvent.setup();
	render(IdentifiersPanel);
	await rows();
	await user.click(screen.getByRole('button', { name: m.open_open({ value: '12345678' }) }));
	return { user, dialog: await screen.findByRole('dialog') };
}

describe('IdentifiersPanel', () => {
	it('lists the open identifiers with where they are open, the contact with its logo', async () => {
		render(IdentifiersPanel);
		const found = await rows();
		expect(found).toHaveLength(2);
		expect(found[0].textContent).toContain('stadtwerke-nord.example');
		expect(found[0].textContent).toContain(UTILITY.name);
		expect(found[0].textContent).toContain(m.open_suggested());
		expect(found[1].textContent).toContain(UTILITY.name);
		expect(found[1].textContent).toContain(m.open_learned());
		const documents = within(found[1]).getByRole('link', {
			name: usageLabel(4)
		});
		// The value by its reference, never as written.
		expect(documents.getAttribute('href')).toContain('fact=customer_number%3AMjAwNDc3MTg');
		// The filter it opens names the value without asking.
		expect(refValue('customer_number', CUSTOMER.ref)).toBe(CUSTOMER.value);
		// The logo comes from the contacts, which the list does not carry.
		await waitFor(() => expect(found[1].querySelector('img')?.getAttribute('src')).toBe(LOGO));
		expect(found[0].querySelector('img')?.getAttribute('src')).toBe(LOGO);
		// What the sources mean stands behind the info button beside them, not above the list.
		expect(
			screen.getByRole('button', { name: m.hint_about({ name: m.open_source() }) })
		).toBeTruthy();
		expect(screen.queryByText(m.open_hint())).toBeNull();
	});

	it('opens one from its whole row on a phone, and chooses it while some are chosen', async () => {
		phone.override(true);
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await screen.findByRole('list', { name: m.master_identifiers() });
		const customer = () => screen.getByRole('button', { name: /^12345678/ });
		// As a row of the master data: the value with its source, kind and contact below, the
		// documents a bare number.
		const [value, below] = customer().querySelectorAll(':scope > span > span');
		expect(value.textContent).toContain('12345678');
		expect(value.textContent).toContain(m.open_learned());
		expect(below.textContent?.replace(/\s+/g, ' ').trim()).toBe(
			`${m.identifier_kind_customer_number()} · ${UTILITY.name}`
		);
		expect(customer().textContent).toContain(usageLabel(4));
		await user.click(
			screen.getByRole('checkbox', { name: m.open_select({ value: DOMAIN.written }) })
		);
		screen.getByRole('region', { name: m.selection_selected({ count: '1' }) });
		// Chosen: the rows choose, the dialog waits.
		await user.click(screen.getByRole('button', { name: m.open_select({ value: '12345678' }) }));
		screen.getByRole('region', { name: m.selection_selected({ count: '2' }) });
		expect(screen.queryByRole('dialog')).toBeNull();
		await user.click(screen.getByRole('button', { name: m.open_selection_clear() }));
		await user.click(customer());
		expect(await screen.findByRole('dialog')).toBeTruthy();
	});

	it('says what the documents recommend, why, and shows the recommended alone', async () => {
		const user = userEvent.setup();
		render(IdentifiersPanel);
		const [domain, customer] = await rows();
		expect(customer.textContent).toContain(m.open_advise_confirm());
		// The reason, for a screen reader beside the badge and on hover; the badge's trigger
		// takes the focus.
		expect(customer.textContent).toContain('Stadtwerke Musterstadt');
		expect(
			within(customer).getByRole('button', { name: new RegExp(m.open_advise_confirm()) }).tagName
		).toBe('BUTTON');
		expect(within(domain).getByText(m.open_advise_none())).toBeTruthy();
		await user.click(screen.getByRole('button', { name: new RegExp(`^${m.open_recommended()}`) }));
		await waitFor(() => {
			const last = fetchMock.mock.calls.at(-1)?.[0];
			expect(new URL(last!.url).searchParams.get('recommended')).toBe('true');
		});
		await waitFor(async () => expect(await rows()).toHaveLength(1));
	});

	it('confirms every recommended one at once, after asking with their number', async () => {
		const user = userEvent.setup();
		render(IdentifiersPanel);
		const button = await screen.findByRole('button', {
			name: m.open_confirm_recommended({ count: '1' })
		});
		await user.click(button);
		const dialog = await screen.findByRole('alertdialog', {
			name: m.open_confirm_recommended_title_one()
		});
		await user.click(
			within(dialog).getByRole('button', { name: m.open_confirm_recommended_do({ count: '1' }) })
		);
		await waitFor(() => expect(confirmedRecommended).toBe(1));
		await waitFor(() =>
			expect(
				screen.queryByRole('button', { name: m.open_confirm_recommended({ count: '1' }) })
			).toBeNull()
		);
		expect(decisions).toEqual([]); // none one by one
	});

	it('closes the question once every recommended one is confirmed, before the list loads', async () => {
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await user.click(
			await screen.findByRole('button', { name: m.open_confirm_recommended({ count: '1' }) })
		);
		const ask = await screen.findByRole('alertdialog');
		holdReads(fetchMock);
		await user.click(
			within(ask).getByRole('button', { name: m.open_confirm_recommended_do({ count: '1' }) })
		);
		await left('alertdialog');
		expect(confirmedRecommended).toBe(1);
	});

	it('loads the list once, and again for other words', async () => {
		// The clock is faked so the wait after the last key passes at once.
		vi.useFakeTimers({ shouldAdvanceTime: true });
		const { rerender } = render(IdentifiersPanel);
		await rows();
		await vi.advanceTimersByTimeAsync(600);
		const lists = () =>
			fetchMock.mock.calls.filter(([request]) =>
				new URL(request.url).pathname.startsWith('/api/v1/identifiers/open')
			);
		expect(lists()).toHaveLength(1);
		await rerender({ query: 'nord' });
		await vi.advanceTimersByTimeAsync(250);
		await elapseUntil(() => expect(lists()).toHaveLength(2));
		// The words go in the body, never in the address.
		const [request] = lists()[1];
		expect(new URL(request.url).pathname).toBe('/api/v1/identifiers/open/search');
		expect(new URL(request.url).searchParams.has('q')).toBe(false);
		expect(await request.clone().json()).toEqual({ q: 'nord' });
	});

	it('takes over the chosen ones', async () => {
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await rows();
		await user.click(screen.getByRole('checkbox', { name: m.open_select_all() }));
		const bar = screen.getByRole('region', { name: m.selection_selected({ count: '2' }) });
		await user.click(within(bar).getByRole('button', { name: m.open_confirm() }));
		await waitFor(() =>
			expect(decisions).toEqual([
				{ kind: 'email_domain', value: 'stadtwerke-nord.example', action: 'confirm' },
				{ kind: 'customer_number', value: '12345678', action: 'confirm' }
			])
		);
		expect(screen.queryByRole('region', { name: /ausgewählt|selected/ })).toBeNull();
	});

	it('rejects all the chosen ones', async () => {
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await rows();
		await user.click(screen.getByRole('checkbox', { name: m.open_select({ value: '12345678' }) }));
		await user.click(screen.getByRole('button', { name: m.open_reject() }));
		await waitFor(() =>
			expect(decisions).toEqual([{ kind: 'customer_number', value: '12345678', action: 'reject' }])
		);
	});

	it('says of decisions what was done, and of the others why not', async () => {
		const reason = reasonOf('text', { text: 'Not open' });
		const outcome = (item: { kind: string; value: string }, done: boolean) => ({
			kind: item.kind,
			value: item.value,
			done,
			reason: done ? null : reason
		});
		let answer: () => unknown = () => [outcome(DOMAIN, true), outcome(CUSTOMER, false)];
		serve({ 'POST /api/v1/identifiers/open/decisions': () => answer() });
		const [done, failed] = [vi.spyOn(toast, 'success'), vi.spyOn(toast, 'error')];
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await rows();
		const confirm = async () => {
			await user.click(screen.getByRole('checkbox', { name: m.open_select_all() }));
			await user.click(screen.getByRole('button', { name: m.open_confirm() }));
		};
		await confirm();
		await waitFor(() => expect(done).toHaveBeenCalledWith(m.open_confirmed({ count: '1' })));
		const why = m.open_failed({ count: '1', reason: reasonText(reason) });
		expect(failed).toHaveBeenCalledExactlyOnceWith(why);
		answer = () => problem(500, { detail: 'boom' });
		await waitFor(() => expect(chosenBar('2')).toBeNull());
		await confirm();
		await waitFor(() => expect(failed).toHaveBeenLastCalledWith('boom'));
		expect(done).toHaveBeenCalledOnce();
	});

	/** The selection bar while `count` are chosen, or null. */
	const chosenBar = (count: string) =>
		screen.queryByRole('region', { name: m.selection_selected({ count }) });

	it('decides only what the list still shows once it is narrowed otherwise', async () => {
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await rows();
		await user.click(screen.getByRole('checkbox', { name: m.open_select({ value: '12345678' }) }));
		await user.click(screen.getByRole('button', { name: new RegExp(`^${m.open_suggestions()}`) }));
		await user.click(
			await screen.findByRole('checkbox', { name: m.open_select({ value: SUGGESTION.written }) })
		);
		await user.click(screen.getByRole('button', { name: m.open_reject() }));
		await waitFor(() =>
			expect(decisions).toEqual([{ kind: 'iban', value: SUGGESTION.value, action: 'reject' }])
		);
	});

	it('lets go of the chosen ones for another source, another kind or other words', async () => {
		const user = userEvent.setup();
		const { rerender } = render(IdentifiersPanel, { query: 'nord' });
		const chooseOne = async () => {
			await rows();
			await user.click(
				screen.getByRole('checkbox', { name: m.open_select({ value: '12345678' }) })
			);
			expect(chosenBar('1')).toBeTruthy();
		};
		await chooseOne();
		await user.click(screen.getByRole('button', { name: new RegExp(`^${m.open_learned()}`) }));
		expect(chosenBar('1')).toBeNull();
		await chooseOne();
		await choose(user, screen.getByLabelText(m.open_kind()), 'customer_number');
		expect(chosenBar('1')).toBeNull();
		await chooseOne();
		await rerender({ query: 'nord ' }); // the same words
		expect(chosenBar('1')).toBeTruthy();
		await rerender({ query: 'nord 5678' });
		expect(chosenBar('1')).toBeNull();
	});

	it('keeps the chosen ones of a page while another is shown', async () => {
		serve({
			'GET /api/v1/identifiers/open': (request, url) => ({
				...openPage(request, url),
				items: url.searchParams.get('offset') === '0' ? [CUSTOMER] : [DOMAIN],
				total: 51
			})
		});
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await rows();
		await user.click(screen.getByRole('checkbox', { name: m.open_select({ value: '12345678' }) }));
		await user.click(screen.getByRole('button', { name: m.pagination_page({ page: '2' }) }));
		await user.click(
			await screen.findByRole('checkbox', { name: m.open_select({ value: DOMAIN.value }) })
		);
		expect(chosenBar('2')).toBeTruthy();
	});

	it('opens one with where it stands and takes it over', async () => {
		const { user, dialog } = await openCustomerNumber();
		expect(await within(dialog).findByText('1234 5678')).toBeTruthy();
		expect(dialog.textContent).toContain('Rechnung Oktober');
		await user.click(within(dialog).getByRole('button', { name: m.open_confirm() }));
		await waitFor(() =>
			expect(decisions).toEqual([
				{ kind: 'customer_number', value: '12345678', action: 'confirm', contact_id: null }
			])
		);
	});

	it('keeps the dialog in the history entry, and opens a place in the Beam', async () => {
		const { user, dialog } = await openCustomerNumber();
		// The address names nothing; the entry holds the identifier by its reference.
		expect(testPage.url.search).toBe('?tab=identifiers');
		expect(testPage.state.identifier).toEqual({ kind: 'customer_number', ref: CUSTOMER.ref });
		await user.click(
			await within(dialog).findByRole('button', {
				name: m.beam_open_named({ title: 'Rechnung Oktober' })
			})
		);
		expect(testPage.state.beam).toMatchObject({
			ids: ['0199a6c4-0000-7000-8000-0000000000d1'],
			index: 0,
			source: { kind: 'open', identifier: 'customer_number', ref: CUSTOMER.ref }
		});
		// Back: first the Beam, then the dialog.
		fakeBack();
		expect(testPage.state.beam).toBeUndefined();
		expect(testPage.state.identifier).toBeTruthy();
		fakeBack();
		await left('dialog');
	});

	it('leaves the dialog in its entry as a jump leaves the page, for the way back; Escape closes it', async () => {
		const { user } = await openCustomerNumber();
		expect(leave(new URL('http://lekto/ui/documents/d1'), { type: 'goto' })).toBe(false);
		expect(history.go).not.toHaveBeenCalled();
		expect(testPage.state.identifier).toEqual({ kind: 'customer_number', ref: CUSTOMER.ref });
		await user.keyboard('{Escape}');
		expect(history.go).toHaveBeenCalledExactlyOnceWith(-1);
		await left('dialog');
	});

	it('opens the dialog a reload brings back, and closes it when it is decided meanwhile', async () => {
		goTo(
			'/ui/admin/master-data?tab=identifiers',
			{},
			{
				identifier: { kind: 'customer_number', ref: CUSTOMER.ref },
				by: 'admin'
			}
		);
		render(IdentifiersPanel);
		const dialog = await screen.findByRole('dialog');
		expect(await within(dialog).findByText('Rechnung Oktober')).toBeTruthy();
		cleanup();
		serve({
			'GET /api/v1/identifiers/open/customer_number/gone': () =>
				problem(404, {
					detail: "'gone' is no longer open",
					code: 'identifier_not_open',
					params: { value: 'gone' }
				})
		});
		goTo(
			'/ui/admin/master-data?tab=identifiers',
			{},
			{
				identifier: { kind: 'customer_number', ref: 'gone' },
				by: 'admin'
			}
		);
		render(IdentifiersPanel);
		await waitFor(() => expect(testPage.state.identifier).toBeUndefined());
	});

	it('shows where the one it is open for stands, not an earlier one whose answer comes late', async () => {
		const late = held();
		serve({ [`GET /api/v1/identifiers/open/${DOMAIN.kind}/${DOMAIN.ref}`]: late.route });
		const opened = ({ kind, ref }: OpenIdentifier) =>
			goTo('/ui/admin/master-data?tab=identifiers', {}, { identifier: { kind, ref }, by: 'admin' });
		opened(DOMAIN);
		render(IdentifiersPanel);
		await waitFor(() => expect(late.asked).toBe(1));
		opened(CUSTOMER);
		const dialog = await screen.findByRole('dialog');
		expect(await within(dialog).findByText('Rechnung Oktober')).toBeTruthy();
		late.answer({ identifier: DOMAIN, places: [] });
		await settled();
		expect(within(dialog).getByText('Rechnung Oktober')).toBeTruthy();
	});

	it('says of one the list does not show that it did not load, and loads it on another try', async () => {
		let down = true;
		serve({
			[`GET /api/v1/identifiers/open/${SUGGESTION.kind}/${SUGGESTION.ref}`]: () =>
				down ? problem(500, { detail: 'boom' }) : { identifier: SUGGESTION, places: [] }
		});
		goTo(
			'/ui/admin/master-data?tab=identifiers',
			{},
			{ identifier: { kind: 'iban', ref: SUGGESTION.ref }, by: 'admin' }
		);
		const user = userEvent.setup();
		render(IdentifiersPanel);
		const dialog = await screen.findByRole('dialog', { name: m.identifier_kind_iban() });
		expect((await within(dialog).findByRole('alert')).textContent).toContain('boom');
		const reject = within(dialog).getByRole('button', { name: m.open_reject() });
		expect(reject).toHaveProperty('disabled', true);
		down = false;
		await user.click(within(dialog).getByRole('button', { name: m.retry() }));
		expect(await within(dialog).findByText(m.open_places_none())).toBeTruthy();
		expect(within(dialog).queryByRole('alert')).toBeNull();
		await user.click(reject);
		await waitFor(() =>
			expect(decisions).toEqual([
				{ kind: 'iban', value: SUGGESTION.value, action: 'reject', contact_id: null }
			])
		);
	});

	it.each([true, false])(
		'promises the logo of a domain as Lekto fetches them: %s',
		async (fetches) => {
			const pipeline = held();
			serve({ 'GET /api/v1/pipeline': pipeline.route });
			const user = userEvent.setup();
			render(IdentifiersPanel);
			await user.click(
				await screen.findByRole('button', { name: m.open_open({ value: DOMAIN.written }) })
			);
			const dialog = await screen.findByRole('dialog');
			// Until it is known, and where Lekto fetches none, the text says nothing of a logo.
			await within(dialog).findByText(m.open_dialog_hint_suggested_contact());
			expect(dialog.textContent).not.toMatch(/logo/i);
			await waitFor(() => expect(pipeline.asked).toBe(1));
			pipeline.answer(pipelineOf({ logo_fetch: fetches }));
			await settled();
			const told = fetches
				? m.open_dialog_hint_suggested_contact_logo()
				: m.open_dialog_hint_suggested_contact();
			expect(within(dialog).getByText(told)).toBeTruthy();
			expect(/logo/i.test(dialog.textContent ?? '')).toBe(fetches);
		}
	);

	it('narrows to the learned ones', async () => {
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await rows();
		await user.click(screen.getByRole('button', { name: new RegExp(`^${m.open_learned()}`) }));
		await waitFor(async () => expect(await rows()).toHaveLength(1));
	});

	it('says that another page did not load, and asks for that page again', async () => {
		let down = false;
		serve({
			'GET /api/v1/identifiers/open': (request, url) =>
				url.searchParams.get('offset') === '0'
					? { ...openPage(request, url), total: 60 }
					: down
						? problem(500, { detail: 'boom' })
						: { ...openPage(request, url), items: [SUGGESTION], total: 60 }
		});
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await rows();
		down = true;
		await user.click(screen.getByRole('button', { name: m.pagination_page({ page: '2' }) }));
		const alert = await screen.findByRole('alert');
		expect(alert.textContent).toContain('boom');
		expect(await rows()).toHaveLength(2);
		down = false;
		await user.click(within(alert).getByRole('button', { name: m.retry() }));
		await waitFor(async () => expect(await rows()).toHaveLength(1));
		expect(screen.getByRole('button', { name: m.pagination_page({ page: '2' }) })).toHaveProperty(
			'ariaCurrent',
			'page'
		);
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('keeps the numbers of the newest request when an older answer comes late', async () => {
		const late = held();
		serve({
			'GET /api/v1/identifiers/open': (request, url) => {
				// The learned ones answer late, with numbers of their own.
				return url.searchParams.get('source') === 'learned' ? late.route() : openPage(request, url);
			}
		});
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await rows();
		const learned = () => screen.getByRole('button', { name: new RegExp(`^${m.open_learned()}`) });
		await user.click(learned());
		await waitFor(() => expect(late.asked).toBe(1));
		await user.click(screen.getByRole('button', { name: new RegExp(`^${m.open_suggested()}`) }));
		await waitFor(async () => expect(await rows()).toHaveLength(1));
		late.answer({
			items: [CUSTOMER],
			total: 1,
			counts: { learned: 100, suggested: 200 },
			kinds: { customer_number: 90 },
			recommended: 50,
			to_confirm: 50
		});
		await settled();
		// The late answer's 100 would stand beside the list of the suggestions.
		expect(learned().textContent).not.toContain('100');
		expect(learned().textContent).toContain('1');
	});

	it('shows a suggestion for a profile and takes it over there', async () => {
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await rows();
		await user.click(screen.getByRole('button', { name: new RegExp(`^${m.open_suggestions()}`) }));
		await waitFor(() => expect(screen.getByText(m.open_column_target())).toBeTruthy());
		const [row] = await rows();
		expect(row.textContent).toContain('John Doe');
		expect(row.textContent).toContain(m.open_target_profile());
		expect(row.textContent).toContain(m.open_suggested());
		await user.click(
			within(row).getByRole('button', { name: m.open_open({ value: SUGGESTION.written }) })
		);
		const dialog = await screen.findByRole('dialog');
		await user.click(
			within(dialog).getByRole('button', { name: m.open_confirm_profile({ person: 'John Doe' }) })
		);
		await waitFor(() =>
			expect(decisions).toEqual([
				{ kind: 'iban', value: SUGGESTION.value, action: 'confirm', contact_id: null }
			])
		);
	});

	it('names the action of a suggestion by its verb alone on a phone', async () => {
		phone.override(true);
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await user.click(
			await screen.findByRole('button', { name: new RegExp(`^${m.open_suggestions()}`) })
		);
		await user.click(
			await screen.findByRole('button', { name: new RegExp(`^${SUGGESTION.written}`) })
		);
		const dialog = await screen.findByRole('dialog');
		// The text names whose profile takes it.
		expect(
			within(dialog).getByText(m.open_suggested_person({ person: 'John Doe', count: '6' }))
		).toBeTruthy();
		expect(within(dialog).getByRole('button', { name: m.open_confirm() })).toBeTruthy();
		expect(
			within(dialog).queryByRole('button', {
				name: m.open_confirm_profile({ person: 'John Doe' })
			})
		).toBeNull();
	});

	/** Both open identifiers chosen. */
	async function chooseBoth() {
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await rows();
		await user.click(screen.getByRole('checkbox', { name: m.open_select_all() }));
		expect(chosenBar('2')).toBeTruthy();
		return user;
	}

	/** How often the list was read. */
	const reads = () =>
		calls(fetchMock).filter((call) => call.startsWith('GET /api/v1/identifiers/open?')).length;

	it('rejects from the dialog, keeps the other one chosen and reads the list anew', async () => {
		const user = await chooseBoth();
		await user.click(screen.getByRole('button', { name: m.open_open({ value: '12345678' }) }));
		const dialog = await screen.findByRole('dialog');
		const before = reads();
		await user.click(within(dialog).getByRole('button', { name: m.open_reject() }));
		await waitFor(() =>
			expect(decisions).toEqual([
				{ kind: 'customer_number', value: '12345678', action: 'reject', contact_id: null }
			])
		);
		await waitFor(() => expect(chosenBar('1')).toBeTruthy());
		await waitFor(() => expect(reads()).toBeGreaterThan(before));
	});

	it('reads the list anew after deciding on the chosen ones', async () => {
		const user = await chooseBoth();
		const before = reads();
		await user.click(screen.getByRole('button', { name: m.open_reject() }));
		await waitFor(() => expect(reads()).toBeGreaterThan(before));
	});

	it('lets go of every chosen one of the page with the same box', async () => {
		const user = await chooseBoth();
		await user.click(screen.getByRole('checkbox', { name: m.open_select_all() }));
		expect(screen.queryByRole('region', { name: /ausgewählt|selected/ })).toBeNull();
	});

	it('lets go of the chosen ones once every recommended one is confirmed', async () => {
		const user = await chooseBoth();
		await user.click(
			screen.getByRole('button', { name: m.open_confirm_recommended({ count: '1' }) })
		);
		const ask = await screen.findByRole('alertdialog');
		await user.click(
			within(ask).getByRole('button', { name: m.open_confirm_recommended_do({ count: '1' }) })
		);
		await waitFor(() =>
			expect(screen.queryByRole('region', { name: /ausgewählt|selected/ })).toBeNull()
		);
	});

	it('asks for one kind alone once it is chosen', async () => {
		const user = userEvent.setup();
		render(IdentifiersPanel);
		await rows();
		await choose(user, screen.getByLabelText(m.open_kind()), 'iban');
		await waitFor(() =>
			expect(calls(fetchMock).at(-1)).toContain('/api/v1/identifiers/open?kind=iban&')
		);
	});
});
