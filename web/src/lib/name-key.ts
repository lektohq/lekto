/**
 * Names of master data (contacts, document types, tags, a contact's other spellings) are unique
 * regardless of case and surrounding spaces, as the API compares them (`name_key` in
 * `core/domain/validation.py`). Two names with one key are the same name: what a picker offers
 * to make, what a check proposed and is made by now, a spelling typed twice.
 */

/** The key a name is compared by. */
export function nameKey(name: string): string {
	return name.trim().toLocaleLowerCase();
}
