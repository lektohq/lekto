import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { setLocale } from '#lib/paraglide/runtime.js';
import {
	closeWaiting,
	deviceName,
	currentSubscription,
	leaveDevice,
	notificationsBlocked,
	pushSupport,
	settleSubscription,
	subscribe,
	switchDeviceOff,
	switchDeviceOn,
	unblockSteps,
	watchPermission
} from '#lib/push-device.ts';
import { keyBytes, noteDevice, ownDevice } from '#lib/push-subscription.ts';
import {
	calls,
	fakeApi,
	noContent,
	offline,
	problem,
	recording,
	type Sent
} from '#lib/testing/api.ts';
import { deviceOf as agent, pushBrowser } from '#lib/testing/browser.ts';
import { fakeCaches } from '#lib/testing/caches.ts';
import { pushDeviceOf } from '#lib/testing/users.ts';

describe('this device', () => {
	it('turns the server key into bytes', () => {
		expect([...keyBytes('BAEC_w')]).toEqual([4, 1, 2, 255]);
	});

	it('names the device by what it is and the browser', () => {
		agent('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15', 5);
		expect(deviceName()).toBe('iPhone');
		agent(
			'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.0 Safari/605.1.15'
		);
		expect(deviceName()).toBe('Mac · Safari');
		agent(
			'Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Chrome/140.0 Mobile Safari/537.36',
			5
		);
		expect(deviceName()).toBe('Android · Chrome');
		agent(
			'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0 Safari/537.36 Edg/140.0'
		);
		expect(deviceName()).toBe('Windows · Edge');
		agent('Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0');
		expect(deviceName()).toBe('Linux · Firefox');
	});

	it('asks for the app on the Home Screen first on an iPhone, where only it gets them', () => {
		pushBrowser(null);
		agent('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15', 5);
		expect(pushSupport()).toBe('install-first');
		// What Safari says in the app from the Home Screen.
		Object.defineProperty(navigator, 'standalone', { value: true, configurable: true });
		onTestFinished(() => void Reflect.deleteProperty(navigator, 'standalone'));
		expect(pushSupport()).toBe('ready');
	});

	it('says where to allow notifications again in this browser', () => {
		vi.spyOn(window, 'matchMedia').mockReturnValue({ matches: false } as MediaQueryList);
		agent(
			'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.0 Safari/605.1.15'
		);
		expect(unblockSteps()).toEqual(['safari', 'macos']);
		vi.spyOn(window, 'matchMedia').mockReturnValue({ matches: true } as MediaQueryList);
		expect(unblockSteps()).toEqual(['dock-app', 'macos']);
		agent(
			'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0 Safari/537.36'
		);
		expect(unblockSteps()).toEqual(['address-bar']);
	});

	it('names the settings of a phone, not a Mac’s menu bar or a click', () => {
		const standalone = (matches: boolean) =>
			vi.spyOn(window, 'matchMedia').mockReturnValue({ matches } as MediaQueryList);
		// The installed app on an iPhone and an iPad (their web apps send no "Safari/").
		standalone(true);
		agent(
			'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148'
		);
		expect(unblockSteps()).toEqual(['ios-app']);
		agent('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Mobile/15E148', 5);
		expect(unblockSteps()).toEqual(['ios-app']);
		// Android: the installed app has no address bar; the browser's is tapped.
		const android =
			'Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Chrome/140.0 Mobile Safari/537.36';
		agent(android);
		expect(unblockSteps()).toEqual(['android-app']);
		standalone(false);
		expect(unblockSteps()).toEqual(['address-bar-tap']);
	});

	it('reads the permission again when the person comes back from the settings', () => {
		vi.stubGlobal('Notification', { permission: 'denied' });
		expect(notificationsBlocked()).toBe(true);
		const changed = vi.fn();
		const stop = watchPermission(changed);
		window.dispatchEvent(new Event('focus'));
		document.dispatchEvent(new Event('visibilitychange'));
		expect(changed).toHaveBeenCalledTimes(2);
		vi.stubGlobal('Notification', { permission: 'granted' });
		expect(notificationsBlocked()).toBe(false);
		// Going away changes nothing yet.
		const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
		document.dispatchEvent(new Event('visibilitychange'));
		expect(changed).toHaveBeenCalledTimes(2);
		visibility.mockReturnValue('visible');
		stop();
		window.dispatchEvent(new Event('focus'));
		expect(changed).toHaveBeenCalledTimes(2);
	});
});

const ENDPOINT = 'https://push.example/own';

