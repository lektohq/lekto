import { describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import {
	shortIdOf,
	keepsForm,
	fieldEvidence,
	byPage,
	laterReveals,
	REVEAL_WAITS,
	marksOf,
	documentApi,
	pageHref,
	pageOf,
	placesApply,
	provenance,
	stepHref,
	stepOf,
	tabHref,
	tabOf,
	viewerFile,
	viewHref,
	viewOf
} from './document-view.ts';
import { reviewOf, openNode, openCheck, nodeReviewOf, checkOf } from '#lib/testing/documents.ts';

const place = { page: 2, boxes: [{ x: 0.1, y: 0.5, width: 0.2, height: 0.02 }] };

describe('tabs', () => {
	it('come from the URL, the document without one', () => {
		expect(tabOf(new URL('http://lekto/ui/documents/1'))).toBe('document');
		expect(tabOf(new URL('http://lekto/ui/documents/1?tab=processing'))).toBe('processing');
		// The tabs of before 0.6 by their names of now.
		expect(tabOf(new URL('http://lekto/ui/documents/1?tab=log'))).toBe('processing');
		expect(tabOf(new URL('http://lekto/ui/documents/1?tab=metadata'))).toBe('properties');
		expect(tabOf(new URL('http://lekto/ui/documents/1?tab=nonsense'))).toBe('document');
		// Names an object has by itself are no tabs.
		expect(tabOf(new URL('http://lekto/ui/documents/1?tab=toString'))).toBe('document');
		expect(tabOf(new URL('http://lekto/ui/documents/1?tab=constructor'))).toBe('document');
		// The tabs of before are the document's.
		expect(tabOf(new URL('http://lekto/ui/documents/1?tab=content'))).toBe('document');
	});

	it('keep the other parameters', () => {
		const url = new URL(
			'http://lekto/ui/documents/1?from=inbox&tab=processing&left=text&right=form'
		);
		expect(tabHref(url, 'properties')).toBe(
			'/ui/documents/1?from=inbox&tab=properties&left=text&right=form'
		);
		expect(tabHref(url, 'document')).toBe('/ui/documents/1?from=inbox&left=text&right=form');
		expect(tabHref(new URL('http://lekto/ui/documents/1?tab=processing'), 'document')).toBe(
			'/ui/documents/1'
		);
	});

	it('keep the step only on the processing tab', () => {
		const url = new URL('http://lekto/ui/documents/1?tab=processing&step=judge');
		expect(tabHref(url, 'document')).toBe('/ui/documents/1');
		expect(tabHref(url, 'properties')).toBe('/ui/documents/1?tab=properties');
		expect(tabHref(url, 'processing')).toBe('/ui/documents/1?tab=processing&step=judge');
		expect(viewHref(url, { left: 'pages', right: 'form' })).toBe(
			'/ui/documents/1?left=pages&right=form'
		);
	});
});

describe('the step of the processing tab', () => {
	it('comes from the URL when the graph knows it', () => {
		const url = new URL('http://lekto/ui/documents/1?tab=processing&step=judge');
		expect(stepOf(url, ['ocr', 'judge'])).toBe('judge');
		expect(stepOf(url, ['ocr'])).toBeNull();
		expect(stepOf(new URL('http://lekto/ui/documents/1?tab=processing'), ['ocr'])).toBeNull();
	});

	it('goes into the link of the processing tab, keeping the other parameters', () => {
		const url = new URL('http://lekto/ui/documents/1?from=inbox&tab=processing');
		expect(stepHref(url, 'ocr')).toBe('/ui/documents/1?from=inbox&tab=processing&step=ocr');
		expect(stepHref(new URL('http://lekto/ui/documents/1?step=ocr&tab=processing'), null)).toBe(
			'/ui/documents/1?tab=processing'
		);
	});
});

describe('the view of the document tab', () => {
	it('comes from the URL, a link of before, else checks: nothing is remembered', () => {
		const at = (query: string) => new URL(`http://lekto/ui/documents/1${query}`);
		const reading = { left: 'text', right: 'facts' } as const;
		// What an earlier version kept in the browser counts no more.
		localStorage.setItem('lekto.document.view', JSON.stringify(reading));
		expect(viewOf(at(''))).toEqual({ left: 'pages', right: 'form' });
		expect(viewOf(at('?left=text&right=form'))).toEqual({ left: 'text', right: 'form' });
		expect(viewOf(at('?tab=content'))).toEqual(reading);
		expect(viewOf(at('?tab=details'))).toEqual({ left: 'pages', right: 'form' });
		expect(viewOf(at('?tab=content&right=form'))).toEqual({ left: 'text', right: 'form' });
		expect(viewOf(at('?left=nonsense&right=facts'))).toEqual({ left: 'pages', right: 'facts' });
	});

	it('shows a page a link asks for, then forgets it', () => {
		const url = new URL('http://lekto/ui/documents/1?from=inbox&tab=processing&step=pages');
		const href = pageHref(url, 3);
		expect(href).toBe('/ui/documents/1?from=inbox&left=pages&right=form&page=3');
		expect(pageOf(new URL(`http://lekto${href}`))).toBe(3);
		expect(pageHref(new URL(`http://lekto${href}`), null)).toBe(
			'/ui/documents/1?from=inbox&left=pages&right=form'
		);
		// The other pane as it is.
		expect(pageHref(new URL('http://lekto/ui/documents/1?left=text&right=facts'), 2)).toBe(
			'/ui/documents/1?left=pages&right=facts&page=2'
		);
		expect(pageOf(new URL('http://lekto/ui/documents/1?page=0'))).toBeNull();
		expect(pageOf(new URL('http://lekto/ui/documents/1?page=x'))).toBeNull();
	});

	it('keeps the form while only the view of the same document changes', () => {
		const at = (href: string) => new URL(`http://lekto/ui/documents/${href}`);
		expect(keepsForm(at('1?from=inbox'), at('1?from=inbox&left=text&right=form'))).toBe(true);
		expect(keepsForm(at('1?left=text&right=form'), at('1?left=pages&right=facts&page=2'))).toBe(
			true
		);
		expect(keepsForm(at('1'), at('1?tab=properties'))).toBe(false);
		expect(keepsForm(at('1'), at('2'))).toBe(false);
	});

	it('is linked, leaving a tab of before behind', () => {
		const url = new URL('http://lekto/ui/documents/1?from=inbox&tab=content');
		expect(viewHref(url, { left: 'pages', right: 'facts' })).toBe(
			'/ui/documents/1?from=inbox&left=pages&right=facts'
		);
	});
});

describe('fieldEvidence', () => {
	it('prefers the open checks to those of the latest runs', () => {
		const review = reviewOf({
			open: [openNode('judge', 'x', [openCheck('contact', null)])],
			nodes: [
				nodeReviewOf(
					'judge',
					[checkOf('contact'), checkOf('document_date', { evidence: '31.03.2026' })],
					{ outcome: 'uncertain', reason: 'x', model_version: 'm' }
				)
			]
		});
		const found = fieldEvidence(review);
		expect(found.get('contact')).toEqual({
			check: openCheck('contact', null),
			open: true
		});
		expect(found.get('document_date')?.open).toBe(false);
		expect(fieldEvidence(null).size).toBe(0);
	});
});

describe('provenance', () => {
	it('tells a quote from one the value follows from and from none', () => {
		expect(
			provenance(checkOf('contact', { evidence: 'Stadtwerke', quote_shows_value: true }))
		).toBe('quote');
		expect(provenance(checkOf('field:1', { evidence: 'Zahlbar bis 15.04.' }))).toBe('quote');
		expect(
			provenance(checkOf('contact', { evidence: 'Kundennummer 4711', quote_shows_value: false }))
		).toBe('derived');
		expect(provenance(checkOf('tags', { evidence: '  ' }))).toBe('none');
	});
});

describe('placesApply', () => {
	it('only while the value is the one checked or suggested', () => {
		const dated = checkOf('document_date', { value: '2026-03-31' });
		expect(placesApply(dated, '2026-03-31')).toBe(true);
		expect(placesApply(dated, '2026-04-01')).toBe(false);
		const amount = openCheck('field:1', null, { suggestion: { amount: '84.20', currency: 'EUR' } });
		expect(placesApply(amount, { amount: '84.20', currency: 'EUR' })).toBe(true);
		expect(placesApply(amount, null)).toBe(false);
		expect(placesApply(checkOf('field:2'), 'anything')).toBe(true);
		expect(placesApply(checkOf('tags', { value: ['a', 'b'] }), ['b', 'a'])).toBe(true);
	});
});

describe('marksOf', () => {
	it('draws each place, dashed for a derived quote', () => {
		const derived = checkOf('contact', {
			evidence: 'Kundennummer 4711',
			quote_shows_value: false,
			locations: [place]
		});
		expect(marksOf('contact', 'Kontakt', derived, { pinned: true })).toEqual([
			{ key: 'contact', label: 'Kontakt', ...place, derived: true, pinned: true }
		]);
		expect(marksOf('contact', 'Kontakt', checkOf('contact'))).toEqual([]);
	});
});

describe('places by page', () => {
	it('makes one place per page with every box on it, in page order', () => {
		const box = (y: number) => ({ x: 0.1, y, width: 0.2, height: 0.02 });
		expect(
			byPage([
				{ page: 9, boxes: [box(0.1)] },
				{ page: 1, boxes: [box(0.2)] },
				{ page: 9, boxes: [box(0.5), box(0.52)] }
			])
		).toEqual([
			{ page: 1, boxes: [box(0.2)] },
			{ page: 9, boxes: [box(0.1), box(0.5), box(0.52)] }
		]);
	});
});

describe('viewerFile', () => {
	/** A document with its text read so far; `ocr` differs from a node still waiting. */
	const seen = (
		ocr: Partial<components['schemas']['NodeStateOut']> = {},
		more: Partial<Parameters<typeof viewerFile>[0]> = {}
	): Parameters<typeof viewerFile>[0] => ({
		id: 'd1',
		media_type: 'application/pdf',
		page_count: null,
		sha256: 'aa',
		processing: {
			status: 'processing',
			run: 1,
			vision: false,
			nodes: [
				{
					node: 'ocr',
					status: 'waiting',
					outcome: null,
					started_at: null,
					finished_at: null,
					deadline: null,
					...ocr
				}
			]
		},
		...more
	});
	const read = { status: 'done', outcome: 'ok', finished_at: '2026-10-01T10:00:00Z' } as const;
	const image = { media_type: 'image/png' };

	it('is the archive once it exists', () => {
		const archive = ['/api/v1/documents/d1/archive'];
		expect(viewerFile(seen(read)).sources).toEqual(archive);
		expect(viewerFile(seen(read, { ...image, page_count: 2 })).sources).toEqual(archive);
	});

	it('is no archive before it can exist, nor where the text could not be read', () => {
		const original = ['/api/v1/documents/d1/original'];
		expect(viewerFile(seen()).sources).toEqual(original);
		expect(viewerFile(seen({ ...read, outcome: 'failed' })).sources).toEqual(original);
		expect(viewerFile(seen({}, image)).sources).toEqual([]);
	});

	it('is none to open once the page images stand in', () => {
		expect(viewerFile(seen({}, { page_count: 2 })).sources).toBeNull();
	});

	it('is another one for another original and for a text read anew, and no other', () => {
		const { version } = viewerFile(seen(read));
		expect(viewerFile(seen({ ...read, outcome: 'uncertain' }, { page_count: 2 })).version).toBe(
			version
		);
		const others = [
			seen({ ...read, finished_at: '2026-10-02T10:00:00Z' }),
			seen(read, { sha256: 'bb' }),
			seen(),
			seen({}, { page_count: 2 })
		].map((each) => viewerFile(each).version);
		expect(new Set([version, ...others]).size).toBe(5);
	});
});

describe('the address of a document in the API', () => {
	it('holds the id as one segment, whatever the link had there', () => {
		expect(documentApi('../users?x')).toBe('/api/v1/documents/..%2Fusers%3Fx');
	});
});

describe('a short id', () => {
	it('is the end of an id an assistant links a document by', () => {
		expect(shortIdOf('9B653410')).toBe('9b653410');
		expect(shortIdOf('54229b653410')).toBe('54229b653410');
		expect(shortIdOf('01a19889-c51a-7602-b24a-54229b653410')).toBeNull();
		expect(shortIdOf('1234')).toBeNull();
		expect(shortIdOf('9b65341x')).toBeNull();
	});
});

describe('laterReveals', () => {
	it('reveals after each wait, and only the latest place', () => {
		vi.useFakeTimers();
		const reveals = laterReveals();
		const seen: string[] = [];
		reveals.soon(() => seen.push('A'));
		vi.advanceTimersByTime(REVEAL_WAITS[0]);
		reveals.soon(() => seen.push('B'));
		vi.advanceTimersByTime(REVEAL_WAITS.at(-1)!);
		expect(seen).toEqual(['A', ...REVEAL_WAITS.map(() => 'B')]);
	});

	it('reveals nothing once dropped: another document, or the page left', () => {
		vi.useFakeTimers();
		const reveals = laterReveals();
		const seen: string[] = [];
		reveals.soon(() => seen.push('A'));
		reveals.drop();
		vi.advanceTimersByTime(2000);
		expect(seen).toEqual([]);
	});
});
