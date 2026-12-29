// The keeper runs in every test, as in the app (`tests/setup.ts`).
import { afterEach, beforeEach, describe, expect, it, onTestFinished } from 'vitest';
import { settled } from './testing/time.ts';
import { coarsePointer } from './touch.svelte.ts';

afterEach(() => {
	document.body.innerHTML = '';
	history.replaceState(null, '', '/');
});

/** Draw the page and put the focus on the element. */
function draw(html: string, focused: string): HTMLElement {
	document.body.innerHTML = html;
	const element = at(focused);
	element.focus();
	expect(document.activeElement).toBe(element);
	return element;
}

const at = (selector: string) => document.querySelector<HTMLElement>(selector)!;

/** The id of what has the focus once the change is through; "" for the page. */
async function after(change: () => void): Promise<string> {
	change();
	await settled();
	return document.activeElement === document.body ? '' : document.activeElement!.id;
}

const button = (id: string, look = '') => `<button id="${id}" class="${look}">${id}</button>`;

/** A list of people, each with a link and two buttons. */
const people = (...names: string[]) =>
	`<main><h1 id="title">Users</h1>${button('new')}<ul id="list">${names
		.map(
			(name) =>
				`<li id="${name}"><a href="#${name}" id="${name}-name">${name}</a>${button(`${name}-edit`, 'icon')}${button(`${name}-delete`, 'icon')}</li>`
		)
		.join('')}</ul></main>`;

describe('the focus, once what has it is gone', () => {
	it('goes to the same control of the row after', async () => {
		draw(people('jane', 'john', 'max'), '#john-delete');
		expect(await after(() => at('#john').remove())).toBe('max-delete');
	});

	it('goes to the row after, however it is drawn (chosen, greyed out)', async () => {
		draw(people('jane', 'john', 'max'), '#john-delete');
		at('#max').className = 'bg-secondary';
		expect(await after(() => at('#john').remove())).toBe('max-delete');
	});

	it('goes to the same control of the row before, where none comes after', async () => {
		draw(people('jane', 'john'), '#john-edit');
		expect(await after(() => at('#john').remove())).toBe('jane-edit');
	});

	it('goes to what stands right before the list, where no row is left', async () => {
		draw(people('jane'), '#jane-delete');
		expect(await after(() => at('#jane').remove())).toBe('new');
	});

	it('goes to the button that adds another, where the last value of a named group went', async () => {
		const roles = (id: string, look: string) =>
			`<span id="${id}">Reader${button(`${id}-remove`, look)}</span>`;
		for (const [open, close] of [
			['<div role="group" aria-labelledby="name">', '</div>'],
			['<fieldset aria-labelledby="name">', '</fieldset>']
		]) {
			draw(
				`<main><h1>User</h1>${button('before')}<h2 id="name">Roles</h2>${open}${roles('role', 'x')}<b>?</b>${button('add', 'plus')}${close}${button('behind')}</main>`,
				'#role-remove'
			);
			expect(await after(() => at('#role').remove()), open).toBe('add');
		}
	});

	it('goes past what comes before in the list to that button', async () => {
		draw(
			`<main><h1>User</h1><div role="group" aria-label="Roles"><p>${button('all', 'link')}<b id="role">${button('remove', 'x')}</b></p>${button('add', 'plus')}</div></main>`,
			'#remove'
		);
		expect(await after(() => at('#role').remove())).toBe('add');
	});

	it('goes to nothing in a column beside it', async () => {
		draw(
			`<main><h1 id="title">Documents</h1><aside>${button('filter')}</aside><div>${button('reset')}</div></main>`,
			'#reset'
		);
		expect(await after(() => at('#reset').remove())).toBe('title');
	});

	it('goes to the heading, where nothing to press stands before', async () => {
		draw(
			`<main><h1>Home</h1>${button('other')}<section><h2 id="card">Sign-in</h2><p>Off</p>${button('on')}</section></main>`,
			'#on'
		);
		expect(await after(() => at('#on').remove())).toBe('card');
	});

	it('goes to the heading, not to the help beside it', async () => {
		draw(
			`<section><h2 id="card">Sign-in</h2><button data-help id="help">i</button>${button('on')}</section>`,
			'#on'
		);
		expect(await after(() => at('#on').remove())).toBe('card');
	});

	it('goes to what stands around the part, where the part had nothing else', async () => {
		draw(`<main><h1 id="title">Home</h1><section>${button('on')}</section></main>`, '#on');
		expect(await after(() => at('#on').remove())).toBe('title');
	});

	it('goes to the first control of what came in its place', async () => {
		draw(
			`<main><h1>Home</h1>${button('before')}<div id="row"><span>IBAN</span>${button('confirm')}</div>${button('behind')}</main>`,
			'#confirm'
		);
		expect(
			await after(() => {
				const undone = document.createElement('span');
				undone.innerHTML = `<b>Confirmed</b>${button('undo')}`;
				at('#confirm').replaceWith(undone);
			})
		).toBe('undo');
	});

	it('finds what came in its place on either side of it, and past what went with it', async () => {
		for (const first of [true, false]) {
			draw(
				`<main><h1>Home</h1><div id="row"><i id="mark"></i>${button('confirm')}<i id="note"></i></div></main>`,
				'#confirm'
			);
			const fresh = document.createElement('p');
			fresh.innerHTML = button('undo');
			expect(
				await after(() => {
					if (first) at('#row').prepend(fresh);
					for (const id of ['mark', 'confirm', 'note']) at(`#${id}`).remove();
					if (!first) at('#row').append(fresh);
				}),
				first ? 'before' : 'behind'
			).toBe('undo');
		}
	});

	it('counts from the place, where what it stood in went after it', async () => {
		draw(people('jane', 'john', 'max'), '#john-delete');
		expect(
			await after(() => {
				const [button, row] = [at('#john-delete'), at('#john')];
				button.remove();
				row.remove();
			})
		).toBe('max-name');
	});

	it('leaves out what cannot have it: disabled, out of the order of Tab, hidden, a field', async () => {
		draw(
			`<main><h1>Home</h1>${button('first')}<div aria-hidden="true">${button('unread')}</div>
			<button disabled>off</button><button tabindex="-1">apart</button><input id="words" />${button('gone')}</main>`,
			'#gone'
		);
		expect(await after(() => at('#gone').remove())).toBe('first');
	});

	it('stays where it is when what has it is only moved', async () => {
		draw(people('jane', 'john', 'max'), '#john-delete');
		expect(await after(() => at('#list').append(at('#john')))).toBe('john-delete');
	});
});