describe('a subscription of an earlier server key', () => {
	// Two keys of the server, as bytes and as the base64url text the API gives.
	const OLD = 'AQID';
	const NEW = 'BAUG';

	/** A browser that holds a subscription made with `key` and refuses a second with another. */
	function browserSubscribed(key: string) {
		const held = {
			endpoint: ENDPOINT,
			options: { applicationServerKey: keyBytes(key).buffer },
			unsubscribe: vi.fn<() => Promise<boolean>>(async () => true)
		};
		let current: typeof held | null = held;
		held.unsubscribe.mockImplementation(async () => {
			current = null;
			return true;
		});
		const made = { endpoint: 'https://push.example/new' };
		const subscribing = vi.fn(async () => {
			if (current) throw new DOMException('another key', 'InvalidStateError');
			return made;
		});
		vi.stubGlobal('Notification', { requestPermission: async () => 'granted' });
		vi.stubGlobal('navigator', {
			userAgent: 'test',
			serviceWorker: {
				// The worker of the app's scope, `/ui/`.
				getRegistration: async (address: string) =>
					address.startsWith('/ui/')
						? { pushManager: { getSubscription: async () => current, subscribe: subscribing } }
						: undefined
			}
		});
		return { held, made, subscribing };
	}

	it('ends it and has the server forget its device before subscribing anew', async () => {
		const { held, made, subscribing } = browserSubscribed(OLD);
		const api = fakeApi({
			'GET /api/v1/push/devices': () => [pushDeviceOf('d-own', ENDPOINT)],
			'DELETE /api/v1/push/devices/d-own': () => noContent()
		});
		vi.stubGlobal('fetch', api);
		expect(await subscribe(NEW)).toBe(made);
		expect(held.unsubscribe).toHaveBeenCalledOnce();
		// Every push is shown to the person: browsers take no other subscription.
		expect(subscribing).toHaveBeenLastCalledWith({
			userVisibleOnly: true,
			applicationServerKey: keyBytes(NEW)
		});
		expect(calls(api)).toContain('DELETE /api/v1/push/devices/d-own');
	});

	it('keeps a subscription made with the key the server has', async () => {
		const { held, subscribing } = browserSubscribed(NEW);
		vi.stubGlobal('fetch', fakeApi());
		await expect(subscribe(NEW)).rejects.toThrow();
		expect(held.unsubscribe).not.toHaveBeenCalled();
		expect(subscribing).toHaveBeenCalledOnce();
	});

	it('counts the device as off while its subscription is of another key', async () => {
		browserSubscribed(OLD);
		expect(await currentSubscription(NEW)).toBeNull();
		expect((await currentSubscription(OLD))?.endpoint).toBe(ENDPOINT);
		// A key that only begins like the own is another.
		expect(await currentSubscription('AQIDBA')).toBeNull();
		// Without a key to compare with, the subscription as it is.
		expect((await currentSubscription())?.endpoint).toBe(ENDPOINT);
	});
});

describe('switching notifications on', () => {
	it('subscribes only once the person said yes, not where the question is left open', async () => {
		const { current } = pushBrowser(null);
		for (const answer of ['default', 'denied']) {
			vi.stubGlobal('Notification', { requestPermission: async () => answer });
			expect(await subscribe('AQID'), answer).toBe('denied');
		}
		expect(current()).toBeNull();
	});

	it('is not possible without a service worker, though the person said yes', async () => {
		vi.stubGlobal('Notification', { requestPermission: async () => 'granted' });
		vi.stubGlobal('navigator', {
			userAgent: 'test',
			serviceWorker: { getRegistration: async () => undefined }
		});
		expect(await subscribe('AQID')).toBe('unavailable');
	});
});

describe('the notification of what waits, once nothing waits', () => {
	it('is closed by the open app, and only that one', async () => {
		const asked: unknown[] = [];
		const waiting = [{ close: vi.fn() }];
		vi.stubGlobal('navigator', {
			userAgent: 'test',
			serviceWorker: {
				getRegistration: async () => ({
					getNotifications: async (filter: unknown) => {
						asked.push(filter);
						return waiting;
					}
				})
			}
		});
		await closeWaiting();
		expect(asked).toEqual([{ tag: 'lekto-waiting' }]);
		expect(waiting[0].close).toHaveBeenCalledOnce();
	});

	it('does nothing in a browser without a service worker', async () => {
		vi.stubGlobal('navigator', { userAgent: 'test' });
		await expect(closeWaiting()).resolves.toBeUndefined();
	});
});

