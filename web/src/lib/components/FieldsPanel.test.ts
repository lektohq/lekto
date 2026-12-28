import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { AMOUNT, fieldRoutes, NUMBER } from '#lib/testing/fields.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { scope } from '#lib/scope.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import WithDialogs from '#lib/testing/WithDialogs.svelte';
import FieldsPanel from './FieldsPanel.svelte';
import { type Routes, fakeApi, holdReads, held, calls } from '#lib/testing/api.ts';
import { fieldOf } from '#lib/testing/master-data.ts';
import { settled } from '#lib/testing/time.ts';
import { testPage } from '#lib/testing/page-state.svelte.ts';
import { left } from '#lib/testing/layers.ts';
import { goto } from '$app/navigation';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

let fetchMock: ReturnType<typeof fakeApi>;

function serve(more: Routes = {}) {
	fetchMock = fakeApi(fieldRoutes(more));
	vi.stubGlobal('fetch', fetchMock);
}

beforeEach(() => {
	testPage.url = new URL('http://lekto/ui/admin/master-data?tab=fields');
	vi.mocked(goto).mockReset();
	signIn('admin', { id: 'admin', username: 'admin' });
	serve();
});

afterEach(() => {
	masterDataDialogs.close();
	phone.override(null);
	scope.set(false);
	session.clear();
});

