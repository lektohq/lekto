<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { onMount } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { focusAfterDelete } from '#lib/after-delete.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import PanelState from '#lib/components/PanelState.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import SwitchRow from '#lib/components/SwitchRow.svelte';
	import { without } from '#lib/entries.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { getLocale, formatMoment } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import { appleDevice } from '#lib/install.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import {
		currentSubscription,
		deviceName,
		notificationsBlocked,
		pushSupport,
		subscribe,
		unblockSteps,
		watchPermission,
		type UnblockStep
	} from '#lib/push-device.ts';

	// Settings › Benachrichtigungen (web/DESIGN.md, "App"): this device (switch on, test, switch
	// off; on an iPhone in Safari the way into the app instead), what the person is told about,
	// whether titles show on a locked screen, and their devices.
	type Device = components['schemas']['PushDeviceOut'];
	type Kind = components['schemas']['PushPreferencesOut']['offered'][number];
	type Choice = { kinds: Kind[]; titles: boolean };

	const support = pushSupport();
	let enabled = $state<boolean | null>(null);
	let publicKey = $state<string | null>(null);
	let devices = $state<Device[] | null>(null);
	let devicesTitle = $state<HTMLElement | null>(null);
	// What the switches show: what the last one asks for until the server has answered (`wanted`),
	// else what the server has as far as it has answered (`confirmed`).
	let confirmed = $state<Choice>({ kinds: [], titles: true });
	let wanted = $state<Choice | null>(null);
	const { kinds, titles } = $derived(wanted ?? confirmed);
	// How many times one was flipped, and which of them `confirmed` answers.
	let flips = 0;
	let answered = 0;
	let endpoint = $state<string | null>(null);
	let problem = $state<string | null>(null);
	let busy = $state(false);
	let blocked = $state(support === 'ready' && notificationsBlocked());
	let removing = $state<Device | null>(null);

	const here = $derived(devices?.find((device) => device.endpoint === endpoint) ?? null);
	const LABELS: Record<Kind, () => string> = {
		waiting: m.notifications_kind_waiting,
		rule: m.notifications_kind_rule,
		webhook_disabled: m.notifications_kind_webhook_disabled,
		mailbox_failed: m.notifications_kind_mailbox_failed,
		folder_failed: m.notifications_kind_folder_failed,
		job_failed: m.notifications_kind_job_failed,
		proposals: m.notifications_kind_proposals
	};
	/** The kinds in the order of `LABELS`, those the API offers the person by their rights. */
	let offered = $state<Kind[]>([]);
	const shown = $derived((Object.keys(LABELS) as Kind[]).filter((kind) => offered.includes(kind)));
	// Where to allow them again, for this browser (a Dock app has settings of its own).
	const UNBLOCK: Record<UnblockStep, () => string> = {
		'ios-app': m.notifications_unblock_ios_app,
		'android-app': m.notifications_unblock_android_app,
		'address-bar-tap': m.notifications_unblock_address_bar_tap,
		'dock-app': m.notifications_unblock_dock_app,
		safari: m.notifications_unblock_safari,
		'address-bar': m.notifications_unblock_address_bar,
		macos: m.notifications_unblock_macos
	};
	const unblock = support === 'ready' ? unblockSteps() : [];
	// The device the hint to install the app first names (only an iPhone or iPad gets it).
	const device = appleDevice() === 'iPad' ? 'iPad' : 'iPhone';

	const begin = latest();
	async function load() {
		const current = begin();
		const [before, saving] = [flips, wanted !== null];
		problem = null;
		try {
			const [settings, list, preferences] = await Promise.all([
				unwrap(api.GET('/api/v1/push')),
				unwrap(api.GET('/api/v1/push/devices')),
				unwrap(api.GET('/api/v1/push/preferences'))
			]);
			if (!current()) return;
			enabled = settings.enabled;
			publicKey = settings.public_key;
			devices = list;
			offered = preferences.offered;
			// Perhaps read before a switch was saved, flipped earlier or meanwhile: its answer is newer.
			if (!saving && before === flips) confirmed = preferences;
			endpoint =
				support === 'ready' ? ((await currentSubscription(publicKey))?.endpoint ?? null) : null;
		} catch (failure) {
			if (current()) problem = describeError(failure);
		}
	}

	onMount(() => {
		void load();
		// Allowed again in the settings: the card knows once the person is back, without a reload.
		return watchPermission(() => (blocked = support === 'ready' && notificationsBlocked()));
	});

	async function switchOn() {
		if (busy || !publicKey) return;
		busy = true;
		try {
			const subscription = await subscribe(publicKey);
			if (subscription === 'denied') {
				blocked = true;
				return;
			}
			if (subscription === 'unavailable') {
				toast.error(m.notifications_unsupported());
				return;
			}
			const keys = subscription.toJSON().keys ?? {};
			await unwrap(
				api.POST('/api/v1/push/devices', {
					body: {
						endpoint: subscription.endpoint,
						keys: { p256dh: keys.p256dh ?? '', auth: keys.auth ?? '' },
						name: deviceName(),
						locale: getLocale()
					}
				})
			);
			await load();
		} catch (failure) {
			reportError(failure);
		} finally {
			busy = false;
		}
	}

	async function switchOff() {
		if (!here) return;
		removing = here;
	}

	async function remove() {
		const device = removing;
		if (!device) return;
		await unwrap(api.DELETE('/api/v1/push/devices/{id}', { params: { path: { id: device.id } } }));
		if (device.endpoint === endpoint) await (await currentSubscription())?.unsubscribe();
		if (devices) devices = without(devices, device.id);
		focusAfterDelete(null, devicesTitle);
		void load();
	}

	async function test() {
		if (!here || busy) return;
		busy = true;
		try {
			const result = await unwrap(
				api.POST('/api/v1/push/devices/{id}/test', { params: { path: { id: here.id } } })
			);
			if (result.outcome === 'delivered') toast.success(m.notifications_test_sent());
			else if (result.outcome === 'gone') {
				toast.error(m.notifications_test_gone());
				await load();
			} else toast.error(m.notifications_test_failed());
		} catch (failure) {
			reportError(failure);
		} finally {
			busy = false;
		}
	}

	// A switch takes effect at once (web/DESIGN.md, "Saving and leaving"). Of the answers to
	// several, that to the newest counts, however late an earlier one comes; one that fails counts
	// for nothing, and the switches stand as the server has them.
	async function save(choice: Choice) {
		const flip = ++flips;
		wanted = choice;
		try {
			const saved = await unwrap(api.PUT('/api/v1/push/preferences', { body: choice }));
			if (flip > answered) {
				answered = flip;
				confirmed = saved;
			}
		} catch (failure) {
			reportError(failure);
		}
		if (flip === flips) wanted = null;
	}

	function toggle(kind: Kind, on: boolean) {
		const others = kinds.filter((item) => item !== kind);
		void save({ kinds: on ? [...others, kind] : others, titles });
	}
