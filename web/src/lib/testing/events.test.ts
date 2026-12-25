import { afterEach, expect, it, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import { FakeEventSource, streamEvents } from './events.ts';

afterEach(() => events.stop());

it('fails a test that sends an event the app does not listen for', () => {
	const send = streamEvents();
	expect(() => send('document.trashd', { document_id: 'd1' })).toThrow(
		'nobody listens for document.trashd'
	);
});

it('sends nothing any more once the stream is closed', () => {
	const heard = vi.fn();
	const send = streamEvents();
	const off = events.subscribe(heard);
	send('document.updated', { document_id: 'd1' });
	events.stop();
	send('document.updated', { document_id: 'd1' });
	off();
	expect(heard).toHaveBeenCalledOnce();
});

it('sends to each of several listeners for one type', () => {
	const source = new FakeEventSource('/api/v1/events');
	const heard = [vi.fn(), vi.fn()];
	for (const listener of heard) source.addEventListener('document.updated', listener);
	source.send('document.updated');
	expect(heard.map((listener) => listener.mock.calls.length)).toEqual([1, 1]);
});
