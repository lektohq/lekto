import { afterEach, describe, expect, it } from 'vitest';
import { scrollerOf } from './scroller.ts';

/** `outer` > `inner` > `leaf`, each as tall as given and showing 100 px of it. */
function nested(outer: { overflow: string; height: number }, inner: typeof outer) {
	document.body.innerHTML = '<div id="outer"><div id="inner"><p id="leaf"></p></div></div>';
	const at = (id: string) => document.getElementById(id)!;
	for (const [id, { overflow, height }] of Object.entries({ outer, inner })) {
		at(id).style.overflowY = overflow;
		Object.defineProperties(at(id), {
			scrollHeight: { value: height },
			clientHeight: { value: 100 }
		});
	}
	return at;
}

afterEach(() => {
	document.body.innerHTML = '';
});

describe('scrollerOf', () => {
	it('is the nearest that scrolls and has more than it shows', () => {
		const at = nested({ overflow: 'auto', height: 500 }, { overflow: 'auto', height: 300 });
		expect(scrollerOf(at('leaf'))).toBe(at('inner'));
	});

	it('passes over one that shows all it has, and one that does not scroll', () => {
		let at = nested({ overflow: 'auto', height: 500 }, { overflow: 'scroll', height: 100 });
		expect(scrollerOf(at('leaf'))).toBe(at('outer'));
		at = nested({ overflow: 'auto', height: 500 }, { overflow: 'hidden', height: 300 });
		expect(scrollerOf(at('leaf'))).toBe(at('outer'));
	});

	it('looks no further than `within`', () => {
		const at = nested({ overflow: 'auto', height: 500 }, { overflow: 'visible', height: 300 });
		expect(scrollerOf(at('leaf'), at('inner'))).toBeNull();
		expect(scrollerOf(at('leaf'))).toBe(at('outer'));
	});
});
