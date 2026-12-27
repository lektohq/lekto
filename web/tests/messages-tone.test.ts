// The texts follow `DESIGN.md` ("Texts"): the German ones address the user with the polite "Du"
// with a capital D, never with "Sie" and never with a lowercase "du", a form is saved with
// "Speichern", not "Sichern", and a value that tells who is a "Kennung", not a "Nummer"
// ("Fakt, Kennung, Nummer"). In both languages one thing has one name, and a label named in
// quotes reads as the label does.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { describe, expect, it } from 'vitest';
import de from '../messages/de.json';
import en from '../messages/en.json';

const catalogue: Record<string, string> = de;
const english: Record<string, string> = en;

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
	'a rule, webhook, mailbox or folder is "aktiv" or "pausiert"':
		/\b(Regel|Webhook|Postfach|Ordner)\b[^.]*\b(aus|ab|ein)geschaltet\b/,
	'the model that reads page images is the "VLM"': /\bBildmodell|\bVision-Sprachmodell/,
	'what a rule or a webhook fills in is a "Template"': /\bVorlagen?\b/,
	'it is "das Token"': /\b([Dd]er|[Dd]ieser|[Dd]iesen|[Dd]en|[Ee]inen|[Kk]einen) (API-)?Token\b/,
	'the second step of a sign-in is the "zweite Faktor"': /Zwei-Faktor/,
	'one signs in with a "Benutzername", and is a "Nutzer"': /\bBenutzern?\b/,
	'the channel is "Web"': /Web-Oberfläche/,
	'a webhook has an "Inhaber"': /\bBesitzer/,
	'documents have a "Bezug"': /\bBeziehung/,
	'a person takes an "Entscheidung"': /\bEntscheids?\b/,
	'what Lekto does with a document is its "Verarbeitung"': /\bPipeline/,
	'the rules for mails and files are "Mail-Regel" and "Ordner-Regel"': /\b(Mail|Ordner)regel/
};
const OTHER_ENGLISH_WORDS: Record<string, RegExp> = {
	'a rule, webhook, mailbox or folder is "active" or "paused"':
		/\b(rule|webhook|mailbox|folder)\b[^.]*\bswitched (on|off)\b|\bswitch (rule|webhook|mailbox|folder)\b/i,
	'the model that reads page images is the "VLM"': /\bvision (language )?model/i,
	'the second step of a sign-in is the "second factor"': /\btwo-factor/i,
	'one signs in with a "username"': /\buser names?\b/i,
	'several persons are "people"': /\bpersons\b/i,
	'a value is "attached" to a contact': /\bpin(s|ned)?\b/i,
	'what Lekto does with a document is its "processing"': /\bpipeline/i
};

// "Nummer" alone, not in a compound ("Kundennummer"): never; what a document shows is a "Fakt",
// one that tells who a "Kennung". This list may only shrink.
const NUMBER = /\bNummer(n)?\b/;

// The texts whose quotes are no labels of the UI: an example, what a phone or a browser shows,
// the words of a letter, what the rule for holders says. This list may only shrink.
const NO_LABELS = new Set([
	'field_def_description_hint',
	'holders_cases_learned_rejected',
	'holders_cases_refused_confirmed',
	'holders_cases_unclear',
	'holders_info',
	'identifier_kind_letter_date',
	'mail_scopes_hint',
	'mail_tenant_hint',
	'notifications_step_home',
	'notifications_unblock_dock_app',
	'notifications_unblock_ios_app',
	'notifications_unblock_safari',
	'space_description_hint',
	'tag_assignment_hint',
	'tag_kind_contact_example',
	'tag_kind_document_example',
	'tag_kind_topic_example',
	'tag_kind_type_example'
]);

function keys(): string[] {
	return Object.keys(catalogue).filter((key) => key !== '$schema');
}

/** The keys whose text matches, but for `allowed`; one of those that does no longer is told too. */
function matching(
	pattern: RegExp,
	allowed: ReadonlySet<string> = new Set(),
	texts: Record<string, string> = catalogue
): string[] {
	const found = keys().filter((key) => pattern.test(texts[key]));
	return [
		...found.filter((key) => !allowed.has(key)),
		...[...allowed]
			.filter((key) => !found.includes(key))
			.map((key) => `${key}: allowed for no reason`)
	];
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

	it('call a value that tells who a "Kennung", not a "Nummer"', () => {
		expect(matching(NUMBER)).toEqual([]);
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

describe('English texts', () => {
	it.each(Object.entries(OTHER_ENGLISH_WORDS))('give one thing one name: %s', (_rule, other) => {
		expect(matching(other, new Set(), english)).toEqual([]);
	});
});

describe('Texts of both languages', () => {
	it('call what a rule would change its dry run, not a preview', () => {
		const previews = keys().filter(
			(key) =>
				/^(mail_|folder_)?rule_/.test(key) &&
				/\bVorschau|\bpreview/i.test(`${catalogue[key]} ${english[key]}`)
		);
		expect(previews).toEqual([]);
	});

	it('name a label in quotes as the label reads', () => {
		const plain = (text: string) =>
			text
				.replaceAll('\u00a0', ' ')
				.replace(/[\s.:…]+$/, '')
				.toLowerCase();
		const quoting = ([texts, quote]: [Record<string, string>, RegExp]) => {
			// A label with a value is named up to it: "fertig in etwa {duration}".
			const labels = new Set(
				keys().flatMap((key) => [plain(texts[key]), plain(texts[key].split('{')[0])])
			);
			return keys().filter((key) =>
				[...texts[key].matchAll(quote)].some(
					([, quoted]) => !quoted.includes('{') && !labels.has(plain(quoted))
				)
			);
		};
		const found = new Set(
			[
				[catalogue, /„([^“]*)“/g] as [Record<string, string>, RegExp],
				[english, /“([^”]*)”/g] as [Record<string, string>, RegExp]
			].flatMap(quoting)
		);
		expect([...found].filter((key) => !NO_LABELS.has(key))).toEqual([]);
		expect([...NO_LABELS].filter((key) => !found.has(key))).toEqual([]);
	});

	it('call what is kept without an end "unbefristet" and "for good", not "nie"', () => {
		// As a choice under "Aufbewahren", "Nie" reads as "not kept at all".
		const never = [...Object.entries(de), ...Object.entries(en)].filter(([, text]) =>
			/^(nie|never)$/i.test(text)
		);
		expect(never).toEqual([]);
	});
});
