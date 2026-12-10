// The kinds of facts the tests offer: the API's catalog as `openapi.json` names it
// (`x-identifier-kinds`), as `GET /fact-kinds` answers it.
import openapi from '../../../openapi.json';
import type { Capability, FactKind } from '#lib/fact-kinds.svelte.ts';
import type { IdentifierKind } from '#lib/identifiers.ts';

type Entry = Omit<FactKind, 'kind' | 'capabilities'> & { capabilities: Capability[] };

export const CATALOG: readonly FactKind[] = Object.entries(
	(openapi as unknown as { 'x-identifier-kinds': Record<string, Entry> })['x-identifier-kinds']
).map(([kind, entry]) => ({
	kind: kind as IdentifierKind,
	capabilities: entry.capabilities,
	contact: entry.contact,
	person: entry.person,
	person_only: entry.person_only,
	names_user: entry.names_user
}));
