<script lang="ts">
	import { page } from '$app/state';
	import FolderRulePage from '#lib/components/rules/FolderRulePage.svelte';
</script>

{#key page.params.id}
	<FolderRulePage id={page.params.id ?? null} />
{/key}
