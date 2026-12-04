/**
 * How strong `element` stands, by the opacity of itself and of what holds it, up to and
 * including `frame`: 1 is full, 0.5 half, as web/DESIGN.md ("Components") greys what cannot be
 * used now, 0.25 half of half. A test has no Tailwind CSS, so the classes are read as Tailwind
 * applies them in the state the DOM is in: `opacity-N` always, `disabled:` on a disabled
 * element, `aria-disabled:` and `data-disabled:` on one marked so, `has-disabled:` and
 * `has-[…]:` on one that holds what they name. Any other variant (hover, focus, a group) is not
 * the state of being disabled and does not count.
 */
export function strength(element: Element, frame: Element): number {
	let found = 1;
	let node: Element | null = element;
	while (node) {
		for (const name of node.classList) {
			const match = /^(?:(.+):)?opacity-(\d+)$/.exec(name);
			if (match && applies(node, match[1])) found *= Number(match[2]) / 100;
		}
		node = node === frame ? null : node.parentElement;
	}
	return found;
}

function applies(node: Element, variant: string | undefined): boolean {
	if (variant === undefined) return true;
	if (variant === 'disabled') return node.matches(':disabled');
	if (variant === 'aria-disabled') return node.getAttribute('aria-disabled') === 'true';
	if (variant === 'data-disabled') return node.hasAttribute('data-disabled');
	if (variant === 'has-disabled') return node.querySelector(':disabled') !== null;
	const has = /^has-\[(.+)\]$/.exec(variant);
	return has !== null && node.querySelector(`:scope ${has[1].replaceAll('_', ' ')}`) !== null;
}
