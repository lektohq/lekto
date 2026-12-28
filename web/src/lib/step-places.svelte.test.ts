import { describe, expect, it } from 'vitest';
import { documentHref } from '#lib/addresses.ts';
import { held } from '#lib/testing/api.ts';
import { settled } from '#lib/testing/time.ts';
import {
	keepPlaces,
	neighbours,
	nextDecision,
	StepPlaces,
	type InboxPlace,
	type Order
} from './step-places.svelte.ts';

type Place = { id: string };

const of = (...names: string[]): Place[] => names.map((id) => ({ id }));
const ids = (places: readonly Place[] | null) => places?.map((place) => place.id);
const at = (id: string, tab: InboxPlace['tab'] = 'new'): InboxPlace => ({ id, tab });

describe('neighbours', () => {
	it('names the documents before and after', () => {
		expect(neighbours(['a', 'b', 'c'], 'b')).toEqual({
			position: 2,
			total: 3,
			previous: 'a',
			next: 'c'
		});
		expect(neighbours(['a', 'b'], 'a')).toEqual({
			position: 1,
			total: 2,
			previous: null,
			next: 'b'
		});
		// Not among them: no neighbours, back to the inbox after confirming.
		expect(neighbours(['a', 'b'], 'x')).toEqual({
			position: null,
			total: 2,
			previous: null,
			next: null
		});
		expect(documentHref('a', 'inbox')).toBe('/ui/documents/a?from=inbox');
	});

	it('counts those beyond the ones named too', () => {
		expect(neighbours(['a', 'b'], 'b', 40)).toEqual({
			position: 2,
			total: 42,
			previous: 'a',
			next: null
		});
	});
});

describe('the places read anew', () => {
	it('keep every place that left where it stood, in the order read anew', () => {
		const all = () => true;
		expect(ids(keepPlaces(of('a', 'b', 'c'), of('b', 'c'), all))).toEqual(['a', 'b', 'c']);
		expect(ids(keepPlaces(of('a', 'b', 'c'), of('c', 'b'), all))).toEqual(['a', 'c', 'b']);
		// Two that left one after the other stay in their order.
		expect(ids(keepPlaces(of('a', 'b', 'c', 'd'), of('d'), all))).toEqual(['a', 'b', 'c', 'd']);
		expect(ids(keepPlaces(of('a', 'b'), of('x', 'b'), all))).toEqual(['a', 'x', 'b']);
	});

	it('keep only what they are told to', () => {
		const only = (id: string) => (place: Place) => place.id === id;
		expect(ids(keepPlaces(of('a', 'b', 'c', 'd'), of('a', 'c', 'd'), only('b')))).toEqual([
			'a',
			'b',
			'c',
			'd'
		]);
		// The ones before it left too: first.
		expect(ids(keepPlaces(of('a', 'b', 'c', 'd'), of('d'), only('c')))).toEqual(['c', 'd']);
		expect(ids(keepPlaces(of('a', 'b'), of('b'), only('b')))).toEqual(['b']);
		expect(ids(keepPlaces([], of('a'), only('x')))).toEqual(['a']);
	});

	it('are as they are now, not as they were', () => {
		const now = [at('a'), at('x', 'review')];
		expect(keepPlaces([at('x')], now, (place) => place.id === 'x')).toEqual(now);
	});
});

