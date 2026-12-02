/**
 * What the signals proposed for a field (contact, document type, tags) and what each signal
 * said about a value, as chips in the review and behind the info icon of a green field.
 */
import type { components } from '#lib/api/schema.ts';
import { BASE } from '#lib/base.ts';
import { formatNumber, formatPercent } from '#lib/i18n.ts';
import { labelOfKind } from '#lib/identifiers.ts';
import { m } from '#lib/paraglide/messages.js';

export type Candidate = components['schemas']['CandidateOut'];
export type CandidateSource = components['schemas']['CandidateSourceOut'];
type Check = components['schemas']['FieldCheckOut'];

export interface SourceChip {
	text: string;
	/** It counts for the judge: a signal sure of the value, or evidence in the text. */
	strong: boolean;
	/** The passage the language model quoted. */
	quote: string | null;
	/** What the value means where it is no probability (the language model's). */
	note: string | null;
	/** Similar documents that carry the value. */
	documents: string[];
}

const percent = formatPercent;
const similarity = (value: number) =>
	formatNumber(value, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const given = (value: number | null | undefined): value is number =>
	value !== null && value !== undefined;

/**
 * The chips of one signal's say: one, or one per thing it measured (the language model, how well
 * the name it read matches; the votes of the similar documents, their highest similarity), for
 * the facts one per identifier and the name: none wider than a card on a phone. They tell the
 * measured value and, where the signal names a value from a threshold on, the threshold: the
 * classifier's probability, how well the name matches (the model gives no probability of its
 * own), the highest similarity. Older checks without them keep the shorter say.
 */
export function sourceChips(source: CandidateSource): SourceChip[] {
	const chip = (text: string, strong = source.names): SourceChip => ({
		text,
		strong,
		quote: null,
		note: null,
		documents: []
	});
	const { score, threshold } = source;
	switch (source.signal) {
		case 'signal_llm': {
			const model = { ...chip(m.candidate_llm()), quote: source.quote ?? null };
			if (!given(score)) return [model];
			const text = given(threshold)
				? m.candidate_llm_match({ score: percent(score), threshold: percent(threshold) })
				: m.candidate_llm_similar({ score: percent(score) });
			return [model, { ...chip(text), note: m.candidate_llm_note() }];
		}
		case 'signal_classifier':
			return [
				chip(
					given(threshold)
						? m.candidate_classifier_threshold({
								score: percent(score ?? 0),
								threshold: percent(threshold)
							})
						: m.candidate_classifier({ score: percent(score ?? 0) })
				)
			];
		case 'signal_neighbours': {
			const votes = {
				...chip(m.candidate_neighbours({ votes: source.votes ?? 0, found: source.found ?? 0 })),
				documents: source.documents ?? []
			};
			return given(source.similarity)
				? [votes, chip(m.candidate_similarity({ similarity: similarity(source.similarity) }))]
				: [votes];
		}
		case 'signal_facts':
			return [
				...(source.identifiers ?? []).map((kind) =>
					chip(m.candidate_identifier({ kind: labelOfKind(kind) }), true)
				),
				...(source.named_in_text ? [chip(m.candidate_named(), true)] : [])
			];
	}
}

/**
 * The candidates behind a checked value: the one it took for a contact or type, those of
 * the tags set; none if the check has no candidates (other fields, older checks).
 */
export function chosen(check: Check): Candidate[] {
	const value = check.value;
	const candidates = check.candidates ?? [];
	if (Array.isArray(value)) return candidates.filter((item) => value.includes(item.value));
	return value === null || value === undefined
		? []
		: candidates.filter((item) => item.value === value);
}

/** A value a field offers by its name (a contact, a document type). */
export interface Known {
	value: string;
	label: string;
}

/** A name as the API compares names of master data: regardless of case and surrounding spaces. */
const nameKey = (name: string) => name.trim().toLocaleLowerCase();

/** What of `known` is named `name`, if anything is. */
export function namedAs<T extends Known>(known: readonly T[], name: string): T | undefined {
	const key = nameKey(name);
	return known.find((entry) => nameKey(entry.label) === key);
}

/**
 * `candidates` with each that did not exist yet (no value: a name the language model read) as
 * the one of `known` named so by now: the check knows it only by its name, which an admin may
 * have made since (from its offer, or elsewhere), and it is taken like any other then.
 */
export function resolveNew(candidates: readonly Candidate[], known: readonly Known[]): Candidate[] {
	return candidates.map((candidate) => {
		if (candidate.value !== null) return candidate;
		const found = namedAs(known, candidate.label);
		return found ? { ...candidate, value: found.value, label: found.label } : candidate;
	});
}

/**
 * Whether to mark a candidate as contradicted: a signal names it, and another signal named
 * another value against it. A candidate no signal names (a classifier's 29 %) is only listed:
 * nothing it says stands against anything.
 */
export function disputed(candidate: Candidate): boolean {
	return candidate.contradicted && (candidate.sources ?? []).some((source) => source.names);
}

export function documentHref(id: string): string {
	return `${BASE}/documents/${encodeURIComponent(id)}`;
}