describe('giving this device up on signing out', () => {
	it('removes the device at the server, ends the subscription, closes what is shown', async () => {
		const { subscription, notifications, badgeCleared } = pushBrowser(ENDPOINT, { shown: 2 });
		const api = fakeApi({
			'GET /api/v1/push/devices': () => [
				pushDeviceOf('d-other', 'https://push.example/phone'),
				pushDeviceOf('d-own', ENDPOINT)
			],
			'DELETE /api/v1/push/devices/d-own': () => noContent()
		});
		vi.stubGlobal('fetch', api);

		await leaveDevice();

		// Only this browser's device, not the person's other ones.
		expect(calls(api).filter((call) => call.startsWith('DELETE'))).toEqual([
			'DELETE /api/v1/push/devices/d-own'
		]);
		expect(subscription!.unsubscribe).toHaveBeenCalledTimes(1);
		for (const notification of notifications) expect(notification.close).toHaveBeenCalled();
		expect(badgeCleared).toHaveBeenCalled();
	});

	it('ends the subscription even when the server cannot be told', async () => {
		const { subscription, badgeCleared } = pushBrowser(ENDPOINT, { shown: 1 });
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/push/devices': offline }));

		await expect(leaveDevice()).resolves.toBeUndefined();

		expect(subscription!.unsubscribe).toHaveBeenCalledTimes(1);
		expect(badgeCleared).toHaveBeenCalled();
	});

	it('asks the server nothing without a subscription, and still clears what is shown', async () => {
		const { notifications, badgeCleared } = pushBrowser(null, { shown: 1 });
		const api = fakeApi();
		vi.stubGlobal('fetch', api);

		await leaveDevice();

		expect(calls(api)).toEqual([]);
		expect(notifications[0].close).toHaveBeenCalled();
		expect(badgeCleared).toHaveBeenCalled();
	});

	it('does not hold signing out up when the push service does not answer', async () => {
		vi.useFakeTimers();
		const { subscription } = pushBrowser(ENDPOINT);
		subscription!.unsubscribe.mockReturnValue(new Promise(() => {}));
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/push/devices': () => [] }));

		let left = false;
		const leaving = leaveDevice().then(() => (left = true));
		await vi.advanceTimersByTimeAsync(2999);
		expect(left).toBe(false);
		await vi.advanceTimersByTimeAsync(1);
		await leaving;
		expect(left).toBe(true);
	});

	it('works in a browser without a service worker', async () => {
		vi.stubGlobal('navigator', { userAgent: 'test' });
		await expect(leaveDevice()).resolves.toBeUndefined();
	});
});

