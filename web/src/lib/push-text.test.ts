import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { type PushPayload, pushPayload, pushText } from '#lib/push-text.ts';

function payload(kind: string, params: Record<string, unknown>, locale = 'de'): PushPayload {
	return { kind, params, url: '/ui/inbox', badge: null, tag: null, locale };
}

describe('the words of a notification', () => {
	it('names how many documents wait, and their titles', () => {
		expect(pushText(payload('waiting', { count: 3, new: 2, titles: ['A', 'B'] }))).toEqual({
			title: m.push_waiting_many({ count: 3 }, { locale: 'de' }),
			body: 'A · B'
		});
		expect(pushText(payload('waiting', { count: 1, new: 1, titles: ['Abschlag'] })).title).toBe(
			'Ein Dokument wartet auf Dich'
		);
	});

	it('says only how many are new when titles are off', () => {
		expect(pushText(payload('waiting', { count: 5, new: 4, titles: [] }, 'en'))).toEqual({
			title: '5 documents wait for you',
			body: '4 new since the last notification'
		});
		expect(pushText(payload('waiting', { count: 5, new: 1, titles: [] }, 'en')).body).toBe(
			'1 new since the last notification'
		);
		expect(pushText(payload('waiting', { count: 5, new: 0, titles: [] }, 'en')).body).toBe('');
		// The only one that waits is what the title says.
		expect(pushText(payload('waiting', { count: 1, new: 1, titles: [] }))).toEqual({
			title: 'Ein Dokument wartet auf Dich',
			body: ''
		});
	});

	it('words what a rule notifies of: one document as the rule wrote it, several counted', () => {
		const one = { count: 1, rule: 'Fristen', title: 'Kündigen bis 21.10.', text: 'Vertrag' };
		expect(pushText(payload('rule', one))).toEqual({
			title: 'Kündigen bis 21.10.',
			body: 'Vertrag'
		});
		expect(pushText(payload('rule', { count: 3, rule: 'Fristen', titles: ['A', 'B'] }))).toEqual({
			title: 'Fristen: 3 Dokumente',
			body: 'A · B'
		});
		expect(pushText(payload('rule', { count: 1 }, 'en'))).toEqual({
			title: 'A rule notifies you about a document',
			body: ''
		});
		expect(pushText(payload('rule', { count: 2 }, 'en')).title).toBe(
			'A rule notifies you about 2 documents'
		);
	});

	it('counts a rule notification without a count as one document', () => {
		const written = { rule: 'Fristen', title: 'Kündigen bis 21.10.', text: 'Vertrag' };
		for (const count of [{}, { count: 0 }]) {
			expect(pushText(payload('rule', { ...written, ...count }))).toEqual({
				title: 'Kündigen bis 21.10.',
				body: 'Vertrag'
			});
		}
		expect(pushText(payload('rule', { rule: 'Fristen' }, 'en')).title).toBe(
			'A rule notifies you about a document'
		);
	});

	it('speaks English to a language it does not have', () => {
		expect(pushText(payload('waiting', { count: 2 }, 'fr')).title).toBe(
			m.push_waiting_many({ count: 2 }, { locale: 'en' })
		);
	});

	it('takes a title that is no text as none, and a waiting without a count as one', () => {
		const rule = { count: 1, rule: 'Fristen', title: 7 };
		expect(pushText(payload('rule', rule)).title).not.toBe('7');
		expect(pushText(payload('waiting', {})).title).toBe('Ein Dokument wartet auf Dich');
	});

	it('speaks the language the device subscribed in', () => {
		const notice = payload('mailbox_failed', { name: 'Rechnungen' });
		expect(pushText(notice).title).toBe('Postfach „Rechnungen“ meldet einen Fehler');
		expect(pushText({ ...notice, locale: 'en' }).title).toBe(
			'Mailbox “Rechnungen” reports an error'
		);
	});

	it('words the other notices and a test', () => {
		expect(pushText(payload('webhook_disabled', { name: 'HA' }))).toEqual({
			title: 'Webhook „HA“ wurde pausiert',
			body: 'Er ist zu oft gescheitert.'
		});
		expect(pushText(payload('mailbox_failed', { name: 'Rechnungen' }))).toEqual({
			title: 'Postfach „Rechnungen“ meldet einen Fehler',
			body: 'Lekto kann seine Mails nicht abrufen.'
		});
		expect(pushText(payload('job_failed', {}))).toEqual({
			title: 'Ein Job hat aufgegeben',
			body: 'Unter System › Jobs steht, welcher.'
		});
		const folder = payload('folder_failed', { name: 'Scanner', file: '' });
		expect(pushText(folder)).toEqual({
			title: 'Ordner „Scanner“ meldet einen Fehler',
			body: 'Lekto kann den Ordner nicht einlesen.'
		});
		expect(pushText(payload('folder_failed', { name: 'Scanner', file: 'scan.pdf' })).body).toBe(
			'Lekto konnte „scan.pdf“ nicht übernehmen.'
		);
		const test = {
			title: 'Benachrichtigungen funktionieren',
			body: 'So sieht eine Nachricht von Lekto aus.'
		};
		expect(pushText(payload('test', {}))).toEqual(test);
		expect(pushText(payload('something new', {}))).toEqual(test);
	});

	it('words a new proposal: its kind and name, who proposed it and for how many documents', () => {
		const params = {
			proposal_kind: 'contact',
			name: 'Muster Verkehrsbetriebe',
			by: 'Kim Beispiel'
		};
		expect(pushText(payload('proposals', { ...params, documents: 2 }))).toEqual({
			title: 'Neuer Vorschlag: Kontakt „Muster Verkehrsbetriebe“',
			body: 'Kim Beispiel, an 2 Dokumenten'
		});
		// Without a count, one document.
		expect(pushText(payload('proposals', params)).body).toBe('Kim Beispiel, an einem Dokument');
		expect(
			pushText(payload('proposals', { ...params, proposal_kind: 'document_type' }, 'en')).title
		).toBe('New proposal: Document type “Muster Verkehrsbetriebe”');
	});

	it('words a proposal without the titles on a locked screen: its kind and how many', () => {
		expect(pushText(payload('proposals', { proposal_kind: 'contact', documents: 3 }))).toEqual({
			title: 'Neuer Vorschlag: Kontakt',
			body: 'An 3 Dokumenten'
		});
		expect(pushText(payload('proposals', { proposal_kind: 'tag' }, 'en'))).toEqual({
			title: 'New proposal: Tag',
			body: 'For one document'
		});
	});
});

describe('the data of a push', () => {
	const json = (value: unknown) => ({ json: () => value });

	it('is read as sent', () => {
		const sent = {
			kind: 'waiting',
			params: {},
			url: '/ui/inbox',
			badge: 2,
			tag: 't',
			locale: 'de'
		};
		expect(pushPayload(json(sent), '/ui')).toEqual(sent);
	});

	it('is the test notification without data or with data that is no JSON or no object', () => {
		const test = { kind: 'test', params: {}, url: '/ui/', badge: null, tag: null, locale: 'en' };
		expect(pushPayload(null, '/ui')).toEqual(test);
		for (const other of [undefined, 'waiting', 7])
			expect(pushPayload(json(other), '/ui')).toEqual(test);
		const broken = {
			json: () => {
				throw new SyntaxError('no JSON');
			}
		};
		expect(pushPayload(broken, '/ui')).toEqual(test);
	});
});
