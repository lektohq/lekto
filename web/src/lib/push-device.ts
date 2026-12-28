import { unwrap } from '#lib/api/call.ts';
import { api } from '#lib/api/client.ts';
import { setAppBadge } from '#lib/app-badge.ts';
import { BASE } from '#lib/base.ts';
import { appleDevice, isAndroid } from '#lib/install.svelte.ts';
import { getLocale } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { isLocale } from '#lib/paraglide/runtime.js';
import {
	enterDevice,
	keyBytes,
	moveDevice,
	noteDevice,
	ownDevice,
	removeDevice,
	subscribeWith
} from '#lib/push-subscription.ts';

/**
 * Notifications on this device (web/DESIGN.md, "App"): whether it can have them, its
 * subscription at its push service and a name for it. The server keeps the devices
 * (`/push/devices`); the service worker shows what comes (`src/service-worker/`).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
 */

/** `ready`: the browser can subscribe; `install-first`: an iPhone or iPad in Safari, where only
 * the app on the Home Screen gets notifications; `unsupported`: no push in this browser. */
export type PushSupport = 'ready' | 'install-first' | 'unsupported';

/** Whether the app runs installed, on its own (not in a browser tab). */
export function installed(): boolean {
	const ios = (navigator as Navigator & { standalone?: boolean }).standalone === true;
	return ios || window.matchMedia('(display-mode: standalone)').matches;
}

export function pushSupport(): PushSupport {
	const apple = appleDevice();
	if ((apple === 'iPhone' || apple === 'iPad') && !installed()) return 'install-first';
	const capable =
		'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
	return capable ? 'ready' : 'unsupported';
}

async function registration(): Promise<ServiceWorkerRegistration | null> {
	if (!('serviceWorker' in navigator)) return null;
	return (await navigator.serviceWorker.getRegistration(`${BASE}/`)) ?? null;
}

/** This browser's subscription, if it has one. With `publicKey` (the server's key now): only
 * one made with that key; one of an earlier key counts as off (docs/reference/configuration.md,
 * `LEKTO_PUSH_VAPID_PRIVATE_KEY`). */
export async function currentSubscription(
	publicKey: string | null = null
): Promise<PushSubscription | null> {
	const found = await registration();
	const held = found ? await found.pushManager.getSubscription() : null;
	return held && publicKey !== null && !madeWith(held, publicKey) ? null : held;
}

/** Whether `subscription` was made with the server key `publicKey`; a browser that does not
 * tell the key of a subscription is taken at its word. */
export function madeWith(subscription: PushSubscription, publicKey: string): boolean {
	const held = subscription.options?.applicationServerKey;
	if (!held) return true;
	const [own, wanted] = [new Uint8Array(held), keyBytes(publicKey)];
	return own.length === wanted.length && own.every((byte, index) => byte === wanted[index]);
}

/** Ask the person (from a tap) and subscribe; `denied` if they
 * said no or blocked it before, `unavailable` without a service worker (`pnpm dev`). */
export async function subscribe(
	publicKey: string
): Promise<PushSubscription | 'denied' | 'unavailable'> {
	if ((await Notification.requestPermission()) !== 'granted') return 'denied';
	const found = await registration();
	if (!found) return 'unavailable';
	// A subscription of an earlier server key ends first, and the server forgets its device.
	const held = await found.pushManager.getSubscription();
	if (held && !madeWith(held, publicKey)) {
		await forget(held);
		await held.unsubscribe();
	}
	return subscribeWith(found.pushManager, publicKey);
}

/** How long signing out waits for the device to be given up. */
const LEAVE_WITHIN_MS = 3000;

/** End this browser's subscription and close the notifications it still shows. */
async function silence(found: ServiceWorkerRegistration, subscription: PushSubscription | null) {
	await noteDevice(null);
	await subscription?.unsubscribe().catch(() => false);
	const shown = await found.getNotifications().catch(() => []);
	for (const notification of shown) notification.close();
}

/** The server forgets the device of `subscription`; if it cannot be told, the ended
 * subscription tells it with the next message it tries to send. Never throws. */
async function forget(subscription: PushSubscription): Promise<void> {
	// Offline, or the session is gone already.
	await removeDevice(subscription.endpoint).catch(() => undefined);
}

async function leave(): Promise<void> {
	const found = await registration();
	if (!found) return;
	const subscription = await found.pushManager.getSubscription();
	if (subscription) await forget(subscription);
	await silence(found, subscription);
}

/**
 * Give this device up, before the person signs out (the session must still hold): it gets no
 * more notifications of theirs, shows none any more, and the app's icon loses its number. Never
 * throws and never holds signing out up for long.
 */
export async function leaveDevice(): Promise<void> {
	let timer: ReturnType<typeof setTimeout> | undefined;
	const late = new Promise<void>((resolve) => (timer = setTimeout(resolve, LEAVE_WITHIN_MS)));
	try {
		await Promise.race([leave(), late]);
	} catch {
		// Signing out goes on.
	} finally {
		clearTimeout(timer);
		setAppBadge(null);
	}
}

