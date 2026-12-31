import { afterEach, describe, expect, it, vi } from 'vitest';
import openapi from '../../openapi.json';
import { events } from './events.svelte.ts';
import { FakeEventSource } from '#lib/testing/events.ts';
import { whileVisible } from '#lib/visible.ts';

events.useFactory((url) => new FakeEventSource(url) as unknown as EventSource);

afterEach(() => {
	events.stop();
});

describe('event stream', () => {
	it('passes events on and reloads after a break', () => {
		const seen: string[] = [];
		const stop = events.subscribe((event) => seen.push(event.type));
		events.start(() => {});
		const source = FakeEventSource.last;
		expect(source.url).toBe('/api/v1/events');
		source.onopen?.();
		source.send('document.filed', { document_id: 'd1' });
		expect(seen).toEqual(['document.filed']);

		const before = events.generation;
		source.onerror?.();
		source.onopen?.();
		expect(events.generation).toBe(before + 1);

		source.message('document.updated', 'not json');
		expect(seen).toHaveLength(1);
		stop();
		events.stop();
		expect(source.closed).toBe(true);
	});

	it('hears every event the API sends, but those that change nothing here', () => {
		// Why each is not heard; a new event of the API is heard, or gets its reason here.
		const UNHEARD: Record<string, string> = {
			'document.moved': 'comes with document.filed',
			'document.date_reached': 'changes nothing; what a rule does on it has its own event',
			'webhook.test': 'goes to a webhook alone'
		};
		// The stream's description names those without a document too.
		const { description } = openapi.paths['/api/v1/events'].get;
		const sent = new Set([
			...openapi.components.schemas.EventBody.properties.type.enum,
			...[...description.matchAll(/`([a-z_]+\.[a-z_]+)`/g)].map(([, type]) => type)
		]);
		events.start(() => {});
		expect(FakeEventSource.last.types.sort()).toEqual(
			[...sent].filter((type) => !(type in UNHEARD)).sort()
		);
		expect(Object.keys(UNHEARD).filter((type) => !sent.has(type))).toEqual([]);
	});

	it("passes the admins' events to those listening for their type", () => {
		const documents: string[] = [];
		const trained: unknown[] = [];
		const stopDocuments = events.subscribe((event) => documents.push(event.type));
		const stop = events.on('classifier.trained', (event) => trained.push(event.number));
		events.start(() => {});
		FakeEventSource.last.send('classifier.trained', { number: 3 });
		FakeEventSource.last.send('mailbox.fetched', { number: 5 });
		expect(trained).toEqual([3]);
		expect(documents).toEqual([]);
		stop();
		FakeEventSource.last.send('classifier.trained', { number: 4 });
		expect(trained).toEqual([3]);
		stopDocuments();
	});

	it('is connected while its stream is open, which a break leaves to the browser', () => {
		const closed = vi.fn();
		events.start(closed);
		const source = FakeEventSource.last;
		source.onopen?.();
		expect(events.connected).toBe(true);
		source.readyState = 0; // the browser connects anew by itself
		source.onerror?.();
		expect(events.connected).toBe(false);
		expect(closed).not.toHaveBeenCalled();
		expect(source.closed).toBe(false);
	});

	it('opens one stream, however often it is started', () => {
		events.start(() => {});
		const source = FakeEventSource.last;
		events.start(() => {});
		expect(FakeEventSource.last).toBe(source);
	});

	it('reports a stream the browser gave up on', () => {
		const closed = vi.fn();
		events.start(closed);
		const source = FakeEventSource.last;
		source.readyState = 2;
		source.onerror?.();
		expect(closed).toHaveBeenCalledOnce();
		expect(source.closed).toBe(true);
	});

	it('counts the first stream after a sign-out as no reconnect', () => {
		events.start(() => {});
		FakeEventSource.last.onopen?.();
		const before = events.generation;
		events.stop(); // sign-out
		events.start(() => {}); // sign-in
		FakeEventSource.last.onopen?.();
		expect(events.generation).toBe(before);
	});

	it('reloads after a stream the server closed was started again', () => {
		events.start(() => {});
		FakeEventSource.last.onopen?.();
		const before = events.generation;
		FakeEventSource.last.readyState = 2;
		FakeEventSource.last.onerror?.(); // the API restarted: 502 from the proxy, the browser gave up
		events.start(() => {});
		FakeEventSource.last.onopen?.();
		expect(events.generation).toBe(before + 1);
	});

	it.each([
		['the API refused at first', 2],
		['the browser reached only after a while', 0]
	])('reloads once a stream opens that %s: the pages loaded before it', (_, readyState) => {
		const before = events.generation;
		events.start(() => {});
		FakeEventSource.last.readyState = readyState;
		FakeEventSource.last.onerror?.();
		// Refused, the app starts it again after a wait; else the browser tries on by itself.
		events.start(() => {});
		expect(events.generation).toBe(before);
		FakeEventSource.last.onopen?.();
		expect(events.generation).toBe(before + 1);
	});

	it('reloads once a tab opened in the background is shown: its page loaded long before', () => {
		let visibility: DocumentVisibilityState = 'hidden';
		vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility);
		const before = events.generation;
		const end = whileVisible(
			() => events.start(() => {}),
			() => events.pause()
		);
		visibility = 'visible';
		document.dispatchEvent(new Event('visibilitychange'));
		FakeEventSource.last.onopen?.();
		end();
		expect(events.generation).toBe(before + 1);
	});

	it('lets go of the stream of a hidden tab and counts its return as a reconnect', () => {
		const closed = vi.fn();
		events.start(closed);
		const first = FakeEventSource.last;
		first.onopen?.();
		const before = events.generation;
		events.pause();
		expect(first.readyState).toBe(2); // the connection is free for another tab
		expect(events.connected).toBe(false);
		expect(closed).not.toHaveBeenCalled(); // no failure: nothing asks the session
		events.start(closed);
		expect(FakeEventSource.last).not.toBe(first);
		FakeEventSource.last.onopen?.();
		// Shown again: the pages read anew what they missed.
		expect(events.generation).toBe(before + 1);
	});
});
