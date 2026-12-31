import { describe, expect, it, vi } from 'vitest';
import { fakeApi, masterData } from '#lib/testing/api.ts';
import { tagOf } from '#lib/testing/master-data.ts';
import { profileOf } from '#lib/testing/users.ts';
import { loadProfile, settingsTab } from './profile.ts';

describe('loadProfile', () => {
	it('brings the topics for the identifiers, no other tag', async () => {
		const tags = (['topic', 'document', 'contact', 'document_type'] as const).map((scope) =>
			tagOf({ id: scope, scope })
		);
		vi.stubGlobal(
			'fetch',
			fakeApi({ ...masterData({ tags }), 'GET /api/v1/auth/me/profile': () => profileOf() })
		);
		expect((await loadProfile(null)).topics).toEqual([tags[0]]);
	});
});

describe('settingsTab', () => {
	it('takes the tab from the address, else the first', () => {
		expect(settingsTab(new URLSearchParams('tab=identifiers'))).toBe('identifiers');
		expect(settingsTab(new URLSearchParams(''))).toBe('profile');
		expect(settingsTab(new URLSearchParams('tab=nonsense'))).toBe('profile');
	});

	it('shows the sign-in where linking an account came back with an error', () => {
		expect(settingsTab(new URLSearchParams('error=denied'))).toBe('sign-in');
		expect(settingsTab(new URLSearchParams('tab=tokens&error=denied'))).toBe('tokens');
	});
});
