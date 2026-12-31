// Reasons with codes in the user's language; the API's English where a code is unknown here.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { afterEach, describe, expect, it } from 'vitest';
import openapi from '../../openapi.json';
import de from '../../messages/de.json';
import en from '../../messages/en.json';
import { m } from '#lib/paraglide/messages.js';
import { getLocale, setLocale } from '#lib/paraglide/runtime.js';
import {
	ACTIONS,
	NEW_NAME_REASONS,
	REASONS,
	THINGS,
	outputReasonText,
	reasonText,
	reasonsText,
	type Reason
} from './reasons.ts';
import { fieldTypeLabel } from '#lib/fields.ts';

const catalog = (openapi as unknown as { 'x-reasons': Record<string, Record<string, string>> })[
	'x-reasons'
];
const before = getLocale();
afterEach(() => setLocale(before, { reload: false }));

function placeholders(text: string): string[] {
	return [...text.matchAll(/\{(\w+)\}/g)].map((match) => match[1]);
}

/** The text called `key`. */
const textOf = (key: string) => m[key as keyof typeof m];

describe('the actions of the API', () => {
	it('each have their own text, and no text is left without its action', () => {
		const actions = (openapi as unknown as { 'x-actions': string[] })['x-actions'];
		expect(ACTIONS).toStrictEqual(
			Object.fromEntries(actions.map((action) => [action, textOf(`action_${action}`)]))
		);
	});
});

describe('the things of the API', () => {
	it('each have their own word, and no word is left without its thing', () => {
		// The nouns a reason names come from the core; each has a word here, called by its name, the
		// kinds of tags the one they have elsewhere.
		const things = (openapi as unknown as { 'x-things': string[] })['x-things'];
		const words = things.map((thing) => {
			const name = thing.toLowerCase().replace(/\W/g, '_');
			return [thing, textOf(name.startsWith('mail_step_') ? name : `thing_${name}`)];
		});
		expect(THINGS).toStrictEqual({
			...Object.fromEntries(words),
			'document tag': m.tag_kind_document,
			'contact group': m.tag_kind_contact,
			'document type group': m.tag_kind_type,
			topic: m.tag_kind_topic
		});
	});
});

describe('the reasons of the API', () => {
	it('each have their own message, with only the parameters the API gives, written as it says', () => {
		for (const [code, params] of Object.entries(catalog)) {
			if (code === 'text' || code === 'error') continue;
			const key = `reason_${code}` as keyof typeof en;
			expect(en[key], code).toBeTypeOf('string');
			for (const text of [en[key], de[key as keyof typeof de]]) {
				expect(
					placeholders(text).filter((name) => !(name in params)),
					code
				).toEqual([]);
			}
			const kinds = Object.fromEntries(
				Object.entries(params).filter(([, kind]) => kind !== 'text')
			);
			expect(REASONS[code as keyof typeof REASONS].kinds, code).toEqual(kinds);
			// Its own message, not the one of another code.
			expect(REASONS[code as keyof typeof REASONS].message, code).toBe(textOf(key));
		}
		expect(Object.keys(REASONS).sort()).toEqual(
			Object.keys(catalog)
				.filter((code) => code !== 'text' && code !== 'error')
				.sort()
		);
	});
});

describe('the reasons that call a name read in the document new', () => {
	it('are those that name it and say that no contact or type is it', () => {
		const calling = Object.keys(REASONS).filter((code) => {
			const text = en[`reason_${code}` as keyof typeof en];
			return /\bno (?:contact|document type)\b/.test(text) && /\{(?:sender|type)\}/.test(text);
		});
		expect([...NEW_NAME_REASONS].sort()).toEqual(calling.sort());
	});
});