describe('the places one steps through', () => {
	/** Places with `open` open; `read` as `StepPlaces.read` in one's own reach, unless told. */
	function stepping(options?: { keepsEvery?: boolean }) {
		let open = $state('a');
		const places = new StepPlaces<Place>(() => open, options);
		return {
			places,
			step: (id: string) => (open = id),
			read: (names: string[], { total = names.length, reach = false } = {}) =>
				places.read(reach, async () => ({ places: of(...names), total })),
			/** "2 von 3", as numbers; none for a document that is not among them. */
			get where() {
				const around = places.around;
				return around && around.position && [around.position, around.total];
			}
		};
	}

	it('are none before they were read', async () => {
		const stepper = stepping();
		expect([stepper.places.all, stepper.places.around]).toEqual([null, null]);
		stepper.places.drop('b');
		expect(stepper.places.all).toBeNull();
		await stepper.read(['a', 'b'], { total: 1200 });
		expect(stepper.where).toEqual([1, 1200]);
	});

	it('of the inbox keep the open document alone, those of the list every one', async () => {
		const [inbox, list] = [stepping(), stepping({ keepsEvery: true })];
		for (const stepper of [inbox, list]) {
			await stepper.read(['a', 'b', 'c', 'd']);
			stepper.step('b');
			await stepper.read(['d']);
		}
		expect(ids(inbox.places.all)).toEqual(['b', 'd']);
		expect(ids(list.places.all)).toEqual(['a', 'b', 'c', 'd']);
		// Another reach is another list: only the open one stays.
		await list.read(['d', 'e'], { reach: true });
		expect(ids(list.places.all)).toEqual(['b', 'd', 'e']);
	});

	it('leave out a document seen or found gone once one steps on from it', async () => {
		const stepper = stepping({ keepsEvery: true });
		await stepper.read(['a', 'b', 'c']);
		stepper.places.leave('a');
		expect(stepper.where).toEqual([1, 3]);
		// Read anew without it, it is still the open one.
		await stepper.read(['b', 'c']);
		expect(stepper.where).toEqual([1, 3]);
		stepper.step('b');
		expect(stepper.where).toEqual([1, 2]);
		expect(stepper.places.around?.previous).toBeNull();
	});

	it('leave out one decided or deleted at once, the open one too', async () => {
		const stepper = stepping({ keepsEvery: true });
		await stepper.read(['a', 'b', 'c']);
		stepper.places.drop('b');
		expect(ids(stepper.places.all)).toEqual(['a', 'c']);
		stepper.places.drop('a');
		expect(stepper.where).toBeNull();
	});

	it('have one that left again only when an answer asked for since names it', async () => {
		const stepper = stepping();
		const { route, answer } = held();
		const order = (...names: string[]) => ({ places: of(...names), total: names.length });
		await stepper.read(['a', 'b', 'c']);
		// Asked for before it left: the answer does not know.
		const before = stepper.places.read(false, () => route() as Promise<Order<Place>>);
		stepper.places.drop('b');
		answer(order('a', 'b', 'c'));
		await before;
		expect(ids(stepper.places.all)).toEqual(['a', 'c']);
		// Confirmed, it is processed on: in the inbox again.
		await stepper.read(['a', 'b', 'c']);
		expect(ids(stepper.places.all)).toEqual(['a', 'b', 'c']);
	});

	it('take the newest answer, and tell the failure of the newest alone', async () => {
		const stepper = stepping();
		const answers = [Promise.withResolvers<Order<Place>>(), Promise.withResolvers<Order<Place>>()];
		const [older, newer] = answers.map(({ promise }) => stepper.places.read(false, () => promise));
		answers[1].resolve({ places: of('a', 'b'), total: 2 });
		await newer;
		answers[0].resolve({ places: of('a', 'b', 'c'), total: 3 });
		await older;
		expect(stepper.where).toEqual([1, 2]);

		const failing = [Promise.withResolvers<Order<Place>>(), Promise.withResolvers<Order<Place>>()];
		const told: string[] = [];
		for (const [n, { promise }] of failing.entries()) {
			stepper.places.read(false, () => promise).catch(() => told.push(`failed ${n}`));
		}
		for (const { reject } of failing) reject(new Error('offline'));
		await settled();
		expect(told).toEqual(['failed 1']);
		// What was read stays.
		expect(stepper.where).toEqual([1, 2]);
	});
});

describe('the document to open after confirming', () => {
	it('waits for a decision, is never a new one or one in processing', () => {
		const places = [
			at('r1', 'intervene'),
			at('me', 'review'),
			at('n1', 'new'),
			at('p1', 'processing'),
			at('y1', 'review'),
			at('r2', 'intervene')
		];
		expect(nextDecision(places, 'me')).toBe('y1');
		// From the last one on, the first before it.
		expect(nextDecision(places, 'r2')).toBe('r1');
		expect(nextDecision([at('me', 'review'), at('n1'), at('p1', 'processing')], 'me')).toBeNull();
		expect(nextDecision([], 'me')).toBeNull();
		// Not (or no longer) in the inbox: the first that waits.
		expect(nextDecision([at('n1'), at('y1', 'review')], 'gone')).toBe('y1');
	});
});
