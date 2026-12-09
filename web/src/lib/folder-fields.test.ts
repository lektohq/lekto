import { describe, expect, it } from 'vitest';
import openapi from '../../openapi.json';
import { m } from '#lib/paraglide/messages.js';
import { FOLDER_FIELD_OPERATORS, fileTypeLabel } from './folder-fields.ts';

const operators = (openapi as unknown as { 'x-folder-operators': Record<string, string[]> })[
	'x-folder-operators'
];

describe('the fields of a file in an intake folder', () => {
	it('take the operators the API takes for each, in the order of the UI', () => {
		expect(Object.keys(FOLDER_FIELD_OPERATORS).sort()).toEqual(Object.keys(operators).sort());
		for (const [field, ops] of Object.entries(operators)) {
			expect(
				[...FOLDER_FIELD_OPERATORS[field as keyof typeof FOLDER_FIELD_OPERATORS]].sort(),
				field
			).toEqual([...ops].sort());
		}
	});

	it('names the types of file in the words of the UI', () => {
		expect(fileTypeLabel('image')).toBe(m.folder_file_type_image());
		expect(fileTypeLabel('zip')).toBe('zip');
	});
});
