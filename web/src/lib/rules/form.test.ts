import { toast } from 'svelte-sonner';
import { describe, expect, it, onTestFinished, vi } from 'vitest';
import { refusal } from '#lib/testing/api.ts';
import { m } from '#lib/paraglide/messages.js';
import { RuleForm } from './form.svelte.ts';
import { newDate, newModel } from './model.ts';

/** The person stays at the form until it answered. */
const staying = () => () => true;

describe('the form of a rule', () => {
	it('shows the problems of the model, and holds its peace once it is in order', () => {
		const form = new RuleForm(staying);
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
		const form = new RuleForm(staying);
		const model = newModel();
		const save = vi.fn(async () => ({ id: 'r1' }));
		expect(await form.save(model, save)).toEqual({ id: 'r1' });
		expect(form.busy).toBe(false);

		const refused = vi.fn(async () => {
			// Request validation: each part with its reason, `detail` joins their English texts.
			throw refusal(422, {
				errors: [
					{ field: 'name', code: 'input_too_long', params: { max: 200 }, message: 'too long' }
				]
			});
		});
		expect(await form.save(model, refused)).toBeNull();
		expect(form.errors.name).toBe('too long');
		expect(form.general).toBe(m.rule_form_invalid());
		expect(form.busy).toBe(false);
	});

	it('is busy while a save is on its way, so that it cannot be sent twice', async () => {
		vi.spyOn(toast, 'success').mockImplementation(() => '');
		const form = new RuleForm(staying);
		let answer: (value: string) => void = () => {};
		const saving = form.save(
			newModel(),
			() => new Promise<string>((resolve) => (answer = resolve))
		);
		expect(form.busy).toBe(true);
		answer('r1');
		expect(await saving).toBe('r1');
		expect(form.busy).toBe(false);
	});

	it('tells who went on by a toast what became of the save, and hands nothing back', async () => {
		const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
		const failure = vi.spyOn(toast, 'error').mockImplementation(() => '');
		onTestFinished(() => {
			success.mockRestore();
			failure.mockRestore();
		});
		let gone = false;
		const form = new RuleForm(() => () => !gone);
		const model = newModel();
		/** The answer to a save, given after the person left. */
		const late = (answer: () => { id: string }) => async () => {
			gone = true;
			return answer();
		};
		expect(
			await form.save(
				model,
				late(() => ({ id: 'r1' }))
			)
		).toBeNull();
		expect(success).toHaveBeenCalledExactlyOnceWith(m.rule_saved());
		expect(failure).not.toHaveBeenCalled();

		gone = false;
		const refused = late(() => {
			throw refusal(409, { detail: 'the name is taken' });
		});
		expect(await form.save(model, refused)).toBeNull();
		expect(failure).toHaveBeenCalledExactlyOnceWith('the name is taken');
		expect(success).toHaveBeenCalledTimes(1);
		expect(form.general).toBeNull();
		expect(form.busy).toBe(false);
	});

	it('keeps what its problem at the date is about, as it arose', async () => {
		const form = new RuleForm(staying);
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
			throw refusal(422, { detail: 'date.shift.count: Input should be valid' });
		};
		expect(await form.save(model, refused)).toBeNull();
		expect(form.errors.date).toBeTruthy();
		expect(form.dateFault).toBe('shift');
		expect(await form.save(model, async () => 'saved')).toBe('saved');
		const other = async () => {
			throw refusal(422, { detail: 'date: no field' });
		};
		await form.save(model, other);
		expect(form.dateFault).toBe('field');
	});
});