describe('the focus, once a layer over the page is gone', () => {
	const dialog = '<div role="dialog" id="dialog"><button id="yes">yes</button></div>';

	it('goes back to what opened it', async () => {
		draw(people('jane', 'john'), '#jane-delete');
		document.body.insertAdjacentHTML('beforeend', dialog);
		at('#yes').focus();
		expect(await after(() => at('#dialog').remove())).toBe('jane-delete');
	});

	it('goes back to what opened it, where the layer is hidden a moment before it goes', async () => {
		draw(people('jane', 'john'), '#jane-delete');
		document.body.insertAdjacentHTML('beforeend', dialog);
		at('#yes').focus();
		// A browser takes the focus from what is hidden, with its next frame.
		at('#yes').checkVisibility = () => false;
		at('#yes').blur();
		await settled();
		expect(await after(() => at('#dialog').remove())).toBe('jane-delete');
	});

	it('goes back to a field, but not under a finger', async () => {
		const search = `<input id="words"><div role="listbox" id="matches"><button role="option" id="match">Jane</button></div>`;
		const take = async () => {
			draw(search, '#words');
			at('#match').focus();
			return after(() => at('#matches').remove());
		};
		expect(await take()).toBe('words');
		coarsePointer.override(true);
		onTestFinished(() => coarsePointer.override(null));
		expect(await take()).toBe('');
	});

	it('goes to what stands in the place of what opened it, where that went meanwhile', async () => {
		draw(people('jane', 'john', 'max'), '#john-delete');
		document.body.insertAdjacentHTML('beforeend', dialog);
		at('#yes').focus();
		expect(await after(() => at('#john').remove())).toBe('yes');
		expect(await after(() => at('#max').remove())).toBe('yes');
		expect(await after(() => at('#dialog').remove())).toBe('jane-delete');
	});

	it('goes to what stands before what opened it, where that takes it no more', async () => {
		for (const off of ['disabled', 'hidden'] as const) {
			draw(people('jane'), '#jane-edit');
			document.body.insertAdjacentHTML('beforeend', dialog);
			at('#yes').focus();
			at('#jane-edit').toggleAttribute(off, true);
			expect(await after(() => at('#dialog').remove()), off).toBe('jane-name');
		}
	});

	it('goes past a menu that opened it, to what opened the menu', async () => {
		draw(people('jane', 'john'), '#jane-edit');
		document.body.insertAdjacentHTML(
			'beforeend',
			'<div role="menu" id="menu"><button id="delete">delete</button></div>'
		);
		at('#delete').focus();
		document.body.insertAdjacentHTML('beforeend', dialog);
		at('#yes').focus();
		expect(await after(() => at('#menu').remove())).toBe('yes');
		expect(await after(() => at('#dialog').remove())).toBe('jane-edit');
	});

	describe('where the layer below holds the focus itself, as bits-ui does', () => {
		/** Its first control gets the focus once what had it there is gone. */
		function trap(layer: string, had: string) {
			const observer = new MutationObserver(() => {
				if (!at(had)) at(`${layer} button`).focus();
			});
			observer.observe(at(layer), { childList: true, subtree: true });
			onTestFinished(() => observer.disconnect());
		}

		beforeEach(() => {
			draw(`<main id="page">${button('edit')}</main>`, '#edit');
			document.body.insertAdjacentHTML(
				'beforeend',
				`<div role="dialog" id="tag">${button('export')}<div id="parent">${button('add')}</div></div>`
			);
			at('#add').focus();
			trap('#tag', '#add');
			document.body.insertAdjacentHTML(
				'beforeend',
				`<div role="dialog" id="choice">${button('house')}</div>`
			);
			at('#house').focus();
		});
		const chosen = () => void (at('#parent').innerHTML = button('chip'));

		it('goes to what came in the place of what opened it, not to the first there', async () => {
			expect(await after(chosen)).toBe('chip');
		});

		it('goes no further down, where what opened the layer below went too', async () => {
			const both = () => {
				at('#page').innerHTML = button('new');
				chosen();
			};
			expect(await after(both)).toBe('chip');
			expect(await after(() => at('#tag').remove())).toBe('new');
		});

		it('stays above while that is open, and goes there once it is gone', async () => {
			const back = ({ target }: FocusEvent) => {
				if (at('#choice') && !at('#choice').contains(target as Node)) at('#house').focus();
			};
			document.addEventListener('focusin', back);
			onTestFinished(() => document.removeEventListener('focusin', back));
			expect(await after(chosen)).toBe('house');
			expect(await after(() => at('#choice').remove())).toBe('chip');
		});
	});

	it('stays in a layer that is still open', async () => {
		draw(
			`<main><h1>Home</h1>${button('open')}</main><div role="dialog"><h2 id="name">Fields</h2><button id="less">less</button></div>`,
			'#open'
		);
		at('#less').focus();
		expect(await after(() => at('#less').remove())).toBe('name');
	});
});

