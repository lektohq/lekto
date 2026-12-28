<script lang="ts">
	import { shareAddress, sharePath } from '#lib/app-cache.ts';
	import { BASE } from '#lib/base.ts';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import { waitingShares } from '#lib/shared-files.ts';
	import { uploads } from '#lib/upload.svelte.ts';
	import { onChange } from '#lib/watch.svelte.ts';

	// Files shared with the app that still wait on this device, without an answer or because their
	// upload broke off, with the way to their page (web/DESIGN.md, "App"). Those the list of the
	// uploads names stand there (`UploadSummary`). Nothing where nothing waits.
	let files = $state(0);

	const begin = latest();
	async function look() {
		const current = begin();
		const shares = session.user ? await waitingShares(session.user.id).catch(() => []) : [];
		if (!current()) return;
		const named = new Set(uploads.items.map((item) => item.again));
		files = shares
			.filter((share) => !named.has(shareAddress(BASE, share.id, 0)))
			.reduce((sum, share) => sum + share.files, 0);
	}
	void look();
	onChange(() => uploads.items.length, look);
</script>

{#if files > 0}
	<Alert.Root variant="warning" role="status" class="flex flex-wrap items-center gap-x-3 gap-y-2">
		<Alert.Description class="min-w-0 flex-1">
			{files === 1 ? m.share_waiting_one() : m.share_waiting({ count: formatNumber(files) })}
		</Alert.Description>
		<Button variant="outline" size="sm" href={sharePath(BASE)}>{m.view_pane()}</Button>
	</Alert.Root>
{/if}
