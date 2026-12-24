import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';

/** The names of what is proposed ("Kontakt"), for the pages and the service worker, which
 * passes the language of the device. */
export const PROPOSAL_KIND_LABELS = {
	contact: m.proposal_kind_contact,
	document_type: m.proposal_kind_document_type,
	tag: m.proposal_kind_tag
} as const satisfies Record<components['schemas']['ProposalKind'], () => string>;
