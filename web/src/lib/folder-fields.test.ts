import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { fileTypeLabel } from './folder-fields.ts';

describe('the fields of a file in an intake folder', () => {
	it('names the types of file in the words of the UI', () => {
		expect(fileTypeLabel('image')).toBe(m.folder_file_type_image());
		expect(fileTypeLabel('zip')).toBe('zip');
	});
});
