// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { afterEach, describe, expect, it } from 'vitest';
import { ApiError, ForeignAnswer, type Problem } from '#lib/api/problem.ts';
import { problemOf, refusal } from '#lib/testing/api.ts';
import { m } from '#lib/paraglide/messages.js';
import { getLocale, setLocale } from '#lib/paraglide/runtime.js';
import { describeError, describeLoad, fieldErrors, formErrors } from './errors.ts';

const before = getLocale();
afterEach(() => setLocale(before, { reload: false }));

describe('describeLoad', () => {
	const missing = () => 'This rule does not exist.';

	it('says in the page’s words that the address names nothing, without a retry', () => {
		// Not there or not the caller's to see, and an id the API cannot read.
		for (const status of [404, 422])
			expect(describeLoad(refusal(status, { detail: 'rule 12345 not found' }), missing)).toEqual({
				text: 'This rule does not exist.',
				final: true
			});
	});

	it('gives the API’s reason for what the caller may not, without a retry', () => {
		const failure = describeLoad(refusal(403, { detail: 'Admins only.' }), missing);
		expect(failure).toEqual({ text: `${m.error_forbidden()} Admins only.`, final: true });
	});

	it('leaves the retry where trying again can help', () => {
		expect(describeLoad(refusal(500, { detail: 'Broken.' }), missing)).toEqual({
			text: 'Broken.',
			final: false
		});
		expect(describeLoad(new TypeError('Failed to fetch'), missing)).toEqual({
			text: m.error_network(),
			final: false
		});
	});
});

describe('describeError', () => {
	it('keeps the detail of the API', () => {
		expect(describeError(refusal(409, { detail: 'Name taken.' }))).toBe('Name taken.');
		expect(describeError(refusal(409, { detail: null }))).toBe('Conflict');
	});

	it('tells how long to wait', () => {
		expect(describeError(new ApiError(429, problemOf(429), 12))).toBe(
			m.error_too_many({ count: 12 })
		);
		expect(describeError(new ApiError(429, problemOf(429), 1))).toBe(m.error_too_many_one());
		expect(describeError(new ApiError(429, null, null))).toBe(m.error_too_many_later());
	});

	it('gives a reason with a code in the user language', () => {
		setLocale('de', { reload: false });
		const taken = problemOf(409, {
			detail: "'Invoice' already exists",
			code: 'name_taken',
			params: { name: 'Invoice' }
		});
		expect(describeError(new ApiError(409, taken, null))).toBe('„Invoice“ gibt es schon.');
		const unknown = { ...taken, reason: { code: 'from_the_future', params: {} } };
		expect(describeError(new ApiError(409, unknown as Problem, null))).toBe(
			"'Invoice' already exists"
		);
	});

	it('says a refused input by its reasons, not in the validation’s English', () => {
		setLocale('de', { reload: false });
		const many = {
			field: 'document_ids',
			message: 'List should have at most 500 items after validation, not 501',
			reason: { code: 'input_too_many', params: { max: 500 } }
		};
		const refused = {
			...problemOf(422, { detail: `document_ids: ${many.message}` }),
			errors: [many, { ...many, field: 'other_ids' }]
		} as unknown as Problem;
		// Each reason once, however many fields share it.
		expect(describeError(new ApiError(422, refused, null))).toBe('Höchstens 500 Einträge.');
		// A reason this UI does not know: the API's sentence, as before.
		const unknown = {
			...refused,
			errors: [{ ...many, reason: { code: 'gizmo', params: {} } }]
		} as unknown as Problem;
		expect(describeError(new ApiError(422, unknown, null))).toBe(refused.detail);
	});

	it('names a missing right', () => {
		expect(describeError(refusal(403, { detail: 'Admins only.' }))).toBe(
			`${m.error_forbidden()} Admins only.`
		);
	});

	it('names an unreachable server', () => {
		expect(describeError(new TypeError('Failed to fetch'))).toBe(m.error_network());
		// As Firefox and Safari word it.
		expect(describeError(new TypeError('NetworkError when attempting to fetch resource.'))).toBe(
			m.error_network()
		);
		expect(describeError(new TypeError('Load failed'))).toBe(m.error_network());
		// A page's module that did not arrive, as Chromium, Firefox and Safari word it.
		for (const words of [
			'Failed to fetch dynamically imported module: https://lekto.example.org/ui/_app/nodes/12.js',
			'error loading dynamically imported module: https://lekto.example.org/ui/_app/nodes/12.js',
			'Importing a module script failed.'
		]) {
			expect(describeError(new TypeError(words))).toBe(m.error_network());
		}
		// A fault in the code is no unreachable server.
		expect(describeError(new TypeError("Cannot read properties of undefined (reading 'id')"))).toBe(
			m.error_fault()
		);
	});

	it('falls back to the status', () => {
		expect(describeError(new ApiError(418, null, null))).toBe(m.error_unexpected({ status: 418 }));
	});

	it('says of a page in place of an answer that it is not Lekto’s, and of a proxy’s limit what is too large', () => {
		expect(describeError(new ForeignAnswer())).toBe(m.answer_not_lekto());
		expect(describeError(new ApiError(413, null, null))).toBe(m.error_too_large());
		expect(describeError(refusal(413, { detail: 'At most 1 MB.' }))).toBe('At most 1 MB.');
	});

	it('names an unreachable server when a proxy answers for it', () => {
		// 502, 503 and 504 without problem details come from the proxy in front; so does any
		// other 5xx without them.
		for (const status of [500, 502, 503, 504]) {
			expect(describeError(new ApiError(status, null, null))).toBe(m.error_network());
		}
	});

	it('keeps what Lekto itself says with a 500', () => {
		expect(describeError(refusal(500, { detail: 'Something broke.' }))).toBe('Something broke.');
	});

	it('keeps what the API itself says with a 503', () => {
		expect(describeError(refusal(503, { detail: 'No search configured.' }))).toBe(
			'No search configured.'
		);
	});
});

