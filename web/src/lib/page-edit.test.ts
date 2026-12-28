import { describe, expect, it } from 'vitest';
import { m } from './paraglide/messages.js';
import {
	History,
	addPages,
	markOf,
	moveBy,
	moveTo,
	partRanges,
	partsOf,
	partsRequest,
	placesFor,
	remove,
	requestPlaces,
	sourcesOn,
	splitOff,
	startStack,
	summaryOf,
	toggleCut,
	turn,
	unchanged,
	type Stack
} from './page-edit.ts';

const six = () => startStack(6, (page) => `p${page}`);
const keys = (...pages: number[]) => new Set(pages.map((page) => `0:${page}`));
const order = (stack: Stack) => stack.map((page) => page.page);
const cuts = (stack: Stack) => stack.flatMap((page, index) => (page.cut ? [index] : []));

describe('page-edit', () => {
	it('starts with the original, which is no change', () => {
		const stack = six();
		expect(order(stack)).toEqual([1, 2, 3, 4, 5, 6]);
		expect(stack[2].image).toBe('p3');
		expect(unchanged(stack, 6)).toBe(true);
		expect(unchanged(turn(stack, keys(2), 90), 6)).toBe(false);
		expect(unchanged(toggleCut(stack, 2), 6)).toBe(false);
		expect(unchanged(remove(stack, keys(6)), 6)).toBe(false);
		// The first page starts a part anyway, cut or not.
		expect(unchanged(moveTo(stack, keys(1), 0, true), 6)).toBe(true);
	});

	it('cuts the stack into parts and names their places', () => {
		const stack = toggleCut(toggleCut(six(), 2), 4);
		expect(partsOf(stack).map(order)).toEqual([
			[1, 2],
			[3, 4],
			[5, 6]
		]);
		expect(partRanges(stack)).toEqual([
			[1, 2],
			[3, 4],
			[5, 6]
		]);
		expect(cuts(toggleCut(stack, 2))).toEqual([4]);
		expect(cuts(toggleCut(stack, 0))).toEqual([2, 4]); // the first page starts a part anyway
	});

	it('turns left and right around the circle', () => {
		const left = turn(six(), keys(1), -90);
		expect(left[0].rotate).toBe(270);
		expect(turn(left, keys(1), 90)[0].rotate).toBe(0);
	});

	it('keeps a cut where the pages that started a part are removed', () => {
		const stack = remove(toggleCut(six(), 2), keys(3, 4));
		expect(order(stack)).toEqual([1, 2, 5, 6]);
		expect(cuts(stack)).toEqual([2]);
	});

	it('moves pages and puts chosen ones off as a part of their own', () => {
		expect(order(moveTo(six(), keys(5), 1))).toEqual([1, 5, 2, 3, 4, 6]);
		// The part a moved page started stays where it was, without it.
		expect(cuts(moveTo(toggleCut(six(), 4), keys(5), 1))).toEqual([5]);
		const off = splitOff(six(), keys(2, 4));
		expect(order(off)).toEqual([1, 3, 5, 6, 2, 4]);
		expect(cuts(off)).toEqual([4]);
		expect(order(splitOff(six(), keys(1, 2, 3, 4, 5, 6)))).toEqual([1, 2, 3, 4, 5, 6]);
	});

	it('moves pages one place, together, and says where they can go no further', () => {
		expect(order(moveBy(six(), keys(3), -1)!)).toEqual([1, 3, 2, 4, 5, 6]);
		expect(order(moveBy(six(), keys(3), 1)!)).toEqual([1, 2, 4, 3, 5, 6]);
		expect(order(moveBy(six(), keys(2, 4), 1)!)).toEqual([1, 3, 5, 2, 4, 6]);
		expect(moveBy(six(), keys(1, 3), -1)).toBeNull();
		expect(moveBy(six(), keys(6), 1)).toBeNull();
		expect(moveBy(six(), keys(), 1)).toBeNull();
	});

	it('names every place pages can go to, by the page they come after', () => {
		const places = placesFor(six(), keys(2, 3));
		expect(places.map(({ after }) => after)).toEqual([null, 1, 4, 5, 6]);
		const [start, , fourth, , end] = places;
		expect(order(moveTo(six(), keys(2, 3), start.at))).toEqual([2, 3, 1, 4, 5, 6]);
		expect(order(moveTo(six(), keys(2, 3), fourth.at))).toEqual([1, 4, 2, 3, 5, 6]);
		expect(order(moveTo(six(), keys(2, 3), end.at))).toEqual([1, 4, 5, 6, 2, 3]);
	});

	it('adds the pages of a file after a page or at the end', () => {
		const after = addPages(six(), 1, ['a', 'b'], 0);
		expect(after.map((page) => page.key).slice(0, 4)).toEqual(['0:1', '1:1', '1:2', '0:2']);
		expect(addPages(six(), 2, ['c'], null).at(-1)).toMatchObject({ source: 2, page: 1 });
	});

	it('makes the request with at most the chosen part replacing the document', () => {
		const stack = turn(toggleCut(six(), 3), keys(6), 90);
		expect(partsRequest(stack, 1)).toEqual([
			{
				pages: [1, 2, 3].map((page) => ({ source: 0, page, rotate: 0 })),
				replaces: false
			},
			{
				pages: [
					{ source: 0, page: 4, rotate: 0 },
					{ source: 0, page: 5, rotate: 0 },
					{ source: 0, page: 6, rotate: 90 }
				],
				replaces: true
			}
		]);
		expect(partsRequest(stack, null).every((part) => !part.replaces)).toBe(true);
	});

	it('goes back and forth through the changes', () => {
		const history = new History(six());
		history.push(remove(history.current, keys(1)));
		history.push(remove(history.current, keys(2)));
		history.undo();
		expect(order(history.current)).toEqual([2, 3, 4, 5, 6]);
		expect(history.canRedo).toBe(true);
		history.redo();
		expect(order(history.current)).toEqual([3, 4, 5, 6]);
		history.undo();
		history.push(turn(history.current, keys(3), 90));
		expect(history.canRedo).toBe(false);
		history.undo();
		history.undo();
		expect(history.canUndo).toBe(false);
		expect(order(history.current)).toEqual([1, 2, 3, 4, 5, 6]);
	});

	it('counts a page put where it stands as no change', () => {
		const history = new History(toggleCut(six(), 3));
		history.push(remove(history.current, keys(6)));
		history.undo();
		history.push(moveTo(history.current, keys(1), 0));
		history.push(moveTo(history.current, keys(2), 1));
		expect(history.canUndo).toBe(false);
		// What was undone can still be done again.
		expect(history.canRedo).toBe(true);
		// The first page of a part put at the end of the part before it: another cut.
		history.push(moveTo(history.current, keys(4), 3));
		expect(order(history.current)).toEqual([1, 2, 3, 4, 5, 6]);
		expect(cuts(history.current)).toEqual([4]);
		expect(history.canUndo).toBe(true);
		// Two of the same turn and cut that change places.
		history.push(moveTo(history.current, keys(2), 0));
		expect(order(history.current)).toEqual([2, 1, 3, 4, 5, 6]);
	});

	it('counts the files first and the other documents after them, as the API does', () => {
		// Added in turn: a document (1), a file (2), a document (3), a file (4).
		const place = requestPlaces([false, true, false, true], new Set([1, 2, 3, 4]));
		expect([0, 1, 2, 3, 4].map(place)).toEqual([0, 3, 1, 4, 2]);
		let stack = addPages(
			startStack(1, (page) => `p${page}`),
			1,
			['b1'],
			null
		);
		stack = addPages(stack, 2, ['f1'], 0);
		expect(partsRequest(stack, 0, place)[0].pages.map((pick) => pick.source)).toEqual([0, 1, 3]);
		expect([0, 1, 25, 26].map(markOf)).toEqual(['A', 'B', 'Z', '27']);
	});

	it('leaves out what has no page on the stack: undone, or every page removed', () => {
		// Added in turn: a document (1, undone), a file (2), a document (3).
		const stack = addPages(
			startStack(1, (page) => `p${page}`),
			3,
			['c1'],
			null
		);
		const used = sourcesOn(addPages(stack, 2, ['f1'], null));
		expect([...used]).toEqual([3, 2]);
		const place = requestPlaces([false, true, false], used);
		expect([0, 2, 3].map(place)).toEqual([0, 1, 2]);
		expect([...sourcesOn(startStack(2, (page) => `p${page}`))]).toEqual([]);
	});
});

