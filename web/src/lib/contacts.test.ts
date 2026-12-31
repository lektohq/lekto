import { describe, expect, it } from 'vitest';
import openapi from '../../openapi.json';
import { initials, LEGAL_FORMS } from './contacts.ts';

const API_FORMS = (openapi as unknown as { 'x-legal-forms': string[] })['x-legal-forms'];

describe('initials', () => {
	it.each([
		['Nord Muster Versicherungsgruppe', 'NV'],
		['Stadtwerke Muster', 'SM'],
		['Praxis Dr. Mustermann', 'PM'],
		['Dr. Mustermann Praxis', 'MP'],
		['Stadtwerke Musterstadt GmbH', 'SM'],
		['Muster', 'M'],
		['ärztekammer musterland', 'ÄM'],
		['Muster & Söhne KG', 'MS'],
		['GmbH', 'G'],
		['24/7 Muster', '2M'],
		['...', '?']
	])('of %s is %s', (name, expected) => {
		expect(initials(name)).toBe(expected);
	});
});

describe('the legal forms', () => {
	it('are those the API compares names without', () => {
		expect([...LEGAL_FORMS].sort()).toEqual(API_FORMS);
	});

	it('are left out of the initials, each of the API', () => {
		// What is read: a floor under it.
		expect(API_FORMS.length).toBeGreaterThan(20);
		for (const form of API_FORMS) {
			expect(initials(`Muster Haus ${form.toUpperCase()}`), form).toBe('MH');
		}
	});
});
