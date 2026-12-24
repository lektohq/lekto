import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import openapi from '../../openapi.json';
import { oidcErrorMessage } from './oidc-errors.ts';

const CODES = (openapi as unknown as { 'x-oidc-errors': string[] })['x-oidc-errors'];

describe('oidcErrorMessage', () => {
	it('has a text of its own for every code of the API', () => {
		expect(CODES).toContain('denied');
		expect(new Set(CODES.map(oidcErrorMessage)).size).toBe(CODES.length);
		expect(CODES.map(oidcErrorMessage)).not.toContain(null);
		expect(oidcErrorMessage('denied')).toBe(m.oidc_error_denied());
	});

	it('ignores anything else', () => {
		expect(oidcErrorMessage(null)).toBeNull();
		expect(oidcErrorMessage('<script>')).toBeNull();
	});
});
