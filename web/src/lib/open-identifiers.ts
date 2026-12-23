/** The open identifiers (`/identifiers/open`, admins): those learned at a contact, and the
 * suggestions, a domain that fits its contact's name and an IBAN for a person's profile;
 * confirming or rejecting them. */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { components } from '#lib/api/schema.ts';
import { BASE } from '#lib/base.ts';
import { ReasonError } from '#lib/errors.ts';
import { learnRefs } from '#lib/fact-refs.svelte.ts';
import { factFilter } from '#lib/facts.ts';

export type OpenIdentifier = components['schemas']['OpenIdentifierOut'];
export type OpenPage = components['schemas']['OpenPageOut'];
export type OpenCounts = components['schemas']['OpenCountsOut'];
export type OpenDetail = components['schemas']['OpenDetailOut'];
export type OpenDecision = components['schemas']['OpenDecisionIn'];
export type OpenOutcome = components['schemas']['OutcomeOut'];
export type OpenAction = OpenDecision['action'];

/** The key that tells an open identifier apart (its kind and normalised value). */
export function openKey(item: Pick<OpenIdentifier, 'kind' | 'value'>): string {
	return `${item.kind}:${item.value}`;
}

/** The documents that show it, in the documents list (a fact of its kind and value, by the
 * value's reference). */
export function documentsHref(item: Pick<OpenIdentifier, 'kind' | 'ref'>): string {
	return `${BASE}/documents?fact=${encodeURIComponent(factFilter(item.kind, item.ref))}`;
}

/** Learn from a `page` on its way the values of its items, for the labels of the documents'
 * filter they link to; passes it on. */
export function learnOpenRefs(page: Promise<OpenPage>): Promise<OpenPage> {
	return learnRefs(page, (found) => found.items);
}

/** Who it belongs to, as the list names it: the person of a suggestion, else its contact. */
export function targetName(item: Pick<OpenIdentifier, 'contacts' | 'person'>): string {
	return item.person?.name ?? item.contacts[0]?.name ?? '';
}

/** All open ones, under every source. */
export function openTotal(counts: OpenCounts): number {
	return counts.learned + counts.suggested;
}

export async function decide(decisions: OpenDecision[]): Promise<OpenOutcome[]> {
	return unwrap(api.POST('/api/v1/identifiers/open/decisions', { body: { decisions } }));
}

/** One decision; a ReasonError if it was not done. */
export async function decideOne(decision: OpenDecision): Promise<void> {
	const [outcome] = await decide([decision]);
	if (outcome && !outcome.done && outcome.reason) throw new ReasonError(outcome.reason);
}

export async function openCounts(): Promise<OpenCounts> {
	return unwrap(api.GET('/api/v1/identifiers/open/summary'));
}
