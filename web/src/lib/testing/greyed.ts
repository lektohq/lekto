/**
 * How strong `element` stands, by the opacity of itself and of what holds it, up to and
 * including `frame`: 1 is full, 0.5 half, as web/DESIGN.md ("Components") greys what cannot be
 * used now, 0.25 half of half. The classes are read as Tailwind applies them in the state the
 * DOM is in: `opacity-N` always, `disabled:` on a disabled element, `aria-disabled:` and
 * `data-disabled:` on one marked so, `has-disabled:` and `has-[…]:` on one that holds what they
 * name. Any other variant (hover, focus, a group) is not the state of being disabled and does
 * not count.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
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

/**
 * The utility of `prefix` (`cursor`, `bg`) that `element` shows in the state the DOM is in, read
 * from its classes as `strength` reads them: of those whose variants all apply, the one with the
 * most variants, whose selector is the more specific (the last of equals); null where none
 * applies. `hover: true` reads it under a resting pointer, where `hover:` applies too. So a test
 * tells whether something that cannot be used still shows a hand or a hover.
 */
export function shown(
	element: Element,
	prefix: string,
	{ hover = false }: { hover?: boolean } = {}
): string | null {
	let found: { utility: string; weight: number } | null = null;
	for (const name of element.classList) {
		const variants = split(name);
		const utility = variants.pop()!;
		if (!utility.startsWith(`${prefix}-`)) continue;
		const all = variants.every((variant) =>
			variant === 'hover' ? hover : applies(element, variant)
		);
		if (all && (found === null || variants.length >= found.weight)) {
			found = { utility, weight: variants.length };
		}
	}
	return found?.utility ?? null;
}

/** Whether `control` takes nothing now: disabled, or held in its place while it has the focus
 * (`lib/disabled-when.ts`). */
export function isOff(control: Element): boolean {
	return control.matches(':disabled') || control.getAttribute('aria-disabled') === 'true';
}

/** The variants of a class and its utility, split at the colons outside `[…]`. */
function split(name: string): string[] {
	const parts = [''];
	let depth = 0;
	for (const char of name) {
		if (char === '[') depth += 1;
		if (char === ']') depth -= 1;
		if (char === ':' && depth === 0) parts.push('');
		else parts[parts.length - 1] += char;
	}
	return parts;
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