</script>

<PanelState {problem} loading={enabled === null || devices === null} onretry={load}>
	<Card.Root>
		<Card.Header>
			<Card.Title class="flex flex-wrap items-center gap-2">
				{m.notifications_device()}
				{#if here}
					<Badge variant="green"><Check aria-hidden="true" />{m.notifications_device_on()}</Badge>
				{/if}
			</Card.Title>
			{#if here}<Card.Description>{here.name}</Card.Description>{/if}
		</Card.Header>
		<Card.Content class="flex flex-col gap-3">
			{#if !enabled}
				<p class="text-muted-foreground">{m.notifications_off_server()}</p>
			{:else if support === 'install-first'}
				<Alert.Root variant="tip">
					<Alert.Title>{m.notifications_install_title({ device })}</Alert.Title>
					<Alert.Description>
						<ol class="list-decimal pl-5">
							<!-- Safari's "Share" stands at the bottom on an iPhone, at the top on an iPad. -->
							<li>
								{device === 'iPad'
									? m.notifications_step_share_top()
									: m.notifications_step_share()}
							</li>
							<li>{m.notifications_step_home()}</li>
							<li>{m.notifications_step_open()}</li>
						</ol>
					</Alert.Description>
				</Alert.Root>
			{:else if support === 'unsupported'}
				<p class="text-muted-foreground">{m.notifications_unsupported()}</p>
			{:else if here}
				<div class="flex flex-wrap gap-2">
					<Button variant="outline" {busy} onclick={test}>
						{m.notifications_test()}
					</Button>
					<Button variant="ghost" onclick={switchOff}>{m.notifications_switch_off()}</Button>
				</div>
			{:else if blocked}
				<Alert.Root variant="warning">
					<Alert.Title>{m.notifications_blocked()}</Alert.Title>
					<Alert.Description>
						<ol class="list-decimal pl-5">
							{#each unblock as step (step)}<li>{UNBLOCK[step]()}</li>{/each}
							<li>{m.notifications_unblock_return()}</li>
						</ol>
					</Alert.Description>
				</Alert.Root>
			{:else}
				<Button class="self-start" {busy} onclick={switchOn}>
					{m.notifications_switch_on()}
				</Button>
			{/if}
		</Card.Content>
	</Card.Root>

	<Card.Root>
		<Card.Header><Card.Title>{m.notifications_when()}</Card.Title></Card.Header>
		<Card.Content>
			<ul class="divide-y">
				{#each shown as kind (kind)}
					<li class="py-2">
						<SwitchRow
							class="min-h-7"
							label={LABELS[kind]()}
							bind:checked={() => kinds.includes(kind), (on) => toggle(kind, on)}
						/>
					</li>
				{/each}
			</ul>
		</Card.Content>
	</Card.Root>

	<Card.Root>
		<Card.Header><Card.Title>{m.notifications_lock_screen()}</Card.Title></Card.Header>
		<Card.Content>
			<SwitchRow
				class="min-h-11"
				label={m.notifications_titles()}
				line={m.notifications_titles_hint()}
				bind:checked={() => titles, (on) => void save({ kinds, titles: on })}
			/>
		</Card.Content>
	</Card.Root>

	<Card.Root>
		<Card.Header>
			<Card.Title bind:ref={devicesTitle}>{m.notifications_devices()}</Card.Title>
		</Card.Header>
		<Card.Content>
			{#if !devices?.length}
				<EmptyNote size="line">{m.notifications_none()}</EmptyNote>
			{:else}
				<ul class="divide-y">
					{#each devices as device (device.id)}
						<li class="flex items-center gap-3 py-3">
							<div class="min-w-0 flex-1">
								<p class="truncate font-medium">{device.name}</p>
								<p class="text-sm text-muted-foreground">
									{[
										device.endpoint === endpoint ? m.notifications_this_device() : null,
										device.last_success_at
											? m.notifications_last({
													time: formatMoment(device.last_success_at)
												})
											: m.notifications_never()
									]
										.filter(Boolean)
										.join(' · ')}
								</p>
							</div>
							<IconButton
								label={m.notifications_remove_named({ name: device.name })}
								onclick={() => (removing = device)}
							>
								<Trash aria-hidden="true" />
							</IconButton>
						</li>
					{/each}
				</ul>
			{/if}
		</Card.Content>
	</Card.Root>
</PanelState>

<ConfirmDialog
	bind:open={() => removing !== null, (open) => !open && (removing = null)}
	title={m.notifications_remove_named({ name: removing?.name ?? '' })}
	description={m.notifications_remove_confirm()}
	confirmLabel={m.notifications_remove()}
	onconfirm={remove}
/>