describe('a subscription this browser has as the app starts', () => {
	const PHONE = pushDeviceOf('d-phone', 'https://push.example/phone');
	const NOTE = { user: 'u1', endpoint: ENDPOINT, name: 'Mac · Safari', locale: 'de' } as const;

	beforeEach(() => {
		fakeCaches();
	});

	/** The API with the devices of the signed-in user. */
	function serve(devices: ReturnType<typeof pushDeviceOf>[]) {
		const sent: Sent[] = [];
		const api = fakeApi(
			recording(
				{
					'GET /api/v1/push/devices': () => devices,
					'POST /api/v1/push/devices': () => pushDeviceOf('d-new', ENDPOINT),
					'DELETE /api/v1/push/devices/d-own': () => noContent()
				},
				sent
			)
		);
		vi.stubGlobal('fetch', api);
		return { api, sent };
	}

	it("ends when it is none of the signed-in user's devices", async () => {
		const { subscription, notifications } = pushBrowser(ENDPOINT, { shown: 1 });
		const { api } = serve([PHONE]);

		await settleSubscription('u1');

		expect(subscription!.unsubscribe).toHaveBeenCalledTimes(1);
		expect(notifications[0].close).toHaveBeenCalled();
		// The device is another user's: nothing to delete for this one.
		expect(calls(api)).toEqual(['GET /api/v1/push/devices']);
	});

	it("stays when it is one of the user's own devices, which the device notes", async () => {
		const { subscription, notifications } = pushBrowser(ENDPOINT, { shown: 1 });
		serve([pushDeviceOf('d-own', ENDPOINT)]);

		await settleSubscription('u1');

		expect(subscription!.unsubscribe).not.toHaveBeenCalled();
		expect(notifications[0].close).not.toHaveBeenCalled();
		expect(await ownDevice()).toEqual(NOTE);
	});

	it('moves to the address the browser gave it since', async () => {
		const RENEWED = 'https://push.example/renewed';
		await noteDevice(NOTE);
		const { subscription, notifications } = pushBrowser(RENEWED, { shown: 1 });
		const { api, sent } = serve([PHONE, pushDeviceOf('d-own', ENDPOINT)]);

		await settleSubscription('u1');

		expect(subscription!.unsubscribe).not.toHaveBeenCalled();
		expect(notifications[0].close).not.toHaveBeenCalled();
		// The old address goes first: a person has a limited number of devices.
		expect(calls(api).filter((call) => !call.startsWith('GET'))).toEqual([
			'DELETE /api/v1/push/devices/d-own',
			'POST /api/v1/push/devices'
		]);
		expect(sent.at(-1)!.body).toEqual({
			endpoint: RENEWED,
			keys: { p256dh: 'p', auth: 'a' },
			name: 'Mac · Safari',
			locale: 'de'
		});
		expect(await ownDevice()).toEqual({ ...NOTE, endpoint: RENEWED });
	});

	it('moves also where the server has let go of the old address by itself', async () => {
		await noteDevice(NOTE);
		const { subscription } = pushBrowser('https://push.example/renewed');
		const { api } = serve([]);

		await settleSubscription('u1');

		expect(subscription!.unsubscribe).not.toHaveBeenCalled();
		expect(calls(api)).toContain('POST /api/v1/push/devices');
	});

	it('is still to be moved by the next start where this one cannot tell the server', async () => {
		await noteDevice(NOTE);
		const { subscription } = pushBrowser('https://push.example/renewed');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/push/devices': () => [],
				'POST /api/v1/push/devices': () => problem(500)
			})
		);
		await expect(settleSubscription('u1')).resolves.toBeUndefined();
		expect(subscription!.unsubscribe).not.toHaveBeenCalled();
		expect(await ownDevice()).toEqual(NOTE);
	});

	it('ends where the device was removed elsewhere, its address as it was', async () => {
		await noteDevice(NOTE);
		const { subscription } = pushBrowser(ENDPOINT);
		const { api } = serve([PHONE]);

		await settleSubscription('u1');

		expect(subscription!.unsubscribe).toHaveBeenCalledTimes(1);
		expect(calls(api)).toEqual(['GET /api/v1/push/devices']);
		expect(await ownDevice()).toBeNull();
	});

	it('ends where someone else switched it on, renewed or not', async () => {
		await noteDevice(NOTE);
		const { subscription } = pushBrowser('https://push.example/renewed');
		const { api } = serve([PHONE]);

		await settleSubscription('u2');

		expect(subscription!.unsubscribe).toHaveBeenCalledTimes(1);
		expect(calls(api)).toEqual(['GET /api/v1/push/devices']);
		expect(await ownDevice()).toBeNull();
	});

	it('stays while the API does not say whose it is', async () => {
		const { subscription } = pushBrowser(ENDPOINT);
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/push/devices': () => problem(500) }));

		await expect(settleSubscription('u1')).resolves.toBeUndefined();

		expect(subscription!.unsubscribe).not.toHaveBeenCalled();
	});

	it('asks the API nothing in a browser without a subscription', async () => {
		pushBrowser(null);
		const { api } = serve([]);
		await settleSubscription('u1');
		expect(calls(api)).toEqual([]);
	});

	it('is entered also where the device has no room for a note', async () => {
		fakeCaches().room = 0;
		const { subscription } = pushBrowser(ENDPOINT);
		const { api } = serve([]);
		await switchDeviceOn('u1', subscription as unknown as PushSubscription);
		expect(calls(api)).toContain('POST /api/v1/push/devices');
		expect(await ownDevice()).toBeNull();
	});

	it('is noted when switched on, and the note gone when switched off or signed out', async () => {
		const { subscription } = pushBrowser(ENDPOINT);
		const { sent } = serve([]);
		setLocale('de', { reload: false });

		await switchDeviceOn('u1', subscription as unknown as PushSubscription);
		expect(sent.at(-1)!.body).toMatchObject({ endpoint: ENDPOINT, locale: 'de' });
		expect(await ownDevice()).toMatchObject({ user: 'u1', endpoint: ENDPOINT, locale: 'de' });

		await switchDeviceOff();
		expect(subscription!.unsubscribe).toHaveBeenCalledTimes(1);
		expect(await ownDevice()).toBeNull();

		await switchDeviceOn('u1', subscription as unknown as PushSubscription);
		await leaveDevice();
		expect(await ownDevice()).toBeNull();
	});
});
