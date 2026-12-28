/**
 * Builders for tests of documents and the inbox, and a fake of the API that answers by method
 * and path.
 */
import { fieldId } from '#lib/check-fields.ts';
import type { components } from '#lib/api/schema.ts';
import { nodeState } from '#lib/testing/pipeline.ts';
import { reasonOf } from '#lib/testing/reasons.ts';

type Document = Required<components['schemas']['DocumentDetails']>;
type Listed = Required<components['schemas']['ListedDocument']>;
type InboxItem = components['schemas']['InboxItemOut'];
type InboxTab = components['schemas']['InboxTab'];
type Summary = components['schemas']['InboxSummaryOut'];
type Processing = components['schemas']['Processing'];

export const OWNER = 'user-1';

/** The state of a document's processing; without `nodes`, received and at the text recognition:
 * that one runs where `status` is `processing`, else it is done. */
export function processingOf({
	status = 'completed',
	run = 1,
	vision = false,
	nodes
}: Partial<Processing> = {}): Processing {
	const untimed = { started_at: null, finished_at: null };
	return {
		status,
		run,
		vision,
		nodes: nodes ?? [
			nodeState('receive', 'ok', 'done', untimed),
			status === 'processing'
				? nodeState('ocr', null, 'running', untimed)
				: nodeState('ocr', 'ok', 'done', untimed)
		]
	};
}

export function documentOf(changes: Partial<Document> = {}): Document {
	return {
		id: 'doc-1',
		title: 'Stromrechnung',
		original_filename: 'scan.pdf',
		media_type: 'application/pdf',
		channel: 'web',
		sha256: 'a'.repeat(64),
		uploaded_by: OWNER,
		space_id: 'space-1',
		access: 'edit',
		contact_id: null,
		document_type_id: null,
		topic_id: null,
		tag_ids: [],
		document_date: null,
		fields: {},
		lane: 'green',
		confirmable:
			changes.lane === 'yellow' || changes.lane === 'red' || (changes.reviews?.length ?? 0) > 0,
		first_lane: null,
		page_count: 1,
		confirmed_at: null,
		space_confirmed_at: null,
		processing: processingOf({ status: changes.lane === null ? 'processing' : 'completed' }),
		reviews: [],
		resubmission: null,
		retention: null,
		hidden: null,
		trash: null,
		created_at: '2026-10-18T08:00:00Z',
		updated_at: '2026-10-18T08:00:00Z',
		...changes
	};
}

export function listedOf(changes: Partial<Listed> = {}): Listed {
	return { ...documentOf(changes), in_inbox: false, ...changes };
}

type SearchPage = components['schemas']['SearchResultPage'];

/** A page of the search by words that found these documents, all there are; nothing of their
 * text. */
export function searchPageOf(found: Listed[] = [], changes: Partial<SearchPage> = {}): SearchPage {
	const total = changes.estimated_total ?? found.length;
	return {
		items: found.map((document) => ({ document, score: 0.9, snippet: [] })),
		estimated_total: total,
		total_at_least: false,
		word_total: total,
		next_offset: null,
		semantic: false,
		mode: 'words',
		reason: null,
		meaning_pending: false,
		...changes
	};
}

const LANES: Record<InboxTab, Document['lane']> = {
	new: 'green',
	review: 'yellow',
	intervene: 'red',
	processing: null,
	done: 'green'
};

/** A document of the inbox under `tab`; done ones seen by the owner unless `done` says. */
export function inboxItem(
	tab: InboxTab,
	document: Partial<Document> = {},
	extra: Partial<InboxItem> = {}
): InboxItem {
	return {
		document: documentOf({ lane: LANES[tab], ...document }),
		tab,
		group: GROUPS[tab],
		open: [],
		done:
			tab === 'done'
				? { how: 'seen', at: '2026-10-18T09:30:00Z', by: OWNER, via_token: null }
				: null,
		...extra
	};
}

/** The group an inbox item stands in under its tab; a yellow one without a question: other. */
const GROUPS: Record<InboxTab, InboxItem['group']> = {
	new: 'new',
	review: 'other',
	intervene: 'intervene',
	processing: 'processing',
	done: null
};

/** The summary of an inbox with these counts; open and the worst lane follow from them. */
export function summaryOf(counts: Partial<Summary> = {}): Summary {
	const base = { new: 0, review: 0, intervene: 0, processing: 0, done: 0, ...counts };
	return {
		...base,
		open: base.new + base.review + base.intervene + base.processing,
		worst_lane: base.intervene ? 'red' : base.review ? 'yellow' : base.new ? 'green' : null,
		groups: {},
		...counts
	};
}

/** What an upload answers with: the document it became, still to be processed. */
export function acceptedOf(id: string): components['schemas']['DocumentAccepted'] {
	return { id, status_url: `/api/v1/documents/${id}` };
}

/** What saving a document answers with: the document as it is now, no rule set off by it. */
export function changedOf(
	document: components['schemas']['DocumentDetails'],
	rules: components['schemas']['DocumentChanged']['rules'] = null
): components['schemas']['DocumentChanged'] {
	return { ...document, rules };
}

