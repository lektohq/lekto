// The dialog "Wartung" of the tab "Jobs" (admins): the actions over the documents with their
// waiting jobs, run after a question; a sheet on a phone.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { signIn } from '#lib/testing/session.ts';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, problem } from '#lib/testing/api.ts';
import { phone } from '#lib/phone.svelte.ts';
import MaintenanceDialog from './MaintenanceDialog.svelte';
import { pipelineOf } from '#lib/testing/pipeline.ts';
import { jobsSummaryOf } from '#lib/testing/system.ts';
import { left } from '#lib/testing/layers.ts';
import { settled } from '#lib/testing/time.ts';

const summary = jobsSummaryOf({
	'pipeline.relate': { running: 1, due: 41, done: 12 },
	'contacts.logo': { failed: 1, done: 41 }
});

function routes(logoFetch = true) {
	return fakeApi({
		'GET /api/v1/pipeline': () => ({
			nodes: [],
			vision: null,
			logo_fetch: logoFetch,
			meaning_search: false
		}),
		'POST /api/v1/pipeline/relate': () => ({ queued: 1284 }),
		'POST /api/v1/pipeline/read-facts': () => ({ queued: 0 }),
		'POST /api/v1/pipeline/render-pages': () => ({ queued: 1 })
	});
}

const onqueued = vi.fn();

beforeEach(() => signIn('admin'));

afterEach(() => {
	phone.override(null);
	session.clear();
});

