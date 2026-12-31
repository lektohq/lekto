import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { fakeApi, held, problem } from '#lib/testing/api.ts';
import { events } from '#lib/events.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import DocumentText from './DocumentText.svelte';
import { streamEvents } from '#lib/testing/events.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { elapse, elapseUntil, fakeTime, settled } from '#lib/testing/time.ts';

let answer: object = {};
let fetchMock = fakeApi();

const TEXT =
	'Gesamtbrutto (EBeschV)      6.767,00\nSteuer-Brutto, EZ           3.544,50\n\f\nSeite zwei';

beforeEach(() => {
	answer = { text: TEXT, offset: 0, total_length: TEXT.length, next_offset: null };
	fetchMock = fakeApi({ 'GET /api/v1/documents/doc-1/text': () => answer });
	vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
	events.stop();
});

/** The text comes as `answer` gives it from the character asked for. */
function answers(answer: (offset: number) => object) {
	fetchMock = fakeApi({
		'GET /api/v1/documents/doc-1/text': (_request, url) =>
			answer(Number(url.searchParams.get('offset')))
	});
	vi.stubGlobal('fetch', fetchMock);
}

/** Page `number` of the text, once it is drawn. */
function pageOf(number: number): Promise<HTMLElement> {
	return elapseUntil(() => {
		const found = document.querySelector<HTMLElement>(`[data-page="${number}"]`);
		expect(found).not.toBeNull();
		return found!;
	});
}

/** A text of three pages, each at its top in `tops`, as one scrolls; `measured`: each look. */
function laidOut(tops: number[]) {
	answer = {
		text: 'eins\n\f\nzwei\n\f\ndrei',
		offset: 0,
		total_length: 17,
		next_offset: null
	};
	const measured = vi
		.spyOn(Element.prototype, 'getBoundingClientRect')
		.mockImplementation(function (this: Element) {
			const page = Number((this as HTMLElement).dataset?.page);
			const top = page ? tops[page - 1] : 0;
			return { top, bottom: page ? top + 400 : 800, left: 0, right: 400 } as DOMRect;
		});
	return { tops, measured };
}