describe('summaryOf', () => {
	const bill = { id: 'd1', title: 'Rechnung' };
	const policy = { id: 'd2', title: 'Police' };

	it('makes the next version of the one part that replaces, a new document of the others', () => {
		const { becomes, gone } = summaryOf([bill], {
			target: 'd1',
			replacing: 0,
			versions: { d1: { count: 2, last: 2 } }
		});
		expect(becomes(0)).toBe(m.page_edit_version_of({ version: '3', title: 'Rechnung' }));
		expect(becomes(1)).toBe(m.page_edit_new());
		expect(gone).toBeNull();
	});

	it('leaves the number out while the versions are not known', () => {
		const { becomes } = summaryOf([bill], { target: 'd1', replacing: 0, versions: {} });
		expect(becomes(0)).toBe(m.page_edit_version_of_any({ title: 'Rechnung' }));
	});

	it('deletes the document no part replaces', () => {
		const { gone } = summaryOf([bill], { target: 'd1', replacing: null, versions: {} });
		expect(gone).toEqual({ titles: ['Rechnung'], line: m.page_edit_gone_lost() });
	});

	it('numbers the new version after the last one, also where numbers below it are free', () => {
		const versions = { d1: { count: 2, last: 3 }, d2: { count: 1, last: 5 } };
		const next = (documents: (typeof bill)[]) =>
			summaryOf(documents, { target: 'd1', replacing: 0, versions }).becomes(0);
		expect(next([bill])).toBe(m.page_edit_version_of({ version: '4', title: 'Rechnung' }));
		// In a merge the other's one version comes between.
		expect(next([bill, policy])).toBe(m.page_edit_version_of({ version: '5', title: 'Rechnung' }));
	});

	it('counts the versions of every merged document and deletes those that are not the goal', () => {
		const { becomes, gone } = summaryOf([bill, policy], {
			target: 'd2',
			replacing: 0,
			versions: { d1: { count: 2, last: 2 }, d2: { count: 3, last: 3 } }
		});
		expect(becomes(0)).toBe(m.page_edit_version_of({ version: '6', title: 'Police' }));
		expect(gone).toEqual({ titles: ['Rechnung'], line: m.merge_moved({ target: 'Police' }) });
	});
});