describe('a key still held once the focus went on', () => {
	/** Whether the key presses what has the focus now. */
	const presses = (key: string, repeat: boolean) =>
		document.activeElement!.dispatchEvent(
			new KeyboardEvent('keydown', { key, repeat, bubbles: true, cancelable: true })
		);

	it.each(['Enter', ' '])('presses nothing there (%j), until it is pressed anew', async (key) => {
		draw(people('jane', 'john', 'max'), '#jane-delete');
		expect(presses(key, false)).toBe(true);
		expect(await after(() => at('#jane').remove())).toBe('john-delete');
		expect(presses(key, true)).toBe(false);
		expect(presses(key, false)).toBe(true);
		expect(presses(key, true)).toBe(true);
	});

	it('opens no layer again that it closed, nor closes one it opened', () => {
		draw(`${button('open')}<div role="dialog">${button('done')}</div>`, '#open');
		expect(presses('Enter', false)).toBe(true);
		at('#done').focus();
		expect(presses('Enter', true)).toBe(false);
		expect(presses('Enter', false)).toBe(true);
		at('#open').focus();
		expect(presses('Enter', true)).toBe(false);
		expect(presses('Enter', false)).toBe(true);
	});

	it('goes on where the focus stays on the page', () => {
		draw(people('jane', 'john'), '#jane-delete');
		expect(presses('Enter', false)).toBe(true);
		at('#john-delete').focus();
		expect(presses('Enter', true)).toBe(true);
	});

	it('moves on where it moves', async () => {
		draw(people('jane', 'john'), '#jane-delete');
		await after(() => at('#jane').remove());
		expect(presses('ArrowDown', true)).toBe(true);
	});
});

describe('the focus is left alone', () => {
	it('where the person let go of it before the element went', async () => {
		const row = draw(people('jane', 'john'), '#jane-delete');
		row.blur();
		await settled();
		expect(await after(() => at('#jane').remove())).toBe('');
	});

	it('where the place gave it to something else', async () => {
		draw(people('jane', 'john', 'max'), '#john-delete');
		expect(
			await after(() => {
				at('#john').remove();
				at('#new').focus();
			})
		).toBe('new');
	});

	it('where another page took the place of the one it stood on', async () => {
		draw(people('jane', 'john'), '#jane-name');
		expect(
			await after(() => {
				history.pushState(null, '', '/another');
				at('main').outerHTML = `<main><h1>Jane Doe</h1>${button('back')}</main>`;
			})
		).toBe('');
	});

	it('while something else goes', async () => {
		draw(people('jane', 'john'), '#jane-delete');
		expect(await after(() => at('#john').remove())).toBe('jane-delete');
	});
});
