import { describe, expect, it, onTestFinished, vi } from 'vitest';
import openapi from '../../openapi.json';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi } from '#lib/testing/api.ts';
import { unsaved } from '#lib/unsaved.svelte.ts';
import { mailSignInError, signInAtProvider } from './mail-sign-in.ts';

const CODES = (openapi as unknown as { 'x-mail-sign-in-errors': string[] })[
	'x-mail-sign-in-errors'
];

describe('mailSignInError', () => {
	it('has a text of its own for every code of the API', () => {
		expect(CODES).toContain('not_lasting');
		expect(new Set(CODES.map(mailSignInError)).size).toBe(CODES.length);
		expect(CODES.map(mailSignInError)).not.toContain(null);
	});

	it('ignores anything else', () => {
		expect(mailSignInError(null)).toBeNull();
		expect(mailSignInError('<script>')).toBeNull();
	});
});

describe('signInAtProvider', () => {
	it('leaves for the provider without a question: the dialog is stored by then', async () => {
		const provider = 'https://login.example.test/authorize?state=x';
		let asks = true;
		const assign = vi.fn(() => void (asks = !unsaved.leaving));
		vi.stubGlobal('location', { ...window.location, assign });
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/mailboxes/m1/oauth/sign-in': () => ({ authorization_url: provider })
			})
		);
		onTestFinished(() => unsaved.arrived());
		expect(await signInAtProvider('m1', () => true)).toBe(true);
		expect(assign).toHaveBeenCalledExactlyOnceWith(provider);
		expect(asks).toBe(false);
	});

	it('sends the browser to a web address only', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/mailboxes/m1/oauth/sign-in': () => ({
					authorization_url: 'javascript:alert(1)'
				})
			})
		);
		await expect(signInAtProvider('m1', () => true)).rejects.toThrow(m.mail_sign_in_bad_url());
	});
});
