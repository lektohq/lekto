import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { RuleForm } from '#lib/rules/form.svelte.ts';
import { newAction, newCondition, newModel, type RuleModel } from '#lib/rules/model.ts';
import RuleBuilder from './RuleBuilder.svelte';
import { fakeApi, recording, type Sent, ruleDates } from '#lib/testing/api.ts';
import { typePartially } from '#lib/testing/date.ts';
import { fieldOf, lookupOf, memberOf } from '#lib/testing/master-data.ts';
import { previewRoutes } from '#lib/testing/templates.ts';
import type { ComponentProps } from 'svelte';

const lookup = lookupOf({
	contacts: [],
	documentTypes: [],
	tags: [],
	fields: [],
	spaces: [],
	users: []
});

const condition = (number: number) => m.rule_row_condition({ number });
const button = (name: string) => screen.getByRole('button', { name });
const focused = () => document.activeElement?.getAttribute('aria-label');

/** The builder of `model`; `more`: what differs from a rule of a user without master data. */
function build(model: RuleModel, more: Partial<ComponentProps<typeof RuleBuilder>> = {}) {
	return render(RuleBuilder, {
		model,
		lookup,
		targets: [],
		errors: {},
		general: null,
		busy: false,
		cancelHref: '/rules',
		onsubmit: vi.fn(),
		...more
	});
}

function builder() {
	const model = $state(newModel());
	model.name = 'Regel';
	model.conditions.items = [
		newCondition('contact'),
		newCondition('document_type'),
		newCondition('text')
	];
	model.actions = [newAction('remove_tags')];
	build(model);
	return model;
}

describe('the rows of a rule by keyboard', () => {
	it('names each button by its row', () => {
		builder();
		for (const number of [1, 2, 3]) {
			expect(button(m.rule_remove_of({ name: condition(number) }))).toBeTruthy();
		}
		const kind = m.rule_action_remove_tags();
		expect(button(m.rule_remove_of({ name: m.rule_row_action({ number: 1, kind }) }))).toBeTruthy();
	});

	it('names a group by its number, as its buttons do', async () => {
		builder();
		await userEvent.setup().click(button(m.rule_add_group()));
		expect(screen.getByRole('group', { name: m.rule_row_group({ number: 4 }) })).toBeTruthy();
	});

	it('draws groups and rows as cards of one size', () => {
		builder();
		const row = button(m.rule_remove_of({ name: condition(1) })).closest('[data-rule-row]')!;
		const classes = row.className.split(' ');
		// `Card` in `sm`, on the page's ground, not `rounded-xl` by hand.
		expect(classes).toEqual(expect.arrayContaining(['rounded-2xl', 'p-3.5', 'bg-background']));
		expect(classes).not.toContain('rounded-xl');
	});

	it('keeps the focus in the list when a row is removed', async () => {
		const model = builder();
		const user = userEvent.setup();
		const [, second, third] = model.conditions.items;
		button(m.rule_remove_of({ name: condition(2) })).focus();
		await user.keyboard('{Enter}');
		expect(model.conditions.items).not.toContain(second);
		// The row that followed stands in its place, and has the focus.
		expect(focused()).toBe(m.rule_remove_of({ name: condition(2) }));
		expect(document.activeElement?.closest('[data-key]')?.getAttribute('data-key')).toBe(third.key);
		// The last one of its list: the one before it.
		await user.keyboard('{Enter}');
		expect(focused()).toBe(m.rule_remove_of({ name: condition(1) }));
		// The only one: what adds a condition.
		await user.keyboard('{Enter}');
		expect(document.activeElement?.textContent).toContain(m.rule_add_condition());
	});

	it('keeps the focus with a row that moves, on the other way where this one ends', async () => {
		const model = builder();
		const user = userEvent.setup();
		const [first] = model.conditions.items;
		button(m.rule_move_down_of({ name: condition(1) })).focus();
		await user.keyboard('{Enter}');
		expect(model.conditions.items[1]).toBe(first);
		expect(focused()).toBe(m.rule_move_down_of({ name: condition(2) }));
		// On to the last place: there "down" ends, the focus goes to "up" of the same row.
		await user.keyboard('{Enter}');
		expect(model.conditions.items[2]).toBe(first);
		expect(focused()).toBe(m.rule_move_up_of({ name: condition(3) }));
	});

	it('goes to what adds an action when the only action is removed', async () => {
		builder();
		const user = userEvent.setup();
		const kind = m.rule_action_remove_tags();
		button(m.rule_remove_of({ name: m.rule_row_action({ number: 1, kind }) })).focus();
		await user.keyboard('{Enter}');
		expect(document.activeElement?.textContent).toContain(m.rule_add_action());
	});
});

