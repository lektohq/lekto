import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi, held, problem, type Routes } from '#lib/testing/api.ts';
import { listedOf } from '#lib/testing/documents.ts';
import ReferencePicker from './ReferencePicker.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));

const STROM = listedOf({ id: 'd1', title: 'Strom', original_filename: 'strom.pdf' });

describe('ReferencePicker', () => {
	const trigger = () => screen.getByRole('button', { name: m.template_reference_choose() });
	const serve = (routes: Routes) => vi.stubGlobal('fetch', fakeApi(routes));
	const page = (...items: (typeof STROM)[]) => ({ items, next_cursor: null });

	it('names its trigger as the caller asks', () => {
		serve({ 'GET /api/v1/documents': () => page() });
		render(ReferencePicker, { props: { id: 'relations-add' } });
		expect(trigger().id).toBe('relations-add');
	});

	it('keeps the id its popover gave the trigger otherwise', () => {
		serve({ 'GET /api/v1/documents': () => page() });
		render(ReferencePicker);
		expect(trigger().id).not.toBe('');
	});

	it('says that the newest documents load, and only then that there are none', async () => {
		const documents = held();
		serve({ 'GET /api/v1/documents': documents.route });
		render(ReferencePicker);
		await userEvent.click(trigger());
		expect(await screen.findByText(m.loading())).toBeTruthy();
		expect(screen.queryByText(m.template_reference_empty())).toBeNull();
		documents.answer(page());
		expect(await screen.findByText(m.template_reference_empty())).toBeTruthy();
		expect(screen.queryByText(m.loading())).toBeNull();
	});

	it('says why the newest documents did not load, and asks for them again', async () => {
		let down = true;
		serve({
			'GET /api/v1/documents': () => (down ? problem(500, { detail: 'boom' }) : page(STROM))
		});
		render(ReferencePicker);
		await userEvent.click(trigger());
		// The popover has no place in jsdom: hidden for the queries by role.
		const hidden = { hidden: true };
		expect((await screen.findByRole('alert', hidden)).textContent).toContain('boom');
		expect(screen.queryByText(m.template_reference_empty())).toBeNull();
		down = false;
		await userEvent.click(screen.getByText(m.retry()));
		expect(await screen.findByText('strom.pdf')).toBeTruthy();
		expect(screen.queryByRole('alert', hidden)).toBeNull();
		// The newest is the example, as if it had loaded at once.
		await waitFor(() => expect(trigger().textContent).toContain('Strom'));
	});

	it('keeps the documents it read before when they do not load anew', async () => {
		let down = false;
		serve({
			'GET /api/v1/documents': () => (down ? problem(500, { detail: 'boom' }) : page(STROM))
		});
		// Without an example they are asked for each time the list opens.
		render(ReferencePicker, { props: { preselect: false } });
		await userEvent.click(trigger());
		await screen.findByText('strom.pdf');
		await userEvent.click(trigger());
		await waitFor(() => expect(screen.queryByText('strom.pdf')).toBeNull());
		down = true;
		await userEvent.click(trigger());
		expect(await screen.findByText('boom')).toBeTruthy();
		expect(screen.getByText('strom.pdf')).toBeTruthy();
	});
});

describe('ReferencePicker, what it offers', () => {
	it('offers the newest of any type where its type has none, but not the document excluded', async () => {
		const documents = [
			listedOf({ id: 'd1', title: 'Strom', original_filename: 'strom.pdf' }),
			listedOf({ id: 'd2', title: 'Gas', original_filename: 'gas.pdf' })
		];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents': (_, url) => ({
					items: url.searchParams.has('document_type_id') ? [] : documents,
					next_cursor: null
				})
			})
		);
		render(ReferencePicker, { props: { documentType: 't1', exclude: 'd1', preselect: false } });
		await userEvent.click(screen.getByRole('button', { name: m.template_reference_choose() }));
		expect(await screen.findByText('gas.pdf')).toBeTruthy();
		expect(screen.queryByText('strom.pdf')).toBeNull();
	});
});
