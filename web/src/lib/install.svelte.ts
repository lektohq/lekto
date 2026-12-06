/**
 * Installing the app from within it (web/DESIGN.md, "App"). Chrome and Edge offer it through
 * `beforeinstallprompt`, which this keeps for a button of Lekto's own; Safari has no such event
 * (there it is the share menu's "Zum Home-Bildschirm").
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
 */

interface InstallPromptEvent extends Event {
	prompt(): Promise<void>;
	userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>;
}

class Install {
	#prompt = $state<InstallPromptEvent | null>(null);

	// The browser's offer is heard from the start, before the app is drawn.
	constructor() {
		if (typeof window === 'undefined') return;
		window.addEventListener('beforeinstallprompt', (event) => {
			event.preventDefault();
			this.#prompt = event as InstallPromptEvent;
		});
		window.addEventListener('appinstalled', () => (this.#prompt = null));
	}

	/** Whether the browser would install the app now. */
	get available(): boolean {
		return this.#prompt !== null;
	}

	/** Ask the browser to install the app; its own dialog asks the person. */
	async ask(): Promise<void> {
		const prompt = this.#prompt;
		if (!prompt) return;
		this.#prompt = null;
		await prompt.prompt();
	}
}

export const install = new Install();

/** Android: the share sheet takes an installed app (the manifest's `share_target`). */
export function isAndroid(): boolean {
	return /Android/i.test(navigator.userAgent);
}

export type AppleDevice = 'iPhone' | 'iPad' | 'Mac';

/** iPhone, iPad or Mac: the share sheet takes a shortcut there (web/DESIGN.md, "App"). A
 * "Macintosh" with a touch screen is an iPad. */
export function appleDevice(): AppleDevice | null {
	const agent = navigator.userAgent;
	if (/iPhone|iPod/.test(agent)) return 'iPhone';
	if (/iPad/.test(agent)) return 'iPad';
	if (/Macintosh/.test(agent)) return navigator.maxTouchPoints > 1 ? 'iPad' : 'Mac';
	return null;
}