type StreamDocument = components['schemas']['StreamDocumentOut'];
type StreamLane = components['schemas']['StreamLaneOut'];

/** A document that stands on `day`: without a date of its own and received on another day, so
 * only the day the API names puts it there. */
export function streamDocumentOf(
	id: string,
	day: string,
	changes: Partial<StreamDocument> = {}
): StreamDocument {
	return {
		id,
		title: id,
		document_date: null,
		created_at: '2020-01-15T10:00:00Z',
		day,
		contact_id: 'c1',
		document_type_id: 't1',
		lane: 'green',
		...changes
	};
}

/** A lane of the stream: the series of these documents, of the contact `c1` and the type `t1`. */
export function laneOf(
	documents: StreamDocument[] = [],
	changes: Partial<StreamLane> = {}
): StreamLane {
	return {
		kind: 'series',
		documents,
		contact_id: 'c1',
		document_type_id: 't1',
		number: null,
		target: null,
		expected: null,
		parent: null,
		joins: null,
		folded: false,
		...changes
	};
}

type Operation = components['schemas']['BulkOperationOut'];

/** The action `op-1` on many: two documents to confirm, queued; `done` with all of them, what it
 * neither found so nor skipped changed. */
export function operationOf(changes: Partial<Operation> = {}): Operation {
	const { status = 'queued', total = 2, unchanged = 0, skipped = [] } = changes;
	const { done = status === 'done' ? total : 0 } = changes;
	return {
		id: 'op-1',
		kind: 'confirm',
		status,
		total,
		done,
		changed: Math.max(0, done - unchanged - skipped.length),
		unchanged,
		skipped,
		error: null,
		created_at: '2026-10-28T12:00:00Z',
		finished_at: status === 'done' ? '2026-10-28T12:00:05Z' : null,
		...changes
	};
}

type Resubmission = components['schemas']['ResubmissionOut'];
type Retention = components['schemas']['RetentionOut'];
type Trash = Required<components['schemas']['TrashOut']>;
type RuleReview = components['schemas']['RuleReviewOut'];

/** To be kept for so many years from the end of the year of the document's date. */
export function keptFor(years: number): Required<components['schemas']['DateTriggerSchema']> {
	return {
		base: 'document_date',
		field_id: null,
		bound: null,
		shift: { count: years, unit: 'years' },
		end_of: 'year'
	};
}

/** A resubmission on 15 January 2026, set by the owner a week before, with a note. */
export function resubmissionOf(changes: Partial<Resubmission> = {}): Resubmission {
	return {
		day: '2026-01-15',
		note: 'Zahlung prüfen',
		set_at: '2026-01-08T09:00:00Z',
		set_by: OWNER,
		rule_id: null,
		...changes
	};
}

/** Why a document lies in the trash: its owner deleted it on 9 December 2026, and it goes for
 * good on 8 January 2027. */
export function trashOf(changes: Partial<Trash> = {}): Trash {
	return {
		trashed_at: '2026-12-09T10:00:00Z',
		trashed_by: OWNER,
		reason: 'deleted',
		merged_into: null,
		split_into: [],
		purge_at: '2027-01-08T10:00:00Z',
		...changes
	};
}

/** A retention date from the period of the document type `invoice`. */
export function retentionOf(changes: Partial<Retention> = {}): Retention {
	return {
		until: '2036-12-31',
		kept_for_good: false,
		origin: 'document_type',
		source_id: 'invoice',
		set_by: null,
		set_at: null,
		...changes
	};
}

/** The review the rule `Frist` asked for with a text of its own: "Kündigungsfrist endet". */
export function ruleReviewOf({
	text = 'Kündigungsfrist endet',
	rule = 'Frist',
	...changes
}: { text?: string; rule?: string } & Partial<RuleReview> = {}): RuleReview {
	return {
		reason: reasonOf('text', { text }, { rule }),
		rule_id: 'r1',
		version: 3,
		since: '2027-03-17T06:00:00Z',
		by_resubmission: false,
		...changes
	};
}

type Files = components['schemas']['DocumentFilesOut'];
type Version = Files['versions'][number];
type Metadata = components['schemas']['FileMetadataOut'];

/** The version `number` of a document's file: a PDF, as received, the current one. */
export function versionOf(number = 1, changes: Partial<Version> = {}): Version {
	return {
		number,
		current: true,
		original_filename: 'scan.pdf',
		media_type: 'application/pdf',
		kind: 'received',
		created_at: '2026-10-15T08:00:00Z',
		created_by: null,
		detail: {},
		origin: null,
		...changes
	};
}

/** What a PDF of one page says about itself: no entries, no conformance to PDF/A. */
export function metadataOf(changes: Partial<Metadata> = {}): Metadata {
	return {
		format: 'PDF',
		pdf_version: '1.7',
		pdfa: null,
		pages: 1,
		width: null,
		height: null,
		dpi: null,
		entries: [],
		...changes
	};
}

/** The files of a document as received: one PDF, its first version, no archive copy. */
export function filesOf(overrides: Partial<Files> = {}): Files {
	return {
		added: '2026-10-15T08:00:00Z',
		modified: '2026-10-15T08:00:00Z',
		original_filename: 'scan.pdf',
		media_type: 'application/pdf',
		page_count: 1,
		original: { size: 12345, sha256: '0'.repeat(64), metadata: null },
		archive: null,
		versions: [versionOf()],
		...overrides
	};
}