describe('a period in an action', () => {
	const PERIOD = '0199a6c4-0000-7000-8000-0000000000f3';
	const periods = lookupOf({
		fields: [fieldOf({ id: PERIOD, name: 'Bezugszeitraum', data_type: 'period' })]
	});

	it('does not save while a period is written in a way it cannot read', async () => {
		const onsubmit = vi.fn();
		const model = $state(newModel());
		model.name = 'Lohn';
		model.actions = [newAction('set_field', { field_id: PERIOD, value: { start: '', end: '' } })];
		build(model, { lookup: periods, onsubmit });
		const save = screen.getByRole('button', { name: m.rule_save() }) as HTMLButtonElement;
		const notation = screen.getByLabelText(
			m.field_period_notation_of({ name: m.rule_condition_value() })
		);
		await fireEvent.input(notation, { target: { value: '2026-1' } });
		await fireEvent.blur(notation);
		expect(screen.getByText(m.field_period_unreadable())).toBeTruthy();
		expect(save.disabled).toBe(true);
		await fireEvent.submit(save.form as HTMLFormElement);
		expect(onsubmit).not.toHaveBeenCalled();

		await fireEvent.input(notation, { target: { value: '2026-11' } });
		await fireEvent.blur(notation);
		expect(save.disabled).toBe(false);
		await fireEvent.submit(save.form as HTMLFormElement);
		expect(onsubmit).toHaveBeenCalledOnce();
		expect(model.actions[0]).toMatchObject({ value: { start: '2026-11-01', end: '2026-11-30' } });
	});
});

describe('a date typed in part', () => {
	const DAY = '0199a6c4-0000-7000-8000-0000000000f4';
	const days = lookupOf({ fields: [fieldOf({ id: DAY, name: 'Zahlbar bis', data_type: 'date' })] });

	it('does not save, in an action and in a condition', async () => {
		for (const place of ['action', 'condition']) {
			const model = $state(newModel());
			model.name = 'Fällig';
			model.actions = [newAction('remove_tags')];
			if (place === 'action') {
				model.actions = [newAction('set_field', { field_id: DAY, value: '2026-10-26' })];
			} else {
				model.conditions.items = [
					{ ...newCondition('document_date'), op: 'gt', value: '2026-10-26' }
				];
			}
			const view = build(model, { lookup: days });
			const save = screen.getByRole('button', { name: m.rule_save() }) as HTMLButtonElement;
			const day = document.querySelector<HTMLElement>('[data-stand="DateInput"]')!;
			expect(save.disabled).toBe(false);
			await typePartially(day);
			expect(save.disabled, place).toBe(true);
			await fireEvent.input(day, { target: { value: '2026-11-01' } });
			expect(save.disabled).toBe(false);
			view.unmount();
		}
	});
});

describe('the trigger date in the builder', () => {
	const dated = lookupOf({
		fields: [fieldOf({ id: 'due', name: 'Kündbar bis', key: 'kuendbar_bis', data_type: 'date' })]
	});

	function datedBuilder(
		date: Partial<ReturnType<typeof newModel>['date']>,
		error: string,
		dateFault: 'field' | 'shift' = 'field'
	) {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...ruleDates()
			})
		);
		const model = $state(newModel());
		model.name = 'Regel';
		model.triggers = ['date'];
		Object.assign(model.date, { base: 'field', fieldId: 'due' }, date);
		build(model, { lookup: dated, errors: { date: error }, dateFault });
	}

	it('hands the error to the date trigger, at the number when the shift is wrong', () => {
		datedBuilder({ count: 0 }, 'wrong shift', 'shift');
		expect(screen.getByText('wrong shift')).toBeTruthy();
		expect(screen.getByLabelText(m.rule_date_count()).getAttribute('aria-invalid')).toBe('true');
		expect(
			screen.getByRole('combobox', { name: m.rule_date_base() }).getAttribute('aria-invalid')
		).not.toBe('true');
	});

	/** The builder as a page holds it: the form is checked, its problems stand until the next
	 * save. */
	function checked() {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...ruleDates(),
				'POST /api/v1/rules/dates/sample': () => null
			})
		);
		const model = $state(newModel());
		model.name = 'Regel';
		model.triggers = ['date'];
		model.actions = [newAction('remove_tags')];
		Object.assign(model.date, { base: 'field', fieldId: 'due', count: 0 });
		const form = new RuleForm(() => () => true);
		form.check(model, dated.fields);
		expect(form.errors.date).toBeTruthy();
		build(model, {
			lookup: dated,
			errors: form.errors,
			dateFault: form.dateFault,
			general: form.general
		});
	}
	const base = () => screen.getByRole('combobox', { name: m.rule_date_base() });

	it('keeps the mark at the shift once the shift is corrected', async () => {
		checked();
		const count = screen.getByLabelText(m.rule_date_count());
		expect(count.getAttribute('aria-invalid')).toBe('true');
		expect(base().getAttribute('aria-invalid')).not.toBe('true');
		const user = userEvent.setup();
		await user.clear(count);
		await user.type(count, '14');
		expect(base().getAttribute('aria-invalid')).not.toBe('true');
		expect(count.getAttribute('aria-invalid')).toBe('true');
	});

	it('keeps the mark at the shift once "On the day" is chosen', async () => {
		checked();
		await userEvent.setup().click(screen.getByRole('button', { name: m.rule_date_on_day() }));
		expect(base().getAttribute('aria-invalid')).not.toBe('true');
	});

	it('marks the date chosen when that is wrong', () => {
		datedBuilder({ fieldId: null }, 'choose a date');
		expect(
			screen.getByRole('combobox', { name: m.rule_date_base() }).getAttribute('aria-invalid')
		).toBe('true');
		expect(screen.getByLabelText(m.rule_date_count()).getAttribute('aria-invalid')).not.toBe(
			'true'
		);
	});
});