describe('the maintenance dialog', () => {
	it('names the actions with their waiting jobs and queues one after a question', async () => {
		const success = vi.spyOn(toast, 'success');
		const api = routes();
		vi.stubGlobal('fetch', api);
		render(MaintenanceDialog, { open: true, summary, onqueued });
		const relate = (await screen.findByText(m.maintenance_relate_name())).closest(
			'li'
		) as HTMLElement;
		expect(within(relate).getByText(m.maintenance_waiting({ count: '42' }))).toBeTruthy();
		const pages = screen.getByText(m.maintenance_pages_name()).closest('li') as HTMLElement;
		expect(within(pages).getByText(m.maintenance_waiting_none())).toBeTruthy();
		await userEvent.click(within(relate).getByRole('button', { name: m.maintenance_run() }));
		const dialog = await screen.findByRole('alertdialog');
		expect(dialog.textContent).toContain(m.maintenance_relate_confirm());
		expect(calls(api)).not.toContain('POST /api/v1/pipeline/relate');
		await userEvent.click(within(dialog).getByRole('button', { name: m.maintenance_run() }));
		await waitFor(() => expect(calls(api)).toContain('POST /api/v1/pipeline/relate'));
		await waitFor(() =>
			expect(success).toHaveBeenCalledWith(m.maintenance_queued_documents({ count: '1,284' }))
		);
		expect(onqueued).toHaveBeenCalled();
	});

	it.each([
		{ name: m.maintenance_facts_name, kind: 'pipeline.facts', path: 'pipeline/read-facts' },
		{ name: m.maintenance_relate_name, kind: 'pipeline.relate', path: 'pipeline/relate' },
		{ name: m.maintenance_pages_name, kind: 'pipeline.catch_up', path: 'pipeline/render-pages' },
		{ name: m.maintenance_logos_name, kind: 'contacts.logo', path: 'contacts/logos/fetch' }
	])('counts the jobs of $kind and queues them alone', async ({ name, kind, path }) => {
		const success = vi.spyOn(toast, 'success');
		const api = fakeApi({
			'GET /api/v1/pipeline': () => pipelineOf({ logo_fetch: true }),
			[`POST /api/v1/${path}`]: () => ({ queued: 12 })
		});
		vi.stubGlobal('fetch', api);
		const own = jobsSummaryOf({ [kind]: { due: 7 } });
		render(MaintenanceDialog, { open: true, summary: own, onqueued });
		const row = within((await screen.findByText(name())).closest('li')!);
		expect(row.getByText(m.maintenance_waiting({ count: '7' }))).toBeTruthy();
		await userEvent.click(row.getByRole('button', { name: m.maintenance_run() }));
		const ask = within(await screen.findByRole('alertdialog'));
		await userEvent.click(ask.getByRole('button', { name: m.maintenance_run() }));
		const said =
			kind === 'contacts.logo' ? m.maintenance_queued_contacts : m.maintenance_queued_documents;
		await waitFor(() => expect(success).toHaveBeenCalledWith(said({ count: '12' })));
		expect(calls(api).filter((call) => call.startsWith('POST'))).toEqual([`POST /api/v1/${path}`]);
	});

	it('says when there was nothing to queue, and when one document was', async () => {
		const success = vi.spyOn(toast, 'success');
		vi.stubGlobal('fetch', routes());
		render(MaintenanceDialog, { open: true, summary, onqueued });
		const facts = (await screen.findByText(m.maintenance_facts_name())).closest(
			'li'
		) as HTMLElement;
		await userEvent.click(within(facts).getByRole('button', { name: m.maintenance_run() }));
		const dialog = await screen.findByRole('alertdialog');
		await userEvent.click(within(dialog).getByRole('button', { name: m.maintenance_run() }));
		await waitFor(() => expect(success).toHaveBeenCalledWith(m.maintenance_queued_none()));
		await left('alertdialog');
		// The closed dialog still holds the page's pointer events for a moment.
		const user = userEvent.setup();
		const pages = screen.getByText(m.maintenance_pages_name()).closest('li') as HTMLElement;
		await user.click(within(pages).getByRole('button', { name: m.maintenance_run() }));
		await user.click(
			within(await screen.findByRole('alertdialog')).getByRole('button', {
				name: m.maintenance_run()
			})
		);
		await waitFor(() => expect(success).toHaveBeenCalledWith(m.maintenance_queued_document_one()));
	});

	it('holds the logos back while Lekto does not fetch them', async () => {
		vi.stubGlobal('fetch', routes(false));
		render(MaintenanceDialog, { open: true, summary, onqueued });
		const logos = (await screen.findByText(m.maintenance_logos_name())).closest(
			'li'
		) as HTMLElement;
		expect(await within(logos).findByText(m.maintenance_logos_off())).toBeTruthy();
		expect(within(logos).getByRole('button', { name: m.maintenance_run() })).toHaveProperty(
			'disabled',
			true
		);
		// Switched off, nothing can wait: no count beside why.
		expect(within(logos).queryByText(m.maintenance_waiting_none())).toBeNull();
	});

	it('offers the logos while it is not known whether Lekto fetches them', async () => {
		const api = fakeApi({ 'GET /api/v1/pipeline': () => problem(500) });
		vi.stubGlobal('fetch', api);
		render(MaintenanceDialog, { open: true, summary, onqueued });
		const row = (await screen.findByText(m.maintenance_logos_name())).closest('li') as HTMLElement;
		await waitFor(() => expect(api).toHaveBeenCalled());
		await settled(api);
		expect(within(row).queryByText(m.maintenance_logos_off())).toBeNull();
		expect(within(row).getByRole('button', { name: m.maintenance_run() })).toHaveProperty(
			'disabled',
			false
		);
	});

	it('orders the actions: facts, relations, page images, logos', async () => {
		vi.stubGlobal('fetch', routes());
		render(MaintenanceDialog, { open: true, summary, onqueued });
		await screen.findByText(m.maintenance_facts_name());
		const names = [
			m.maintenance_facts_name(),
			m.maintenance_relate_name(),
			m.maintenance_pages_name(),
			m.maintenance_logos_name()
		];
		const rows = names.map((name) => screen.getByText(name).closest('li') as HTMLElement);
		const list = rows[0].parentElement as HTMLElement;
		expect(rows.map((row) => [...list.children].indexOf(row))).toEqual([0, 1, 2, 3]);
	});

	it('opens as a sheet named "Wartung" on a phone, closed by its button', async () => {
		phone.override(true);
		vi.stubGlobal('fetch', routes());
		render(MaintenanceDialog, { open: true, summary, onqueued });
		const sheet = await screen.findByRole('dialog');
		expect(within(sheet).getByRole('heading', { name: m.maintenance_title() })).toBeTruthy();
		expect(within(sheet).getByText(m.maintenance_info())).toBeTruthy();
		expect(within(sheet).getAllByRole('button', { name: m.maintenance_run() })).toHaveLength(4);
		await userEvent.click(within(sheet).getByRole('button', { name: m.close() }));
		await left('dialog');
	});
});
