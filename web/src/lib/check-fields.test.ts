import { describe, expect, it } from 'vitest';
import openapi from '../../openapi.json';
import { CHECK_FIELDS, fieldId, fieldKey, isCheckField } from './check-fields.ts';

describe('the names of checked fields', () => {
	it('are those of the API', () => {
		const names = (openapi as unknown as { 'x-check-fields': string[] })['x-check-fields'];
		expect([...CHECK_FIELDS].sort()).toEqual(names);
	});

	it('name a custom field by its id', () => {
		expect(fieldKey('a-1')).toBe('field:a-1');
		expect(fieldId('field:a-1')).toBe('a-1');
		expect(fieldId('contact')).toBeNull();
	});

	it('are told apart', () => {
		expect(isCheckField('space', 'title', 'space')).toBe(true);
		expect(isCheckField('contact', 'title', 'space')).toBe(false);
		expect(isCheckField(undefined, 'title')).toBe(false);
	});
});
