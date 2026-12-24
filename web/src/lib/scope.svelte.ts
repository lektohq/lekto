/**
 * The reach of the lists for admins: their own documents, inbox and rules, or those of all
 * users. A setting of this browser, from the user menu; kept across sign-ins. The API decides
 * who may ask for all users (`all_users`); for anyone but an admin the setting counts as off.
 */
import { canListAllUsers } from '#lib/permissions.ts';
import { session } from '#lib/session.svelte.ts';
import { STORED, store, stored } from '#lib/stored.ts';

class Scope {
	#chosen = $state(stored(STORED.allUsers) === '1');

	/** Whether the lists cover all users: an admin chose so. */
	get allUsers(): boolean {
		return this.#chosen && canListAllUsers(session.user);
	}

	/** The query parameter of the API: present only when on. */
	get query(): true | undefined {
		return this.allUsers || undefined;
	}

	set(allUsers: boolean): void {
		this.#chosen = allUsers;
		store(STORED.allUsers, allUsers ? '1' : null);
	}
}

export const scope = new Scope();