describe('DocumentText', () => {
	it('reads the text again only when its node has read it again', async () => {
		// Of a run's events only the text's node changes the text.
		const send = streamEvents();
		const completed = (node: string) =>
			send('document.node_completed', { document_id: 'doc-1', node, run: 1, outcome: 'ok' });
		render(DocumentText, { documentId: 'doc-1' });
		await pageOf(1);
		fakeTime();
		for (const node of ['ocr', 'pages', 'signal_llm', 'judge']) completed(node);
		send('document.node_completed', { document_id: 'doc-2', node: 'parse', run: 1, outcome: 'ok' });
		await elapse(300);
		expect(fetchMock).toHaveBeenCalledTimes(1);
		completed('parse');
		await elapse(300);
		expect(fetchMock).toHaveBeenCalledTimes(2);
	});

	it('keeps the text one reads, the problem above, when it cannot be read anew', async () => {
		const send = streamEvents();
		render(DocumentText, { documentId: 'doc-1' });
		const page = await pageOf(1);
		answer = problem(500);
		send('document.node_completed', { document_id: 'doc-1', node: 'parse', run: 1, outcome: 'ok' });
		expect(await screen.findByRole('alert')).toBeTruthy();
		expect(page.isConnected).toBe(true);
	});

	it('keeps the text read last when the one asked for before comes late', async () => {
		const slow = held();
		fetchMock = fakeApi({ 'GET /api/v1/documents/doc-1/text': slow.route });
		vi.stubGlobal('fetch', fetchMock);
		const send = streamEvents();
		render(DocumentText, { documentId: 'doc-1' });
		send('document.node_completed', { document_id: 'doc-1', node: 'parse', run: 1, outcome: 'ok' });
		await waitFor(() => expect(slow.asked).toBe(2));
		const whole = (text: string) => ({
			text,
			offset: 0,
			total_length: text.length,
			next_offset: null
		});
		slow.answer(whole('Neu gelesen'), 1);
		await screen.findByText('Neu gelesen');
		slow.answer(whole('Vorher gelesen'), 0);
		await settled(fetchMock);
		expect(screen.getByText('Neu gelesen')).toBeTruthy();
	});

	it('waits for a text that is not parsed yet, without calling that a problem', async () => {
		answer = problem(409);
		const send = streamEvents();
		render(DocumentText, { documentId: 'doc-1' });
		await settled(fetchMock);
		expect(screen.queryByRole('alert')).toBeNull();
		const copy = screen.getByRole('button', { name: m.content_copy() });
		expect(isOff(copy)).toBe(true);
		answer = { text: TEXT, offset: 0, total_length: TEXT.length, next_offset: null };
		send('document.node_completed', { document_id: 'doc-1', node: 'parse', run: 1, outcome: 'ok' });
		await pageOf(1);
		expect(isOff(copy)).toBe(false);
	});

	it('reads a text the API gives in pieces to its end', async () => {
		answers((offset) => ({
			text: TEXT.slice(offset, offset + 40),
			offset,
			total_length: TEXT.length,
			next_offset: offset + 40 < TEXT.length ? offset + 40 : null
		}));
		render(DocumentText, { documentId: 'doc-1' });
		expect(within(await pageOf(2)).getByText('Seite zwei')).toBeTruthy();
	});

	describe('copying a text longer than what is shown', () => {
		const MOST = 2_000_000;
		const END = ' and its end';
		const pieces = (offset: number) => ({
			text: offset === 0 ? 'x'.repeat(MOST) : END,
			offset,
			total_length: MOST + END.length,
			next_offset: offset === 0 ? MOST : null
		});
		const copy = async (user: ReturnType<typeof userEvent.setup>) => {
			await pageOf(1);
			await user.click(screen.getByRole('button', { name: m.content_copy() }));
		};

		it('takes all of it', async () => {
			const user = userEvent.setup();
			answers(pieces);
			render(DocumentText, { documentId: 'doc-1' });
			await copy(user);
			await waitFor(async () => {
				const copied = await navigator.clipboard.readText();
				expect([copied.length, copied.slice(-END.length)]).toEqual([MOST + END.length, END]);
			});
		});

		it('says why the rest could not be read, and copies no part of it', async () => {
			const user = userEvent.setup();
			const write = vi.spyOn(navigator.clipboard, 'writeText');
			const failure = vi.spyOn(toast, 'error');
			answers((offset) =>
				offset === 0 ? pieces(0) : problem(409, { detail: 'is being processed' })
			);
			render(DocumentText, { documentId: 'doc-1' });
			await copy(user);
			await waitFor(() => expect(failure).toHaveBeenCalledExactlyOnceWith('is being processed'));
			expect(write).not.toHaveBeenCalled();
		});
	});

	it('shows the text as it is set, page by page', async () => {
		render(DocumentText, { documentId: 'doc-1' });
		const first = await pageOf(1);
		const second = await pageOf(2);
		// Columns stay where they are set: no Markdown, no collapsed spaces.
		expect(first.querySelector('pre')?.textContent).toBe(
			'Gesamtbrutto (EBeschV)      6.767,00\nSteuer-Brutto, EZ           3.544,50'
		);
		expect(within(second).getByText('Seite zwei')).toBeTruthy();
		// The text alone: no switch to its structure.
		expect(screen.queryByRole('group')).toBeNull();
	});

	it('says when the model read the text', async () => {
		const { rerender } = render(DocumentText, { documentId: 'doc-1' });
		await pageOf(1);
		expect(screen.queryByText(m.vision_read_by(), { exact: false })).toBeNull();
		await rerender({ vision: true });
		expect(screen.getByText(m.vision_read_by(), { exact: false })).toBeTruthy();
	});

	it('asks for no text before the document has it, and counts no page', async () => {
		const onpage = vi.fn();
		render(DocumentText, { documentId: 'doc-1', hasText: false, onpage });
		await settled();
		expect(onpage).toHaveBeenLastCalledWith(1, 0);
		expect(fetchMock).not.toHaveBeenCalled();
		expect(document.querySelector('[data-page]')).toBeNull();
		expect(screen.queryByText(m.loading())).toBeNull();
	});

	it('marks what it is given, and scrolls there when asked', async () => {
		const scrolled = vi.fn();
		// Given for this test, gone after it however it ends.
		Element.prototype.scrollIntoView = scrolled;
		onTestFinished(() => {
			delete (Element.prototype as Partial<Element>).scrollIntoView;
		});
		const view = render(DocumentText, {
			documentId: 'doc-1',
			marks: [{ start: 14, end: 21 }]
		});
		await pageOf(1);
		expect(document.querySelector('mark[data-mark]')?.textContent).toBe('EBeschV');
		await view.component.revealMark();
		expect(scrolled).toHaveBeenCalled();
	});

	it('tells the page in the upper third of what is seen', async () => {
		// Page 1 has gone up, page 2 starts above the line a third down the window, page 3 below.
		laidOut([-500, 100, 900]);
		const onpage = vi.fn();
		render(DocumentText, { documentId: 'doc-1', onpage });
		await pageOf(3);
		window.dispatchEvent(new Event('scroll'));
		await waitFor(() => expect(onpage).toHaveBeenLastCalledWith(2, 3));
	});

	it('follows the scrolling once a frame, and not while it is hidden', async () => {
		const frame = () => new Promise((resolve) => requestAnimationFrame(resolve));
		const { tops, measured } = laidOut([0, 400, 800]);
		const onpage = vi.fn();
		render(DocumentText, { documentId: 'doc-1', onpage });
		await pageOf(3);
		await frame();
		expect(onpage).toHaveBeenLastCalledWith(1, 3);
		measured.mockClear();
		tops.splice(0, 3, -300, 100, 500);
		for (let step = 0; step < 5; step++) window.dispatchEvent(new Event('scroll'));
		await frame();
		expect(onpage).toHaveBeenLastCalledWith(2, 3);
		expect(measured).toHaveBeenCalledTimes(4); // the box and its three pages
		// Hidden (another tab of the page), everything measures nothing: it is no last page.
		Element.prototype.checkVisibility = () => false;
		onTestFinished(() => {
			delete (Element.prototype as Partial<Element>).checkVisibility;
		});
		tops.fill(0);
		window.dispatchEvent(new Event('scroll'));
		await frame();
		expect(onpage).toHaveBeenLastCalledWith(2, 3);
	});

	it('marks the quotes it is given where they stand, however their spaces fall', async () => {
		render(DocumentText, {
			documentId: 'doc-1',
			marks: [{ start: 14, end: 21 }],
			quotes: ['Steuer-Brutto, EZ 3.544,50', 'nicht im Text']
		});
		await pageOf(1);
		const marked = [...document.querySelectorAll('mark[data-mark]')].map(
			(mark) => mark.textContent
		);
		expect(marked).toEqual(['EBeschV', 'Steuer-Brutto, EZ           3.544,50']);
	});
});