describe('a reason in the user language', () => {
	it('writes names, numbers, values and fields as the language does', () => {
		setLocale('de', { reload: false });
		const reason = (code: string, params: Record<string, unknown>, extra = {}): Reason =>
			({ code, params, ...extra }) as Reason;
		expect(reasonText(reason('signals_disagree', { names: ['A', 'B'] }))).toBe(
			'die Signale sind uneins: „A“ oder „B“'
		);
		expect(reasonText(reason('page_poorly_read', { page: 2, share: 0.1834 }))).toBe(
			'Seite 2 wurde schlecht gelesen (18\u00a0% ihrer Wörter unsicher)'
		);
		const values = [
			{ rule: 'Bezahlt', value: true },
			{ rule: 'Offen', value: "'offen'" },
			{ rule: 'Leer', value: null }
		];
		expect(reasonText(reason('rules_disagree', { values }))).toBe(
			'Regeln setzen verschiedene Werte („Bezahlt“: Ja, „Offen“: „offen“, „Leer“: Nicht gesetzt)'
		);
		// A value the API sends with its type is written as the language writes it.
		const typed = (type: string, value: unknown, text: string) => ({ type, value, text });
		const other = (value: unknown) => reasonText(reason('model_value_other', { value }));
		expect(other(typed('date', '2026-03-31', '2026-03-31'))).toBe(
			'das Modell hat einen anderen Wert gesetzt (31.03.2026)'
		);
		expect(other(typed('amount', { amount: '84.2', currency: 'EUR' }, '84.2 EUR'))).toBe(
			'das Modell hat einen anderen Wert gesetzt (84,20\u00a0€)'
		);
		expect(other(typed('number', '1234.5', '1234.5'))).toBe(
			'das Modell hat einen anderen Wert gesetzt (1.234,5)'
		);
		// Every digit of the API's decimal text, past the 15 to 17 a JavaScript number holds.
		expect(other(typed('number', '12345678901234567.89', '12345678901234567.89'))).toBe(
			'das Modell hat einen anderen Wert gesetzt (12.345.678.901.234.567,89)'
		);
		const september = { start: '2026-09-01', end: '2026-09-30' };
		expect(other(typed('period', september, '2026-09'))).toBe(
			'das Modell hat einen anderen Wert gesetzt (2026-09)'
		);
		expect(
			reasonText(
				reason('rules_disagree', {
					values: [{ rule: 'a', value: typed('date', '2026-03-31', '2026-03-31') }]
				})
			)
		).toBe('Regeln setzen verschiedene Werte („a“: 31.03.2026)');
		// A type this UI does not know, and a reason kept from before: the API's text.
		expect(other(typed('gizmo', 'x', 'as written'))).toBe(
			'das Modell hat einen anderen Wert gesetzt (as written)'
		);
		expect(other('2026-03-31')).toBe('das Modell hat einen anderen Wert gesetzt (2026-03-31)');
		const widens = reason('space_widens_needs_confirmed', {
			space: 'Familie',
			fields: ['contact', 'document_type']
		});
		expect(reasonText(widens, { field: (name) => ({ contact: 'Kontakt' })[name] ?? name })).toBe(
			'legt nur mit bestätigtem Kontakt und document_type in den Space „Familie“ ab, in dem es mehr Personen oder mehr davon sehen'
		);
		expect(reasonText(reason('amount_not_in_text', {}, { subject: 'Betrag', rule: 'Strom' }))).toBe(
			'Regel „Strom“: „Betrag“: der Betrag steht nicht im Text'
		);
		expect(reasonText(reason('text', { text: 'Bitte prüfen' }))).toBe('Bitte prüfen');
	});

	it('names the pages the vision model read, one as several', () => {
		const model = { model: 'vlm', endpoint: 'chat.example' };
		const read = (code: string, params: Record<string, unknown>) =>
			reasonText({ code, params: { ...model, ...params } } as unknown as Reason);
		expect(read('vision_read_primary', { pages: '1' })).toBe(
			"the VLM vlm (chat.example) read in Tesseract's place, as set for every scan (page 1)"
		);
		expect(read('vision_read_poor', { pages: '1, 2', poor: '2' })).toBe(
			'Tesseract read poorly (page 2): the VLM vlm (chat.example) read again (page 1, 2)'
		);
		setLocale('de', { reload: false });
		expect(read('vision_read_primary', { pages: '1' })).toBe(
			'das VLM vlm (chat.example) hat an Tesseracts Stelle gelesen, wie für jeden Scan eingestellt (Seite 1)'
		);
		expect(read('vision_read_no_text', { pages: '1, 2' })).toBe(
			'Tesseract hat keinen Text erkannt: das VLM vlm (chat.example) hat neu gelesen (Seite 1, 2)'
		);
		expect(read('vision_read_poor', { pages: '1, 2', poor: '2' })).toBe(
			'Tesseract hat schlecht gelesen (Seite 2): das VLM vlm (chat.example) hat neu gelesen (Seite 1, 2)'
		);
		// Words, of an IBAN whose check sum fails too: not only numbers.
		expect(reasonText({ code: 'vision_disputed', params: { numbers: 6 } } as Reason)).toBe(
			'Wörter des VLM gelten als unsicher, wo Tesseract eine Zahl anders gelesen hat oder die Prüfsumme einer IBAN nicht stimmt: 6'
		);
		expect(
			reasonText({ code: 'vision_omitted', params: { numbers: 2, pages: '1, 3' } } as Reason)
		).toBe('im Text des VLM fehlen Zahlen, die Tesseract gelesen hat (Seite 1, 3): 2');
	});

	it('writes a reason within a reason, the field a node names and a log output', () => {
		setLocale('de', { reload: false });
		const why = { code: 'no_language_model', params: {} };
		expect(reasonText({ code: 'date_none_from_model', params: { why } } as unknown as Reason)).toBe(
			'kein Datum erkannt: kein Sprachmodell eingerichtet'
		);
		const field = { code: 'contact_none', params: {}, field: 'contact' } as Reason;
		expect(reasonText(field, { field: () => 'Kontakt' })).toBe('Kontakt: kein Kontakt erkannt');
		const back = { code: 'rules_back_and_forth', params: { spaces: ['john', 'Haushalt', 'john'] } };
		expect(outputReasonText(back, 'English')).toBe(
			'Regeln verschieben es hin und her: john → Haushalt → john'
		);
		expect(outputReasonText(undefined, 'English')).toBe('English');
		expect(outputReasonText(undefined, undefined)).toBeNull();
	});

	it('names things and actions in the user language', () => {
		setLocale('de', { reload: false });
		const reason = (code: string, params: Record<string, unknown>): Reason =>
			({ code, params }) as Reason;
		expect(reasonText(reason('admins_only', { action: 'manage_users' }))).toBe(
			'Nur Admins dürfen Nutzer verwalten.'
		);
		expect(reasonText(reason('not_found', { kind: 'document type', id: 'x1' }))).toBe(
			'Dokumenttyp x1 wurde nicht gefunden.'
		);
		expect(reasonText(reason('name_too_long', { what: 'title', max: 300 }))).toBe(
			'Der Titel darf höchstens 300 Zeichen haben.'
		);
		// The nouns of the pages and cards that name what is gone.
		expect(reasonText(reason('not_found', { kind: 'mailbox', id: 'x3' }))).toBe(
			'Postfach x3 wurde nicht gefunden.'
		);
		expect(reasonText(reason('not_found', { kind: 'mail rule', id: 'x3' }))).toBe(
			'Mail-Regel x3 wurde nicht gefunden.'
		);
		expect(reasonText(reason('not_found', { kind: 'API token', id: 'x3' }))).toBe(
			'API-Token x3 wurde nicht gefunden.'
		);
		expect(reasonText(reason('not_found', { kind: 'push device', id: 'x3' }))).toBe(
			'Gerät x3 wurde nicht gefunden.'
		);
		expect(reasonText(reason('name_empty', { what: 'device name' }))).toBe(
			'Der Name des Geräts darf nicht leer sein.'
		);
		expect(reasonText(reason('not_found', { kind: 'gizmo', id: 'x2' }))).toBe(
			'gizmo x2 wurde nicht gefunden.'
		);
		expect(
			reasonText(
				reason('tag_wrong_scope', { tag: 'Kfz', scope: 'topic', expected: 'contact group' })
			)
		).toBe('„Kfz“ hat die Art „Thema“, nicht „Kontaktgruppe“.');
		expect(reasonText(reason('password_too_short', { min: 1000 }))).toBe(
			'Das Passwort muss mindestens 1.000 Zeichen haben.'
		);
	});

	it('writes rights, model calls, sizes, media types and periods in the words of the UI', () => {
		setLocale('de', { reload: false });
		const text = (code: string, params: Record<string, unknown>) =>
			reasonText({ code, params } as unknown as Reason);
		expect(text('token_lacks_right', { right: 'documents:write' })).toBe(
			'Diesem API-Token fehlt das Recht „Dokumente: Ändern“.'
		);
		expect(text('right_missing', { right: 'manage:contacts' })).toBe(
			'Das braucht das Recht „Kontakte pflegen“, das eine Rolle gibt.'
		);
		expect(text('model_call_taken', { webhook: 'Eigenes Modell', kind: 'propose' })).toBe(
			'Webhook „Eigenes Modell“ beantwortet schon „Modellaufruf: Vorschlag“.'
		);
		expect(text('upload_too_large', { max: 104_857_600 })).toBe(
			'Die Datei ist größer als 104,9 MB.'
		);
		const types = ['application/pdf', 'image/jpeg', 'image/png', 'image/tiff', 'message/rfc822'];
		expect(text('file_type_unsupported', { types })).toBe(
			'Dieser Dateityp wird nicht unterstützt; möglich sind: PDF, JPEG, PNG, TIFF und Mail.'
		);
		expect(text('period_implausible', { period: '1826-01-01/1826-03-31' })).toBe(
			'1826-Q1 ist nicht plausibel'
		);
		expect(text('fact_not_asked', { kind: 'tax_id' })).not.toContain('tax_id');
		// What an open older tab does not know stands as the API sends it.
		expect(text('right_missing', { right: 'manage:gizmos' })).toContain('„manage:gizmos“');
		expect(text('model_call_taken', { webhook: 'A', kind: 'gizmo' })).toContain('„gizmo“');
		expect(text('file_type_unsupported', { types: ['image/gizmo'] })).toContain('image/gizmo');
		expect(text('period_implausible', { period: 'gizmo' })).toBe('gizmo ist nicht plausibel');
	});

	it('falls back to the English text without codes or for a code it does not know', () => {
		setLocale('de', { reload: false });
		const known = { code: 'contact_none', params: {} } as Reason;
		const unknown = { code: 'from_the_future', params: {} } as unknown as Reason;
		expect(reasonsText([known, known], 'English')).toBe(
			'kein Kontakt erkannt; kein Kontakt erkannt'
		);
		expect(reasonsText([known, unknown], 'English')).toBe('English');
		expect(reasonsText([], 'English')).toBe('English');
		expect(reasonsText(undefined, null)).toBeNull();
		// Within a reason it knows, too.
		const within = { code: 'date_none_from_model', params: { why: unknown } } as unknown as Reason;
		expect(reasonsText([within], 'English')).toBe('English');
	});

	it('names the code where no English text stands beside it, alone and within a reason', () => {
		setLocale('de', { reload: false });
		const unknown = { code: 'from_the_future', params: {}, rule: 'Prüfen' } as unknown as Reason;
		const why = { code: 'from_the_future', params: {} };
		expect(reasonText(unknown)).toBe(
			'Regel „Prüfen“: Grund „from_the_future“ (im Klartext nach dem Neuladen)'
		);
		expect(reasonsText([unknown], null)).toBe(reasonText(unknown));
		expect(reasonText({ code: 'date_none_from_model', params: { why } } as unknown as Reason)).toBe(
			'kein Datum erkannt: Grund „from_the_future“ (im Klartext nach dem Neuladen)'
		);
	});
});

describe('what a reason was given', () => {
	it('is said as it came for an error, a field type by its name', () => {
		expect(reasonText({ code: 'error', params: { detail: 'disk full' } })).toBe('disk full');
		expect(
			reasonText({ code: 'template_unreadable', params: { type: 'date', value: 'x' } })
		).toContain(fieldTypeLabel('date'));
	});
});