describe('a rule of a space in the builder', () => {
	const house = lookupOf({
		fields: [fieldOf({ id: 'due', name: 'Kündbar bis', key: 'kuendbar_bis', data_type: 'date' })],
		spaces: [
			{
				id: 'house',
				name: 'Haushalt',
				members: [memberOf('erika', { username: 'erika', display_name: 'Erika' })]
			}
		],
		users: [{ id: 'stranger', display_name: 'Fremd' }]
	});

	function spaceBuilder(place: string) {
		const sent: Sent[] = [];
		const api = fakeApi(
			recording(
				{
					...ruleDates(),
					'POST /api/v1/rules/dates/sample': () => null,
					...previewRoutes()
				},
				sent
			)
		);
		vi.stubGlobal('fetch', api);
		const model = $state(newModel());
		model.triggers = ['date'];
		Object.assign(model.date, { base: 'field', fieldId: 'due' });
		model.actions = [newAction('notify', { recipients: 'users', user_ids: [] })];
		build(model, { lookup: house, place });
		// The space the date trigger asks about the next document in.
		return async () => {
			const asked = () => sent.filter((request) => request.path.endsWith('/rules/dates/sample'));
			await waitFor(() => expect(asked()).toHaveLength(1));
			return (asked()[0].body as { space_id: string | null }).space_id;
		};
	}

	it('lets its notification choose among the members, and looks for its own documents', async () => {
		const spaceAsked = spaceBuilder('house');
		const picker = screen.getByRole('group', { name: m.rule_notify_users() });
		expect(picker.textContent).toContain('Erika');
		expect(picker.textContent).not.toContain('Fremd');
		expect(await spaceAsked()).toBe('house');
	});

	it('lets the notification of a global rule choose among everyone', async () => {
		const spaceAsked = spaceBuilder('global');
		const picker = screen.getByRole('group', { name: m.rule_notify_users() });
		expect(picker.textContent).toContain('Fremd');
		expect(await spaceAsked()).toBeNull();
	});
});

describe('the documents a rule by date previews its templates with', () => {
	const due = fieldOf({
		id: 'due',
		name: 'Kündbar bis',
		key: 'kuendbar_bis',
		data_type: 'date'
	});

	/** A rule by date whose notification has a title; the date row's sample is `sample`. */
	function dated(sample: unknown) {
		const sent: Sent[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi(
				recording(
					{
						...ruleDates(),
						'POST /api/v1/rules/dates/sample': () => sample,
						...previewRoutes({ rendered: 'x' }, { id: 'd1', title: 'Mietvertrag' })
					},
					sent
				)
			)
		);
		const model = $state(newModel());
		model.name = 'Frist';
		model.triggers = ['ingest', 'date'];
		Object.assign(model.date, { base: 'field', fieldId: 'due' });
		model.actions = [newAction('notify', { title: 'Frist' })];
		build(model, { lookup: lookupOf({ fields: [due] }) });
		return () =>
			sent
				.filter((request) => request.path === '/api/v1/templates/preview')
				.map((request) => (request.body as { document_id?: string }).document_id);
	}

	const SAMPLE = {
		document_id: 'd9',
		title: 'Pachtvertrag',
		day: '2027-01-20',
		reached: '2027-01-06',
		passed: false
	};

	it('is the document the date row names, the newest while it names none', async () => {
		const previewed = dated(SAMPLE);
		await waitFor(() => expect(previewed()).toContain('d9'));
		// The line under the date and the preview of the notification name the same document.
		await waitFor(() => expect(screen.getAllByText(/Pachtvertrag/).length).toBeGreaterThan(1));
		await userEvent.setup().click(screen.getByRole('checkbox', { name: m.rule_trigger_date() }));
		await waitFor(() => expect(previewed().at(-1)).toBe('d1'));
	});

	it('is the newest document where the date row finds none', async () => {
		const previewed = dated(null);
		await waitFor(() => expect(previewed()).toContain('d1'));
		expect(previewed()).not.toContain('d9');
	});
});
