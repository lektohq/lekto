import { afterEach, describe, expect, it, vi } from 'vitest';
import { scope } from './scope.svelte.ts';
import { session, type User } from './session.svelte.ts';

const user = (role: 'admin' | 'user') => ({ id: 'u1', username: 'john', role }) as unknown as User;

afterEach(() => {
	scope.set(false);
	session.clear();
});

describe('the scope setting', () => {
	it('covers all users for an admin who chose so, and is kept in this browser', () => {
		session.user = user('admin');
		expect(scope.allUsers).toBe(false);
		scope.set(true);
		expect(scope.allUsers).toBe(true);
		expect(scope.query).toBe(true);
		expect(localStorage.getItem('lekto.scope.all-users')).toBe('1');
		scope.set(false);
		expect(scope.query).toBeUndefined();
		expect(localStorage.getItem('lekto.scope.all-users')).toBeNull();
	});

	it('is still chosen after the page is loaded anew', async () => {
		scope.set(true);
		vi.resetModules();
		const loaded = await import('./scope.svelte.ts');
		const fresh = await import('./session.svelte.ts');
		fresh.session.user = user('admin');
		expect(loaded.scope.allUsers).toBe(true);
	});

	it('counts as off for anyone but an admin', () => {
		session.user = user('admin');
		scope.set(true);
		session.user = user('user');
		expect(scope.allUsers).toBe(false);
		expect(scope.query).toBeUndefined();
	});
});
