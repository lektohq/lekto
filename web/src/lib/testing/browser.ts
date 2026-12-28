/**
 * Stand-ins for what a browser differs in, each given back once the test finished.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
 */
import { onTestFinished, vi } from 'vitest';

/** `run` without storage, as in a private window or with blocked site data: reading
 * `localStorage` throws. */
export function withoutStorage(run: () => void): void {
	const storage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')!;
	Object.defineProperty(globalThis, 'localStorage', {
		configurable: true,
		get() {
			throw new Error('blocked');
		}
	});
	try {
		run();
	} finally {
		Object.defineProperty(globalThis, 'localStorage', storage);
	}
}

/** The browser of a device: its user agent and its touch points. */
export function deviceOf(agent: string, touchPoints = 0): void {
	vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(agent);
	const before = Object.getOwnPropertyDescriptor(navigator, 'maxTouchPoints');
	Object.defineProperty(navigator, 'maxTouchPoints', { value: touchPoints, configurable: true });
	onTestFinished(() => {
		if (before) Object.defineProperty(navigator, 'maxTouchPoints', before);
		else Reflect.deleteProperty(navigator, 'maxTouchPoints');
	});
}

/** A push subscription as a browser gives it. */
export const subscriptionAt = (endpoint: string) => ({
	endpoint,
	unsubscribe: vi.fn<() => Promise<boolean>>(async () => true),
	toJSON: () => ({ endpoint, keys: { p256dh: 'p', auth: 'a' } })
});

/** What a browser that can have notifications gives this device: a push subscription at
 * `endpoint` (or none until the person switches them on, then at `next`) and `shown`
 * notifications it still shows. */
export function pushBrowser(
	endpoint: string | null,
	{ shown = 0, next = 'https://push.example/next' } = {}
) {
	const subscription = endpoint === null ? null : subscriptionAt(endpoint);
	const notifications = Array.from({ length: shown }, () => ({ close: vi.fn() }));
	let current = subscription;
	const registration = {
		pushManager: {
			getSubscription: async () => current,
			subscribe: async () => (current = subscriptionAt(next))
		},
		getNotifications: async () => notifications
	};
	const badge = vi.fn(async () => {});
	const has = {
		serviceWorker: { getRegistration: async () => registration },
		setAppBadge: vi.fn(async () => {}),
		clearAppBadge: badge
	};
	for (const [name, value] of Object.entries(has))
		Object.defineProperty(navigator, name, { value, configurable: true });
	onTestFinished(() => {
		for (const name of Object.keys(has)) Reflect.deleteProperty(navigator, name);
	});
	vi.stubGlobal('PushManager', class {});
	vi.stubGlobal('Notification', {
		permission: 'granted',
		requestPermission: async () => 'granted'
	});
	return { subscription, notifications, badgeCleared: badge, current: () => current };
}
