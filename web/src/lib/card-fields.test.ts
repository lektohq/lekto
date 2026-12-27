import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { cardLines, dueDay, dueOf, dueText } from './card-fields.ts';
import { fieldOf } from '#lib/testing/master-data.ts';

const TODAY = '2026-10-20';

const AMOUNT = fieldOf({ id: 'a', name: 'Betrag', data_type: 'amount' });
const DUE = fieldOf({ id: 'd', name: 'Fällig am', data_type: 'date' });
const NOTE = fieldOf({ id: 'n', name: 'Notiz' });
const COUNT = fieldOf({ id: 'c', name: 'Anzahl', data_type: 'number' });

describe('a deadline', () => {
	it('is overdue once passed, soon within seven days, later after', () => {
		expect(dueOf('2026-10-19', TODAY)).toMatchObject({ state: 'overdue', days: -1 });
		expect(dueOf('2026-10-20', TODAY)).toMatchObject({ state: 'soon', days: 0 });
		expect(dueOf('2026-10-27', TODAY)).toMatchObject({ state: 'soon', days: 7 });
		expect(dueOf('2026-10-28', TODAY)).toMatchObject({ state: 'later', days: 8 });
	});

	it('counts days across the end of a year and the changes of the clocks', () => {
		const eve = '2026-12-31';
		expect(dueOf('2027-01-01', eve)).toMatchObject({ state: 'soon', days: 1 });
		expect(dueOf('2026-12-24', eve)).toMatchObject({ state: 'overdue', days: -7 });
		// Summer time begins on 29.03. and ends on 25.10.: those days have 23 and 25 hours.
		expect(dueOf('2026-03-30', '2026-03-28')).toMatchObject({ days: 2 });
		expect(dueOf('2026-10-26', '2026-10-24')).toMatchObject({ days: 2 });
		expect(dueOf('2026-10-25', '2026-10-25')).toMatchObject({ days: 0 });
	});

	it('says in words how soon', () => {
		expect(dueText(dueOf('2026-10-16', TODAY))).toBe(m.due_overdue({ count: '4' }));
		expect(dueText(dueOf('2026-10-19', TODAY))).toBe(m.due_overdue_one());
		expect(dueText(dueOf('2026-10-20', TODAY))).toBe(m.due_today());
		expect(dueText(dueOf('2026-10-21', TODAY))).toBe(m.due_tomorrow());
		expect(dueText(dueOf('2026-10-25', TODAY))).toBe(m.due_in({ count: '5' }));
		expect(dueText(dueOf('2026-11-15', TODAY))).toContain('15');
		// The seventh day is still soon: in words, with its day beside them; the eighth is not.
		expect(dueText(dueOf('2026-10-27', TODAY))).toBe(m.due_in({ count: '7' }));
		expect(dueDay(dueOf('2026-10-27', TODAY))).not.toBeNull();
		expect(dueDay(dueOf('2026-10-28', TODAY))).toBeNull();
	});
});

describe('the lines of a card', () => {
	it('puts an amount and the deadline on one line, the rest as name and value', () => {
		const values = { a: { amount: '89.00', currency: 'EUR' }, d: '2026-10-16', c: '1250', n: '' };
		const lines = cardLines(values, [NOTE, AMOUNT, COUNT, DUE], 'd', TODAY);
		expect(lines).toHaveLength(2);
		expect(lines[0]).toMatchObject({ kind: 'pay', due: { state: 'overdue', days: -4 } });
		expect(lines[0].kind === 'pay' && lines[0].amount).toMatch(/89/);
		// The empty note is left out; a number in the user's format.
		expect(lines[1]).toMatchObject({ kind: 'value', name: 'Anzahl' });
		expect(lines[1].kind === 'value' && lines[1].text).toMatch(/1.?250/);
	});

	it('shows a deadline without an amount as its own line, nothing without values', () => {
		const lines = cardLines({ d: '2026-10-25' }, [DUE, NOTE], 'd', TODAY);
		expect(lines).toEqual([
			{ kind: 'value', name: 'Fällig am', text: expect.any(String), due: expect.anything() }
		]);
		expect(cardLines({}, [AMOUNT, DUE], 'd', TODAY)).toEqual([]);
		expect(cardLines(undefined, [NOTE], null, TODAY)).toEqual([]);
	});
});