/** The tag of the notification that says what waits (`WAITING_TAG` in the core's `push.py`). */
const WAITING_TAG = 'lekto-waiting';

/**
 * Close the notification "… wait for you" this device still shows: the app is open and nothing
 * waits any more. Never throws.
 */
export async function closeWaiting(): Promise<void> {
	try {
		const found = await registration();
		const shown = (await found?.getNotifications({ tag: WAITING_TAG })) ?? [];
		for (const notification of shown) notification.close();
	} catch {
		// A browser without notifications: nothing to close.
	}
}

/** Switch notifications on for `user` with the subscription the browser gave. */
export async function switchDeviceOn(user: string, subscription: PushSubscription): Promise<void> {
	await enterDevice(subscription, { user, name: deviceName(), locale: getLocale() });
}

/** Switch them off on this device, which the server has forgotten already. */
export async function switchDeviceOff(): Promise<void> {
	await noteDevice(null);
	await (await currentSubscription())?.unsubscribe();
}

/**
 * Settle whose a subscription of this browser is. One of the signed-in user's devices stays. One
 * the browser gave another address since `user` switched notifications on is entered under it.
 * Any other ends: someone else switched them on here and never signed out (their session ran
 * out), or the device was removed elsewhere. Called once the app starts for a user. Never
 * throws; without an answer of the API the subscription stays as it is.
 */
export async function settleSubscription(user: string): Promise<void> {
	try {
		const found = await registration();
		const subscription = await found?.pushManager.getSubscription();
		if (!found || !subscription) return;
		const { endpoint } = subscription;
		const own = await ownDevice();
		const devices = await unwrap(api.GET('/api/v1/push/devices'));
		const here = devices.find((device) => device.endpoint === endpoint);
		if (here) {
			const { name, locale } = here;
			await noteDevice({ user, endpoint, name, locale: isLocale(locale) ? locale : getLocale() });
		} else if (own?.user === user && own.endpoint !== endpoint) {
			await moveDevice(own, subscription);
		} else {
			await silence(found, subscription);
		}
	} catch {
		// Not now: the next start tries again.
	}
}

function browserName(agent: string): string {
	if (/Edg\//.test(agent)) return 'Edge';
	if (/Firefox\//.test(agent)) return 'Firefox';
	if (/Chrome\//.test(agent)) return 'Chrome';
	if (/Safari\//.test(agent)) return 'Safari';
	return m.device_browser();
}

function systemName(agent: string): string {
	if (/Windows/.test(agent)) return 'Windows';
	if (/CrOS/.test(agent)) return 'ChromeOS';
	if (/Linux/.test(agent)) return 'Linux';
	return '';
}

/** What the device list calls this device: "iPhone", "Mac · Safari", "Android · Chrome". */
export function deviceName(): string {
	const agent = navigator.userAgent;
	const apple = appleDevice();
	if (apple === 'iPhone' || apple === 'iPad') return apple;
	const system = apple ?? (isAndroid() ? 'Android' : systemName(agent));
	return [system, browserName(agent)].filter(Boolean).join(' · ');
}

/** Where the person allows notifications again after blocking them, for this device: on an
 * iPhone or iPad the system's settings of the app (push is only in the app there), on Android
 * those of the installed app or the browser's address bar, tapped; on a Mac the app in the Dock
 * has settings of its own, apart from Safari's, and macOS asks once more for the app. */
export type UnblockStep =
	'ios-app' | 'android-app' | 'address-bar-tap' | 'dock-app' | 'safari' | 'address-bar' | 'macos';

export function unblockSteps(): UnblockStep[] {
	const apple = appleDevice();
	if (apple === 'iPhone' || apple === 'iPad') return ['ios-app'];
	if (isAndroid()) return [installed() ? 'android-app' : 'address-bar-tap'];
	const steps: UnblockStep[] = [];
	if (browserName(navigator.userAgent) === 'Safari')
		steps.push(installed() ? 'dock-app' : 'safari');
	else steps.push('address-bar');
	if (apple === 'Mac') steps.push('macos');
	return steps;
}

/** Whether the person has blocked notifications for this app. */
export function notificationsBlocked(): boolean {
	return 'Notification' in window && Notification.permission === 'denied';
}

/**
 * Tell `changed` whenever the person may have changed that outside the app: they come back
 * from the settings (the tab or the app shows again, the window gets the focus). Returns what
 * ends the watching.
 */
export function watchPermission(changed: () => void): () => void {
	const back = () => {
		if (document.visibilityState === 'visible') changed();
	};
	document.addEventListener('visibilitychange', back);
	window.addEventListener('focus', back);
	return () => {
		document.removeEventListener('visibilitychange', back);
		window.removeEventListener('focus', back);
	};
}