describe('FieldsPanel', () => {
	it('shows the types a field applies to, most documents first, and says where it is required', async () => {
		render(FieldsPanel);
		const list = await screen.findByRole('list', { name: m.master_fields() });
		const [first] = within(list).getAllByRole('listitem');
		const chips = [...first.querySelectorAll('.rounded-full')].map((chip) =>
			chip.textContent?.replace(/\s+/g, ' ').trim()
		);
		expect(chips).toEqual([
			`Mahnung (${m.field_def_optional_short()})`,
			`Rechnung (${m.field_def_required_short()})`
		]);
		// Filled where required, outlined where optional.
		const [optional, required] = first.querySelectorAll('.rounded-full');
		expect(optional.className).toContain('border');
		expect(optional.className).not.toContain('bg-secondary');
		expect(required.className).toContain('bg-secondary');
	});

	it('marks a field of every type with one chip', async () => {
		serve({
			'GET /api/v1/fields': () => [
				fieldOf({ id: 'f9', name: 'Archivnummer', data_type: 'number', required: true })
			]
		});
		render(FieldsPanel);
		const list = await screen.findByRole('list', { name: m.master_fields() });
		expect(
			within(list).getByText(m.field_def_all_types()).closest('.rounded-full')?.textContent
		).toContain(m.field_def_required_short());
	});

	it('leads each row with the tile of its data type', async () => {
		render(FieldsPanel);
		const list = await screen.findByRole('list', { name: m.master_fields() });
		const tiles = within(list)
			.getAllByRole('listitem')
			.map((row) => row.querySelector('[data-field-type]'));
		expect(tiles.map((tile) => tile?.getAttribute('data-field-type'))).toEqual(['text', 'amount']);
		expect(tiles[1]?.textContent).toContain(m.field_def_type_amount());
	});

	it('shows the data type the URL names and puts another choice there', async () => {
		testPage.url = new URL('http://lekto/ui/admin/master-data?tab=fields&data_type=amount');
		render(FieldsPanel);
		const list = await screen.findByRole('list', { name: m.master_fields() });
		expect(
			within(list)
				.getAllByRole('listitem')
				.map((row) => row.textContent)
		).toEqual([expect.stringContaining('Betrag')]);
		// A bar of the data types the fields have, each with how many it holds.
		const bar = screen.getByRole('group', { name: m.field_def_type() });
		const choice = (name: string) =>
			within(bar).getByRole('button', { name: new RegExp(`^${name}`) });
		expect(choice(m.field_def_type_amount()).getAttribute('aria-pressed')).toBe('true');
		expect(
			within(bar)
				.getAllByRole('button')
				.map((button) => button.textContent?.replace(/\s+/g, ' ').trim())
		).toEqual([
			`${m.field_types_all()} 2`,
			`${m.field_def_type_text()} 1`,
			`${m.field_def_type_amount()} 1`
		]);
		await fireEvent.click(choice(m.field_def_type_text()));
		expect(vi.mocked(goto)).toHaveBeenLastCalledWith('?tab=fields&data_type=text', {
			reset: false
		});
		await fireEvent.click(choice(m.field_types_all()));
		expect(vi.mocked(goto)).toHaveBeenLastCalledWith('?tab=fields', { reset: false });
	});

	it('lists the fields as the API orders them and shows a position other than 0', async () => {
		serve({ 'GET /api/v1/fields': () => [NUMBER, { ...AMOUNT, document_count: 4 }] });
		render(FieldsPanel);
		const list = await screen.findByRole('list', { name: m.master_fields() });
		const rows = within(list).getAllByRole('listitem');
		expect(rows.map((row) => row.textContent)).toEqual([
			expect.stringContaining('Rechnungsnummer'),
			expect.stringContaining('Betrag')
		]);
		expect(within(rows[0]).queryByText(/Position/)).toBeNull();
		// Each leads to the documents that hold a value of it.
		expect(within(rows[1]).getByRole('link').getAttribute('href')).toBe('/ui/documents?field=f2');
		expect(within(rows[1]).getByText(m.field_def_position_short({ position: '5' }))).toBeTruthy();
	});

	it('shows the answer of the newest load, not of the slowest', async () => {
		const field = (name: string) => fieldOf({ id: name, name, key: name.toLowerCase() });
		const slow = held();
		serve({
			// The own fields take their time; those of all users, asked for later, come first.
			'GET /api/v1/fields': (_, url) =>
				url.searchParams.has('all_users') ? [field('Betrag')] : slow.route()
		});
		render(FieldsPanel);
		await waitFor(() => expect(fetchMock).toHaveBeenCalled());
		scope.set(true);
		expect(await screen.findByText('Betrag')).toBeTruthy();
		slow.answer([field('Rechnungsnummer')]);
		await settled();
		expect(screen.queryByText('Rechnungsnummer')).toBeNull();
		expect(screen.getByText('Betrag')).toBeTruthy();
	});

	it('says in its row that Lekto computes a field', async () => {
		serve({ 'GET /api/v1/fields': () => [fieldOf({ id: 'f4', assignment: 'template' })] });
		render(FieldsPanel);
		const row = (await screen.findByText('f4')).closest('li')!;
		expect(within(row).getByText(m.field_def_template_short(), { exact: false })).toBeTruthy();
	});

	it('finds a field by its name, key or description', async () => {
		const { rerender } = render(FieldsPanel, { query: 'kundennummer' });
		expect(await screen.findByText(m.assignment_none_found())).toBeTruthy();
		await rerender({ query: 'geführt' });
		expect(screen.getByText('Rechnungsnummer')).toBeTruthy();
		await rerender({ query: 'field.rechnungs' });
		expect(screen.getByText('Rechnungsnummer')).toBeTruthy();
	});

	it('deletes a field from its editor, after asking', async () => {
		render(WithDialogs, { component: FieldsPanel });
		await screen.findByText('Rechnungsnummer');
		await userEvent.click(
			screen.getByRole('button', { name: m.master_edit({ name: 'Rechnungsnummer' }) })
		);
		await userEvent.click(
			await screen.findByRole('button', { name: m.master_delete({ name: 'Rechnungsnummer' }) })
		);
		const confirm = await screen.findByRole('alertdialog');
		holdReads(fetchMock);
		await userEvent.click(within(confirm).getByRole('button', { name: m.delete_title() }));
		// Gone at once, before the list is loaded again.
		await left('dialog');
		expect(screen.queryByText('Rechnungsnummer')).toBeNull();
		expect(calls(fetchMock)).toContain('DELETE /api/v1/fields/f1');
	});
});