describe('fieldErrors', () => {
	it('splits a 422 by field', () => {
		const error = refusal(422, {
			detail: 'title: String should have at least 1 character; fields.abc-1: bad value'
		});
		expect(fieldErrors(error)).toEqual({
			title: 'String should have at least 1 character',
			'field:abc-1': 'bad value'
		});
	});

	it('gives each part with a code in the user language', () => {
		setLocale('de', { reload: false });
		const error = refusal(422, {
			errors: [
				{
					field: 'name',
					code: 'input_too_long',
					params: { max: 200 },
					message: 'String should have at most 200 characters'
				},
				{
					field: 'fields.abc-1',
					code: 'input_invalid',
					params: { detail: 'odd' },
					message: 'odd'
				}
			]
		});
		// A value the validator refuses without a code of its own says so in the words of the UI.
		expect(fieldErrors(error)).toEqual({
			name: 'Höchstens 200 Zeichen.',
			'field:abc-1': 'Dieser Wert ist ungültig.'
		});
	});

	it('names a field confirmed with its document as a changed one', () => {
		const error = refusal(422, {
			detail: 'changes.title: too short; changes.fields.abc-1: bad value'
		});
		expect(fieldErrors(error)).toEqual({ title: 'too short', 'field:abc-1': 'bad value' });
	});

	it('is empty for other errors', () => {
		expect(fieldErrors(refusal(409, { detail: 'title: x' }))).toEqual({});
		expect(fieldErrors(new Error('x'))).toEqual({});
		expect(fieldErrors(refusal(422, { detail: 'Name is taken.' }))).toEqual({});
	});
});

describe('formErrors', () => {
	const shows = (field: string) => field === 'title';

	it('says at the field what it shows, and in a line what no field does', () => {
		const error = refusal(422, { detail: 'title: too short; tag_ids: too many; note: no text' });
		expect(formErrors(error, shows, (field) => (field === 'tag_ids' ? 'Tags' : field))).toEqual({
			fields: { title: 'too short' },
			line: 'Tags: too many note: no text'
		});
		expect(formErrors(refusal(422, { detail: 'title: too short' }), shows)).toEqual({
			fields: { title: 'too short' },
			line: null
		});
	});

	it('says in the line what names no field', () => {
		expect(formErrors(refusal(409, { detail: 'Name taken.' }), shows)).toEqual({
			fields: {},
			line: 'Name taken.'
		});
	});
});
