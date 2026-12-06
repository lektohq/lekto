/**
 * Names of master data (contacts, document types, tags, a contact's other spellings) are unique
 * regardless of case and surrounding spaces, as the API compares them (`name_key` in
 * `core/domain/validation.py`). Two names with one key are the same name: what a picker offers
 * to make, what a check proposed and is made by now, a spelling typed twice.
 */

/**
 * The key a name is compared by: the API's `strip().casefold()`, as near as JavaScript comes
 * without tables of its own. Upper case and back folds what lower case alone keeps apart ("ß"
 * and "ss", "ﬁ" and "fi", the long "ſ"), the capital "ẞ" and the final "ς" are folded by hand,
 * and neither step depends on the browser's language. Not covered: the dotless "ı" (casefold
 * keeps it, here it becomes "i"), the Cherokee letters (casefold turns them into capitals),
 * letters the two sides know from different versions of Unicode, and the separators U+001C to
 * U+001F and U+0085, which Python strips and JavaScript does not (U+FEFF the other way round).
 * Where the two differ, the API decides: it refuses a second name of one key (409).
 */
export function nameKey(name: string): string {
	return name.trim().toUpperCase().toLowerCase().replaceAll('ß', 'ss').replaceAll('ς', 'σ');
}
