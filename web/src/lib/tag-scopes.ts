import type { TagScope } from '#lib/masterdata.svelte.ts';

/** How a tag is drawn (web/DESIGN.md, "Chips"): filled, a topic with an edge, a group outlined. */
export type TagLook = 'tag' | 'topic' | 'group';

/** What holds for every tag of a scope. */
export interface ScopeRules {
	/** They group contacts or document types: set by hand only, so nothing asks how. */
	group: boolean;
	/** A new one shows at documents unless told otherwise. */
	shown: boolean;
	/** They can keep their documents for a period. */
	retention: boolean;
}

/** The rules of each scope, as the core has them (`TagScope`, `RETENTION_SCOPES`):
 * `tag-scopes.json` is the list a test here and one of the backend hold them to. */
export const SCOPE_RULES: Record<TagScope, ScopeRules> = {
	document: { group: false, shown: true, retention: true },
	contact: { group: true, shown: false, retention: false },
	document_type: { group: true, shown: false, retention: true },
	topic: { group: false, shown: true, retention: false }
};

export function lookOf(scope: TagScope): TagLook {
	if (scope === 'topic') return 'topic';
	return SCOPE_RULES[scope].group ? 'group' : 'tag';
}
