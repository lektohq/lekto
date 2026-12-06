// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-ui.md`.
import type { Component } from 'svelte';

// Colors are tokens that follow the theme (`var(--chart-1)`); a chart has no theme of its own.
export type ChartConfig = {
	[k in string]: {
		label?: string;
		icon?: Component;
		color?: string;
	};
};
