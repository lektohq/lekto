import { render, screen, waitFor } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { NO_FILTERS, type Filters } from '#lib/filters.ts';
import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
import { quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { typePartially } from '#lib/testing/date.ts';
import { fieldOf } from '#lib/testing/master-data.ts';
import { choose, optionsOf } from '#lib/testing/select.ts';
import BulkFieldDialog, { countTypes, hitTypes, type TypeCount } from './BulkFieldDialog.svelte';

const field = (
	id: string,
	name: string,
	data_type: FieldDefinition['data_type'],
	document_type_ids: string[] | null = null
) => fieldOf({ id, name, data_type, document_type_ids });

const FIELDS = [
	field('paid', 'Bezahlt', 'boolean'),
	field('total', 'Rechnungsbetrag', 'amount', ['invoice']),
	field('salary', 'Brutto', 'amount', ['payslip'])
];

function renderDialog(types: TypeCount[] | null, fields = FIELDS) {
	const start = vi.fn(async () => {});
	render(BulkFieldDialog, { open: true, fields, types, documents: '3 Dokumente', start });
	return { start, picker: () => screen.getByLabelText(m.bulk_field()) };
}

describe('setting a field on many documents', () => {
	it('offers the fields that fit, those for all first, and sets for those it fits', async () => {
		const user = userEvent.setup();
		const { start, picker } = renderDialog(countTypes(['invoice', 'invoice', null]));

		const offered = await optionsOf(picker());
		expect(offered.map((option) => option.value)).toStrictEqual(['paid', 'total']);
		expect(offered[1].label).toContain(
			m.bulk_field_fits({ type: m.field_def_type_amount(), fit: '2', total: '3' })
		);

		await choose(user, picker(), 'total');
		expect(screen.getByText(m.bulk_field_skips_one({ total: '3' }), { exact: false })).toBeTruthy();
		await user.type(screen.getByLabelText(m.bulk_field_value()), '12,50');
		await user.click(screen.getByRole('button', { name: m.bulk_field_set_some({ fit: '2' }) }));

		await waitFor(() =>
			expect(start).toHaveBeenCalledWith({
				kind: 'set_field',
				field_id: 'total',
				value: { amount: '12.50', currency: 'EUR' }
			})
		);
	});

	it('removes the value when it is left empty, and offers every field for every hit', async () => {
		const user = userEvent.setup();
		const { start, picker } = renderDialog(null);

		const offered = await optionsOf(picker());
		expect(offered.map((option) => option.value)).toStrictEqual(['paid', 'total', 'salary']);

		await choose(user, picker(), 'paid');
		await user.click(screen.getByRole('button', { name: m.bulk_field_remove() }));
		await waitFor(() =>
			expect(start).toHaveBeenCalledWith({ kind: 'set_field', field_id: 'paid', value: null })
		);
	});

	it('sends nothing while the value cannot be read: it would remove that of all', async () => {
		const user = userEvent.setup();
		const start = vi.fn(async () => {});
		const fields = [
			field('period', 'Bezugszeitraum', 'period'),
			field('due', 'Zahlbar bis', 'date'),
			field('paid', 'Bezahlt', 'boolean')
		];
		render(BulkFieldDialog, { open: true, fields, types: null, documents: '3 Dokumente', start });
		const submit = () => document.querySelector<HTMLButtonElement>('button[type="submit"]')!;
		const picker = screen.getByLabelText(m.bulk_field());

		await choose(user, picker, 'period');
		expect(submit().disabled).toBe(false);
		await user.type(screen.getByPlaceholderText(m.field_period_placeholder()), 'Sommer 2026');
		await user.tab();
		expect(submit().disabled).toBe(true);

		// The next field starts anew.
		await choose(user, picker, 'due');
		expect(submit().disabled).toBe(false);
		await typePartially(document.getElementById('bulk-field-value')!);
		expect(submit().disabled).toBe(true);
		await user.click(submit());
		await choose(user, picker, 'paid');
		expect(submit().disabled).toBe(false);
		expect(start).not.toHaveBeenCalled();
	});

	it('offers no field Lekto computes from a template, and names those left out', async () => {
		const computed = fieldOf({
			id: 'due',
			name: 'Zahlbar bis',
			data_type: 'date',
			assignment: 'template'
		});
		render(BulkFieldDialog, {
			open: true,
			fields: [...FIELDS, computed],
			types: null,
			documents: '3 Dokumente',
			start: vi.fn(async () => {})
		});
		const offered = await optionsOf(screen.getByLabelText(m.bulk_field()));
		expect(offered.map((option) => option.value)).not.toContain('due');
		expect(screen.getByText(m.computed_left_out({ names: quoted('Zahlbar bis') }))).toBeTruthy();
	});

	it('keeps the API order among fields that fit alike', async () => {
		const pay = field('pay', 'Zahlbetrag', 'amount');
		const gross = field('gross', 'Brutto', 'amount');
		for (const types of [null, countTypes(['a', 'b'])]) {
			const { unmount } = render(BulkFieldDialog, {
				open: true,
				fields: [pay, gross],
				types,
				documents: '2 Dokumente',
				start: vi.fn(async () => {})
			});
			const offered = await optionsOf(screen.getByLabelText(m.bulk_field()));
			expect(offered.map((option) => option.value)).toStrictEqual(['pay', 'gross']);
			unmount();
		}
	});

	it('forgets the field and the value when it is closed', async () => {
		const user = userEvent.setup();
		const start = vi.fn(async () => {});
		const { rerender } = render(BulkFieldDialog, {
			open: true,
			fields: FIELDS,
			types: null,
			documents: '3 Dokumente',
			start
		});
		await choose(user, screen.getByLabelText(m.bulk_field()), 'total');
		await user.type(screen.getByLabelText(m.bulk_field_value()), '12,50');
		await rerender({ open: false });
		await rerender({ open: true });
		expect(await screen.findByLabelText(m.bulk_field())).toBeTruthy();
		expect(screen.queryByLabelText(m.bulk_field_value())).toBeNull();
		await choose(user, screen.getByLabelText(m.bulk_field()), 'total');
		expect((screen.getByLabelText(m.bulk_field_value()) as HTMLInputElement).value).toBe('');
	});

	it.each(['amount', 'number', 'text'] as const)(
		'carries no value over to another field: %s',
		async (kind) => {
			const user = userEvent.setup();
			const { picker } = renderDialog(null, [
				field('one', 'Rechnungsbetrag', kind),
				field('other', 'Brutto', kind)
			]);
			const value = () => screen.getByLabelText<HTMLInputElement>(m.bulk_field_value());
			await choose(user, picker(), 'one');
			await user.type(value(), '12,50');
			expect(value().value).toBe('12,50');
			await choose(user, picker(), 'other');
			expect(value().value).toBe('');
		}
	);

	it('counts every hit by the facets of its filter', async () => {
		const user = userEvent.setup();
		const facets = [
			{ id: 'invoice', count: 40 },
			{ id: 'payslip', count: 12 },
			{ id: null, count: 3 }
		];
		const { picker } = renderDialog(hitTypes(facets, NO_FILTERS));

		const offered = await optionsOf(picker());
		expect(offered.map((option) => option.value)).toStrictEqual(['paid', 'total', 'salary']);
		await choose(user, picker(), 'salary');
		expect(
			screen.getByText(m.bulk_field_skips({ count: '43', total: '55' }), { exact: false })
		).toBeTruthy();
		await user.type(screen.getByLabelText(m.bulk_field_value()), '3000');
		expect(screen.getByRole('button', { name: m.bulk_field_set_some({ fit: '12' }) })).toBeTruthy();
	});
});

describe('the types of the chosen documents', () => {
	it('counts those of chosen documents', () => {
		expect(countTypes(['a', null, 'a'])).toStrictEqual([
			{ type: 'a', count: 2 },
			{ type: null, count: 1 }
		]);
	});

	// The facets count every type, whatever the filter chooses of them.
	const [a, b, none] = [
		{ type: 'a', count: 5 },
		{ type: 'b', count: 2 },
		{ type: null, count: 1 }
	];
	it.each<[string, Partial<Filters>, TypeCount[]]>([
		['every type without a choice', {}, [a, b, none]],
		['the chosen ones', { types: ['b'] }, [b]],
		['all but those left out', { notTypes: ['a'] }, [b, none]],
		['the chosen ones but those left out', { types: ['a', 'b'], notTypes: ['a'] }, [b]],
		['the chosen ones or none', { types: ['b'], without: ['document_type'] }, [b, none]],
		['only those without a type', { without: ['document_type'] }, [none]],
		['every type beside those without a contact', { without: ['contact'] }, [a, b, none]]
	])('takes of the hits of a filter %s', (_, chosen, hits) => {
		const facets = [a, b, none].map(({ type, count }) => ({ id: type, count }));
		expect(hitTypes(facets, { ...NO_FILTERS, ...chosen })).toStrictEqual(hits);
	});
});