type Lens = components['schemas']['LensOut'];

/** A filter of a lens that filters nothing. */
export const NO_LENS_FILTER: Lens['filter'] = {
	contact_ids: [],
	document_type_ids: [],
	contact_group_ids: [],
	document_type_group_ids: [],
	topic_ids: [],
	tag_ids: [],
	space_ids: [],
	field_id: null,
	field_from: null,
	field_to: null,
	document_date_from: null,
	document_date_to: null,
	document_period: null,
	facts: [],
	not_contact_ids: [],
	not_document_type_ids: [],
	not_contact_group_ids: [],
	not_document_type_group_ids: [],
	not_topic_ids: [],
	not_tag_ids: [],
	not_space_ids: [],
	without: [],
	in_inbox: null,
	hidden: 'false',
	expired: null,
	resubmission: null,
	conditions: null,
	conditions_ref: null
};

/** The lens `l1` "Zu bezahlen" in a grid, without words, sort or filter unless given. */
export function lensOf(
	parts: Omit<Partial<Lens>, 'filter'> & { filter?: Partial<Lens['filter']> } = {}
): Lens {
	const { filter, ...rest } = parts;
	return {
		id: 'l1',
		name: 'Zu bezahlen',
		position: 0,
		query: null,
		sort: null,
		sort_field_id: null,
		grouping: 'none',
		layout: 'grid',
		card_field_ids: [],
		due_field_id: null,
		created_at: '2026-10-20T10:00:00Z',
		updated_at: '2026-10-20T10:00:00Z',
		...rest,
		filter: { ...NO_LENS_FILTER, ...filter }
	};
}

type OpenNode = Required<InboxItem['open'][number]>;
type FieldCheck = Required<OpenNode['fields'][number]>;

type Candidate = components['schemas']['CandidateOut'];
type CandidateSource = Required<Candidate['sources'][number]>;

/** What `signal` says about a value: it names it, without a score or a quote. */
export function sourceOf(
	signal: CandidateSource['signal'],
	changes: Partial<CandidateSource> = {}
): CandidateSource {
	return {
		signal,
		names: true,
		score: null,
		threshold: null,
		similarity: null,
		votes: null,
		found: null,
		quote: null,
		identifiers: [],
		documents: [],
		named_in_text: false,
		recipient: false,
		...changes
	};
}

/** A value the signals propose, contradicted only where `changes` says so. */
export function candidateOf(
	value: unknown,
	label: string,
	sources: Candidate['sources'] = [],
	changes: Partial<Candidate> = {}
): Candidate {
	return { value, label, contradicted: false, sources, ...changes };
}

/** The question a check of `field` asks in the inbox (`question_of` in `domain/inbox.py`). */
function questionOf(field: string): FieldCheck['question'] {
	if (fieldId(field) !== null) return 'fields';
	const own = ['document_date', 'contact', 'topic', 'document_type', 'space', 'title', 'review'];
	return own.includes(field) ? (field as FieldCheck['question']) : 'other';
}

/** The check of `field` when nothing is open: sure, without a quote, a suggestion or another
 * candidate. */
export function checkOf(field: string, changes: Partial<FieldCheck> = {}): FieldCheck {
	return {
		field,
		question: questionOf(field),
		outcome: 'ok',
		confidence: 1,
		reason: null,
		reasons: [],
		proposed: null,
		evidence: null,
		value: null,
		suggestion: null,
		new_name: null,
		quote_shows_value: null,
		locations: [],
		candidates: [],
		label: null,
		unseen_by: [],
		...changes
	};
}

/** An uncertain check of `field` with its reason in words. */
export function openCheck(
	field: string,
	reason: string | null,
	changes: Partial<FieldCheck> = {}
): FieldCheck {
	return checkOf(field, { outcome: 'uncertain', confidence: 0.4, reason, ...changes });
}

/** An open node: uncertain with `fields`, unless `changes` says that it failed. */
export function openNode(
	node: OpenNode['node'],
	reason: string | null,
	fields: OpenNode['fields'] = [],
	changes: Partial<OpenNode> = {}
): OpenNode {
	return { node, outcome: 'uncertain', reason, reasons: [], fields, ...changes };
}

type Review = components['schemas']['ReviewOut'];
type NodeReview = Required<Review['nodes'][number]>;

/** What `node` checked in its latest run, all of it sure. */
export function nodeReviewOf(
	node: NodeReview['node'],
	fields: NodeReview['fields'] = [],
	changes: Partial<NodeReview> = {}
): NodeReview {
	return {
		node,
		run: 1,
		outcome: 'ok',
		reason: null,
		reasons: [],
		model_version: 'qwen3:8b',
		truncated: false,
		fields,
		...changes
	};
}

/** The review of a document: nothing open, nothing checked. */
export function reviewOf(changes: Partial<Review> = {}): Review {
	return { document: documentOf(), open: [], nodes: [], ...changes };
}
