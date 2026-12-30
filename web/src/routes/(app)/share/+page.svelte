<script lang="ts">
	// Why it is built so: `.knowledge/architecture/pwa-and-push.md`.
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { PAGES } from '#lib/addresses.ts';
	import {
		isMissed,
		isUnkept,
		leftOut,
		SHARED_MAX_BYTES,
		SHARED_MAX_FILES,
		shareAddress,
		sharePath
	} from '#lib/app-cache.ts';
	import { BASE } from '#lib/base.ts';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import Loading from '#lib/components/Loading.svelte';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { reportError } from '#lib/errors.ts';
	import { fileSize } from '#lib/file-passport.ts';
	import { formatNumber, formatTime } from '#lib/i18n.ts';
	import { intakeOf } from '#lib/intake.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import { forgetShared, forgetSharedFile, readShares, type Share } from '#lib/shared-files.ts';
	import { stillHere } from '#lib/still-here.ts';
	import { uploads } from '#lib/upload.svelte.ts';

	// Files another app shared with the installed one (web/DESIGN.md, "App"). Nothing is uploaded
	// here by itself: the page shows every share that waits on the device, each with a question of
	// its own, and only "Hochladen" hands its files to the upload (into the personal space; the
	// inbox shows what came of them). The share that just came stands first, its id in the address
	// until the person has decided. A file stays on the device until its upload has a result; one
	// that failed stays, and the inbox's list leads back here to try again. What the device or its
	// limits left out of the share that just came, the page says (its address does).

	/** How long the page must have been in front, as it stands, before its buttons count. */
	const HELD_FOR_MS = 1000;

	/** The share that just came: the one the address names. */
	let asked = $state<string | null>(null);
	let shares = $state.raw<Share[] | null>(null);
	/** Why nothing of the share that just came waits here; null where it does, or none came. */
	let gone = $state<string | null>(null);
	/** How many of its files the limits left out. */
	let left = $state(0);
	const limits = {
		most: formatNumber(SHARED_MAX_FILES),
		size: formatNumber(SHARED_MAX_BYTES / 1024 / 1024)
	};
	let held = $state(true);
	let decided = false;
	const here = stillHere();

	let timer: ReturnType<typeof setTimeout> | undefined;
	const hold = () => {
		held = true;
		clearTimeout(timer);
	};
	const release = () => {
		hold();
		timer = setTimeout(() => (held = false), HELD_FOR_MS);
	};

	onMount(() => {
		const seen = () => (document.visibilityState === 'visible' ? release() : hold());
		window.addEventListener('focus', release);
		window.addEventListener('blur', hold);
		document.addEventListener('visibilitychange', seen);
		void show().then(release);
		return () => {
			clearTimeout(timer);
			window.removeEventListener('focus', release);
			window.removeEventListener('blur', hold);
			document.removeEventListener('visibilitychange', seen);
		};
	});

	/** The page of a share, where the inbox's list leads back to when a file of it failed. */
	const addressOf = (share: Share) => shareAddress(BASE, share.id, 0);

	async function show() {
		const still = here();
		const params = page.url.searchParams;
		const unkept = isUnkept(params);
		const missed = isMissed(params);
		asked = params.get('id');
		left = leftOut(params);
		let waiting: Share[] = [];
		try {
			if (session.user) waiting = await readShares(session.user.id);
		} catch (error) {
			reportError(error);
		}
		if (!still()) return;
		// What this window is uploading already is not asked about again.
		waiting = waiting.filter((share) => !uploads.busy(addressOf(share)));
		const first = (share: Share) => (share.id === asked ? 0 : 1);
		shares = waiting.sort((a, b) => first(a) - first(b));
		if (unkept) gone = m.share_unkept();
		else if (missed) gone = m.share_missed();
		else if (asked && shares[0]?.id !== asked) gone = missing();
		if (gone) await goto(sharePath(BASE), { replace: true });
	}

	function missing(): string {
		if (left === 0) return m.share_missing();
		return left === 1
			? m.share_too_large_one(limits)
			: m.share_too_large({ ...limits, count: formatNumber(left) });
	}

	/** A file's upload has a result: it leaves the device. */
	const drop = (file: File) => void forgetSharedFile(file).catch(reportError);

	async function upload(share: Share) {
		if (decided) return;
		decided = true;
		const taken = intakeOf(share.files);
		// What the upload does not take (another type, hidden) has its result already.
		const sent = new Set(taken.files.map((entry) => entry.file));
		for (const file of share.files) if (!sent.has(file)) drop(file);
		uploads.add(taken, {
			settled: (file, state) => {
				if (state !== 'failed') drop(file);
			},
			again: addressOf(share)
		});
		await goto(PAGES.inbox, { replace: true });
	}

	/** The share leaves the device. The others still wait for an answer; after the last one the
	 * inbox is next. */
	async function discard(share: Share) {
		if (decided) return;
		const still = here();
		try {
			await forgetShared(share.id);
		} catch (error) {
			reportError(error);
			return;
		}
		if (!still()) return;
		shares = (shares ?? []).filter((other) => other !== share);
		// The next card moves up under the pointer: a second click must not decide on it.
		release();
		if (shares.length === 0) await goto(PAGES.inbox, { replace: true });
		else if (share.id === asked) await goto(sharePath(BASE), { replace: true });
	}
</script>

<svelte:head><title>{m.share_title()} · {m.app_name()}</title></svelte:head>

<div class="flex flex-col gap-6">
	<PageHeader title={m.share_title()} />
	{#if !shares}
		<Loading />
	{:else if shares.length === 0}
		<EmptyNote>
			{gone ?? m.share_none()}
			{#snippet action()}
				<Button variant="outline" href={PAGES.inbox}>{m.share_to_inbox()}</Button>
			{/snippet}
		</EmptyNote>
	{:else}
		{#if gone}
			<Alert.Root variant="warning"><Alert.Description>{gone}</Alert.Description></Alert.Root>
		{/if}
		{#each shares as share, index (share.id)}
			{const own = $derived(share.id === asked)}
			<Card.Root
				as="section"
				class="flex flex-col gap-4"
				aria-label={own ? m.share_files() : undefined}
				aria-labelledby={own ? undefined : `share-${share.id}`}
			>
				{#if !own}
					<Card.Title id="share-{share.id}">
						{m.share_earlier({ time: formatTime(new Date(share.kept)) })}
					</Card.Title>
				{/if}
				{#if index === 0}
					<p class="text-sm text-muted-foreground">{m.share_hint()}</p>
				{/if}
				{#if own && left > 0}
					<Alert.Root variant="warning">
						<Alert.Description>
							{left === 1
								? m.share_left_out_one(limits)
								: m.share_left_out({ ...limits, count: formatNumber(left) })}
						</Alert.Description>
					</Alert.Root>
				{/if}
				<ul class="flex flex-col divide-y">
					{#each share.files as file, place (place)}
						<li class="flex items-baseline gap-3 py-2">
							<span class="min-w-0 flex-1 wrap-anywhere">{file.name}</span>
							<span class="shrink-0 text-sm text-muted-foreground">{fileSize(file.size)}</span>
						</li>
					{/each}
				</ul>
				<div class="flex justify-end gap-2">
					<Button variant="ghost" busy={held} onclick={() => discard(share)}>
						{m.share_discard()}
					</Button>
					<Button busy={held} onclick={() => upload(share)}>{m.upload_title()}</Button>
				</div>
			</Card.Root>
		{/each}
	{/if}
</div>
