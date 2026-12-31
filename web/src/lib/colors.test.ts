// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { describe, expect, it } from 'vitest';
import CSS from '../app.css?raw';
import { buttonVariants } from './components/ui/button/index.ts';
import {
	AIM,
	chipStyle,
	contrast,
	GROUND_SHARE,
	hexOf,
	isHex,
	isPalette,
	mix,
	PALETTE,
	parseHex,
	THEMES,
	writingShare,
	type Theme
} from './colors.ts';

/** The custom properties of the first block that `selector` opens with `{`. */
function tokens(selector: ':root' | '.dark'): Map<string, string> {
	const found = new Map<string, string>();
	const pattern = new RegExp(`^${selector.replace('.', '\\.')} \\{([^}]*)\\}`, 'gm');
	for (const block of CSS.matchAll(pattern)) {
		for (const [, name, value] of block[1].matchAll(/--([\w-]+):\s*([^;]+);/g)) {
			if (!found.has(name)) found.set(name, value.trim());
		}
	}
	return found;
}

const THEME_TOKENS: Record<Theme, Map<string, string>> = {
	light: tokens(':root'),
	dark: tokens('.dark')
};

type Rgb = ReturnType<typeof parseHex>;

/** A colour laid over another with this share, as the browser paints what is transparent. */
const over = (top: Rgb, ground: Rgb, share: number) =>
	top.map((channel, at) => share * channel + (1 - share) * ground[at]) as unknown as Rgb;

/** The colour a class draws after `prefix` (`bg-`, `hover:text-`), and how much of it: a token
 * (`bg-destructive/20`) or two of them mixed; null for a class of something else. */
function paint(name: string, prefix: string, of: (token: string) => Rgb) {
	if (!name.startsWith(prefix)) return null;
	const rest = name.slice(prefix.length);
	const mixed = /^\[color-mix\(in_oklch,var\(--([\w-]+)\),var\(--([\w-]+)\)_(\d+)%\)\]$/.exec(rest);
	if (mixed) {
		const [, one, other, percent] = mixed;
		return { colour: mix(of(one), of(other), 1 - Number(percent) / 100), share: 1 };
	}
	const [, token, percent] = /^([\w-]+)(?:\/(\d+))?$/.exec(rest) ?? [];
	if (!token || !THEME_TOKENS.light.has(token)) return null;
	return { colour: of(token), share: Number(percent ?? 100) / 100 };
}

function writing(hex: string, theme: Theme) {
	const own = parseHex(hex);
	const { card, text } = THEMES[theme];
	const ground = mix(own, parseHex(card), GROUND_SHARE);
	return contrast(mix(own, parseHex(text), writingShare(hex, theme)), ground);
}

