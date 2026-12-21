<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import { page } from '$app/state';
	import ChannelRuleApply from '#lib/components/rules/ChannelRuleApply.svelte';
	import { FOLDER_RULES } from '#lib/folder-rule-channel.ts';
</script>

<ChannelRuleApply channel={FOLDER_RULES} id={page.params.id ?? ''} />
