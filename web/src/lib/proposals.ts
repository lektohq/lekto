/**
 * The names proposed for master data (`/proposals`): who may not create a contact, document type
 * or document tag proposes its name for a document; who may create the kind lists, rejects or
 * creates it, and Lekto then sets it in the documents of the proposal where they hold none
 * (docs/use/master-data.md, "Proposals").
 *
 * Why it is built so: `.knowledge/plans/roles-and-proposals.md`.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { components } from '#lib/api/schema.ts';
import { formatList } from '#lib/i18n.ts';
import type { Right } from '#lib/token-rights.ts';
import { userName, type UserName } from '#lib/masterdata.svelte.ts';
import { nameKey } from '#lib/name-key.ts';
import { m } from '#lib/paraglide/messages.js';

export type Proposal = components['schemas']['ProposalOut'];
export type ProposalKind = components['schemas']['ProposalKind'];
export type ProposalStatus = components['schemas']['ProposalStatus'];

export const PROPOSAL_KINDS = [
	'contact',
	'document_type',
	'tag'
] as const satisfies readonly ProposalKind[];

/** Characters of a rejection's note. */
export const MAX_PROPOSAL_NOTE = 500;

/** Who sees the proposals of a kind and decides them: who may create it. */
export const PROPOSAL_RIGHTS: Record<ProposalKind, Right> = {
	contact: 'manage:contacts_create',
	document_type: 'manage:document_types_create',
	tag: 'manage:tags_create'
};

/** The kinds `may` lets the caller decide (create). */
export function decidedKinds(may: (right: Right) => boolean): ProposalKind[] {
	return PROPOSAL_KINDS.filter((kind) => may(PROPOSAL_RIGHTS[kind]));
}

/** The kind a field of the document is proposed as: its contact, type or tags. */
export function kindOfField(key: string): ProposalKind | null {
	if (key === 'contact') return 'contact';
	if (key === 'document_type') return 'document_type';
	if (key === 'tags') return 'tag';
	return null;
}

/** The kind's name ("Kontakt"). */
export function kindLabel(kind: ProposalKind): string {
	if (kind === 'contact') return m.proposal_kind_contact();
	if (kind === 'document_type') return m.proposal_kind_document_type();
	return m.proposal_kind_tag();
}

/** The proposals of the kinds the caller may create (none if they may create none), the
 * latest first; open ones unless `status` says. */
export function listProposals(status: ProposalStatus = 'open'): Promise<Proposal[]> {
	return unwrap(api.GET('/api/v1/proposals', { params: { query: { status } } }));
}

/** The proposals made for a document the caller reads, of every status. */
export function documentProposals(document: string): Promise<Proposal[]> {
	return unwrap(api.GET('/api/v1/proposals', { params: { query: { document_id: document } } }));
}

/** Proposes `name` as a new `kind` for `document`, which the caller edits. */
export function propose(kind: ProposalKind, name: string, document: string): Promise<Proposal> {
	return unwrap(
		api.POST('/api/v1/proposals', { body: { kind, name: name.trim(), document_id: document } })
	);
}

/** Rejects a proposal with a note for its proposers. */
export function reject(id: string, note: string): Promise<Proposal> {
	return unwrap(
		api.POST('/api/v1/proposals/{id}/reject', {
			params: { path: { id } },
			body: { note: note.trim() }
		})
	);
}

/** The proposal of `kind` named `name` among `proposals` that waits or was rejected, if any:
 * regardless of case and of runs of white space, as the API keeps one proposal per name. A done
 * one is no more of the name: it was created, under it or another. */
export function proposalNamed(
	proposals: readonly Proposal[],
	kind: ProposalKind,
	name: string
): Proposal | undefined {
	const key = proposalKey(name);
	return proposals.find(
		(item) => item.kind === kind && item.status !== 'done' && proposalKey(item.name) === key
	);
}

/** The key a proposal's name is one by: `nameKey` of it on one line, as the API keeps it. */
export function proposalKey(name: string): string {
	return nameKey(name.replace(/\s+/g, ' '));
}

/** The proposal of `kind` that created `value` (done), if any. */
export function proposalMade(
	proposals: readonly Proposal[],
	kind: ProposalKind,
	value: unknown
): Proposal | undefined {
	return proposals.find(
		(item) => item.kind === kind && item.status === 'done' && item.made_id === value
	);
}

/** Who proposed it, by name, the first first. */
export function proposers(proposal: Proposal, users: readonly UserName[]): string {
	return formatList(proposal.proposed_by.map((id) => userName(users, id)));
}

/** Who proposed it for `document`: the caller ("Dir") or by name. */
export function proposerAt(
	proposal: Proposal,
	document: string,
	users: readonly UserName[],
	me: string | undefined
): { mine: boolean; name: string; at: string } {
	const item = proposal.documents.find((entry) => entry.document_id === document);
	const by = item?.proposed_by ?? proposal.proposed_by[0];
	return {
		mine: by === me,
		name: userName(users, by),
		at: item?.proposed_at ?? proposal.proposed_at
	};
}

/** The proposals the caller decides, counted by kind. */
export function countByKind(proposals: readonly Proposal[]): Record<ProposalKind, number> {
	const counts: Record<ProposalKind, number> = { contact: 0, document_type: 0, tag: 0 };
	for (const item of proposals) counts[item.kind] += 1;
	return counts;
}
