import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '#lib/api/problem.ts';
import { problemOf } from '#lib/testing/api.ts';
import { m } from '#lib/paraglide/messages.js';
import { RuleForm } from './form.svelte.ts';
import { newDate, newModel } from './model.ts';

describe('the form of a rule', () => {
	it('shows the problems of the model, and holds its peace once it is in order', () => {
		const form = new RuleForm();
		const model = newModel();
		expect(form.check(model, [])).toBe(false);
		expect(form.errors.name).toBeTruthy();
		expect(form.general).toBe(m.rule_form_invalid());

		model.name = 'Strom';
		const condition = model.conditions.items[0];
		if (condition.kind === 'condition') condition.value = 'c1';
		model.actions = [{ key: 'a1', type: 'set_contact', contact_id: 'c1' }];
		expect(form.check(model, [])).toBe(true);
		expect(form.errors).toEqual({});
		expect(form.general).toBeNull();
	});

	it('hands back what was saved, or the problems the API named', async () => {
		const form = new RuleForm();
		const model = newModel();
		const save = vi.fn(async () => ({ id: 'r1' }));
		expect(await form.save(model, save)).toEqual({ id: 'r1' });
		expect(form.busy).toBe(false);

		const refused = vi.fn(async () => {
			// Request validation: each part with its reason, `detail` joins their English texts.
			throw new ApiError(
				422,
				problemOf(422, {
					errors: [
						{ field: 'name', code: 'input_too_long', params: { max: 200 }, message: 'too long' }
					]
				}),
				null
			);
		});
		expect(await form.save(model, refused)).toBeNull();
		expect(form.errors.name).toBe('too long');
		expect(form.general).toBe(m.rule_form_invalid());
		expect(form.busy).toBe(false);
	});

	it('keeps what its problem at the date is about, as it arose', async () => {
		const form = new RuleForm();
		const model = newModel();
		model.name = 'Strom';
		model.triggers = ['date'];
		model.actions = [{ key: 'a1', type: 'set_contact', contact_id: 'c1' }];
		const condition = model.conditions.items[0];
		if (condition.kind === 'condition') condition.value = 'c1';
		model.date = { ...newDate(), base: 'field', count: 0 };
		expect(form.check(model, [])).toBe(false);
		expect(form.dateFault).toBe('field');
		model.date = { ...newDate(), base: 'added', direction: 'before', count: 0 };
		expect(form.check(model, [])).toBe(false);
		expect(form.dateFault).toBe('shift');
		// Corrected, the problem and its place stay until the next check.
		model.date.count = 14;
		expect(form.dateFault).toBe('shift');
		expect(form.check(model, [])).toBe(true);
		expect(form.dateFault).toBe('field');

		const refused = async () => {
			throw new ApiError(
				422,
				problemOf(422, { detail: 'date.shift.count: Input should be valid' }),
				null
			);
		};
		expect(await form.save(model, refused)).toBeNull();
		expect(form.errors.date).toBeTruthy();
		expect(form.dateFault).toBe('shift');
		expect(await form.save(model, async () => 'saved')).toBe('saved');
		const other = async () => {
			throw new ApiError(422, problemOf(422, { detail: 'date: no field' }), null);
		};
		await form.save(model, other);
		expect(form.dateFault).toBe('field');
	});
});
