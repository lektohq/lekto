// The German texts follow `DESIGN.md` ("Texts"): they address the user with the polite "Du" with
// a capital D, never with "Sie" and never with a lowercase "du", a form is saved with
// "Speichern", not "Sichern", and a value that tells who is a "Kennung", not a "Nummer"
// ("Fakt, Kennung, Nummer").
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { describe, expect, it } from 'vitest';
import de from '../messages/de.json';

const catalogue: Record<string, string> = de;

const FORMAL = /\b(Sie|Ihr|Ihre|Ihren|Ihrem|Ihrer|Ihres|Ihnen)\b/;
const LOWERCASE_INFORMAL =
	/\b(du|dich|dir|dein|deine|deinen|deinem|deiner|deines|deins|euch|euer|eure|euren|eurem|eurer)\b/;
// The button word, not "sichern" in a sentence ("Jetzt sichern").
const SICHERN = /\bSichern\b/;
// Create is "Anlegen" (DESIGN.md, "Words"); "erstellen" only where nothing is created by a button.
const ERSTELLEN = /\b[Ee]rstellen\b/;
const ERSTELLEN_ALLOWED = new Set(['reason_archive_not_pdfa']);

// Keys whose "Sie"/"Ihr" is not an address of the user. This list may only shrink.
const FORMAL_ALLOWED = new Set([
	// The heading „Ihr Schreiben vom“ as it stands in a letter.
	'identifier_kind_letter_date'
]);

// One thing has one name (DESIGN.md, "Words"): the words that were used
// beside it stay out.
const OTHER_WORDS: Record<string, RegExp> = {
	'a paused webhook is "pausiert"': /Webhook[^.]*\b(aus|ab)geschaltet\b/,
	'the model that reads page images is the "VLM"': /\bBildmodell/,
	'what a rule or a webhook fills in is a "Template"': /\bVorlagen?\b/,
	'it is "das Token"': /\b([Dd]er|[Dd]ieser|[Dd]iesen|[Dd]en|[Ee]inen|[Kk]einen) (API-)?Token\b/,
	'the second step of a sign-in is the "zweite Faktor"': /Zwei-Faktor/,
	'the channel is "Web"': /Web-Oberfläche/
};

// "Nummer" alone, not in a compound ("Kundennummer"): only for the numbers of a document as
// a whole (their card, the filter, a rule's condition); one that tells who is a "Kennung".
const NUMBER = /\bNummer(n)?\b/;
const NUMBER_ALLOWED = new Set([
	'facts_numbers',
	'filter_fact',
	'filter_fact_add',
	'facet_facts',
	'rule_field_fact'
]);

function keys(): string[] {
	return Object.keys(catalogue).filter((key) => key !== '$schema');
}

function matching(pattern: RegExp, allowed: Set<string> = new Set()): string[] {
	return keys().filter((key) => !allowed.has(key) && pattern.test(catalogue[key]));
}

describe('German texts', () => {
	it('address the user without "Sie"', () => {
		expect(matching(FORMAL, FORMAL_ALLOWED)).toEqual([]);
	});

	it('write Du, Dich, Dir and Dein with a capital letter', () => {
		expect(matching(LOWERCASE_INFORMAL)).toEqual([]);
	});

	it('say "Speichern", not "Sichern"', () => {
		expect(matching(SICHERN)).toEqual([]);
	});

	it('say "Anlegen", not "erstellen"', () => {
		expect(matching(ERSTELLEN, ERSTELLEN_ALLOWED)).toEqual([]);
	});

	it.each(Object.entries(OTHER_WORDS))('give one thing one name: %s', (_rule, other) => {
		expect(matching(other)).toEqual([]);
	});

	it('name a channel the same wherever it stands', () => {
		for (const channel of ['web', 'api', 'migration', 'mail']) {
			expect(catalogue[`automation_channel_${channel}`]).toBe(catalogue[`rule_channel_${channel}`]);
		}
		expect(catalogue.origin_channel_mail).toBe(catalogue.rule_channel_mail);
	});

	it('keep allowlisted keys that still need it', () => {
		const needless = [...FORMAL_ALLOWED].filter(
			(key) => !(key in catalogue) || !FORMAL.test(catalogue[key])
		);
		expect(needless).toEqual([]);
	});

	it('call a value that tells who a "Kennung", not a "Nummer"', () => {
		expect(matching(NUMBER, NUMBER_ALLOWED)).toEqual([]);
	});

	it('names the choice of what a condition looks at unlike any of its options', () => {
		// "Bezug" is the relation (DESIGN.md, glossary), one of the options; the choice is "Worauf".
		const options = keys().filter((key) => key.startsWith('rule_field_'));
		expect(options.length).toBeGreaterThan(5);
		expect(options.map((key) => catalogue[key])).not.toContain(catalogue.rule_condition_subject);
	});

	it('notice a formal or lowercase address', () => {
		expect(FORMAL.test('Melden Sie sich an.')).toBe(true);
		expect(FORMAL.test('Ihr Konto ist verknüpft.')).toBe(true);
		expect(LOWERCASE_INFORMAL.test('Bitte melde dich an.')).toBe(true);
		expect(LOWERCASE_INFORMAL.test('Nur du')).toBe(true);
		expect(LOWERCASE_INFORMAL.test('Bitte melde Dich an. Dein Konto, Deine Spaces.')).toBe(false);
		expect(FORMAL.test('Die Dokumente ihres Eingangs')).toBe(false);
		expect(SICHERN.test('Sichern')).toBe(true);
		expect(SICHERN.test('Speichern')).toBe(false);
		expect(NUMBER.test('Eigene Nummern')).toBe(true);
		expect(NUMBER.test('Kunden- und Vertragsnummer')).toBe(false);
	});
});
