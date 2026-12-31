import { describe, expect, it } from 'vitest';
import {
	chosen,
	disputed,
	namedAs,
	resolveNew,
	sourceChips,
	type CandidateSource
} from '#lib/candidates.ts';
import { m } from '#lib/paraglide/messages.js';
import { sourceOf, candidateOf, checkOf } from '#lib/testing/documents.ts';

describe('sourceChips', () => {
	it('stresses only what names the value', () => {
		const [model] = sourceChips(sourceOf('signal_llm', { names: false }));
		expect(model.strong).toBe(false);
	});

	it('names what each signal said, solid where it counts', () => {
		expect(sourceChips(sourceOf('signal_llm', { quote: 'Stadtwerke' }))).toEqual([
			{ text: m.candidate_llm(), strong: true, quote: 'Stadtwerke', note: null, documents: [] }
		]);
		expect(
			sourceChips(sourceOf('signal_llm', { names: false, score: 0.82 })).map((c) => c.text)
		).toEqual([m.candidate_llm(), m.candidate_llm_similar({ score: '82%' })]);
		expect(
			sourceChips(sourceOf('signal_classifier', { names: false, score: 0.5 }))[0]
		).toMatchObject({
			text: m.candidate_classifier({ score: '50%' }),
			strong: false
		});
		expect(
			sourceChips(sourceOf('signal_neighbours', { votes: 2, found: 3, documents: ['d1'] }))[0]
		).toMatchObject({ text: m.candidate_neighbours({ votes: 2, found: 3 }), documents: ['d1'] });
	});

	it('tells the measured value and the threshold it names a value from, a chip each', () => {
		const model = sourceChips(
			sourceOf('signal_llm', { score: 1, threshold: 0.9, quote: 'Muster' })
		);
		expect(model).toMatchObject([
			{ text: m.candidate_llm(), quote: 'Muster', note: null, strong: true },
			{
				text: m.candidate_llm_match({ score: '100%', threshold: '90%' }),
				quote: null,
				note: m.candidate_llm_note(),
				strong: true
			}
		]);
		expect(
			sourceChips(sourceOf('signal_classifier', { names: false, score: 0.77, threshold: 0.8 }))[0]
		).toMatchObject({
			text: m.candidate_classifier_threshold({ score: '77%', threshold: '80%' }),
			strong: false
		});
		expect(
			sourceChips(
				sourceOf('signal_neighbours', {
					names: false,
					votes: 3,
					found: 5,
					similarity: 0.8776,
					documents: ['d1']
				})
			)
		).toMatchObject([
			{ text: m.candidate_neighbours({ votes: 3, found: 5 }), documents: ['d1'] },
			{ text: m.candidate_similarity({ similarity: '0.88' }), documents: [] }
		]);
	});

	it('gives facts in the text a chip each: they are evidence', () => {
		const chips = sourceChips(
			sourceOf('signal_facts', {
				names: false,
				identifiers: ['iban', 'other'],
				named_in_text: true
			})
		);
		expect(chips.map((chip) => [chip.text, chip.strong])).toEqual([
			[m.candidate_identifier({ kind: m.identifier_kind_iban() }), true],
			[m.candidate_identifier({ kind: 'other' }), true],
			[m.candidate_named(), true]
		]);
	});
});

describe('chosen', () => {
	const candidate = (value: string | null) => candidateOf(value, String(value));
	const check = (value: unknown) =>
		checkOf('contact', { value, candidates: [candidate('a'), candidate('b'), candidate(null)] });

	it('is the candidate of the value, or those of the tags set', () => {
		expect(chosen(check('b')).map((item) => item.value)).toEqual(['b']);
		expect(chosen(check(['a', 'b'])).map((item) => item.value)).toEqual(['a', 'b']);
		expect(chosen(check(null))).toEqual([]);
		expect(chosen(checkOf('contact', { value: 'a' }))).toEqual([]);
	});
});

describe('disputed', () => {
	const named = (names: boolean) => sourceOf('signal_classifier', { names });
	const candidate = (contradicted: boolean, ...sources: CandidateSource[]) =>
		candidateOf('a', 'a', sources, { contradicted });

	it('marks a contradicted candidate only if a signal names it', () => {
		expect(disputed(candidate(true, named(true)))).toBe(true);
		expect(disputed(candidate(true, named(false)))).toBe(false); // 29 %: only listed
		expect(disputed(candidate(false, named(true)))).toBe(false);
	});
});

describe('resolveNew', () => {
	const known = [
		{ value: 'c-1', label: 'Muster Bank' },
		{ value: 'c-2', label: 'Muster Verkehrsbetriebe' }
	];

	it('takes a new name as the value named so by now, regardless of case and spaces', () => {
		expect(namedAs(known, ' muster verkehrsbetriebe ')).toBe(known[1]);
		expect(namedAs(known, 'Muster Versicherung')).toBeUndefined();
		const resolved = resolveNew(
			[
				candidateOf('c-1', 'Muster Bank'),
				candidateOf(null, 'MUSTER VERKEHRSBETRIEBE'),
				candidateOf(null, 'Muster Versicherung')
			],
			known
		);
		expect(resolved.map((item) => [item.value, item.label])).toEqual([
			['c-1', 'Muster Bank'],
			['c-2', 'Muster Verkehrsbetriebe'],
			[null, 'Muster Versicherung']
		]);
	});

	it('leaves a candidate with a value alone, also where another is called so by now', () => {
		const renamed = candidateOf('c-1', 'Muster Verkehrsbetriebe');
		expect(resolveNew([renamed], known)).toEqual([renamed]);
	});

	it('finds a name the API holds the same, also with a sharp s written as ss', () => {
		const made = [{ value: 'c-3', label: 'Muster Straßenbau' }];
		expect(namedAs(made, 'MUSTER STRASSENBAU')).toBe(made[0]);
		expect(resolveNew([candidateOf(null, 'MUSTER STRASSENBAU')], made)[0].value).toBe('c-3');
	});
});