describe('colors', () => {
	it.each(['light', 'dark'] as const)('the palette meets AA in %s', (theme) => {
		const found = THEME_TOKENS[theme];
		for (const color of PALETTE) {
			const ground = found.get(`tag-${color}`);
			const text = found.get(`tag-${color}-foreground`);
			expect(ground, color).toMatch(/^#[0-9a-f]{6}$/);
			expect(text, color).toMatch(/^#[0-9a-f]{6}$/);
			expect(contrast(parseHex(ground!), parseHex(text!)), color).toBeGreaterThanOrEqual(4.5);
		}
	});

	it.each(['light', 'dark'] as const)('keeps the lanes readable in %s', (theme) => {
		// Lane badges and the inbox counter write in the lane's colour on its ground.
		const found = THEME_TOKENS[theme];
		for (const lane of ['green', 'yellow', 'red', 'running']) {
			const ground = parseHex(found.get(`lane-${lane}`)!);
			const text = parseHex(found.get(`lane-${lane}-foreground`)!);
			expect(contrast(ground, text), lane).toBeGreaterThanOrEqual(4.5);
		}
	});

	it.each(['light', 'dark'] as const)('keeps the lanes as marks visible in %s', (theme) => {
		// The marks of the processing view are drawn like the lane chips (ground and text of the
		// lane); a pale ground stands out from the card by an edge in the lane's text colour.
		const found = THEME_TOKENS[theme];
		const card = parseHex(found.get('card')!);
		for (const lane of ['green', 'yellow', 'red']) {
			const edge = parseHex(found.get(`lane-${lane}-foreground`)!);
			expect(contrast(edge, card), lane).toBeGreaterThanOrEqual(3);
		}
	});

	describe.each(['light', 'dark'] as const)('a button in %s', (theme) => {
		const of = (name: string) => parseHex(THEME_TOKENS[theme].get(name)!);
		// The foot of a dialog lies half as dark over it (`bg-muted/50`).
		const grounds = {
			card: of('card'),
			background: of('background'),
			surface: of('surface'),
			foot: over(of('muted'), of('popover'), 0.5)
		};
		const VARIANTS = ['default', 'outline', 'secondary', 'ghost', 'destructive'] as const;

		it.each(VARIANTS)('keeps `%s` readable at rest and under the pointer', (variant) => {
			const classes = buttonVariants({ variant }).split(' ');
			/** What the classes draw in this theme, at rest or under the pointer: the last one wins. */
			const drawn = (kind: 'bg' | 'text', hover: boolean) => {
				const states = hover ? ['', 'hover:'] : [''];
				if (theme === 'dark') states.push(...states.map((state) => `dark:${state}`));
				return states
					.flatMap((state) => classes.map((name) => paint(name, `${state}${kind}-`, of)))
					.findLast((found) => found !== null);
			};
			for (const hover of [false, true]) {
				const text = drawn('text', hover)?.colour ?? of('foreground');
				const fill = drawn('bg', hover);
				for (const [name, ground] of Object.entries(grounds)) {
					const under = fill ? over(fill.colour, ground, fill.share) : ground;
					expect(contrast(text, under), `${name}, hover ${hover}`).toBeGreaterThanOrEqual(4.5);
				}
			}
		});
	});

	it.each(['light', 'dark'] as const)('mixes against the colours of %s', (theme) => {
		expect(THEME_TOKENS[theme].get('card')).toBe(THEMES[theme].card);
		expect(THEME_TOKENS[theme].get('foreground')).toBe(THEMES[theme].text);
	});

	it('keeps own colours readable in light and dark', () => {
		const steps = [0, 51, 102, 153, 204, 255];
		let worst = Infinity;
		for (const r of steps)
			for (const g of steps)
				for (const b of steps) {
					const hex = `#${[r, g, b].map((c) => c.toString(16).padStart(2, '0')).join('')}`;
					for (const theme of ['light', 'dark'] as const) {
						worst = Math.min(worst, writing(hex, theme));
					}
				}
		expect(worst).toBeGreaterThanOrEqual(AIM);
		// Extremes stay readable, with less than the preview's 70 %.
		expect(writing('#ffffff', 'light')).toBeGreaterThanOrEqual(4.5);
		expect(writing('#000000', 'dark')).toBeGreaterThanOrEqual(4.5);
		expect(writingShare('#ffffff', 'light')).toBeLessThan(0.7);
		// A middle colour keeps the preview's share.
		expect(writingShare('#b45309', 'light')).toBe(0.7);
	});

	it('reads a typed colour in either case, with or without its #', () => {
		for (const text of ['#12ab3f', '12AB3F', ' #12AB3f ']) expect(hexOf(text)).toBe('#12ab3f');
		expect(hexOf('#12ab3')).toBeNull();
	});

	it('names the chip colours as a style', () => {
		expect(chipStyle('red')).toBe(
			'--chip-bg: var(--tag-red); --chip-fg: var(--tag-red-foreground)'
		);
		expect(chipStyle('#B45309')).toMatch(
			/^--chip-own: #b45309; --chip-light: \d+%; --chip-dark: \d+%$/
		);
		expect(chipStyle(null)).toBeNull();
		expect(chipStyle('purple')).toBeNull();
		expect(isPalette('teal') && !isPalette('#123456')).toBe(true);
		expect(isHex('#a1B2c3') && !isHex('#a1b2c') && !isHex('teal')).toBe(true);
	});
});
